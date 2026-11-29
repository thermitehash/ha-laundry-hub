"""v0.3.8: washer settings per bin, dryer settings per dry type, loads and the washer."""

from __future__ import annotations

from datetime import timedelta
import json
from pathlib import Path
from types import MappingProxyType
from typing import Any

from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.laundry_hub import appliance
from custom_components.laundry_hub.care import TO_CONFIRM

from .test_app_api import ALEX, SAM, Client, clients
from .test_v028 import CLIENT_ID
from .test_v031 import make
from .test_v036 import notify
from .test_v037 import bin_id, dry_id, setup

FIXTURE = Path(__file__).parent / "fixtures" / "washer" / "smartthings_wd53.json"


@pytest.fixture(autouse=True)
def _now(freezer) -> None:
    freezer.move_to("2026-11-30 20:00:00+00:00")


def washer_fixture() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text())


async def add_dry_type(hass: HomeAssistant, hub: Any, name: str) -> str:
    hass.config_entries.async_add_subentry(
        hub.entry,
        ConfigSubentry(
            data=MappingProxyType(
                {"name": name, "color": [9, 9, 9], "light_entity": None, "order": 9}
            ),  # fmt: skip
            subentry_type="dry_type",
            title=name,
            unique_id=None,
        ),
    )
    await hass.async_block_till_done()
    hub = hub.entry.runtime_data
    return dry_id(hub, name)


def dirty(hub: Any, name: str, wash: str, dry: str, *, owner: str = SAM) -> Any:
    g = make(hub, name, "top", owner=owner)
    g.state, g.location = "in_wash", "laundry"
    g.wash_bin, g.dry_type = wash, dry
    return g


def darks_load(hub: Any) -> dict[str, Any]:
    darks = bin_id(hub, "Darks")
    out = {
        "tees": [dirty(hub, f"Black tee {n}", darks, dry_id(hub, "Dryer")) for n in range(3)],
        "hang": [dirty(hub, f"Navy shirt {n}", darks, dry_id(hub, "Hang rod")) for n in range(2)],
        "flat": [dirty(hub, "Charcoal sweater", darks, dry_id(hub, "Lay flat"))],
    }  # fmt: skip
    dirty(hub, "White tee", bin_id(hub, "Lights & whites"), dry_id(hub, "Dryer"))
    return out


async def test_settings_defaults_and_editing(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    client = Client(await hass_ws_client(hass))
    data = (await client("data"))["result"]
    bins = {b["name"]: b for b in data["wash_bins"]}
    assert bins["Darks"]["settings"]["water_temperature"] == "cold"
    assert "Inside out" in bins["Darks"]["settings"]["notes"]
    assert bins["Delicates"]["settings"]["cycle"] == "Delicates"
    assert bins["Delicates"]["settings"]["spin"] == "low"
    dries = {d["name"]: d for d in data["dry_types"]}
    assert dries["Dryer"]["settings"]["method"] == "machine"
    assert dries["Hang rod"]["settings"]["method"] == "hang"
    assert dries["Lay flat"]["settings"]["method"] == "flat"
    res = await client("zone/settings", zone_id=bin_id(hub, "Darks"),
                       settings={"water_temperature": "warm", "cycle": "Quick",
                                 "cycle_minutes": 30, "bubble_soak": True})  # fmt: skip
    s = res["result"]["settings"]
    assert (s["water_temperature"], s["cycle"], s["cycle_minutes"], s["bubble_soak"]) == (
        "warm", "Quick", 30, True,
    )  # fmt: skip
    assert res["result"]["summary"].startswith("Quick · Warm")
    bad = await client("zone/settings", zone_id=bin_id(hub, "Darks"),
                       settings={"water_temperature": "lava"})  # fmt: skip
    assert bad["error"]["code"] == "invalid_setting"
    reset = await client("zone/settings", zone_id=bin_id(hub, "Darks"),
                         settings={"water_temperature": None})  # fmt: skip
    assert reset["result"]["settings"]["water_temperature"] == "cold"


async def test_a_mixed_dry_type_bin_splits(hass: HomeAssistant, hass_ws_client) -> None:
    hub = await setup(hass)
    load = darks_load(hub)
    client = Client(await hass_ws_client(hass))
    plan = (await client("load/plan", wash_bin=bin_id(hub, "Darks")))["result"]
    assert plan["count"] == 6  # the White tee is in another bin
    assert plan["machine"]["count"] == 3
    assert {g["id"] for g in plan["machine"]["garments"]} == {
        g.id for g in load["tees"]
    }
    assert plan["machine"]["text"] == "Dry in machine: 3 (Medium, Normal dry)"
    assert plan["take_out"]["text"] == "Take out before drying: 3 — hang 2, lay flat 1"
    groups = {g["method"]: g for g in plan["take_out"]["groups"]}
    assert {g["id"] for g in groups["hang"]["garments"]} == {g.id for g in load["hang"]}
    assert [g["id"] for g in groups["flat"]["garments"]] == [load["flat"][0].id]
    assert groups["flat"]["instructions"].startswith("Lay flat")
    assert plan["wash_summary"].startswith("Normal · Cold")


async def test_the_combo_heat_is_the_gentlest_common_one(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    low = await add_dry_type(hass, hub, "Low heat")
    hub = hub.entry.runtime_data
    darks = bin_id(hub, "Darks")
    for n in range(2):
        dirty(hub, f"Jeans {n}", darks, dry_id(hub, "Dryer"))
    dirty(hub, "Black leggings", darks, low)
    plan = hub.laundry.plan(darks)
    m = plan["machine"]
    assert (m["heat"], m["dryness"]) == ("low", "less")
    assert m["label"] == "Low, Less dry"
    assert m["reason"] == "Low because of the Black leggings"
    # Never hotter than any garment allows, even with an explicit high type.
    hub.laundry.set_settings(hub.resolve_zone(dry_id(hub, "Dryer")), {"heat": "high"})
    assert hub.laundry.plan(darks)["machine"]["heat"] == "low"
    # And on the machine: "low" or below, never "medium".
    assert appliance.match_option("dry_heat", "low", ["air_fluff", "medium", "high"],
                                  at_most=True) == "air_fluff"  # fmt: skip


async def test_manual_combo_take_out_list_and_states(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    sent = await notify(hass, hub)
    load = darks_load(hub)
    hub.laundry.set_config({"combo": True})
    view = await hub.laundry.async_start(bin_id(hub, "Darks"), by=SAM)
    assert view["phase"] == "washing" and view["mode"] == "manual"
    assert len(view["machine"]) == 3 and len(view["take_out"]) == 3
    client = Client(await hass_ws_client(hass))
    again = await client("load/start", wash_bin=bin_id(hub, "Darks"))
    assert again["error"]["code"] == "load_running"
    # The timer (the bin's 60 min cycle) ends the wash phase: take out the rest.
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=61))
    await hass.async_block_till_done()
    assert hub.laundry.load["phase"] == "drying"
    msg = sent[-1]["message"]
    assert msg.startswith("Take out before drying: ")
    for g in load["hang"]:
        assert f"{g.name}: hang" in msg
    assert "Charcoal sweater: lay flat" in msg
    assert "Black tee" not in msg.split(". The rest")[0]
    assert all(g.state == "drying" for g in load["hang"] + load["flat"])
    assert all(g.state == "in_wash" for g in load["tees"])  # still in the drum
    res = (await client("load/done"))["result"]["load"]
    assert res["phase"] == "done"
    assert all(g.state == "put_away" and g.location == "laundry" for g in load["tees"])
    assert all(g.state == "drying" for g in load["hang"] + load["flat"])
    assert sent[-1]["message"].startswith("Darks is done: 3 clean and dry")


async def register_washer(hass: HomeAssistant) -> str:
    fx = washer_fixture()
    st = MockConfigEntry(domain="smartthings", title="SmartThings")
    st.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=st.entry_id, identifiers={("smartthings", "washer-1")},
        name=fx["device"]["name"], manufacturer=fx["device"]["manufacturer"],
        model=fx["device"]["model"],
    )  # fmt: skip
    reg = er.async_get(hass)
    for e in fx["entities"]:
        domain, obj = e["entity_id"].split(".", 1)
        entry = reg.async_get_or_create(
            domain, "smartthings", e["entity_id"], device_id=device.id,
            suggested_object_id=obj, original_name=e["original_name"],
            translation_key=e["translation_key"], config_entry=st,
        )  # fmt: skip
        assert entry.entity_id == e["entity_id"]
        hass.states.async_set(e["entity_id"], e["state"], e["attributes"])
    return device.id


async def test_smartthings_washer_detect_apply_and_follow(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    sent = await notify(hass, hub)
    device_id = await register_washer(hass)
    calls: list[ServiceCall] = []
    for domain, service in (
        ("select", "select_option"),
        ("switch", "turn_on"),
        ("switch", "turn_off"),
    ):
        hass.services.async_register(domain, service, calls.append)
    client = Client(await hass_ws_client(hass))
    devices = (await client("washer/devices"))["result"]["devices"]
    assert [d["id"] for d in devices] == [device_id] and devices[0][
        "profile"
    ] == "smartthings"
    found = (await client("washer/detect", device_id=device_id))["result"]
    roles = found["roles"]
    assert found["profile_name"] == "Samsung SmartThings" and found["combo"] is True
    assert roles["machine_state"] == "sensor.washer_washer_machine_state"
    assert roles["job_state"] == "sensor.washer_washer_job_state"
    assert roles["water_temperature"] == "select.washer_water_temperature"
    assert roles["spin"] == "select.washer_spin_level"
    assert roles["softener"] == "select.washer_flexible_compartment_dispense_amount"
    assert roles["wrinkle_prevent"] == "switch.washer_wrinkle_prevent"
    assert roles["remote_control"] == "binary_sensor.washer_remote_control"
    cfg = (await client("washer/config", mode="device", device_id=device_id))["result"]
    assert cfg["combo"] is True and cfg["roles"] == roles
    # Re-map one role by hand.
    cfg = (await client("washer/config", roles={"power": "sensor.washer_power_meter"}))[
        "result"
    ]
    assert cfg["roles"]["power"] == "sensor.washer_power_meter"
    load = darks_load(hub)
    await hub.laundry.async_start(bin_id(hub, "Darks"), by=SAM)
    # Darks: cold (already), medium spin (was extra_high): only the spin changes.
    applied = [(c.domain, c.service, dict(c.data)) for c in calls]
    assert applied == [("select", "select_option",
                        {"entity_id": "select.washer_spin_level", "option": "medium"})]  # fmt: skip
    assert hub.laundry.load["applied"] == [{"role": "spin", "value": "medium"}]

    async def job(machine: str, phase: str) -> None:
        hass.states.async_set("sensor.washer_washer_machine_state", machine,
                              {"device_class": "enum", "options": ["pause", "run", "stop"]})  # fmt: skip
        hass.states.async_set(
            "sensor.washer_washer_job_state", phase, {"device_class": "enum"}
        )
        await hass.async_block_till_done()

    await job("run", "wash")
    await job("run", "rinse")
    await job("run", "spin")
    assert hub.laundry.load["phase"] == "washing" and not sent
    await job("run", "drying")  # end of spin
    assert hub.laundry.load["phase"] == "drying"
    assert sent[-1]["message"].startswith("Take out before drying: ")
    assert all(g.state == "drying" for g in load["hang"] + load["flat"])
    await job("run", "cooling")
    await job("stop", "finish")
    assert hub.laundry.load["phase"] == "done"
    assert all(g.state == "put_away" and g.location == "laundry" for g in load["tees"])
    assert all(g.state == "drying" for g in load["hang"] + load["flat"])


async def test_power_monitor_with_a_separate_dryer(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    await notify(hass, hub)
    hass.states.async_set(
        "sensor.plug_power", "0", {"unit_of_measurement": "W", "device_class": "power"}
    )
    hub.laundry.set_config(
        {"mode": "power", "power_entity": "sensor.plug_power", "combo": False}
    )
    load = darks_load(hub)
    await hub.laundry.async_start(bin_id(hub, "Darks"), by=SAM)
    hass.states.async_set(
        "sensor.plug_power",
        "350",
        {"unit_of_measurement": "W", "device_class": "power"},
    )
    await hass.async_block_till_done()
    hass.states.async_set(
        "sensor.plug_power",
        "1.2",
        {"unit_of_measurement": "W", "device_class": "power"},
    )
    await hass.async_block_till_done()
    assert hub.laundry.load["phase"] == "washing"  # not quiet for 5 minutes yet
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=6))
    await hass.async_block_till_done()
    # Washer done: machine-dry garments go in the dryer, the rest hang.
    assert hub.laundry.load["phase"] == "drying"
    assert all(g.state == "drying" for g in load["tees"] + load["hang"] + load["flat"])
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=70))
    await hass.async_block_till_done()
    assert hub.laundry.load["phase"] == "done"
    assert all(g.state == "put_away" and g.location == "laundry" for g in load["tees"])
    assert all(g.state == "drying" for g in load["hang"] + load["flat"])


async def test_wash_bin_and_dry_type_confirmed_independently(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    g = make(hub, "Grey cardigan", "top", subtype="cardigan")
    g.description = {
        **g.description,
        "colors": [{"name": "grey"}],
        "material": ["wool"],
    }
    hub.care.apply(g, hub.care.suggest(hub.care.facts(g)), accept=False)
    assert g.care_status == TO_CONFIRM
    client = Client(await hass_ws_client(hass))
    res = (await client("care/confirm", garment_id=g.id, dry_type=dry_id(hub, "Hang rod"),
                        fields=["dry_type"]))["result"]  # fmt: skip
    assert res["garment"]["care_confirmed"] == {"wash_bin": False, "dry_type": True}
    assert res["garment"]["care_status"] == "to_confirm"
    assert g.dry_type == dry_id(hub, "Hang rod")
    # The learned rule is about the dry type only.
    assert (
        res["rule"]["dry_type"] == dry_id(hub, "Hang rod")
        and res["rule"]["wash_bin"] is None
    )
    res = (await client("care/confirm", garment_id=g.id, fields=["wash_bin"]))["result"]
    assert res["garment"]["care_status"] == "confirmed" and res["rule"] is None
    assert res["garment"]["care_confirmed"] == {"wash_bin": True, "dry_type": True}
    # A partial rule fills its field; the other comes from the usual guess.
    other = make(hub, "Grey cardigan 2", "top", subtype="cardigan")
    other.description = {
        **other.description,
        "colors": [{"name": "grey"}],
        "material": ["wool"],
    }
    s = hub.care.suggest(hub.care.facts(other))
    assert s["source"] == "rule" and s["dry_type"] == dry_id(hub, "Hang rod")
    assert s["wash_bin"] == bin_id(hub, "Delicates")


def test_option_mapping_uses_each_entitys_own_options() -> None:
    m = appliance.match_option
    assert (
        m("water_temperature", "cold", ["none", "tap_cold", "cold", "warm"]) == "cold"
    )
    hc = ["laundry_care_washer_enum_type_temperature_cold",
          "laundry_care_washer_enum_type_temperature_g_c_30",
          "laundry_care_washer_enum_type_temperature_g_c_40",
          "laundry_care_washer_enum_type_temperature_g_c_60"]  # fmt: skip
    assert m("water_temperature", "warm", hc) == hc[2]
    assert m("water_temperature", "hot", hc) == hc[3]
    rpm = ["rpm_400", "rpm_800", "rpm_1000", "rpm_1400"]
    assert m("spin", "extra_high", rpm) == "rpm_1400"
    assert m("spin", "low", rpm) in ("rpm_800", "rpm_400")
    assert m("amount", "standard", ["off", "low", "normal", "high"]) == "normal"
    assert (
        m("dry_level", "normal", ["iron_dry", "cupboard_dry", "extra_dry"])
        == "cupboard_dry"
    )
    assert m("dry_heat", "medium", ["low", "high"], at_most=True) == "low"
    # Status-only and generic detection both work on the real SmartThings set.
    fx = washer_fixture()["entities"]
    generic = appliance.detect(fx, None)
    assert generic["roles"]["job_state"] == "sensor.washer_washer_job_state"
    assert generic["roles"]["start"] == "select.washer"
    assert appliance.phase_of("wrinkle_prevent") == "finished"
    assert appliance.phase_of("ai_spin") == "spinning"
    assert appliance.phase_of("delay_wash") == "idle"
    by_id = {e["entity_id"]: e for e in fx}
    calls = appliance.setting_calls(
        generic["roles"], by_id,
        {"water_temperature": "warm", "spin": "extra_high", "detergent": "extra",
         "bubble_soak": True},
    )  # fmt: skip
    assert [(c["role"], c["value"]) for c in calls] == [
        ("water_temperature", "warm"), ("detergent", "extra"), ("bubble_soak", True),
    ]  # fmt: skip
    # Remote start only when the machine allows it.
    assert appliance.start_call(generic["roles"], by_id) is None
    by_id["binary_sensor.washer_remote_control"] = {
        **by_id["binary_sensor.washer_remote_control"],
        "state": "on",
    }
    assert appliance.start_call(generic["roles"], by_id)["data"]["option"] == "run"


async def test_members_see_only_their_own_garments_in_a_load(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass, app_access="household")
    user = await hass.auth.async_create_user("Alex Kid", group_ids=["system-users"])
    refresh = await hass.auth.async_create_refresh_token(user, CLIENT_ID)
    hass.states.async_set(ALEX, "home", {"user_id": user.id})
    member = (user, hass.auth.async_create_access_token(refresh))
    darks = bin_id(hub, "Darks")
    mine = dirty(hub, "Alex hoodie", darks, dry_id(hub, "Hang rod"), owner=ALEX)
    dirty(hub, "Sam leggings", darks, dry_id(hub, "Hang rod"))
    dirty(hub, "Sam tee", darks, dry_id(hub, "Dryer"))
    admin, kid = await clients(hass, hass_ws_client, member)
    plan = (await kid("load/plan", wash_bin=darks))["result"]
    names = [g["name"] for grp in plan["take_out"]["groups"] for g in grp["garments"]]
    assert names == [mine.name] and plan["machine"]["garments"] == []
    assert plan["take_out"]["count"] == 2  # counts stay household-wide
    started = (await kid("load/start", wash_bin=darks))["result"]["load"]
    assert [g["name"] for g in started["take_out"]] == [mine.name]
    assert started["take_out_count"] == 2 and started["take_out_text"] is None
    data = (await kid("data"))["result"]
    assert set(data["washer"]) == {"mode", "combo", "status", "profile_name",
                                   "offline_text", "can_pause", "can_resume", "remote_start_allowed"}  # fmt: skip
    assert (await kid("washer/config", mode="off"))["error"]["code"] == "unauthorized"
    full = (await admin("data"))["result"]["load"]
    assert len(full["take_out"]) == 2

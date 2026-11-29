"""v0.3.9: pause/resume, the offline fallback, auto-link, clean to put away."""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import Any

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.laundry_hub.laundry import OFFLINE_TEXT

from .test_app_api import ALEX, SAM, Client, clients
from .test_v028 import CLIENT_ID
from .test_v036 import notify
from .test_v037 import bin_id, dry_id, setup
from .test_v038 import darks_load, dirty, register_washer, washer_fixture

START = dt_util.parse_datetime("2026-12-15 18:00:00+00:00")
_clock: list[Any] = []


@pytest.fixture(autouse=True)
def _now(freezer) -> None:
    freezer.move_to(START)
    _clock[:] = [freezer]


async def tick(hass: HomeAssistant, minutes: float) -> None:
    """Move the clock to START + minutes and let timers fire."""
    when = START + timedelta(minutes=minutes)
    _clock[0].move_to(when)
    async_fire_time_changed(hass, when)
    await hass.async_block_till_done()


def selects(hass: HomeAssistant) -> list[ServiceCall]:
    calls: list[ServiceCall] = []
    for domain, service in (("select", "select_option"), ("switch", "turn_on"),
                            ("switch", "turn_off")):  # fmt: skip
        hass.services.async_register(domain, service, calls.append)
    return calls


async def test_heathers_washer_links_itself_as_a_combo(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    assert hub.catalog.washer == {}
    await register_washer(hass)
    await tick(hass, 1.5)
    cfg = hub.laundry.config()
    assert cfg["mode"] == "device" and cfg["combo"] is True
    assert cfg["apply_settings"] is True and cfg["remote_start"] is False
    assert cfg["profile"] == "smartthings" and hub.catalog.washer["auto_linked"]
    assert cfg["roles"]["job_state"] == "sensor.washer_washer_job_state"
    # Never again once set up (even by hand to manual).
    hub.laundry.set_config({"mode": "manual"})
    await tick(hass, 3)
    assert hub.laundry.config()["mode"] == "manual"


async def test_offline_washer_falls_back_to_manual_quietly(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    hub = await setup(hass)
    device_id = await register_washer(hass)
    hub.laundry.set_config({"mode": "device", "device_id": device_id})
    load = darks_load(hub)
    await hub.laundry.async_start(bin_id(hub, "Darks"), by=SAM)
    assert hub.laundry.load["mode"] == "device"
    caplog.clear()
    caplog.set_level(logging.DEBUG, logger="custom_components.laundry_hub")
    # The SmartThings connection ends: every mapped entity disappears.
    for e in washer_fixture()["entities"]:
        hass.states.async_remove(e["entity_id"])
    await hass.async_block_till_done()
    await tick(hass, 1.5)
    assert hub.laundry.config()["mode"] == "device"  # not yet: under 10 minutes
    await tick(hass, 12)
    cfg = hub.laundry.config()
    assert cfg["mode"] == "manual" and cfg["fallback"]["previous_mode"] == "device"
    assert cfg["fallback"]["device_name"] == "Washer"
    assert hub.laundry.load["mode"] == "manual"  # the running load goes on, on a timer
    data = hub.snapshot()  # what the panel and app read
    assert data["washer"]["offline_text"] == OFFLINE_TEXT
    assert data["washer"]["can_pause"] is False
    # Every setting is still there, as written instructions.
    dirty(hub, "Navy jeans", bin_id(hub, "Lights & whites"), dry_id(hub, "Dryer"))
    plan = hub.laundry.plan(bin_id(hub, "Lights & whites"))
    assert plan["offline"] is True
    assert "Water temperature: Warm" in plan["instructions"]
    assert "Softener / bleach compartment: Standard" in plan["instructions"]
    assert plan["instructions"][0] == "Cycle: Normal"
    # Quiet: one info line at the switch, nothing more while ticking on.
    for _ in range(5):
        await tick(hass, 15 + _)
    records = [
        r for r in caplog.records if r.name.startswith("custom_components.laundry_hub")
    ]
    assert [r.levelno for r in records if r.levelno >= logging.WARNING] == []
    own = [r for r in records if r.name == "custom_components.laundry_hub.laundry"]
    assert [r.levelno for r in own] == [logging.INFO]
    # The timer still finishes the load.
    await tick(hass, 200)  # the wash phase's timer…
    assert hub.laundry.load["phase"] == "drying"
    await tick(hass, 270)  # …then the dry phase's
    assert hub.laundry.load["phase"] == "done"
    assert all(g.state == "put_away" and g.location == "laundry" for g in load["tees"])
    # A power sensor appears: offered as Re-detect; choosing it clears the banner.
    hass.states.async_set("sensor.washer_plug_power", "0",
                          {"device_class": "power", "unit_of_measurement": "W",
                           "friendly_name": "Washer plug power"})  # fmt: skip
    await tick(hass, 275)
    redetect = hub.snapshot()["washer"]["redetect"]
    assert [p["entity_id"] for p in redetect["power_sensors"]] == [
        "sensor.washer_plug_power"
    ]
    cfg = hub.laundry.set_config(
        {"mode": "power", "power_entity": "sensor.washer_plug_power"}
    )
    assert cfg["fallback"] is None and cfg["offline_text"] is None


async def test_pause_and_resume_only_with_remote_control(
    hass: HomeAssistant, hass_ws_client, hass_admin_user
) -> None:
    hub = await setup(hass)
    hass.states.async_set(SAM, "home", {"user_id": hass_admin_user.id})  # an admin
    sent = await notify(hass, hub)
    calls = selects(hass)
    device_id = await register_washer(hass)
    # v0.3.14: Resume is a remote start, so remote start is on here.
    hub.laundry.set_config(
        {"mode": "device", "device_id": device_id, "remote_start": True}
    )
    darks_load(hub)
    await hub.laundry.async_start(bin_id(hub, "Darks"), by=SAM)
    client = Client(await hass_ws_client(hass))

    def machine(state: str, job: str) -> None:
        hass.states.async_set(
            "sensor.washer_washer_machine_state", state, {"device_class": "enum"}
        )
        hass.states.async_set(
            "sensor.washer_washer_job_state", job, {"device_class": "enum"}
        )

    machine("run", "wash")
    await hass.async_block_till_done()
    # Remote control off: no button, and the command says why.
    assert hub.laundry.can_pause() is False
    res = await client("load/pause")
    assert res["error"]["code"] == "cant_pause"
    hass.states.async_set("binary_sensor.washer_remote_control", "on")
    await hass.async_block_till_done()
    load = (await client("data"))["result"]["load"]
    assert load["can_pause"] is True and load["can_resume"] is False
    # Spin ends: the take-out notification offers Pause washer (never automatic).
    machine("run", "spin")
    await hass.async_block_till_done()
    machine("run", "drying")
    await hass.async_block_till_done()
    assert sent[-1]["data"]["actions"] == [
        {"action": "LH_LOAD|pause", "title": "Pause washer"}
    ]
    assert not [c for c in calls if c.data.get("option") == "pause"]
    hass.bus.async_fire("mobile_app_notification_action", {"action": "LH_LOAD|pause"})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert dict(calls[-1].data) == {"entity_id": "select.washer", "option": "pause"}
    assert sent[-1]["data"]["actions"] == [
        {"action": "LH_LOAD|resume", "title": "Resume"}
    ]
    machine("pause", "drying")
    await hass.async_block_till_done()
    load = (await client("data"))["result"]["load"]
    assert load["can_resume"] is True and load["can_pause"] is False and load["paused"]
    res = await client("load/pause", resume=True)
    assert res["success"] and dict(calls[-1].data) == {
        "entity_id": "select.washer",
        "option": "run",
    }


async def test_clean_to_put_away_tile_and_sensor(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass, app_access="household")
    darks = bin_id(hub, "Darks")
    mine = dirty(hub, "Alex jeans", darks, dry_id(hub, "Dryer"), owner=ALEX)
    theirs = dirty(hub, "Sam jeans", darks, dry_id(hub, "Dryer"))
    hung = dirty(hub, "Sam blouse", darks, dry_id(hub, "Hang rod"))
    await hub.laundry.async_start(darks, by=SAM)
    await hub.laundry.async_advance("all")
    hub.notify_changed()
    await hass.async_block_till_done()
    state = hass.states.get("sensor.laundry_hub_clean_to_put_away")
    assert state is not None and state.state == "2"
    assert state.attributes["garments"] == ["Alex jeans", "Sam jeans"]
    assert state.attributes["by_person"] == {ALEX: 1, SAM: 1}
    assert hung.state == "drying"
    # A closet tap puts it away as usual.
    await hub.async_handle_tap("closet_1", theirs.uids[0])
    await hass.async_block_till_done()
    assert hass.states.get("sensor.laundry_hub_clean_to_put_away").state == "1"
    # Members only see their own (the panel's tile reads data.garments).
    user = await hass.auth.async_create_user("Alex Kid", group_ids=["system-users"])
    refresh = await hass.auth.async_create_refresh_token(user, CLIENT_ID)
    hass.states.async_set(ALEX, "home", {"user_id": user.id})
    _admin, kid = await clients(
        hass, hass_ws_client, (user, hass.auth.async_create_access_token(refresh))
    )
    data = (await kid("data"))["result"]
    clean = [
        g["name"]
        for g in data["garments"]
        if g["state"] == "put_away" and g["location"] == "laundry"
    ]
    assert clean == [mine.name]


async def test_suggested_in_notifications_and_the_plan(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    sent = await notify(hass, hub)
    load = darks_load(hub)
    unsure = load["hang"][0]
    unsure.care_status = "to_confirm"
    unsure.care_suggestion = {"wash_bin": unsure.wash_bin, "dry_type": unsure.dry_type,
                              "confidence": 0.5, "source": "local", "label": "Darks · Hang rod",
                              "confirmed": {"wash_bin": True, "dry_type": False}}  # fmt: skip
    tee = load["tees"][0]
    tee.care_status = "to_confirm"
    plan = hub.laundry.plan(bin_id(hub, "Darks"))
    flagged = {
        g["name"]
        for grp in plan["take_out"]["groups"]
        for g in grp["garments"]
        if g["suggested"]
    }
    flagged |= {g["name"] for g in plan["machine"]["garments"] if g["suggested"]}
    assert flagged == {unsure.name, tee.name}
    hub.laundry.set_config({"combo": False})
    await hub.laundry.async_start(bin_id(hub, "Darks"), by=SAM)
    await hub.laundry.async_advance("wash")
    msg = sent[-1]["message"]
    assert f"{unsure.name}: hang (suggested)" in msg
    assert "1 in the machine with care still suggested" in msg
    # The "right?" question at the laundry names the suggestion.
    other = dirty(hub, "Red tee", bin_id(hub, "Reds"), dry_id(hub, "Dryer"))
    other.state, other.location = "put_away", "closet_1"
    hub.care.apply(other, {"wash_bin": bin_id(hub, "Reds"), "dry_type": dry_id(hub, "Dryer"),
                           "confidence": 0.4, "source": "local"}, accept=False)  # fmt: skip
    await hub.async_handle_tap("laundry", other.uids[0], "auto")
    await hass.async_block_till_done()
    assert sent[-1]["message"] == "Red tee: Reds · Dryer (suggested) — right?"


# --- appended to v0.3.9 ------------------------------------------------------------


async def test_tryon_from_an_unassigned_card_assigns_the_owner(
    hass: HomeAssistant, hass_ws_client
) -> None:
    from .test_v026 import stored_card

    hub = await setup(hass, app_access="household")
    for cid in ("c1", "c2", "c3", "c4"):
        hub.catalog.purchases[cid] = stored_card(cid, f"Jeans {cid}", "lands_end")
    hub.catalog.purchases["c4"]["owner"] = SAM
    user = await hass.auth.async_create_user("Alex Kid", group_ids=["system-users"])
    refresh = await hass.auth.async_create_refresh_token(user, CLIENT_ID)
    hass.states.async_set(ALEX, "home", {"user_id": user.id})
    admin, kid = await clients(
        hass, hass_ws_client, (user, hass.auth.async_create_access_token(refresh))
    )
    info = (await admin("api_info"))["result"]
    assert "tryon_assign" in info["capabilities"]
    # Admin (not a household person): must say whose it was.
    res = await admin("tryon/from_card", card_id="c1")
    assert res["error"]["code"] == "owner_needed"
    assert hub.catalog.purchases["c1"].get("owner") is None and not hub.catalog.tryons
    res = (await admin("tryon/from_card", card_id="c1", owner=SAM))["result"]
    assert res["tryon"]["owner"] == SAM and res["card"]["owner"] == SAM
    assert res["tryon"]["outcome"] == "returning"
    # A member: assigned to themselves, never to someone else.
    res = (await kid("tryon/from_card", card_id="c2"))["result"]
    assert (
        res["tryon"]["owner"] == ALEX and hub.catalog.purchases["c2"]["owner"] == ALEX
    )
    res = await kid("tryon/from_card", card_id="c3", owner=SAM)
    assert res["error"]["code"] == "unauthorized"
    assert hub.catalog.purchases["c3"].get("owner") is None
    # An assigned card keeps its owner.
    res = (await admin("tryon/from_card", card_id="c4", owner=ALEX))["result"]
    assert res["tryon"]["owner"] == SAM and hub.catalog.purchases["c4"]["owner"] == SAM
    assert (await kid("tryon/from_card", card_id="c4"))["error"][
        "code"
    ] == "unauthorized"


async def test_stats_sensors_for_every_owner_without_any_setup(
    hass: HomeAssistant,
) -> None:
    from .test_v031 import make

    hub = await setup(hass)  # no suggestions, schedules or fit set up
    make(hub, "Tee", "top")
    make(hub, "Uniform shirt", "top", uniform=True)
    hub.notify_changed()
    await hass.async_block_till_done()
    worn = hass.states.get("sensor.laundry_hub_sam_worn_90d_pct")
    unworn = hass.states.get("sensor.laundry_hub_sam_unworn_90d")
    assert worn is not None and unworn is not None
    assert unworn.state == "1"  # the uniform isn't counted
    assert hass.states.get("sensor.laundry_hub_alex_unworn_90d") is None
    # Alex's first garment adds Alex's sensors, no restart.
    make(hub, "Hoodie", "top", owner=ALEX)
    hub.notify_changed()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.laundry_hub_alex_worn_90d_pct") is not None
    assert hass.states.get("sensor.laundry_hub_alex_unworn_90d") is not None
    # Alex is removed from Home Assistant: the sensors go.
    hass.states.async_remove(ALEX)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.laundry_hub_alex_unworn_90d") is None
    assert hass.states.get("sensor.laundry_hub_sam_unworn_90d") is not None
    # Garments without an owner are counted for the Settings note.
    make(hub, "Mystery scarf", "accessory").owner = None
    assert hub.snapshot()["unowned_garments"] == 1


async def test_station_shows_check_for_unconfirmed_care(hass: HomeAssistant) -> None:
    from homeassistant.helpers import device_registry as dr
    from pytest_homeassistant_custom_component.common import async_mock_service

    from .conftest import add_esphome_station
    from .test_v031 import make

    _, laundry = add_esphome_station(hass, "laundry-room")
    feedback = async_mock_service(hass, "esphome", "laundry_room_feedback")
    hub = await setup(hass, station_devices={"laundry": laundry})
    sure = make(hub, "Black tee", "top")
    unsure = make(hub, "Red tee", "top")
    hub.care.apply(unsure, hub.care.local({"colors": ["red"]}), accept=False)
    # Old firmware: plain "known" (no reflash needed, nothing breaks).
    await hub.async_handle_tap("laundry", unsure.uids[0], "auto")
    await hass.async_block_till_done()
    assert feedback[-1].data["result"] == "known"
    unsure.state, unsure.location = "put_away", "closet_1"
    dr.async_get(hass).async_update_device(
        laundry, sw_version="0.3.9 (ESPHome 2025.11.2)"
    )
    await hub.async_handle_tap("laundry", unsure.uids[0], "auto")
    await hass.async_block_till_done()
    assert feedback[-1].data["result"] == "check"
    await hub.async_handle_tap("laundry", sure.uids[0], "auto")
    await hass.async_block_till_done()
    assert feedback[-1].data["result"] == "known"


async def test_owner_settings_say_whose_they_are(
    hass: HomeAssistant, hass_ws_client
) -> None:
    await setup(hass)
    client = Client(await hass_ws_client(hass))
    res = (await client("owner/settings", owner=SAM, show_fit_scores=False))["result"]
    assert res["owner"] == SAM
    data = (await client("data"))["result"]
    assert all(v["owner"] == k for k, v in data["owners"].items())

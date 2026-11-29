"""v0.3.13: a quieter Find washer, one entity per role, drying set by hand."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from .test_app_api import SAM, Client
from .test_v036 import notify
from .test_v037 import bin_id, setup
from .test_v038 import darks_load, register_washer


def add_device(
    hass: HomeAssistant,
    domain: str,
    name: str,
    entities: list[tuple[str, dict[str, Any]]],
    *,
    model: str | None = None,
) -> str:
    entry = MockConfigEntry(domain=domain, title=domain.replace("_", " ").title())
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(domain, name)}, name=name, model=model,
    )  # fmt: skip
    reg = er.async_get(hass)
    for entity_id, attrs in entities:
        d, obj = entity_id.split(".", 1)
        reg.async_get_or_create(d, domain, entity_id, device_id=device.id,
                                suggested_object_id=obj, config_entry=entry,
                                original_name=attrs.pop("original_name", obj))  # fmt: skip
        hass.states.async_set(entity_id, attrs.pop("state", "on"), attrs)
    return device.id


async def test_find_washer_lists_only_real_washers_best_first(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    washer = await register_washer(hass)
    add_device(hass, "sonos", "Laundry", [("media_player.laundry", {})])
    add_device(hass, "music_assistant", "Laundry", [("media_player.laundry_2", {})])
    add_device(hass, "hacs", "Laundry Hub", [("update.laundry_hub", {})])
    fridge = add_device(hass, "ge_home", "Fridge", [
        ("sensor.fridge_door_status", {"device_class": "enum", "options": ["open", "closed"]}),
        ("sensor.fridge_temperature", {"unit_of_measurement": "°F"}),
    ], model="GE Profile Refrigerator")  # fmt: skip
    oven = add_device(hass, "ge_home", "Oven", [
        ("sensor.oven_cook_mode", {}), ("sensor.oven_time_remaining", {"unit_of_measurement": "min"}),
    ])  # fmt: skip
    client = Client(await hass_ws_client(hass))
    res = (await client("washer/devices"))["result"]
    assert [d["id"] for d in res["devices"]] == [washer]
    assert res["devices"][0]["best"] is True and res["devices"][0]["roles_filled"] == 14
    others = {d["id"] for d in res["others"]}
    assert others == {fridge, oven}  # GE Home appliances, under "Other devices"
    names = {d["name"] for d in res["devices"] + res["others"]}
    assert "Laundry" not in names and "Laundry Hub" not in names  # speakers, the hub
    assert all(d["roles_filled"] < 4 for d in res["others"])
    assert hub.laundry.config()["device_id"] is None


async def test_one_entity_per_role_and_time_remaining_calculated(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    device_id = await register_washer(hass)
    client = Client(await hass_ws_client(hass))
    found = (await client("washer/detect", device_id=device_id))["result"]
    picks = [e for e in found["roles"].values() if e]
    assert len(picks) == len(set(picks)) == 14
    assert found["roles"]["time_remaining"] is None
    assert found["roles_derived"] == [{"role": "time_remaining", "from": "completion_time",
                                       "label": "Time remaining",
                                       "text": "Calculated from Completion time"}]  # fmt: skip
    assert found["roles_missing"] == [
        "Extra rinse",
        "Dryer heat",
        "Dryness level",
        "Dry time",
    ]
    assert (
        found["roles_text"] == "14 of 19 roles filled · 5 not available on this washer"
    )
    labels = {e["entity_id"]: e["name"] for e in found["entities"]}
    assert labels["select.washer"] == "Washer · Start"  # no name of its own
    assert labels["sensor.washer_washer_machine_state"] == "Machine state"
    cfg = (await client("washer/config", mode="device", device_id=device_id))["result"]
    assert cfg["roles_text"] == found["roles_text"]
    # A duplicate saved earlier is dropped when read; a new one is refused.
    hub.catalog.washer["roles"]["time_remaining"] = (
        "sensor.washer_washer_completion_time"
    )
    assert hub.laundry.config()["roles"]["time_remaining"] is None
    res = await client("washer/config",
                       roles={"time_remaining": "sensor.washer_washer_completion_time"})  # fmt: skip
    assert res["error"]["code"] == "duplicate_role"
    # Machine state and job may share one entity (some brands report both there).
    ok = await client(
        "washer/config", roles={"job_state": "sensor.washer_washer_machine_state"}
    )
    assert ok["success"]


async def test_combo_drying_shown_to_set_by_hand(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    sent = await notify(hass, hub)
    device_id = await register_washer(hass)
    hub.laundry.set_config({"mode": "device", "device_id": device_id})
    darks_load(hub)
    plan = hub.laundry.plan(bin_id(hub, "Darks"))
    m = plan["machine"]
    assert m["by_hand"] is True
    assert m["hand_text"] == "Set drying on the washer: Medium · Normal dry · 60 min"
    view = await hub.laundry.async_start(bin_id(hub, "Darks"), by=SAM)
    assert view["dry"]["by_hand"] is True
    assert all(a["role"] not in ("dry_heat", "dry_level") for a in view["applied"])
    await hub.laundry.async_advance("wash")
    assert "set them by hand" in sent[-1]["message"]
    hub.laundry.cancel()
    # A washer that does expose a dryer heat select: applied, not "by hand".
    hass.states.async_set("select.washer_dry_heat", "medium",
                          {"options": ["low", "medium", "high"]})  # fmt: skip
    hub.laundry.set_config({"roles": {"dry_heat": "select.washer_dry_heat"}})
    assert hub.laundry.plan(bin_id(hub, "Darks"))["machine"]["by_hand"] is False

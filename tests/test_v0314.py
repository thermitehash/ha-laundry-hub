"""v0.3.14: roles counted right, time roles typed, resume for admins, clean counts."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant, ServiceCall

from custom_components.laundry_hub import appliance

from .test_app_api import ALEX, SAM, Client, clients
from .test_v028 import CLIENT_ID
from .test_v036 import notify
from .test_v037 import bin_id, dry_id, setup
from .test_v038 import darks_load, dirty, register_washer, washer_fixture


async def test_summary_counts_calculated_apart_from_missing(
    hass: HomeAssistant, hass_ws_client
) -> None:
    await setup(hass)
    device_id = await register_washer(hass)
    client = Client(await hass_ws_client(hass))
    found = (await client("washer/detect", device_id=device_id))["result"]
    assert (
        found["roles_text"] == "14 of 19 roles filled · 1 calculated · 4 not available"
    )
    assert "Time remaining" not in found["roles_missing"]  # derived, not missing
    assert [d["role"] for d in found["roles_derived"]] == ["time_remaining"]
    assert len(found["roles_missing"]) == 4
    cfg = (await client("washer/config", mode="device", device_id=device_id))["result"]
    assert cfg["roles_text"] == found["roles_text"]


def test_time_remaining_takes_only_a_duration() -> None:
    """With the SmartThings set, Completion time (a timestamp) never fills Time remaining."""
    fx = washer_fixture()
    found = appliance.detect(fx["entities"], "smartthings")
    assert found["roles"]["completion_time"] == "sensor.washer_washer_completion_time"
    assert found["roles"]["time_remaining"] is None
    assert (
        "sensor.washer_washer_completion_time"
        not in found["candidates"]["time_remaining"]
    )
    # Even named "remaining time" and in minutes, a timestamp class is refused.
    odd = {"entity_id": "sensor.washer_remaining_time", "original_name": "Remaining time",
           "attributes": {"device_class": "timestamp", "unit_of_measurement": "min"}}  # fmt: skip
    assert appliance._score("time_remaining", odd, ()) == 0
    # A duration sensor fits, by device class or by unit.
    by_class = {"entity_id": "sensor.washer_remaining", "original_name": "Remaining",
                "attributes": {"device_class": "duration", "unit_of_measurement": "d"}}  # fmt: skip
    by_unit = {"entity_id": "sensor.washer_time_left", "original_name": "Time left",
               "attributes": {"unit_of_measurement": "min"}}  # fmt: skip
    assert appliance._score("time_remaining", by_class, ()) > 0
    assert appliance._score("time_remaining", by_unit, ()) > 0
    assert (
        appliance.detect([*fx["entities"], by_unit], "smartthings")["roles"][
            "time_remaining"
        ]
        == "sensor.washer_time_left"
    )
    # Completion time is a timestamp only.
    assert appliance._score("completion_time", by_unit, ()) == 0
    assert appliance.fits_role("completion_time", {"device_class": "timestamp"})
    assert not appliance.fits_role("time_remaining", {"device_class": "timestamp"})


async def test_wrong_kind_dropped_and_refused_duplicates_rewritten(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    device_id = await register_washer(hass)
    client = Client(await hass_ws_client(hass))
    await client("washer/config", mode="device", device_id=device_id)
    stamp = "sensor.washer_washer_completion_time"
    # Saved by an older version: Time remaining on the completion timestamp,
    # and the same entity on two setting roles.
    hub.catalog.washer["roles"]["time_remaining"] = stamp
    hub.catalog.washer["roles"]["completion_time"] = None
    spin = hub.catalog.washer["roles"]["spin"]
    hub.catalog.washer["roles"]["soil"] = spin
    assert hub.laundry.config()["roles"]["time_remaining"] is None  # wrong kind
    # The next save rewrites the stored roles without either.
    hub.laundry.set_config({"apply_settings": True})
    stored = hub.catalog.washer["roles"]
    assert stored["time_remaining"] is None and stored["soil"] is None
    assert stored["spin"] == spin
    # Picking a timestamp for Time remaining is refused, and the reverse.
    res = await client("washer/config", roles={"time_remaining": stamp})
    assert res["error"]["code"] == "invalid_role_entity"
    res = await client(
        "washer/config", roles={"completion_time": "sensor.washer_washer_machine_state"}
    )
    assert res["error"]["code"] == "invalid_role_entity"
    ok = await client("washer/config", roles={"completion_time": stamp})
    assert ok["result"]["roles"]["completion_time"] == stamp


async def test_done_i_set_it_hides_the_banner_for_this_load(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    device_id = await register_washer(hass)
    hub.laundry.set_config({"mode": "device", "device_id": device_id})
    darks_load(hub)
    client = Client(await hass_ws_client(hass))
    info = (await client("api_info"))["result"]
    assert "dry_set_by_hand" in info["capabilities"]
    res = await client("load/dry_set")
    assert res["error"]["code"] == "nothing_to_set"  # no load yet
    await hub.laundry.async_start(bin_id(hub, "Darks"), by=SAM)
    load = (await client("load/dry_set"))["result"]["load"]
    assert load["dry"]["by_hand"] is True and load["dry"]["hand_done"] is True
    hub.laundry.cancel()
    # The next load shows it again.
    darks_load(hub)
    view = await hub.laundry.async_start(bin_id(hub, "Darks"), by=SAM)
    assert view["dry"]["by_hand"] is True and not view["dry"].get("hand_done")


async def test_resume_follows_the_remote_start_rule(
    hass: HomeAssistant, hass_ws_client, hass_admin_user
) -> None:
    hub = await setup(hass, app_access="household")
    hass.states.async_set(SAM, "home", {"user_id": hass_admin_user.id})
    sent = await notify(hass, hub)
    calls: list[ServiceCall] = []

    async def capture(call: ServiceCall) -> None:
        calls.append(call)

    hass.services.async_register("select", "select_option", capture)
    device_id = await register_washer(hass)
    hub.laundry.set_config({"mode": "device", "device_id": device_id})
    darks_load(hub)
    await hub.laundry.async_start(bin_id(hub, "Darks"), by=SAM)
    hass.states.async_set("binary_sensor.washer_remote_control", "on")
    hass.states.async_set("sensor.washer_washer_machine_state", "pause",
                          {"device_class": "enum"})  # fmt: skip
    await hass.async_block_till_done()
    user = await hass.auth.async_create_user("Alex Kid", group_ids=["system-users"])
    refresh = await hass.auth.async_create_refresh_token(user, CLIENT_ID)
    hass.states.async_set(ALEX, "home", {"user_id": user.id})
    admin, kid = await clients(
        hass, hass_ws_client, (user, hass.auth.async_create_access_token(refresh))
    )
    # Remote start off: nobody gets Resume.
    assert hub.laundry.can_resume() is False
    assert (await admin("data"))["result"]["washer"]["can_resume"] is False
    hub.laundry.set_config({"remote_start": True})
    a = (await admin("data"))["result"]
    k = (await kid("data"))["result"]
    assert a["washer"]["can_resume"] is True and a["load"]["can_resume"] is True
    assert k["washer"]["can_resume"] is False and k["load"]["can_resume"] is False
    before = len(calls)
    res = await kid("load/pause", resume=True)
    assert res["error"]["code"] == "remote_start_admin" and len(calls) == before
    assert (await admin("load/pause", resume=True))["success"]
    assert calls[-1].data["option"] == "run"
    # Pause stays open to everyone (stopping is safe).
    hass.states.async_set("sensor.washer_washer_machine_state", "run",
                          {"device_class": "enum"})  # fmt: skip
    await hass.async_block_till_done()
    a = (await admin("data"))["result"]
    k = (await kid("data"))["result"]
    assert a["washer"]["can_pause"] is True and k["washer"]["can_pause"] is True
    assert k["load"]["can_pause"] is True
    assert (await kid("load/pause"))["success"]
    assert calls[-1].data["option"] == "pause"
    # The paused notification offers Resume only while remote start is allowed.
    hub.laundry.set_config({"remote_start": False})
    await hub.laundry.async_pause(notify=True)
    assert not sent[-1]["data"].get("actions")
    assert "resume it on the washer" in sent[-1]["message"]


async def test_clean_to_put_away_counts_in_data(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass, app_access="household")
    darks = bin_id(hub, "Darks")
    dirty(hub, "Alex jeans", darks, dry_id(hub, "Dryer"), owner=ALEX)
    dirty(hub, "Sam jeans", darks, dry_id(hub, "Dryer"))
    dirty(hub, "Sam tee", darks, dry_id(hub, "Dryer"))
    await hub.laundry.async_start(darks, by=SAM)
    await hub.laundry.async_advance("all")
    hub.notify_changed()
    await hass.async_block_till_done()
    user = await hass.auth.async_create_user("Alex Kid", group_ids=["system-users"])
    refresh = await hass.auth.async_create_refresh_token(user, CLIENT_ID)
    hass.states.async_set(ALEX, "home", {"user_id": user.id})
    admin, kid = await clients(
        hass, hass_ws_client, (user, hass.auth.async_create_access_token(refresh))
    )
    assert "clean_counts" in (await admin("api_info"))["result"]["capabilities"]
    a: dict[str, Any] = (await admin("data"))["result"]["clean_to_put_away"]
    assert a == {"total": 3, "by_person": {ALEX: 1, SAM: 2}}
    k = (await kid("data"))["result"]["clean_to_put_away"]
    assert k == {"total": 1, "by_person": {ALEX: 1}}  # members: only their own
    state = hass.states.get("sensor.laundry_hub_clean_to_put_away")
    assert state is not None and state.state == "3"  # the sensor stays
    assert state.attributes["by_person"] == {ALEX: 1, SAM: 2}

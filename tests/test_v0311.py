"""v0.3.11: calibrate drying, no-dip drying, HA deprecations, undo, remote start."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from unittest.mock import patch

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from .test_app_api import ALEX, SAM, Client, clients
from .test_v028 import CLIENT_ID
from .test_v031 import make
from .test_v036 import notify
from .test_v037 import bin_id, dry_id, setup
from .test_v038 import darks_load, register_washer

START = dt_util.parse_datetime("2026-12-20 18:00:00+00:00")
_clock: list[Any] = []
PLUG = "sensor.washer_plug_power"


@pytest.fixture(autouse=True)
def _now(freezer) -> None:
    freezer.move_to(START)
    _clock[:] = [freezer]


async def at(hass: HomeAssistant, minutes: float, watts: float | None = None) -> None:
    when = START + timedelta(minutes=minutes)
    _clock[0].move_to(when)
    if watts is not None:
        hass.states.async_set(
            PLUG, str(watts), {"unit_of_measurement": "W", "device_class": "power"}
        )
    async_fire_time_changed(hass, when)
    await hass.async_block_till_done()


def calls_of(hass: HomeAssistant) -> list[ServiceCall]:
    calls: list[ServiceCall] = []
    for domain, service in (("select", "select_option"), ("switch", "turn_on"),
                            ("switch", "turn_off")):  # fmt: skip
        hass.services.async_register(domain, service, calls.append)
    return calls


async def power_combo(hass: HomeAssistant, **cfg: Any) -> Any:
    hub = await setup(hass)
    await notify(hass, hub)
    hass.states.async_set(
        PLUG, "0", {"unit_of_measurement": "W", "device_class": "power"}
    )
    hub.laundry.set_config(
        {"mode": "power", "power_entity": PLUG, "combo": True, **cfg}
    )
    load = darks_load(hub)
    await hub.laundry.async_start(bin_id(hub, "Darks"), by=SAM)
    return hub, load


async def run_dry_phase(
    hass: HomeAssistant, *, start: float, end: float, dip: bool = True
) -> None:
    """A wash, a spin (with or without a dip), then a drying draw around 900 W."""
    await at(hass, 1, 1800)  # heating water
    await at(hass, 20, 300)
    await at(hass, start - 8, 450)  # spin
    if dip:
        await at(hass, start - 1, 1)  # spin drop
    minute = start
    while minute < end:
        await at(hass, minute, 900 + (20 if int(minute) % 2 else -20))
        minute += 1
    await at(hass, end, 0.5)
    await at(hass, end + 6)  # quiet: done


# --- calibrate drying ----------------------------------------------------------------


async def test_calibrate_drying_from_settings(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub, _load = await power_combo(hass)
    client = Client(await hass_ws_client(hass))
    cfg = (await client("washer/calibrate", action="start"))["result"]
    assert cfg["calibrate_next"] is True and cfg["calibration"] is None
    await run_dry_phase(hass, start=50, end=110)
    assert hub.laundry.load["phase"] == "done"
    proposal = hub.laundry.config()["calibration"]
    assert 880 <= proposal["median"] <= 920 and proposal["from_spin_drop"]
    assert proposal["suggested"] == round(proposal["median"] * 0.8 / 10) * 10
    assert hub.laundry.config()["power_dry_watts"] == 700  # not saved until confirmed
    cfg = hub.laundry.calibrate("apply")
    assert (
        cfg["power_dry_watts"] == proposal["suggested"] and cfg["calibration"] is None
    )
    assert cfg["calibrate_next"] is False


async def test_calibrate_from_a_load_where_drying_was_missed(
    hass: HomeAssistant,
) -> None:
    hub, _load = await power_combo(hass, power_dry_watts=2500)  # far too high
    await run_dry_phase(hass, start=50, end=110)
    view = hub.laundry.view()
    assert view["phase"] == "done" and view["drying_missed"] is True
    assert hub.laundry.config()["calibration"] is None  # only when asked
    cfg = hub.laundry.calibrate("from_load")
    assert 880 <= cfg["calibration"]["median"] <= 920
    cfg = hub.laundry.calibrate("apply")
    assert 700 <= cfg["power_dry_watts"] <= 740


async def test_drying_without_a_dip_after_the_wash_portion(hass: HomeAssistant) -> None:
    hub, load = await power_combo(hass)
    # High draw early (heating) isn't drying, with or without a dip.
    await at(hass, 1, 1800)
    await at(hass, 8)
    assert hub.laundry.load["phase"] == "washing"
    await at(hass, 50, 450)  # spin, then straight into drying: no dip
    await at(hass, 61, 900)  # the bin's 60-minute wash portion has passed
    await at(hass, 64)
    assert hub.laundry.load["phase"] == "washing"
    await at(hass, 66.5)
    assert hub.laundry.load["phase"] == "drying"
    assert all(g.state == "drying" for g in load["hang"])


# --- HA deprecations -----------------------------------------------------------------


async def test_no_deprecated_device_registry_use(hass: HomeAssistant) -> None:
    from .conftest import add_esphome_station

    _, laundry = add_esphome_station(hass, "laundry-room")

    def boom(what: str, *args: Any, **kwargs: Any) -> None:
        raise AssertionError(f"deprecated: {what}")

    with (
        patch("homeassistant.helpers.device_registry.report_usage", boom),
        patch("homeassistant.helpers.frame.report_usage", boom),
    ):
        hub = await setup(hass, station_devices={"laundry": laundry})
        device_id = await register_washer(hass)
        devices = hub.laundry.devices()
        assert [d["id"] for d in devices] == [device_id]
        assert devices[0]["manufacturer"] == "Samsung Electronics"
        found = hub.laundry.detect(device_id)
        assert found["device"]["model"] == "AWM-US-M64-24-WD80"
        hub.laundry.check_connection()  # auto-link walks the registry too
        assert hub.laundry.config()["device_id"] == device_id
        hub.laundry.set_config({"mode": "power"})
        hub.laundry._candidates({"fallback": {"device_id": device_id}})
        assert hub.station_supports_check("laundry") is False
        assert hub.feedback_service("laundry") == "laundry_room_feedback"


# --- care/undo_learned ---------------------------------------------------------------


async def test_undo_a_phone_tap_learned_bin(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    await notify(hass, hub)
    g = make(hub, "Red tee", "top", subtype="t-shirt")
    g.description = {
        **g.description,
        "colors": [{"name": "red"}],
        "material": ["cotton"],
    }
    hub.care.apply(g, {"wash_bin": bin_id(hub, "Darks"), "dry_type": dry_id(hub, "Dryer"),
                       "confidence": 0.5, "source": "local"}, accept=False)  # fmt: skip
    client = Client(await hass_ws_client(hass))
    reds = bin_id(hub, "Reds")
    tap = (
        await client("tap", uid=g.uids[0], source="phone", action=f"in_wash:{reds}")
    )["result"]
    assert tap["event_id"] and tap["learned"]["wash_bin"] == reds
    assert tap["learned"]["previous_bin"] == bin_id(hub, "Darks")
    assert g.wash_bin == reds and len(hub.catalog.care_rules) == 1
    res = (
        await client("care/undo_learned", garment_id=g.id, event_id=tap["event_id"])
    )["result"]
    assert res["undone"] is True and g.wash_bin == bin_id(hub, "Darks")
    assert hub.catalog.care_rules == []
    assert res["garment"]["care_confirmed"]["wash_bin"] is False
    again = await client("care/undo_learned", garment_id=g.id, event_id=tap["event_id"])
    assert again["error"]["code"] == "unknown_event"


async def test_undo_keeps_a_rule_another_confirmation_supports(
    hass: HomeAssistant,
) -> None:
    hub = await setup(hass)
    reds = bin_id(hub, "Reds")

    def red(name: str) -> Any:
        g = make(hub, name, "top", subtype="t-shirt")
        g.description = {
            **g.description,
            "colors": [{"name": "red"}],
            "material": ["cotton"],
        }
        hub.care.apply(g, {"wash_bin": bin_id(hub, "Darks"), "dry_type": dry_id(hub, "Dryer"),
                           "confidence": 0.5, "source": "local"}, accept=False)  # fmt: skip
        return g

    first, second = red("Red tee 1"), red("Red tee 2")
    hub.care.confirm(first, wash_bin=reds, fields=("wash_bin",))  # rule: uses 1
    learned = await hub.care.async_on_laundry(second, chosen_bin=reds)  # uses 2
    assert hub.catalog.care_rules[0]["uses"] == 2
    assert hub.care.undo_learned(second, learned["event_id"])
    assert len(hub.catalog.care_rules) == 1 and hub.catalog.care_rules[0]["uses"] == 1
    assert hub.catalog.care_rules[0]["wash_bin"] == reds  # first's confirmation stands


# --- remote start ----------------------------------------------------------------------


async def test_remote_start_is_admin_only_with_confirm(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass, app_access="household")
    calls = calls_of(hass)
    device_id = await register_washer(hass)
    hub.laundry.set_config(
        {"mode": "device", "device_id": device_id, "remote_start": True}
    )
    hass.states.async_set("binary_sensor.washer_remote_control", "on")
    user = await hass.auth.async_create_user("Alex Kid", group_ids=["system-users"])
    refresh = await hass.auth.async_create_refresh_token(user, CLIENT_ID)
    hass.states.async_set(ALEX, "home", {"user_id": user.id})
    admin, kid = await clients(
        hass, hass_ws_client, (user, hass.auth.async_create_access_token(refresh))
    )
    assert (await admin("data"))["result"]["washer"]["remote_start_allowed"] is True
    assert (await kid("data"))["result"]["washer"]["remote_start_allowed"] is False

    def starts() -> list[dict[str, Any]]:
        return [
            dict(c.data) for c in calls if c.data.get("entity_id") == "select.washer"
        ]

    darks = bin_id(hub, "Darks")
    for n in range(2):
        g = make(hub, f"Alex tee {n}", "top", owner=ALEX)
        g.state, g.wash_bin = "in_wash", darks
    # A member, even asking for it: settings applied, never a remote start.
    res = await kid("load/start", wash_bin=darks, confirm_remote_start=True)
    assert res["success"] and starts() == []
    assert any(c.data.get("entity_id") == "select.washer_spin_level" for c in calls)
    hub.laundry.cancel()
    # An admin without the confirm: no start either.
    await admin("load/start", wash_bin=darks)
    assert starts() == []
    hub.laundry.cancel()
    # An admin who confirmed: the washer is started.
    await admin("load/start", wash_bin=darks, confirm_remote_start=True)
    assert starts() == [{"entity_id": "select.washer", "option": "run"}]


# --- idle baseline, 15 W default, SPAN first -------------------------------------------


@pytest.mark.parametrize(("idle_peak", "threshold"), [(4.8, 15.0), (8.0, 24.0)])
async def test_calibration_sets_running_from_the_idle_baseline(
    hass: HomeAssistant, idle_peak: float, threshold: float
) -> None:
    hub = await setup(hass)
    await notify(hass, hub)
    hass.states.async_set(
        PLUG, "1.2", {"unit_of_measurement": "W", "device_class": "power"}
    )
    hub.laundry.set_config({"mode": "power", "power_entity": PLUG, "combo": True})
    hub.laundry.calibrate("start")
    for minute, idle in ((1, 3.0), (2, idle_peak), (3, 1.0)):  # idle while armed
        await at(hass, minute, idle)
    darks_load(hub)
    hub.laundry.set_config({"power_threshold": 15})  # (set by hand for the run)
    # Start a load at minute 5; reuse the dry-phase curve relative to it.
    await at(hass, 5)
    await hub.laundry.async_start(bin_id(hub, "Darks"), by=SAM)
    for minute, watts in ((6, 1800), (25, 300), (47, 450), (54, 1)):
        await at(hass, minute, watts)
    for minute in range(55, 100):
        await at(
            hass, minute, 600 + (15 if minute % 2 else -15)
        )  # a 20 A circuit: low draw
    await at(hass, 100, 2.0)
    await at(hass, 106)
    proposal = hub.laundry.config()["calibration"]
    assert proposal["idle_peak"] == idle_peak
    assert proposal["suggested_threshold"] == threshold
    assert 580 <= proposal["median"] <= 620
    assert proposal["suggested"] == round(proposal["median"] * 0.8 / 10) * 10
    cfg = hub.laundry.calibrate("apply")
    assert cfg["power_threshold"] == threshold
    assert cfg["power_dry_watts"] == proposal["suggested"]


async def test_running_default_is_15_w_and_old_saves_upgrade(
    hass: HomeAssistant,
) -> None:
    hub = await setup(hass)
    assert hub.laundry.config()["power_threshold"] == 15
    hub.catalog.washer = {
        "mode": "manual",
        "power_threshold": 5.0,
    }  # saved by v0.3.8–10
    assert hub.laundry.config()["power_threshold"] == 15
    hub.laundry.set_config({"power_threshold": 5})  # chosen by hand: kept
    assert hub.laundry.config()["power_threshold"] == 5


async def test_span_circuit_sensors_come_first(hass: HomeAssistant) -> None:
    from homeassistant.helpers import entity_registry as er
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    hub = await setup(hass)
    hass.states.async_set(
        "sensor.washer_plug_power",
        "1",
        {"unit_of_measurement": "W", "device_class": "power"},
    )
    hass.states.async_set("sensor.span_panel_circuit_12_power", "2",
                          {"unit_of_measurement": "W", "device_class": "power",
                           "friendly_name": "Circuit 12 power"})  # fmt: skip
    span = MockConfigEntry(domain="span_panel")
    span.add_to_hass(hass)
    entry = er.async_get(hass).async_get_or_create(
        "sensor", "span_panel", "circuit-7-power", suggested_object_id="laundry_circuit_power",
        config_entry=span,
    )  # fmt: skip
    hass.states.async_set(
        entry.entity_id, "3", {"unit_of_measurement": "W", "device_class": "power"}
    )
    ids = [p["entity_id"] for p in hub.laundry.power_sensors()]
    assert ids[:2] == sorted([entry.entity_id, "sensor.span_panel_circuit_12_power"],
                             key=lambda e: hass.states.get(e).name.lower())  # fmt: skip
    assert ids[2] == "sensor.washer_plug_power"

"""v0.3.10: power meters for any wiring, drying from power, owners for garments."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from .test_app_api import ALEX, SAM, Client
from .test_v026 import stored_card
from .test_v031 import make
from .test_v036 import notify
from .test_v037 import bin_id, setup
from .test_v038 import darks_load

START = dt_util.parse_datetime("2026-12-16 18:00:00+00:00")
_clock: list[Any] = []
PLUG = "sensor.span_panel_circuit_7_power"  # a 240 V circuit from the panel


@pytest.fixture(autouse=True)
def _now(freezer) -> None:
    freezer.move_to(START)
    _clock[:] = [freezer]


async def at(hass: HomeAssistant, minutes: float, watts: float | None = None) -> None:
    """Move to START + minutes; optionally report a new power reading."""
    when = START + timedelta(minutes=minutes)
    _clock[0].move_to(when)
    if watts is not None:
        hass.states.async_set(PLUG, str(watts), {"unit_of_measurement": "W",
                                                "device_class": "power"})  # fmt: skip
    async_fire_time_changed(hass, when)
    await hass.async_block_till_done()


async def test_any_power_sensor_in_watts_is_offered(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    hass.states.async_set(PLUG, "0", {"unit_of_measurement": "W", "device_class": "power",
                                      "friendly_name": "Circuit 7"})  # fmt: skip
    hass.states.async_set(
        "sensor.unclassed_watts", "3", {"unit_of_measurement": "W"}
    )  # left out
    hass.states.async_set("sensor.clamp_total", "1.2", {"unit_of_measurement": "kW",
                                                        "device_class": "power"})  # fmt: skip
    hass.states.async_set(
        "sensor.living_room_temp", "21", {"unit_of_measurement": "°C"}
    )
    hass.states.async_set(
        "sensor.dead_plug",
        "unavailable",
        {"unit_of_measurement": "W", "device_class": "power"},
    )
    client = Client(await hass_ws_client(hass))
    found = (await client("washer/devices"))["result"]["power_sensors"]
    ids = [p["entity_id"] for p in found]
    assert set(ids) == {PLUG, "sensor.clamp_total"}
    assert found[0]["likely"]  # "circuit" / "span" / "clamp" sort first
    # Threshold, quiet period and drying level are settings.
    cfg = (await client("washer/config", mode="power", power_entity="sensor.clamp_total",
                        power_threshold=8, power_quiet_minutes=2,
                        power_dry_watts=900))["result"]  # fmt: skip
    assert (cfg["power_threshold"], cfg["power_quiet_minutes"], cfg["power_dry_watts"]) == (
        8, 2, 900,
    )  # fmt: skip
    assert hub.laundry._watts() == 1200  # kW converted


async def test_quiet_period_is_adjustable(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    await notify(hass, hub)
    hass.states.async_set(
        PLUG, "0", {"unit_of_measurement": "W", "device_class": "power"}
    )
    hub.laundry.set_config({"mode": "power", "power_entity": PLUG, "combo": False,
                            "power_quiet_minutes": 2})  # fmt: skip
    darks_load(hub)
    await hub.laundry.async_start(bin_id(hub, "Darks"), by=SAM)
    await at(hass, 1, 400)
    await at(hass, 30, 1)
    await at(hass, 31.5)
    assert hub.laundry.load["phase"] == "washing"  # not quiet for 2 minutes yet
    await at(hass, 32.5)
    assert hub.laundry.load["phase"] == "drying"  # washer done → into the dryer


async def test_combo_drying_phase_from_power_alone(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    sent = await notify(hass, hub)
    hass.states.async_set(
        PLUG, "0", {"unit_of_measurement": "W", "device_class": "power"}
    )
    hub.laundry.set_config({"mode": "power", "power_entity": PLUG, "combo": True})
    load = darks_load(hub)
    await hub.laundry.async_start(bin_id(hub, "Darks"), by=SAM)
    # Early in the wash: a pause and a heating burst aren't drying.
    await at(hass, 1, 1800)  # heating water
    await at(hass, 6, 2)  # a pause (before 15 minutes running)
    await at(hass, 7, 1900)
    await at(hass, 13)
    assert hub.laundry.load["phase"] == "washing" and not sent
    # Final spin, the spin drop, then a sustained higher draw: drying.
    await at(hass, 40, 450)  # spin (under the drying level)
    await at(hass, 48, 1)  # spin drop
    await at(hass, 49, 850)  # dryer heats
    await at(hass, 52)
    assert hub.laundry.load["phase"] == "washing"  # not 5 minutes yet
    await at(hass, 54.5)
    assert hub.laundry.load["phase"] == "drying"
    assert sent[-1]["message"].startswith("Take out before drying: ")
    assert all(g.state == "drying" for g in load["hang"] + load["flat"])
    assert all(g.state == "in_wash" for g in load["tees"])
    # Drying ends, quiet for 5 minutes: done, machine-dried garments clean.
    await at(hass, 120, 0.5)
    await at(hass, 126)
    assert hub.laundry.load["phase"] == "done"
    assert all(g.state == "put_away" and g.location == "laundry" for g in load["tees"])


async def test_matched_card_owner_goes_to_the_garment(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    unowned = make(hub, "Jeans", "bottom")
    unowned.owner = None
    theirs = make(hub, "Hoodie", "top", owner=ALEX)
    hub.catalog.purchases["c1"] = stored_card("c1", "Jeans", "lands_end", owner=SAM)
    hub.catalog.purchases["c2"] = stored_card("c2", "Hoodie", "lands_end", owner=SAM)
    await hub.purchases.async_match("c1", unowned)
    assert unowned.owner == SAM
    await hub.purchases.async_match("c2", theirs)
    assert theirs.owner == ALEX  # never taken from another person
    # Assigning an already-matched card gives its unowned garment the owner.
    later = make(hub, "Socks", "accessory")
    later.owner = None
    hub.catalog.purchases["c3"] = stored_card("c3", "Socks", "lands_end")
    await hub.purchases.async_match("c3", later)
    assert later.owner is None
    hub.purchases.assign(["c3"], ALEX)
    assert later.owner == ALEX


async def test_assign_all_unowned_and_creator_default(
    hass: HomeAssistant, hass_ws_client, hass_admin_user
) -> None:
    hub = await setup(hass)
    hass.states.async_set(
        SAM, "home", {"user_id": hass_admin_user.id}
    )  # Heather = Sam here
    for n in range(3):
        make(hub, f"Old {n}", "top").owner = None
    make(hub, "Owned", "top", owner=ALEX)
    assert hub.snapshot()["unowned_garments"] == 3
    client = Client(await hass_ws_client(hass))
    assert (await client("garment/assign_unowned", owner=ALEX))["result"] == {
        "updated": 3
    }
    assert hub.snapshot()["unowned_garments"] == 0
    assert (await client("garment/assign_unowned", owner="person.nobody"))[
        "success"
    ] is False
    # A new garment defaults to the person creating it; "No owner" stays possible.
    bins = {
        "wash_bin": bin_id(hub, "Darks"),
        "dry_type": hub.zones_of("dry_type")[0].id,
    }
    mine = (await client("garment/create", name="New tee", **bins))["result"]
    assert mine["owner"] == SAM
    nobody = (await client("garment/create", name="Spare", owner=None, **bins))[
        "result"
    ]
    assert nobody["owner"] is None

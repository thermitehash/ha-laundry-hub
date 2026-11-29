"""v0.3.12: power-sensor picker, validation, Settings tidy-ups."""

from __future__ import annotations

from homeassistant.core import HomeAssistant

from .test_app_api import Client
from .test_v037 import dry_id, setup

POWER = {"unit_of_measurement": "W", "device_class": "power"}


async def test_power_candidates_span_first_with_live_watts(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    hass.states.async_set("sensor.span_panel_laundry_power", "4.2",
                          {**POWER, "friendly_name": "Laundry circuit"})  # fmt: skip
    hass.states.async_set("sensor.washer_plug_power", "1.5",
                          {**POWER, "friendly_name": "Washer plug"})  # fmt: skip
    hass.states.async_set("sensor.tv_power", "80", {**POWER, "friendly_name": "TV"})
    hass.states.async_set("sensor.heat_pump", "1.1",
                          {"unit_of_measurement": "kW", "device_class": "power",
                           "friendly_name": "Heat pump"})  # fmt: skip
    hass.states.async_set("sensor.watts_no_class", "3", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.energy", "12", {"unit_of_measurement": "kWh",
                                                  "device_class": "energy"})  # fmt: skip
    client = Client(await hass_ws_client(hass))
    info = (await client("api_info"))["result"]
    assert "power_candidates" in info["capabilities"]
    sensors = (await client("washer/power_candidates"))["result"]["sensors"]
    assert [s["entity_id"] for s in sensors] == [
        "sensor.span_panel_laundry_power",  # SPAN first
        "sensor.washer_plug_power",  # then likely washer meters
        "sensor.heat_pump",  # then the rest, by name
        "sensor.tv_power",
    ]
    assert sensors[0] == {"entity_id": "sensor.span_panel_laundry_power",
                          "name": "Laundry circuit", "watts": 4.2, "source": "span"}  # fmt: skip
    assert sensors[2]["watts"] == 1100 and sensors[2]["source"] == "other"
    # The picker's list also rides along in the washer config (power mode).
    hub.laundry.set_config({"mode": "power"})
    data = (await client("data"))["result"]
    assert (
        data["washer"]["power_candidates"][0]["entity_id"]
        == "sensor.span_panel_laundry_power"
    )


async def test_saving_a_power_sensor_is_validated(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    hass.states.async_set("sensor.washer_plug_power", "1.5", POWER)
    hass.states.async_set("sensor.watts_no_class", "3", {"unit_of_measurement": "W"})
    client = Client(await hass_ws_client(hass))
    for bad in ("sensor.does_not_exist", "sensor.watts_no_class", "light.kitchen"):
        res = await client("washer/config", mode="power", power_entity=bad)
        assert res["error"]["code"] == "invalid_power_sensor", bad
    assert hub.laundry.config()["power_entity"] is None
    ok = await client(
        "washer/config", mode="power", power_entity="sensor.washer_plug_power"
    )
    assert ok["result"]["power_entity"] == "sensor.washer_plug_power"
    cleared = (await client("washer/config", power_entity=None))["result"]
    assert cleared["power_entity"] is None  # "None" in the picker


async def test_dry_summary_uses_the_same_separator_as_bins(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    dryer = hub.resolve_zone(dry_id(hub, "Dryer"))
    assert hub.zone_view(dryer)["summary"] == "Medium · Normal dry · 60 min"


async def test_find_washer_lists_heathers_smartthings_washer(
    hass: HomeAssistant, hass_ws_client, caplog
) -> None:
    import logging

    from .test_v038 import register_washer

    hub = await setup(hass)
    device_id = await register_washer(hass)
    client = Client(await hass_ws_client(hass))
    caplog.set_level(logging.DEBUG, logger="custom_components.laundry_hub.laundry")
    res = (await client("washer/devices"))["result"]
    assert res["reason"] is None
    [washer] = res["devices"]
    assert washer["id"] == device_id and washer["name"] == "Washer"
    assert washer["integration"] == "Samsung SmartThings"
    assert (washer["roles_filled"], washer["roles_total"]) == (14, 19)
    assert washer["combo"] is True
    assert (
        "Washer search: 1 candidate(s): Washer (Samsung SmartThings, 14 roles)"
        in caplog.text
    )
    assert hub.laundry.config()["device_id"] is None  # searching doesn't link


async def test_find_washer_explains_when_none_is_found(
    hass: HomeAssistant, hass_ws_client, caplog
) -> None:
    import logging

    await setup(hass)
    client = Client(await hass_ws_client(hass))
    caplog.set_level(logging.DEBUG, logger="custom_components.laundry_hub.laundry")
    res = (await client("washer/devices"))["result"]
    assert res["devices"] == [] and "No device in Home Assistant" in res["reason"]
    assert "Washer search: 0 candidate(s): none" in caplog.text

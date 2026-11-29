"""v0.3.6: calendar shift windows, "Evening ends at", weather entity info."""

from __future__ import annotations

from datetime import date
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
import pytest

from .test_app_api import SAM, Client
from .test_v026 import setup as _setup
from .test_v031 import make, schedule
from .test_v035 import forecasts, hourly

WEATHER = "weather.home"


async def setup(hass: HomeAssistant, **options: Any) -> Any:
    return await _setup(hass, connected=False, **options)


@pytest.fixture(autouse=True)
def _now(freezer) -> None:
    freezer.move_to("2026-11-30 12:00:00+00:00")  # Monday 04:00 local (US/Pacific)


def wardrobe(hub: Any) -> None:
    make(hub, "Uniform shirt", "top", uniform=True)
    make(hub, "Uniform pants", "bottom", uniform=True)
    make(hub, "Tee", "top", worn_days_ago=10)
    make(hub, "Jeans", "bottom", worn_days_ago=10)


def local_hm(iso: str) -> str:
    return dt_util.as_local(dt_util.parse_datetime(iso)).strftime("%a %H:%M")


async def notify(hass: HomeAssistant, hub: Any) -> list[dict[str, Any]]:
    sent: list[dict[str, Any]] = []

    async def capture(call: Any) -> None:
        sent.append(dict(call.data))

    hass.services.async_register("notify", "mobile_app_sam", capture)
    hub.catalog.set_owner_settings(SAM, notify="notify.mobile_app_sam")
    return sent


async def test_24h_calendar_shift_uses_its_own_window_and_push_time(
    hass: HomeAssistant, freezer
) -> None:
    hub = await setup(hass, weather_entity=WEATHER)
    wardrobe(hub)
    hass.states.async_set(
        WEATHER, "sunny", {"temperature": 15, "temperature_unit": "°C"}
    )
    forecasts(
        hass, {"hourly": hourly(dt_util.utcnow(), 72, lambda h: {"temperature": 10})}
    )
    sent = await notify(hass, hub)
    # Shift length says 07:00 + 12 h; the calendar says 06:30 Monday → 06:30 Tuesday.
    schedule(hub, source="calendar", calendar="calendar.heather", uniform=True,
             deliver="before_shift", shift_start="07:00", shift_hours=12)  # fmt: skip
    hub.schedule.set_events(
        SAM,
        [
            {
                "summary": "24 hr shift",
                "start": "2026-11-30T06:30:00-08:00",
                "end": "2026-12-01T06:30:00-08:00",
            }
        ],  # fmt: skip
    )
    day = hub.schedule.day_type(SAM, date(2026, 11, 30))
    assert day["type"] == "uniform" and day["shift_from"] == "calendar"
    assert (local_hm(day["shift_start"]), local_hm(day["shift_end"])) == (
        "Mon 06:30",
        "Tue 06:30",
    )
    # Tuesday is only the shift's tail (it ends before noon): a day off.
    assert hub.schedule.day_type(SAM, date(2026, 12, 1))["type"] == "off"
    freezer.move_to("2026-11-30 13:20:00+00:00")  # 05:20 local: too early (push 05:30)
    await hub.async_suggestion_push(dt_util.utcnow())
    assert sent == []
    freezer.move_to("2026-11-30 13:31:00+00:00")  # 05:31 local
    await hub.async_suggestion_push(dt_util.utcnow())
    await hass.async_block_till_done()
    assert len(sent) == 1
    answer = hub.suggest.latest[SAM]
    window = answer["weather"]["window"]
    assert (local_hm(window[0]), local_hm(window[1])) == ("Mon 06:30", "Tue 06:30")
    assert answer["window_label"] == "Shift 06:30–06:30 from calendar"


async def test_overnight_calendar_shift(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    schedule(hub, source="calendar", calendar="calendar.heather")
    hub.schedule.set_events(
        SAM,
        [
            {
                "summary": "Night shift",
                "start": "2026-11-30T19:00:00-08:00",
                "end": "2026-12-01T07:00:00-08:00",
            }
        ],  # fmt: skip
    )
    day = hub.schedule.day_type(SAM, date(2026, 11, 30))
    assert day["type"] == "work" and day["shift_from"] == "calendar"
    assert (local_hm(day["shift_start"]), local_hm(day["shift_end"])) == (
        "Mon 19:00",
        "Tue 07:00",
    )


async def test_without_a_calendar_shift_length_is_the_fallback(
    hass: HomeAssistant, freezer
) -> None:
    hub = await setup(hass)
    wardrobe(hub)
    sent = await notify(hass, hub)
    schedule(hub, deliver="before_shift", uniform=True, shift_start="07:00",
             shift_hours=24, week={"mon": "uniform"})  # fmt: skip
    day = hub.schedule.day_type(SAM, date(2026, 11, 30))
    assert day["shift_from"] == "shift_length"
    assert (local_hm(day["shift_start"]), local_hm(day["shift_end"])) == (
        "Mon 07:00",
        "Tue 07:00",
    )
    # An all-day calendar event has no times: shift length too.
    schedule(hub, source="calendar", calendar="calendar.heather", uniform=True,
             deliver="before_shift", shift_start="07:00", shift_hours=24)  # fmt: skip
    hub.schedule.set_events(SAM, [{"summary": "Shift", "start": "2026-11-30",
                                   "end": "2026-12-01"}])  # fmt: skip
    assert (
        hub.schedule.day_type(SAM, date(2026, 11, 30))["shift_from"] == "shift_length"
    )
    freezer.move_to("2026-11-30 14:05:00+00:00")  # 06:05 local
    await hub.async_suggestion_push(dt_util.utcnow())
    await hass.async_block_till_done()
    assert sent and hub.suggest.latest[SAM]["window_label"] == (
        "Shift 07:00–07:00 shift length"
    )


async def test_evening_ends_at_setting(
    hass: HomeAssistant, hass_ws_client, freezer
) -> None:
    hub = await setup(hass)
    wardrobe(hub)
    sent = await notify(hass, hub)
    client = Client(await hass_ws_client(hass))
    res = await client("owner/settings", owner=SAM,
                       schedule={"deliver": "morning", "morning": "07:00", "evening": "23:30",
                                 "week": {"mon": "off"}})  # fmt: skip
    assert res["result"]["schedule"]["evening"] == "23:30"
    freezer.move_to("2026-11-30 15:05:00+00:00")  # 07:05 local
    await hub.async_suggestion_push(dt_util.utcnow())
    await hass.async_block_till_done()
    answer = hub.suggest.latest[SAM]
    assert sent and answer["window_label"] == "Day 07:05–23:30"
    # The default is 21:00; on demand it's the next 12 hours.
    assert hub.schedule.config("person.alex")["evening"] == "21:00"
    on_demand = await hub.suggest.async_suggest(SAM, use_ai=False)
    assert on_demand["window_label"] == "Next 12 hours"


async def test_weather_entity_info_and_recommendation(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    hass.states.async_set("weather.other", "sunny", {"supported_features": 1})
    hass.states.async_set("weather.kdec_daynight", "cloudy",
                          {"supported_features": 4, "friendly_name": "KDEC day/night"})  # fmt: skip
    info = hub.snapshot()["weather"]
    assert info["entity"] is None
    rec = info["recommended"]
    assert (
        rec["entity"] == "weather.kdec_daynight"
        and rec["twice_daily"]
        and not rec["hourly"]
    )
    hass.states.async_remove("weather.kdec_daynight")
    hass.states.async_set("weather.hourly_one", "sunny", {"supported_features": 3})
    assert hub.suggest.weather_info()["recommended"]["entity"] == "weather.hourly_one"


async def test_weather_entity_info_when_chosen(hass: HomeAssistant) -> None:
    hass.states.async_set("weather.hourly_one", "sunny", {"supported_features": 3})
    hub = await setup(hass, weather_entity="weather.hourly_one")
    info = hub.suggest.weather_info()
    assert info["entity"] == "weather.hourly_one" and info["hourly"] and info["daily"]
    assert not info["twice_daily"] and info["recommended"] is None and info["available"]

"""v0.3.25: a refreshed suggestion keeps the person's shift (or day) hours.

Heather 2026-12-21: the card's refresh switched a work day's high/low from her
shift to "the next 12 hours"; it should keep the shift.
"""

from __future__ import annotations

from datetime import timedelta

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
import pytest

from .test_app_api import SAM, Client
from .test_v031 import schedule
from .test_v036 import local_hm, setup, wardrobe


@pytest.fixture(autouse=True)
def _now(freezer) -> None:
    freezer.move_to("2026-11-30 17:00:00+00:00")  # Monday 09:00 local (US/Pacific)


async def test_card_refresh_on_a_work_day_keeps_the_shift(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    wardrobe(hub)
    schedule(hub, shift_start="07:00", shift_hours=12, week={"mon": "work"})
    hass.states.async_set(SAM, "home", {"friendly_name": "Sam Smith"})
    admin = Client(await hass_ws_client(hass))
    res = (await admin("outfit_card", people=[SAM]))["result"]["people"][0]
    answer = res["answer"]
    assert answer["day_type"] == "work"
    assert answer["window_label"] == "Shift 07:00–19:00 shift length"
    start, end, _ = hub.person_window(SAM, dt_util.utcnow())
    # From now (09:00) to the shift's end, not the next 12 hours.
    assert (local_hm(start.isoformat()), local_hm(end.isoformat())) == (
        "Mon 09:00",
        "Mon 19:00",
    )


async def test_background_refresh_on_a_new_day_keeps_the_shift(
    hass: HomeAssistant, freezer
) -> None:
    hub = await setup(hass)
    wardrobe(hub)
    schedule(hub, shift_start="07:00", shift_hours=12, week={"mon": "work"})
    # Yesterday's answer, made on demand: stale on a new day.
    freezer.move_to("2026-11-29 20:00:00+00:00")
    await hub.suggest.async_suggest(SAM, use_ai=False)
    freezer.move_to("2026-11-30 17:00:00+00:00")
    assert await hub.suggest.async_refresh_stale(dt_util.utcnow()) == [SAM]
    answer = hub.suggest.latest[SAM]
    assert answer["window_label"] == "Shift 07:00–19:00 shift length"
    assert answer["refreshed_because"] == "day"


async def test_day_off_uses_the_day_and_late_evening_the_next_12_hours(
    hass: HomeAssistant, freezer
) -> None:
    hub = await setup(hass)
    wardrobe(hub)
    schedule(hub, morning="07:00", evening="21:00", week={"mon": "off"})
    assert hub.person_window(SAM, dt_util.utcnow())[2] == "Day 09:00–21:00"
    # 20:00 local: one hour of the day left, so the next 12 hours.
    late = dt_util.utcnow() + timedelta(hours=11)
    assert hub.person_window(SAM, late) is None
    freezer.move_to("2026-11-29 20:00:00+00:00")
    await hub.suggest.async_suggest(SAM, use_ai=False)  # yesterday's: stale
    freezer.move_to(late)
    assert await hub.suggest.async_refresh_stale(dt_util.utcnow()) == [SAM]
    assert hub.suggest.latest[SAM]["window_label"] == "Next 12 hours"


async def test_away_uses_the_next_12_hours(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    schedule(hub, week={"mon": "away"})
    assert hub.person_window(SAM, dt_util.utcnow()) is None

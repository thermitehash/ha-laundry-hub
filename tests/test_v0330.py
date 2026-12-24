"""v0.3.30: weather in Home Assistant's units, judged the same in either."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from homeassistant.core import HomeAssistant
from homeassistant.util.unit_system import METRIC_SYSTEM, US_CUSTOMARY_SYSTEM
import pytest

from custom_components.laundry_hub.suggest import (
    Weather,
    _to_c,
    _to_kmh,
    temperature_text,
)

from .test_app_api import SAM, Client
from .test_v035 import GEN, current, setup, wardrobe


async def test_data_says_which_units_to_show(
    hass: HomeAssistant, hass_ws_client
) -> None:
    await setup(hass)
    admin = Client(await hass_ws_client(hass))
    assert "weather_units" in (await admin("api_info"))["result"]["capabilities"]
    hass.config.units = US_CUSTOMARY_SYSTEM
    units = (await admin("data"))["result"]["units"]
    assert units == {"temperature": "°F", "wind_speed": "mph"}
    hass.config.units = METRIC_SYSTEM
    units = (await admin("data"))["result"]["units"]
    assert units == {"temperature": "°C", "wind_speed": "km/h"}


@pytest.mark.parametrize(
    ("units", "text"),
    [(US_CUSTOMARY_SYSTEM, "Weather: 39 °F, "), (METRIC_SYSTEM, "Weather: 4 °C, ")],
)
async def test_the_ai_is_told_the_weather_in_that_unit(
    hass: HomeAssistant, units: Any, text: str
) -> None:
    hub = await setup(hass)
    wardrobe(hub)
    hass.config.units = units
    current(hass, temp=39, temperature_unit="°F")
    prompts: list[str] = []

    async def fake(_hass: Any, **kwargs: Any) -> Any:
        prompts.append(kwargs["instructions"])
        return SimpleNamespace(data={})

    with patch(GEN, fake):
        answer = await hub.suggest.async_suggest(SAM)
    assert text in prompts[0]
    # The answer itself stays in °C: apps and thresholds rely on it.
    assert answer["weather"]["temperature_c"] == 3.9
    assert temperature_text(None, "°F") == "unknown"


async def test_the_same_day_gives_the_same_outfits_in_either_unit(
    hass: HomeAssistant,
) -> None:
    hub = await setup(hass)
    wardrobe(hub)
    seen = []
    for units, attrs in (
        (METRIC_SYSTEM, {"temp": 10, "wind_speed": 32.2}),
        (
            US_CUSTOMARY_SYSTEM,
            {"temp": 50, "temperature_unit": "°F",
             "wind_speed": 20, "wind_speed_unit": "mph"},
        ),
    ):  # fmt: skip
        hass.config.units = units
        current(hass, **attrs)
        plan = hub.suggest.plan(SAM)
        seen.append(
            (plan.weather, {g.name: hub.suggest.score(g, plan, hub_now())
                            for g in hub.catalog.garments.values()})
        )  # fmt: skip
    assert seen[0] == seen[1]


def hub_now() -> Any:
    from homeassistant.util import dt as dt_util

    return dt_util.utcnow()


def test_warmth_and_layers_match_across_the_whole_range() -> None:
    """Every threshold (5, 12, 18, 24 °C; a 12 °C low; 30 km/h) from both sides."""
    for tenth in range(-300, 451):
        c = tenth / 10
        f = round(c * 9 / 5 + 32, 1)
        assert _to_c(f, "°F") == c
        metric, us = (Weather(t, "sunny", low_c=t) for t in (c, _to_c(f, "°F")))
        assert (metric.warmth, metric.layer) == (us.warmth, us.layer)
    windy = [Weather(30, wind_kmh=_to_kmh(mph, "mph")).layer for mph in (18, 19)]
    assert windy == [False, True]  # 29.0 and 30.6 km/h

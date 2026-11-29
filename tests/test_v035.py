"""v0.3.5: forecasts for suggestions, suggestions kept across restarts, drafts for the app."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.util import dt as dt_util
import pytest

from .test_app_api import ALEX, SAM, Client
from .test_v026 import setup as _setup
from .test_v028 import CLIENT_ID
from .test_v031 import make, schedule
from .test_wardrobe import jpeg

GEN = "custom_components.laundry_hub.describe._generate_data"
WEATHER = "weather.home"


async def setup(hass: HomeAssistant, **options: Any) -> Any:
    return await _setup(hass, connected=False, weather_entity=WEATHER, **options)


@pytest.fixture(autouse=True)
def _now(freezer) -> None:
    freezer.move_to("2026-11-30 12:00:00+00:00")  # Monday 04:00 local (US/Pacific)


@pytest.fixture
async def kid(hass: HomeAssistant) -> Any:
    user = await hass.auth.async_create_user("Alex Kid", group_ids=["system-users"])
    refresh = await hass.auth.async_create_refresh_token(user, CLIENT_ID)
    return user, hass.auth.async_create_access_token(refresh)


def current(
    hass: HomeAssistant, temp: float = 20, condition: str = "sunny", **attrs: Any
) -> None:
    hass.states.async_set(
        WEATHER,
        condition,
        {
            "temperature": temp,
            "temperature_unit": "°C",
            "wind_speed": 5,
            "wind_speed_unit": "km/h",
            **attrs,
        },  # fmt: skip
    )


def hourly(start: datetime, hours: int, fn) -> list[dict[str, Any]]:
    """Forecast rows from ``start`` for ``hours``; ``fn(local_hour)`` → row fields."""
    rows = []
    for h in range(hours):
        when = start + timedelta(hours=h)
        rows.append({"datetime": when.isoformat(), **fn(dt_util.as_local(when).hour)})
    return rows


def forecasts(hass: HomeAssistant, data: dict[str, list[dict[str, Any]]]) -> list[str]:
    """Register weather.get_forecasts; ``data`` maps a type to its rows."""
    asked: list[str] = []

    async def handler(call: Any) -> dict[str, Any]:
        asked.append(call.data["type"])
        if call.data["type"] not in data:
            raise ValueError("unsupported forecast type")
        return {WEATHER: {"forecast": data[call.data["type"]]}}

    hass.services.async_register(
        "weather", "get_forecasts", handler, supports_response=SupportsResponse.ONLY
    )
    return asked


def wardrobe(hub: Any) -> None:
    make(hub, "Light tee", "top", warmth=1, worn_days_ago=10)
    make(hub, "Wool sweater", "top", warmth=4, worn_days_ago=10)
    make(hub, "Jeans", "bottom", warmth=3, worn_days_ago=10)
    make(hub, "Rain shell", "outerwear", subtype="rain shell", worn_days_ago=10)


# --- forecasts -----------------------------------------------------------------------


async def test_before_shift_push_uses_the_shift_forecast(
    hass: HomeAssistant, freezer
) -> None:
    hub = await setup(hass)
    wardrobe(hub)
    current(hass, temp=24, condition="sunny")  # warm now: must not be used
    start = dt_util.utcnow()

    def row(hour: int) -> dict[str, Any]:
        cold = 7 <= hour < 19  # the shift
        return {"temperature": 6 if cold else 22, "condition": "rainy" if cold else "sunny",
                "precipitation_probability": 80 if cold else 0, "wind_speed": 35 if cold else 5}  # fmt: skip

    asked = forecasts(hass, {"hourly": hourly(start, 48, row)})
    sent: list[dict[str, Any]] = []

    async def capture(call: Any) -> None:
        sent.append(dict(call.data))

    hass.services.async_register("notify", "mobile_app_sam", capture)
    hub.catalog.set_owner_settings(SAM, notify="notify.mobile_app_sam")
    schedule(hub, deliver="before_shift", shift_start="07:00", shift_hours=12)
    freezer.move_to("2026-11-30 14:05:00+00:00")  # 06:05 local, an hour before
    await hub.async_suggestion_push(dt_util.utcnow())
    await hass.async_block_till_done()
    answer = hub.suggest.latest[SAM]
    w = answer["weather"]
    assert asked[0] == "hourly" and w["source"] == "forecast"
    assert (w["high_c"], w["low_c"]) == (6.0, 6.0)  # only the shift's hours
    assert w["precip_chance"] == 80 and w["wind_kmh"] == 35 and w["rain"] and w["layer"]
    window = [
        dt_util.as_local(dt_util.parse_datetime(x)).strftime("%H:%M")
        for x in w["window"]
    ]
    assert window == ["07:00", "19:00"]
    assert sent and "Rain shell" in sent[0]["message"]


async def test_on_demand_uses_the_next_12_hours(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    wardrobe(hub)
    current(hass, temp=24)
    start = dt_util.utcnow()
    rows = hourly(start, 24, lambda h: {"temperature": 15, "condition": "cloudy"})
    rows[13]["temperature"] = -5  # 13 h ahead: outside the window
    forecasts(hass, {"hourly": rows})
    answer = await hub.suggest.async_suggest(SAM, use_ai=False)
    w = answer["weather"]
    assert w["source"] == "forecast" and w["low_c"] == 15.0
    end = dt_util.parse_datetime(w["window"][1])
    assert end - dt_util.parse_datetime(w["window"][0]) == timedelta(hours=12)


async def test_twice_daily_then_current_fallback_and_units(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    wardrobe(hub)
    current(hass, temp=50, condition="windy", temperature_unit="°F",
            wind_speed=25, wind_speed_unit="mph")  # fmt: skip
    start = dt_util.utcnow()
    asked = forecasts(hass, {"twice_daily": [
        {"datetime": start.isoformat(), "temperature": 59, "templow": 41,
         "condition": "cloudy", "precipitation_probability": 20, "wind_speed": 10}]})  # fmt: skip
    hass.states.async_set(WEATHER, "windy", {**hass.states.get(WEATHER).attributes})
    w = (await hub.suggest.async_suggest(SAM, use_ai=False))["weather"]
    assert asked == ["hourly", "twice_daily"]  # no hourly: twice daily
    assert (w["high_c"], w["low_c"]) == (15.0, 5.0)  # °F → °C, templow counts
    assert w["wind_kmh"] == 16.1 and w["layer"] is True  # low below 12 °C
    # No forecast service at all: the current reading.
    hass.services.async_remove("weather", "get_forecasts")
    w = (await hub.suggest.async_suggest(SAM, use_ai=False))["weather"]
    assert w["source"] == "current" and w["temperature_c"] == 10.0
    assert w["wind_kmh"] == 40.2 and w["layer"] is True  # 25 mph is windy


# --- kept across restarts ------------------------------------------------------------


async def test_latest_suggestions_survive_a_restart(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    wardrobe(hub)
    current(hass)
    answer = await hub.suggest.async_suggest(SAM, use_ai=False)
    entry = hub.entry
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hub = entry.runtime_data
    kept = hub.suggest.latest[SAM]
    assert kept["generated_at"] == answer["generated_at"]
    assert kept["outfits"] == answer["outfits"]
    hub.suggest.respond(SAM, kept["outfits"][0]["id"], "skip")  # still answerable
    assert "suggestions_latest" not in hub.owner_view(SAM)
    assert hub.snapshot()["suggestions"][SAM]["generated_at"] == answer["generated_at"]


async def test_regenerated_after_the_day_starts_or_the_day_type_changes(
    hass: HomeAssistant, freezer
) -> None:
    hub = await setup(hass)
    wardrobe(hub)
    current(hass)
    first = await hub.suggest.async_suggest(SAM, use_ai=False)
    assert await hub.suggest.async_refresh_stale(dt_util.utcnow()) == []  # fresh
    freezer.tick(timedelta(days=1))  # a new day
    assert SAM not in hub.snapshot()["suggestions"]  # stale ones aren't shown
    assert await hub.suggest.async_refresh_stale(dt_util.utcnow()) == [SAM]
    second = hub.suggest.latest[SAM]
    assert second["generated_at"] != first["generated_at"]
    assert second["refreshed_because"] == "day"
    today = dt_util.as_local(dt_util.utcnow()).date().isoformat()
    schedule(hub, overrides={today: "away"})  # Tuesday became an away day
    assert await hub.suggest.async_refresh_stale(dt_util.utcnow()) == [SAM]
    assert hub.suggest.latest[SAM]["refreshed_because"] == "day_type"


async def test_regenerated_when_the_weather_changes_enough(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    wardrobe(hub)
    current(hass)
    start = dt_util.utcnow()
    mild = hourly(start, 24, lambda h: {"temperature": 20, "condition": "sunny"})
    forecasts(hass, {"hourly": mild})
    await hub.suggest.async_suggest(SAM, use_ai=False)
    slightly = hourly(start, 24, lambda h: {"temperature": 21, "condition": "sunny"})
    hass.services.async_remove("weather", "get_forecasts")
    forecasts(hass, {"hourly": slightly})
    assert await hub.suggest.async_refresh_stale(dt_util.utcnow()) == []  # same clothes
    stormy = hourly(start, 24, lambda h: {"temperature": 9, "condition": "rainy",
                                           "precipitation_probability": 90})  # fmt: skip
    hass.services.async_remove("weather", "get_forecasts")
    forecasts(hass, {"hourly": stormy})
    assert await hub.suggest.async_refresh_stale(dt_util.utcnow()) == [SAM]
    latest = hub.suggest.latest[SAM]
    assert latest["refreshed_because"] == "weather" and latest["weather"]["rain"]
    shell = next(g for g in hub.catalog.garments.values() if g.name == "Rain shell")
    assert shell.id in latest["outfits"][0]["garment_ids"]


# --- drafts for the app ----------------------------------------------------------------


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


async def test_drafts_queue_for_the_app(
    hass: HomeAssistant, hass_ws_client, kid
) -> None:
    hub = await setup(hass, app_access="household")
    hass.states.async_set(ALEX, "home", {"user_id": kid[0].id})
    make(hub, "Old navy cardigan", "top", subtype="cardigan", owner=ALEX).description[
        "colors"
    ] = [{"name": "navy", "hex": "#1E2A5A"}]
    member = Client(await hass_ws_client(hass, kid[1]))
    admin = Client(await hass_ws_client(hass))

    async def fake(_hass: Any, **kwargs: Any) -> Any:
        return SimpleNamespace(
            data={
                "name": "Navy cardigan",
                "brand": "J.Crew",
                "size": "M",
                "material": "wool",
                "care": "",
                "color": "navy",
                "subtype": "cardigan",
                "type": "top",
            }  # fmt: skip
        )

    photos = [{"content_type": "image/jpeg", "data": b64(jpeg())} for _ in range(2)]
    with patch(GEN, fake):
        res = (await member("garment/drafts", action="create", photos=photos))["result"]
    assert res["count"] == 2 and len(res["done"]) == 2
    d = res["drafts"][0]
    # Everything the swipe queue needs: photos, AI fields, owner, what was read.
    assert (
        d["owner"] == ALEX
        and d["photo_urls"][0]["thumb"]
        and d["photo_urls"][0]["full"]
    )
    assert d["brand"] == "J.Crew" and d["size"]["label"] == "M"
    assert (
        d["description"]["subtype"] == "cardigan" and d["description"]["type"] == "top"
    )
    assert d["draft"]["read_by"] == "ai"
    assert set(d["draft"]["fields_read"]) >= {"brand", "size", "colors", "type"}
    assert d["draft"]["duplicates"]["text"] == "You have 1 navy cardigan"
    # Edit (no keep), then keep with edits, then discard.
    res = (await member("garment/drafts", action="edit", garment_ids=[d["id"]],
                        edits={"name": "Navy J.Crew cardigan", "size": "L"}))["result"]  # fmt: skip
    edited = next(x for x in res["drafts"] if x["id"] == d["id"])
    assert edited["name"] == "Navy J.Crew cardigan" and edited["size"]["label"] == "L"
    assert edited["lifecycle"] == "draft"
    refused = await member("garment/drafts", action="edit", garment_ids=[d["id"]],
                           edits={"owner": SAM})  # fmt: skip
    assert refused["error"]["code"] == "owner_not_allowed"
    res = (await member("garment/drafts", action="keep", garment_ids=[d["id"]],
                        edits={"color": "black"}))["result"]  # fmt: skip
    kept = hub.catalog.garments[d["id"]]
    assert (
        kept.lifecycle == "active" and kept.description["colors"][0]["name"] == "black"
    )
    assert res["count"] == 1
    other = res["drafts"][0]["id"]
    res = (await member("garment/drafts", action="discard", garment_ids=[other]))[
        "result"
    ]
    assert res["count"] == 0 and other not in hub.catalog.garments
    # Admins can list one person's drafts; drafts stay out of data/changes.
    with patch(GEN, AsyncMock(side_effect=RuntimeError("no AI"))):
        await admin("garment/drafts", action="create", photos=photos[:1], owner=SAM)
    sams = (await admin("garment/drafts", action="list", owner=SAM))["result"]
    assert sams["count"] == 1 and sams["drafts"][0]["draft"]["read_by"] == "none"
    assert (await admin("garment/drafts", action="list", owner=ALEX))["result"][
        "count"
    ] == 0
    data = (await admin("data"))["result"]
    assert all(g["lifecycle"] != "draft" for g in data["garments"])
    assert data["drafts"][0]["draft"]["read_by"] == "none"

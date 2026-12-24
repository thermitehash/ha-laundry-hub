"""Outfit suggestions, "Still want this?" and listings (v0.3.1).

Candidates come from the Standby pile, the closet and long-unworn garments the
person owns (v0.3.28: the pile first, the closet for what it can't cover),
filtered by the day (work / off / uniform / away, or a requested occasion or
athletic outing) and the weather. Ranking is local. With an AI Task entity,
the AI only proposes *combinations*, from garment names and attributes (never
photos, fit, weight or measurements); local ranking still decides the order,
and anything invalid is dropped.

Neglect boost: from 21 days unworn, full at 90 (occasion clothes: full at
180). Uniforms have no clock. Athletic clothes only appear in athletic
suggestions, so they only compete with each other. One outfit per answer is a
"wildcard" built around the most neglected garment.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import hashlib
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.const import UnitOfSpeed, UnitOfTemperature
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import TemperatureConverter
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
import probatio

from .const import (
    CONF_WEATHER_ENTITY,
    STATE_PUT_AWAY,
    STATE_WEARING,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .hub import LaundryHub
    from .models import Garment

_LOGGER = logging.getLogger(__name__)

NEGLECT_START = 21
NEGLECT_FULL = 90
OCCASION_FULL = 180
MAX_OUTFITS = 3
AI_CANDIDATES = 15
RECENT_DAYS = 2
SKIP_COOLDOWN = timedelta(days=3)
STILL_WANT_SKIPS = 8
STILL_WANT_DAYS = 120
STILL_WANT_PER_WEEK = 2
KEEP_SNOOZE = timedelta(days=120)
SELL_FACTOR = 0.35  # local price estimate: share of what it cost
TASK_NAME = "Laundry Hub outfits"
CONTEXTS = ("auto", "work", "off", "uniform", "occasion", "athletic")

# Garment type → outfit slot. Underwear, socks, sleepwear, swimwear and
# accessories are never part of a suggestion.
_SLOT = {"top": "top", "bottom": "bottom", "dress": "one", "jumpsuit": "one",
         "outerwear": "outer", "shoes": "shoes"}  # fmt: skip
_ACTIVE_SLOT = {
    "sports bra": "top", "athletic top": "top", "athletic shorts": "bottom",
    "athletic leggings": "bottom", "track pants": "bottom", "track jacket": "outer",
}  # fmt: skip
_SEASON = {12: "winter", 1: "winter", 2: "winter", 3: "spring", 4: "spring",
           5: "spring", 6: "summer", 7: "summer", 8: "summer", 9: "fall",
           10: "fall", 11: "fall"}  # fmt: skip
_RAIN = {"rainy", "pouring", "lightning-rainy", "snowy-rainy", "hail"}
RAIN_CHANCE = 50  # % chance of rain that counts as rain (v0.3.5)
LAYER_BELOW_C = 12  # a low below this suggests an outer layer
WINDY_KMH = 30
ON_DEMAND_HOURS = 12  # on-demand suggestions look at the next 12 hours
# WeatherEntityFeature bits (v0.3.6: shown in Settings).
FORECAST_DAILY, FORECAST_HOURLY, FORECAST_TWICE_DAILY = 1, 2, 4
RECOMMENDED_WEATHER = "weather.kdec_daynight"  # Heather's install


def slot_of(garment: Garment) -> str | None:
    """Which part of an outfit this garment fills (None: not suggested)."""
    desc = garment.description or {}
    type_ = desc.get("type")
    if type_ == "activewear":
        return _ACTIVE_SLOT.get(str(desc.get("subtype") or ""), "top")
    if type_ in _SLOT:
        return _SLOT[type_]
    if type_ is None and garment.uniform:
        return "one"  # an undescribed uniform piece stands on its own
    return None


STYLED_BONUS = 0.25  # v0.3.4: a pairing the store's photos show


def styled_like_store(items: list[Garment]) -> bool:
    """One garment's ``styled_with`` ("wide-leg trousers") names another's kind."""
    for a in items:
        for descriptor in a.styled_with:
            words = set(descriptor.replace("-", " ").lower().split())
            for b in items:
                if b is a:
                    continue
                sub = str((b.description or {}).get("subtype") or "")
                sub_words = set(sub.replace("-", " ").split())
                if sub_words and sub_words <= words | {w.rstrip("s") for w in words}:
                    return True
    return False


def outfit_id(ids: list[str]) -> str:
    """Stable id for a set of garments (respond/skip refer to it)."""
    return hashlib.sha1("|".join(sorted(ids)).encode()).hexdigest()[:12]


def _days_since(when: datetime | None, now: datetime) -> float:
    return (now - when).total_seconds() / 86400 if when else 10_000.0


@dataclass
class Weather:
    """What the weather means for clothes.

    From a forecast (v0.3.5) for the hours the person is out: high, low, the
    highest chance of rain and the strongest wind; or the current reading.
    """

    temperature_c: float | None = None
    condition: str | None = None
    high_c: float | None = None
    low_c: float | None = None
    precip_chance: int | None = None
    wind_kmh: float | None = None
    source: str | None = None  # forecast | current
    window: tuple[str, str] | None = None

    @property
    def warmth(self) -> int | None:
        """Target warmth 1 (light) .. 5 (very warm), from the day's average."""
        t = self.temperature_c
        if t is None:
            return None
        for limit, value in ((5, 5), (12, 4), (18, 3), (24, 2)):
            if t < limit:
                return value
        return 1

    @property
    def rain(self) -> bool:
        """Rain or similar expected (a 50 %+ chance counts)."""
        return (self.condition or "") in _RAIN or (
            self.precip_chance or 0
        ) >= RAIN_CHANCE

    @property
    def layer(self) -> bool:
        """An outer layer is worth it: cool, a cold low, rain or wind."""
        warmth = self.warmth
        return (
            self.rain
            or (warmth is not None and warmth >= 3)
            or (self.low_c is not None and self.low_c < LAYER_BELOW_C)
            or (self.wind_kmh or 0) >= WINDY_KMH
        )

    def view(self) -> dict[str, Any] | None:
        """For answers (None without a weather entity)."""
        if self.temperature_c is None and self.condition is None:
            return None
        return {
            "temperature_c": self.temperature_c,
            "condition": self.condition,
            "warmth": self.warmth,
            "rain": self.rain,
            "high_c": self.high_c,
            "low_c": self.low_c,
            "precip_chance": self.precip_chance,
            "wind_kmh": self.wind_kmh,
            "layer": self.layer,
            "source": self.source,
            "window": list(self.window) if self.window else None,
        }

    def differs(self, other: Weather) -> bool:
        """A change that would change the clothes (warmth, rain or layering)."""
        return (
            self.warmth != other.warmth
            or self.rain != other.rain
            or self.layer != other.layer
        )

    @classmethod
    def from_view(cls, view: dict[str, Any] | None) -> Weather:
        """Back from a stored answer."""
        if not view:
            return cls()
        window = view.get("window")
        return cls(
            temperature_c=view.get("temperature_c"),
            condition=view.get("condition"),
            high_c=view.get("high_c"),
            low_c=view.get("low_c"),
            precip_chance=view.get("precip_chance"),
            wind_kmh=view.get("wind_kmh"),
            source=view.get("source"),
            window=(window[0], window[1]) if window else None,
        )


def _to_c(value: Any, unit: str) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return round((number - 32) * 5 / 9, 1) if "F" in unit else round(number, 1)


def _to_kmh(value: Any, unit: str) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    factor = {"mph": 1.609, "m/s": 3.6, "kn": 1.852, "ft/s": 1.097}.get(
        unit.strip(), 1.0
    )
    return round(number * factor, 1)


def weather_units(hass: HomeAssistant) -> dict[str, str]:
    """The units Home Assistant shows weather in (v0.3.30), for display only.

    Everything here is stored and judged in °C and km/h, so the same day gives
    the same outfits in either unit. Wind follows Home Assistant's weather
    default (mph or km/h), not the unit system's own m/s.
    """
    units = hass.config.units
    us = units is US_CUSTOMARY_SYSTEM
    return {
        "temperature": str(units.temperature_unit),
        "wind_speed": str(
            UnitOfSpeed.MILES_PER_HOUR if us else UnitOfSpeed.KILOMETERS_PER_HOUR
        ),
    }


def temperature_text(celsius: float | None, unit: str) -> str:
    """A stored °C value as words in ``unit`` ("39 °F")."""
    if celsius is None:
        return "unknown"
    value = TemperatureConverter.convert(celsius, UnitOfTemperature.CELSIUS, unit)
    return f"{round(value)} {unit}"


@dataclass
class Plan:
    """One suggestion request."""

    owner: str
    day: date
    day_type: str
    context: str  # the effective context: work/off/uniform/occasion/athletic
    weather: Weather
    anchor: str | None = None  # garment id every outfit must include
    scores: dict[str, float] = field(default_factory=dict)
    pile: set[str] = field(default_factory=set)  # v0.3.28: garments to use first

    def tier(self, ids: list[str]) -> int:
        """0: all from the Standby pile, 1: some of it, 2: all from the closet."""
        on_pile = sum(i in self.pile for i in ids)
        return 0 if on_pile == len(ids) else 1 if on_pile else 2


class Suggester:
    """Suggestions, skips, "Still want this?" and listings."""

    def __init__(self, hub: LaundryHub) -> None:
        """Initialize."""
        self.hub = hub
        self.latest: dict[str, dict[str, Any]] = {}  # owner → last answer

    # --- inputs --------------------------------------------------------------------

    async def async_forecast(self, start: datetime, end: datetime) -> Weather:
        """The forecast for ``start``..``end`` (hourly, else twice daily).

        Falls back to the current reading when the entity has no forecast.
        """
        entity = self.hub.options.get(CONF_WEATHER_ENTITY)
        state = self.hub.hass.states.get(entity) if entity else None
        if state is None:
            return Weather()
        t_unit = str(state.attributes.get("temperature_unit") or "°C")
        w_unit = str(state.attributes.get("wind_speed_unit") or "km/h")
        for kind, span in (
            ("hourly", timedelta(hours=1)),
            ("twice_daily", timedelta(hours=12)),
        ):
            try:
                response = await self.hub.hass.services.async_call(
                    "weather",
                    "get_forecasts",
                    {"entity_id": entity, "type": kind},
                    blocking=True,
                    return_response=True,
                )
            except Exception as err:
                _LOGGER.debug("No %s forecast for %s: %s", kind, entity, err)
                continue
            found: Any = (
                response.get(str(entity)) if isinstance(response, dict) else None
            )
            rows = found.get("forecast") if isinstance(found, dict) else None
            picked = []
            for row in rows if isinstance(rows, list) else []:
                when = (
                    dt_util.parse_datetime(str(row.get("datetime") or ""))
                    if isinstance(row, dict)
                    else None
                )
                if when is not None and when < end and when + span > start:
                    picked.append(row)
            if not picked:
                continue
            temps = [
                t
                for r in picked
                if (t := _to_c(r.get("temperature"), t_unit)) is not None
            ]
            lows = [
                t for r in picked if (t := _to_c(r.get("templow"), t_unit)) is not None
            ]
            winds = [
                w
                for r in picked
                if (w := _to_kmh(r.get("wind_speed"), w_unit)) is not None
            ]
            chances = [
                int(c)
                for r in picked
                if isinstance(c := r.get("precipitation_probability"), (int, float))
            ]
            if not temps:
                continue
            high, low = max(temps), min(temps + lows)
            conditions = [str(r.get("condition") or "") for r in picked]
            wet = next((c for c in conditions if c in _RAIN), None)
            return Weather(
                temperature_c=round((high + low) / 2, 1),
                condition=wet or max(set(conditions), key=conditions.count) or None,
                high_c=high,
                low_c=low,
                precip_chance=max(chances) if chances else None,
                wind_kmh=max(winds) if winds else None,
                source="forecast",
                window=(start.isoformat(), end.isoformat()),
            )
        current = self.weather()
        current.window = (start.isoformat(), end.isoformat())
        return current

    def weather_info(self) -> dict[str, Any]:
        """The chosen weather entity and the forecasts it offers (v0.3.6).

        Without one, recommend ``weather.kdec_daynight`` when this install has
        it, else the first weather entity with an hourly or twice-daily forecast.
        """
        hass = self.hub.hass
        entity = self.hub.options.get(CONF_WEATHER_ENTITY)

        def describe(entity_id: str) -> dict[str, Any]:
            state = hass.states.get(entity_id)
            features = (
                int(state.attributes.get("supported_features") or 0) if state else 0
            )
            return {
                "entity": entity_id,
                "name": state.name if state else None,
                "available": state is not None and state.state != "unavailable",
                "hourly": bool(features & FORECAST_HOURLY),
                "twice_daily": bool(features & FORECAST_TWICE_DAILY),
                "daily": bool(features & FORECAST_DAILY),
            }

        if entity:
            return {**describe(str(entity)), "recommended": None}
        recommended = None
        if hass.states.get(RECOMMENDED_WEATHER) is not None:
            recommended = describe(RECOMMENDED_WEATHER)
        else:
            for state in hass.states.async_all("weather"):
                info = describe(state.entity_id)
                if info["hourly"] or info["twice_daily"]:
                    recommended = info
                    break
        return {"entity": None, "recommended": recommended}

    def weather(self) -> Weather:
        """Current conditions from the configured weather entity."""
        entity = self.hub.options.get(CONF_WEATHER_ENTITY)
        state = self.hub.hass.states.get(entity) if entity else None
        if state is None:
            return Weather()
        temp = state.attributes.get("temperature")
        try:
            value = float(temp) if temp is not None else None
        except (TypeError, ValueError):
            value = None
        unit = str(state.attributes.get("temperature_unit") or "°C")
        if value is not None and "F" in unit:
            value = round((value - 32) * 5 / 9, 1)
        wind = _to_kmh(
            state.attributes.get("wind_speed"),
            str(state.attributes.get("wind_speed_unit") or "km/h"),
        )
        return Weather(value, state.state, wind_kmh=wind, source="current")

    def plan(
        self,
        owner: str,
        *,
        context: str = "auto",
        when: datetime | None = None,
        anchor: str | None = None,
        weather: Weather | None = None,
    ) -> Plan:
        """Work out the day, the context and the weather."""
        local = dt_util.as_local(when or dt_util.utcnow())
        day = self.hub.schedule.day_type(owner, local.date())
        effective = context
        if context == "auto":
            effective = {"away": "off"}.get(day["type"], day["type"])
        return Plan(
            owner,
            local.date(),
            day["type"],
            effective,
            weather or self.weather(),
            anchor,
        )

    # --- candidates and ranking ----------------------------------------------------

    def allowed(self, garment: Garment, plan: Plan) -> bool:
        """Whether this garment fits the day or context."""
        slot = slot_of(garment)
        if slot is None:
            return False
        accessory = slot in ("outer", "shoes")
        if plan.context == "uniform":
            return garment.uniform or (accessory and garment.wear_for == "any")
        if garment.uniform:
            return False
        if plan.context in ("occasion", "athletic"):
            return garment.wear_for == plan.context or (
                accessory and garment.wear_for == "any"
            )
        if garment.wear_for in ("occasion", "athletic"):
            return False
        if plan.context == "work":
            return garment.wear_for in ("any", "work")
        return garment.wear_for in ("any", "off_duty")

    def candidates(self, plan: Plan, now: datetime) -> list[Garment]:
        """Pile, closet and long-unworn garments that fit the plan."""
        from .hub import availability  # noqa: PLC0415 - avoid an import cycle

        out = []
        for g in self.hub.catalog.garments.values():
            if g.owner != plan.owner or g.lifecycle != "active":
                continue
            # v0.3.28: the whole Standby pile. v0.3.31: also what is being worn
            # (tomorrow it is on the pile), though Home counts that apart.
            if g.state not in (STATE_WEARING, STATE_PUT_AWAY):
                continue
            if g.state == STATE_PUT_AWAY and availability(g, now) < 0.3:
                continue
            if self.allowed(g, plan):
                out.append(g)
        return out

    def pile_first(self, garment: Garment, now: datetime) -> bool:
        """On the Standby pile, and not turned down in the last few days."""
        skipped = dt_util.parse_datetime(
            str((garment.suggest_state or {}).get("last_skipped") or "")
        )
        return garment.state == STATE_WEARING and (
            skipped is None or now - skipped >= SKIP_COOLDOWN
        )

    def neglect(self, garment: Garment, now: datetime) -> float:
        """0..1: how overdue a wear is (uniforms: never).

        The clock counts eligible days: days the garment was clean, active and
        in season (v0.3.3). Until the daily count has started for a garment,
        calendar days since its last wear stand in.
        """
        if garment.uniform:
            return 0.0
        state = garment.suggest_state or {}
        if state.get("eligible_on"):
            days = float(state.get("eligible_days") or 0)
        else:
            from .hub import last_worn  # noqa: PLC0415

            last = dt_util.parse_datetime(last_worn(garment) or "") or garment.created
            days = _days_since(last, now)
        full = OCCASION_FULL if garment.wear_for == "occasion" else NEGLECT_FULL
        return max(0.0, min(1.0, (days - NEGLECT_START) / (full - NEGLECT_START)))

    def score(self, garment: Garment, plan: Plan, now: datetime) -> float:
        """Local ranking (fit data only nudges; it never leaves HA)."""
        from .hub import availability, last_worn  # noqa: PLC0415

        desc = garment.description or {}
        on_pile = garment.state == STATE_WEARING
        value = availability(garment, now) if not on_pile else 1.0
        value += 0.3 if on_pile else 0.0
        value += 0.5 * self.neglect(garment, now)
        target = plan.weather.warmth
        warmth = desc.get("warmth")
        if target is not None and isinstance(warmth, int):
            value -= 0.15 * abs(warmth - target)
        seasons = desc.get("seasons") or []
        if seasons and _SEASON[plan.day.month] not in seasons:
            value -= 0.3
        if plan.weather.rain and desc.get("subtype") == "rain shell":
            value += 0.3
        worn = dt_util.parse_datetime(last_worn(garment) or "")
        if not on_pile and _days_since(worn, now) < RECENT_DAYS:
            value -= 0.6
        skipped = dt_util.parse_datetime(
            str((garment.suggest_state or {}).get("last_skipped") or "")
        )
        if skipped is not None and now - skipped < SKIP_COOLDOWN:
            value -= 0.3
        fit_state = garment.fit_state or {}
        if fit_state.get("retire_suggested"):
            value -= 0.3
        if garment.fit_score is not None and garment.fit_score < 40:
            value -= 0.2
        return round(value, 4)

    # --- outfits -------------------------------------------------------------------

    @staticmethod
    def valid(items: list[Garment]) -> bool:
        """One piece, or a top and a bottom; at most one of each slot."""
        slots = [slot_of(g) for g in items]
        if any(s is None for s in slots) or len(set(slots)) != len(slots):
            return False
        has_one = "one" in slots
        has_pair = "top" in slots and "bottom" in slots
        return has_one != has_pair and not (
            has_one and ("top" in slots or "bottom" in slots)
        )

    def _needs_outer(self, plan: Plan) -> bool:
        return plan.weather.layer

    def compose(
        self, plan: Plan, ranked: list[Garment], now: datetime
    ) -> list[dict[str, Any]]:
        """Local outfits from the ranked candidates (best first)."""
        by_slot: dict[str, list[Garment]] = {}
        for g in ranked:
            by_slot.setdefault(str(slot_of(g)), []).append(g)
        bases: list[list[Garment]] = [[g] for g in by_slot.get("one", [])]
        for top in by_slot.get("top", [])[:6]:
            bases.extend([top, bottom] for bottom in by_slot.get("bottom", [])[:6])
        if plan.anchor:
            anchored = []
            for base in bases:
                if any(g.id == plan.anchor for g in base):
                    anchored.append(base)
            anchor = self.hub.catalog.garments.get(plan.anchor)
            if not anchored and anchor is not None and slot_of(anchor) == "outer":
                anchored = bases
            bases = anchored
        bases.sort(
            key=lambda b: (
                plan.tier([g.id for g in b]),
                -(
                    sum(plan.scores[g.id] for g in b) / len(b)
                    + (STYLED_BONUS if styled_like_store(b) else 0)
                ),
            )
        )
        outfits: list[dict[str, Any]] = []
        used: set[str] = set()
        for base in bases:
            if len(outfits) >= MAX_OUTFITS:
                break
            if used & {g.id for g in base if g.id != plan.anchor}:
                continue
            outfits.append(self._finish(plan, base, by_slot, used, source="local"))
            used |= {g.id for g in base}
        wild = self._wildcard(plan, ranked, by_slot, outfits, now)
        if wild is not None:
            if len(outfits) >= MAX_OUTFITS:
                outfits[-1] = wild
            else:
                outfits.append(wild)
        return outfits

    def _finish(
        self,
        plan: Plan,
        base: list[Garment],
        by_slot: dict[str, list[Garment]],
        used: set[str],
        *,
        source: str,
        wildcard: bool = False,
        note: str | None = None,
    ) -> dict[str, Any]:
        items = list(base)
        anchor = self.hub.catalog.garments.get(plan.anchor or "")
        if anchor is not None and slot_of(anchor) == "outer" and anchor not in items:
            items.append(anchor)
        elif self._needs_outer(plan) and not any(slot_of(g) == "outer" for g in items):
            outer = next(
                (g for g in by_slot.get("outer", []) if g.id not in used), None
            )
            if outer is not None:
                items.append(outer)
        ids = [g.id for g in items]
        styled = styled_like_store(items)
        return {
            "id": outfit_id(ids),
            "garment_ids": ids,
            "source": source,
            "wildcard": wildcard,
            "note": note or ("Styled like the store photos" if styled else None),
            "styled": styled,
            "score": round(
                sum(plan.scores.get(i, 0) for i in ids) / len(ids)
                + (STYLED_BONUS if styled else 0),
                3,
            ),
        }

    def _wildcard(
        self,
        plan: Plan,
        ranked: list[Garment],
        by_slot: dict[str, list[Garment]],
        outfits: list[dict[str, Any]],
        now: datetime,
    ) -> dict[str, Any] | None:
        """One outfit around the most neglected main piece (21+ days unworn)."""
        if plan.anchor or plan.context == "uniform":
            return None
        shown = {i for o in outfits for i in o["garment_ids"]}
        pool = [
            g
            for g in ranked
            if g.id not in shown
            and slot_of(g) in ("top", "bottom", "one")
            and self.neglect(g, now) > 0
        ]
        if not pool:
            return None
        pick = max(pool, key=lambda g: (self.neglect(g, now), plan.scores[g.id]))
        slot = slot_of(pick)
        if slot == "one":
            base = [pick]
        else:
            other = "bottom" if slot == "top" else "top"
            mate = next(iter(by_slot.get(other, [])), None)
            if mate is None:
                return None
            base = [pick, mate]
        return self._finish(plan, base, by_slot, shown, source="local", wildcard=True)

    # --- AI combinations -----------------------------------------------------------

    @staticmethod
    def structure(aliases: list[str]) -> probatio.Schema:
        """3 outfits as lists of candidate aliases, with a short reason each."""
        from homeassistant.helpers import selector  # noqa: PLC0415

        pick = selector.SelectSelector(
            selector.SelectSelectorConfig(options=aliases, multiple=True)
        )
        text = selector.TextSelector()
        schema: dict[Any, Any] = {}
        for n in range(1, MAX_OUTFITS + 1):
            schema[probatio.Required(f"outfit_{n}", description="Candidate ids")] = pick
            schema[probatio.Required(f"reason_{n}", description="Under 12 words")] = (
                text
            )
        return probatio.Schema(schema, extra=probatio.REMOVE_EXTRA)

    @staticmethod
    def ai_pool(ranked: list[Garment]) -> list[Garment]:
        """The AI's candidates: the best of every slot, then the best overall.

        A big pile of tops must not crowd out every bottom (v0.3.28).
        """
        by_slot: dict[str, list[Garment]] = {}
        for g in ranked:
            by_slot.setdefault(str(slot_of(g)), []).append(g)
        keep = {g.id for slot in by_slot.values() for g in slot[:3]}
        for g in ranked:
            if len(keep) >= AI_CANDIDATES:
                break
            keep.add(g.id)
        return [g for g in ranked if g.id in keep]

    @staticmethod
    def describe_for_ai(alias: str, garment: Garment) -> str:
        """Name and attributes only: no photos, fit, weight or measurements."""
        desc = garment.description or {}
        colors = ", ".join(
            str(c.get("name")) for c in desc.get("colors") or [] if isinstance(c, dict)
        )
        parts = [
            str(desc.get("type") or ""),
            str(desc.get("subtype") or ""),
            colors,
            str(desc.get("pattern") or ""),
            f"formality {desc['formality']}" if desc.get("formality") else "",
            f"warmth {desc['warmth']}" if desc.get("warmth") else "",
        ]
        return f"{alias}: {garment.name} ({'; '.join(p for p in parts if p)})"

    async def async_ai_outfits(
        self, plan: Plan, ranked: list[Garment]
    ) -> list[dict[str, Any]]:
        """Combinations proposed by the AI (validated; [] on any problem)."""
        entity = self.hub.wardrobe.ai_entity
        if not entity or len(ranked) < 2:
            return []
        pool = self.ai_pool(ranked)
        aliases = {f"c{n}": g for n, g in enumerate(pool, start=1)}
        weather = plan.weather.view() or {}
        unit = weather_units(self.hub.hass)["temperature"]
        lines = [
            "Suggest up to 3 outfits from these clothes for today.",
            f"Day: {plan.context}. Weather: "
            # v0.3.30: Home Assistant's unit, as the AI's reason may repeat it.
            f"{temperature_text(weather.get('temperature_c'), unit)}, "
            f"{weather.get('condition') or 'unknown'}.",
            "Each outfit is one dress/jumpsuit, or one top plus one bottom, with an",
            "optional outer layer and shoes. Use only the ids listed. Leave an outfit",
            "empty if nothing good is left. Keep colours and formality compatible.",
            *(self.describe_for_ai(alias, g) for alias, g in aliases.items()),
        ]
        on_pile = [a for a, g in aliases.items() if g.id in plan.pile]
        if on_pile:
            lines.append(
                f"Use these first, they are already out: {', '.join(on_pile)}. "
                "Use the others only for what these can't cover."
            )
        if plan.anchor:
            anchor = next((a for a, g in aliases.items() if g.id == plan.anchor), None)
            if anchor:
                lines.append(f"Every outfit must include {anchor}.")
        from .describe import _generate_data  # noqa: PLC0415

        try:
            result = await _generate_data(
                self.hub.hass,
                task_name=TASK_NAME,
                entity_id=entity,
                instructions="\n".join(lines),
                structure=self.structure(list(aliases)),
            )
        except Exception as err:
            _LOGGER.debug("AI outfits unavailable: %s", err)
            return []
        data = result.data if isinstance(result.data, dict) else {}
        outfits = []
        for n in range(1, MAX_OUTFITS + 1):
            picked = [aliases[a] for a in data.get(f"outfit_{n}") or [] if a in aliases]
            if not picked or not self._valid_with_extras(picked):
                continue
            if plan.anchor and all(g.id != plan.anchor for g in picked):
                continue
            ids = [g.id for g in picked]
            note = str(data.get(f"reason_{n}") or "").strip()[:120] or None
            styled = styled_like_store(picked)
            outfits.append(
                {
                    "id": outfit_id(ids),
                    "garment_ids": ids,
                    "source": "ai",
                    "wildcard": False,
                    "note": note
                    or ("Styled like the store photos" if styled else None),
                    "styled": styled,
                    "score": round(
                        sum(plan.scores.get(i, 0) for i in ids) / len(ids)
                        + (STYLED_BONUS if styled else 0),
                        3,
                    ),
                }
            )
        return outfits

    def _valid_with_extras(self, items: list[Garment]) -> bool:
        main = [g for g in items if slot_of(g) not in ("outer", "shoes")]
        extras = [slot_of(g) for g in items if slot_of(g) in ("outer", "shoes")]
        return self.valid(main) and len(set(extras)) == len(extras)

    # --- the answer ----------------------------------------------------------------

    async def async_suggest(
        self,
        owner: str,
        *,
        context: str = "auto",
        anchor: str | None = None,
        use_ai: bool = True,
        now: datetime | None = None,
        window: tuple[datetime, datetime] | None = None,
        window_label: str | None = None,
    ) -> dict[str, Any]:
        """Suggestions for one person, for the hours in ``window``.

        Pushes pass the hours the person is out (the shift, or the day); on
        demand it's the next 12 hours.
        """
        now = now or dt_util.utcnow()
        start, end = window or (now, now + timedelta(hours=ON_DEMAND_HOURS))
        weather = await self.async_forecast(start, end)
        plan = self.plan(
            owner, context=context, when=now, anchor=anchor, weather=weather
        )
        cands = self.candidates(plan, now)
        anchor_g = self.hub.catalog.garments.get(anchor or "")
        if anchor_g is not None and anchor_g not in cands and anchor_g.owner == owner:
            cands.append(anchor_g)  # just tapped out: it's the starting point
        plan.scores = {g.id: self.score(g, plan, now) for g in cands}
        if anchor_g is not None:
            plan.scores[anchor_g.id] = max(plan.scores.values(), default=1.0) + 1
        plan.pile = {g.id for g in cands if self.pile_first(g, now)}
        ranked = sorted(
            cands,
            key=lambda g: (g.id != anchor, g.id not in plan.pile, -plan.scores[g.id]),
        )
        outfits = self.compose(plan, ranked, now)
        if use_ai:
            ai = await self.async_ai_outfits(plan, ranked)
            if ai:
                local_wild = [o for o in outfits if o["wildcard"]]
                merged: dict[str, dict[str, Any]] = {}
                for o in [*ai, *outfits]:  # the AI's copy (with its note) wins
                    if not o["wildcard"]:
                        merged.setdefault(o["id"], o)
                best = sorted(
                    merged.values(),
                    key=lambda o: (plan.tier(o["garment_ids"]), -o["score"]),
                )
                outfits = best[: MAX_OUTFITS - len(local_wild)] + local_wild
        for outfit in outfits:
            for gid in outfit["garment_ids"]:
                garment = self.hub.catalog.garments.get(gid)
                if garment is not None:
                    garment.last_suggested = now
        self.hub.catalog.schedule_save()
        answer = {
            "owner": owner,
            "date": plan.day.isoformat(),
            "day_type": plan.day_type,
            "context": plan.context,
            "weather": plan.weather.view(),
            "anchor": anchor,
            "outfits": outfits,
            "generated_at": now.isoformat(),
            # v0.3.6: which hours the forecast covered, in words.
            "window_label": window_label or f"Next {ON_DEMAND_HOURS} hours",
        }
        self.latest[owner] = answer
        self._save(owner)
        return answer

    # --- the latest suggestions, kept across restarts (v0.3.5) ------------------

    def load(self) -> None:
        """Read the stored latest suggestions (after the catalog loaded)."""
        for owner, settings in self.hub.catalog.owners.items():
            stored = (
                settings.get("suggestions_latest")
                if isinstance(settings, dict)
                else None
            )
            if isinstance(stored, dict) and stored.get("outfits") is not None:
                self.latest[owner] = stored

    def _save(self, owner: str) -> None:
        if owner in self.latest:
            self.hub.catalog.set_owner_settings(
                owner, suggestions_latest=self.latest[owner]
            )

    def stale_reason(
        self, answer: dict[str, Any], now: datetime, weather: Weather | None = None
    ) -> str | None:
        """Why a stored answer is out of date: ``day``, ``day_type``, ``weather``."""
        owner = str(answer.get("owner") or "")
        local = dt_util.as_local(now)
        generated = dt_util.parse_datetime(str(answer.get("generated_at") or ""))
        day_start = dt_util.start_of_local_day(local)
        if generated is None or generated < day_start:
            return "day"
        if self.hub.schedule.day_type(owner, local.date())["type"] != answer.get(
            "day_type"
        ):
            return "day_type"
        if (
            weather is not None
            and weather.view() is not None
            and weather.differs(Weather.from_view(answer.get("weather")))
        ):
            return "weather"
        return None

    async def async_refresh_stale(self, now: datetime) -> list[str]:
        """Regenerate stored answers that are out of date (local ranking only)."""
        refreshed = []
        for owner, answer in list(self.latest.items()):
            reason = self.stale_reason(answer, now)
            # v0.3.25: the person's own hours (shift or day), like the morning
            # suggestion; the next 12 hours only when those are over or away.
            hours = self.hub.person_window(owner, now)
            if reason is None:
                end = hours[1] if hours else now + timedelta(hours=ON_DEMAND_HOURS)
                weather = await self.async_forecast(now, end)
                reason = self.stale_reason(answer, now, weather)
            if reason is None:
                continue
            await self.async_suggest(
                owner,
                context="auto",
                use_ai=False,
                now=now,
                window=hours[:2] if hours else None,
                window_label=hours[2] if hours else None,
            )
            self.latest[owner]["refreshed_because"] = reason
            self._save(owner)
            refreshed.append(owner)
        if refreshed:
            self.hub.notify_changed()
        return refreshed

    # --- skips and "Still want this?" ----------------------------------------------

    def respond(self, owner: str, outfit: str, response: str) -> dict[str, Any]:
        """``wear`` (chosen) or ``skip`` an outfit from the latest suggestions."""
        answer = self.latest.get(owner) or {}
        found = next((o for o in answer.get("outfits", []) if o["id"] == outfit), None)
        if found is None:
            from .hub import validation_error  # noqa: PLC0415

            raise validation_error(
                "unknown_outfit", "That suggestion is no longer current"
            )
        now = dt_util.utcnow()
        for gid in found["garment_ids"]:
            garment = self.hub.catalog.garments.get(gid)
            if garment is None:
                continue
            state = dict(garment.suggest_state or {})
            if response == "skip":
                garment.skip_count += 1
                state["last_skipped"] = now.isoformat()
            else:
                state["chosen_at"] = now.isoformat()
            garment.suggest_state = state
        if response == "wear":
            # v0.3.23: one chosen outfit at a time ("Change" on the card).
            for other in answer.get("outfits", []):
                if other is not found and other.get("response") == "wear":
                    other.pop("response", None)
            self.hub.wearing.forget(owner)  # v0.3.28: the newest choice shows
        found["response"] = response
        self._save(owner)
        self.hub.catalog.schedule_save()
        self.hub.notify_changed()
        return dict(found)

    def on_wear(self, garment: Garment) -> None:
        """A wear resets skips and the eligible-day count."""
        garment.skip_count = 0
        state = dict(garment.suggest_state or {})
        state["eligible_days"] = 0
        state.pop("still_want", None)
        garment.suggest_state = state

    def count_eligible_day(self, now: datetime) -> None:
        """Once a day: each clean, active, in-season, non-uniform garment had a chance.

        The first count seeds the clock with the days since the last wear, so
        upgrading doesn't reset everything to zero.
        """
        from .hub import last_worn  # noqa: PLC0415

        local = dt_util.as_local(now)
        today = local.date().isoformat()
        season = _SEASON[local.month]
        for g in self.hub.catalog.garments.values():
            if g.lifecycle != "active" or g.uniform or g.state != STATE_PUT_AWAY:
                continue
            state = dict(g.suggest_state or {})
            if state.get("eligible_on") == today:
                continue
            if not state.get("eligible_on"):
                last = dt_util.parse_datetime(last_worn(g) or "") or g.created
                state["eligible_days"] = int(_days_since(last, now)) if last else 0
            seasons = (g.description or {}).get("seasons") or []
            state["eligible_on"] = today
            if not seasons or season in seasons:
                state["eligible_days"] = int(state.get("eligible_days") or 0) + 1
            g.suggest_state = state
        self.hub.catalog.schedule_save()

    def ask_still_want(self, now: datetime) -> list[Garment]:
        """Raise "Still want this?" cards: max 2 a week per person."""
        raised = []
        for g in sorted(
            self.hub.catalog.garments.values(),
            key=lambda x: -int((x.suggest_state or {}).get("eligible_days") or 0),
        ):
            state = dict(g.suggest_state or {})
            if (
                g.lifecycle != "active"
                or g.uniform
                or not g.owner
                or state.get("still_want")
                or g.skip_count < STILL_WANT_SKIPS
                or int(state.get("eligible_days") or 0) < STILL_WANT_DAYS
            ):
                continue
            snooze = dt_util.parse_datetime(str(state.get("snooze_until") or ""))
            if snooze is not None and now < snooze:
                continue
            settings = self.hub.catalog.owner_settings(g.owner)
            asks = [
                a
                for a in settings.get("still_want_asks") or []
                if (t := dt_util.parse_datetime(str(a))) and now - t < timedelta(days=7)
            ]
            if len(asks) >= STILL_WANT_PER_WEEK:
                continue
            state["still_want"] = {"asked_at": now.isoformat()}
            g.suggest_state = state
            self.hub.catalog.set_owner_settings(
                g.owner, still_want_asks=[*asks, now.isoformat()]
            )
            raised.append(g)
        if raised:
            self.hub.catalog.schedule_save()
            self.hub.notify_changed()
        return raised

    def still_want_view(self, garment: Garment) -> dict[str, Any] | None:
        """The card for the garment view (None when not asking)."""
        state = garment.suggest_state or {}
        if not state.get("still_want"):
            return None
        return {
            "asked_at": state["still_want"].get("asked_at"),
            "skips": garment.skip_count,
            "eligible_days": int(state.get("eligible_days") or 0),
        }

    # --- listings ------------------------------------------------------------------

    def local_listing(self, garment: Garment) -> dict[str, Any]:
        """A listing without AI: title from brand/name/size, price ~35 % of cost."""
        desc = garment.description or {}
        size = (garment.size or {}).get("label")
        title = " ".join(
            p
            for p in (garment.brand, garment.name, f"size {size}" if size else "")
            if p
        )[:80]
        colors = ", ".join(
            str(c.get("name")) for c in desc.get("colors") or [] if isinstance(c, dict)
        )
        bits = [
            desc.get("summary") or "",
            f"Colour: {colors}." if colors else "",
            f"Material: {', '.join(desc.get('material') or [])}."
            if desc.get("material")
            else "",
            "Gently worn." if garment.wear_log else "Never worn.",
        ]
        price = (garment.purchase or {}).get("price")
        estimate = (
            round(max(5.0, float(price) * SELL_FACTOR))
            if isinstance(price, (int, float)) and not isinstance(price, bool)
            else None
        )
        return {
            "title": title or garment.name,
            "text": " ".join(b for b in bits if b),
            "price": estimate,
            "currency": (garment.purchase or {}).get("currency")
            or self.hub.hass.config.currency,
            "method": "local",
        }

    @staticmethod
    def listing_structure() -> probatio.Schema:
        """A short resale listing."""
        from homeassistant.helpers import selector  # noqa: PLC0415

        text = selector.TextSelector()
        number = selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0, max=10000, mode=selector.NumberSelectorMode.BOX
            )
        )
        return probatio.Schema(
            {
                probatio.Required("title", description="Under 80 characters"): text,
                probatio.Required("text", description="2-4 sentences"): text,
                probatio.Required("price", description="Asking price"): number,
            },
            extra=probatio.REMOVE_EXTRA,
        )

    async def async_listing(self, garment: Garment) -> dict[str, Any]:
        """A resale listing with a price estimate (AI when set up, else local)."""
        listing = self.local_listing(garment)
        entity = self.hub.wardrobe.ai_entity
        if entity:
            from .describe import _generate_data  # noqa: PLC0415

            purchase = garment.purchase or {}
            lines = [
                "Write a short, honest second-hand listing for this garment and",
                "estimate a fair asking price in "
                f"{listing['currency']} for a typical resale site.",
                self.describe_for_ai("item", garment),
                f"Brand: {garment.brand or 'unknown'}. Size: "
                f"{(garment.size or {}).get('label') or 'unknown'}.",
                f"Paid: {purchase.get('price') or 'unknown'} "
                f"{purchase.get('currency') or ''} on "
                f"{purchase.get('purchased_on') or 'unknown date'}.",
                f"Worn about {len(garment.wear_log)} times.",
            ]
            try:
                result = await _generate_data(
                    self.hub.hass,
                    task_name="Laundry Hub listing",
                    entity_id=entity,
                    instructions="\n".join(lines),
                    structure=self.listing_structure(),
                )
                data = result.data if isinstance(result.data, dict) else {}
                title = str(data.get("title") or "").strip()[:80]
                text = str(data.get("text") or "").strip()[:800]
                price = data.get("price")
                if title and text:
                    listing.update(
                        title=title,
                        text=text,
                        price=round(float(price))
                        if isinstance(price, (int, float)) and price > 0
                        else listing["price"],
                        method="ai",
                    )
            except Exception as err:
                _LOGGER.debug("AI listing unavailable: %s", err)
        return listing

"""Fit (v0.3.0): three quick measures, a hidden score, and gentle questions.

Measures (each answer is one ``fit_feedback`` entry on the garment):

* tightness, two-sided, -2..2: tight · snug · just right · loose · baggy
* length, two-sided, -2..2: too short · a bit short · just right · a bit long
  · too long (sleeves, hem or inseam by garment type)
* look & feel, 1..5

The score (0..100) weighs them 45/30/25. An unrated measure counts 50 with
low confidence. A per-owner weight entity adjusts tightness only, using a
14-day average. Confidence drops with time and weight drift.

Privacy: weight, measurements and scores never leave Home Assistant. They're
never sent to the AI provider, never put in a notification, and are redacted
from diagnostics. Questions are worded neutrally and never mention weight or
a direction.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.util import dt as dt_util
from homeassistant.util.ulid import ulid_now

from .const import PANEL_URL

if TYPE_CHECKING:
    from .hub import LaundryHub
    from .models import Garment

_LOGGER = logging.getLogger(__name__)

TIGHTNESS = ("tight", "snug", "just_right", "loose", "baggy")  # -2..2
LENGTH = ("too_short", "a_bit_short", "just_right", "a_bit_long", "too_long")
WEIGHTS = (0.45, 0.30, 0.25)
UNRATED = 50.0
WEIGHT_DRIFT_PCT = 3.0  # 14-day average this far from the last feedback's → ask
STALE_AFTER = timedelta(days=182)  # ~6 months without feedback → ask
CHILD_CHECK = timedelta(days=91)  # "Still fits?" for children, every 3 months
MAX_PER_WEEK = 3
PAUSE = timedelta(days=30)
WEIGHT_WINDOW = timedelta(days=14)
WEIGHT_KEEP = timedelta(days=60)
SHRINK_WASHES = 3
ACTION_PREFIX = "LH_FIT"

# Brand size charts (cm): brand (lower case) → size → measure → (low, high).
# None are bundled: no verified charts. Code and tests can add one; a garment
# then starts from the owner's measurements instead of 50.
SIZE_CHARTS: dict[str, dict[str, dict[str, tuple[float, float]]]] = {}
MEASURES = ("height", "chest", "waist", "hips", "inseam", "shoe")


def _component(value: float) -> float:
    """Two-sided measure → 0..100: 0 → 100, ±1 → 70, ±2 → 20 (linear between)."""
    v = min(2.0, abs(value))
    return 100 - 30 * v if v <= 1 else 70 - 50 * (v - 1)


def _parse(value: Any) -> datetime | None:
    return dt_util.parse_datetime(str(value)) if value else None


def length_label(garment: Garment) -> str:
    """What "length" means for this garment."""
    kind = (garment.description or {}).get("type")
    if kind in ("bottom",):
        return "inseam"
    if kind in ("dress", "jumpsuit") or (garment.description or {}).get("subtype") in (
        "skirt",
    ):
        return "hem"
    if kind in ("top", "outerwear", "activewear", "sleepwear", "loungewear"):
        return "sleeves"
    return "length"


class FitTracker:
    """Fit scores and questions for one hub."""

    def __init__(self, hub: LaundryHub) -> None:
        """Initialize."""
        self.hub = hub

    # --- settings ----------------------------------------------------------

    def settings(self, owner: str | None) -> dict[str, Any]:
        """The owner's settings (defaults filled in)."""
        return self.hub.catalog.owner_settings(owner) if owner else {}

    def _save_settings(self, owner: str, **changes: Any) -> None:
        self.hub.catalog.set_owner_settings(owner, **changes)

    # --- weight ------------------------------------------------------------------

    def sample_weights(self, now: datetime) -> None:
        """Keep one weight sample a day per owner with a weight entity."""
        for owner in list(self.hub.catalog.owners):
            settings = self.settings(owner)
            entity = settings.get("weight_entity")
            if not entity or settings.get("child"):
                continue
            state = self.hub.hass.states.get(entity)
            try:
                value = float(state.state) if state is not None else None
            except (TypeError, ValueError):
                value = None
            if value is None or value <= 0:
                continue
            today = now.date().isoformat()
            samples = [
                s
                for s in settings.get("weight_samples") or []
                if s.get("date") != today
                and date.fromisoformat(s["date"]) >= (now - WEIGHT_KEEP).date()
            ]
            samples.append({"date": today, "value": value})
            self._save_settings(owner, weight_samples=samples)

    def weight_avg(self, owner: str | None, now: datetime) -> float | None:
        """The 14-day average weight, or None (no entity, no samples, a child)."""
        settings = self.settings(owner)
        if not settings.get("weight_entity") or settings.get("child"):
            return None
        since = (now - WEIGHT_WINDOW).date()
        values = [
            float(s["value"])
            for s in settings.get("weight_samples") or []
            if date.fromisoformat(s["date"]) > since
        ]
        return round(sum(values) / len(values), 2) if values else None

    def drift_pct(self, garment: Garment, now: datetime) -> float | None:
        """% change of the 14-day average since the last feedback with a weight."""
        then = next(
            (
                float(f["weight_avg"])
                for f in reversed(garment.fit_feedback)
                if isinstance(f, dict) and f.get("weight_avg")
            ),
            None,
        )
        current = self.weight_avg(garment.owner, now)
        if then is None or current is None or then <= 0:
            return None
        return round((current - then) / then * 100, 2)

    # --- score -------------------------------------------------------------------

    def _latest(self, garment: Garment, key: str) -> Any:
        for entry in reversed(garment.fit_feedback):
            if isinstance(entry, dict) and entry.get(key) is not None:
                return entry[key]
        return None

    def chart_score(self, garment: Garment) -> float | None:
        """Starting score from a brand size chart and the owner's measurements."""
        chart = SIZE_CHARTS.get(str(garment.brand or "").lower())
        size = (garment.size or {}).get("label")
        ranges = chart.get(str(size)) if chart and size else None
        measures = self.settings(garment.owner).get("measurements") or {}
        if not ranges or not measures:
            return None
        scores = []
        for key, (low, high) in ranges.items():
            value = measures.get(key)
            if value is None:
                continue
            off = max(0.0, low - float(value), float(value) - high)
            scores.append(max(0.0, 100 - 10 * off))
        return round(sum(scores) / len(scores), 1) if scores else None

    def score(self, garment: Garment, now: datetime | None = None) -> tuple[int, float]:
        """(score 0..100, confidence 0..1)."""
        now = now or dt_util.utcnow()
        tight = self._latest(garment, "tightness")
        length = self._latest(garment, "length")
        look = self._latest(garment, "look")
        if tight is None and length is None and look is None:
            start = self.chart_score(garment)
            if start is not None:
                return round(start), 0.4
            # v0.3.2: earlier try-ons of this brand and size ("M was too small").
            prior = self.hub.tryons.tightness_prior(garment)
            if prior is not None:
                t_score = _component(prior)
                return round(WEIGHTS[0] * t_score + (1 - WEIGHTS[0]) * UNRATED), 0.3
            return round(UNRATED), 0.2
        drift = self.drift_pct(garment, now)
        if tight is not None and drift is not None:
            # Gaining makes things tighter (more negative), losing looser.
            tight = max(-2.0, min(2.0, float(tight) - drift / 3))
        parts = (
            _component(float(tight)) if tight is not None else UNRATED,
            _component(float(length)) if length is not None else UNRATED,
            (float(look) - 1) * 25 if look is not None else UNRATED,
        )
        value = sum(w * p for w, p in zip(WEIGHTS, parts, strict=True))
        rated = sum(x is not None for x in (tight, length, look))
        confidence = 0.9 if rated == 3 else 0.3 + 0.2 * rated
        last = _parse(self._latest(garment, "at"))
        if last is not None and now - last >= STALE_AFTER:
            confidence *= 0.4
        if drift is not None and abs(drift) >= WEIGHT_DRIFT_PCT:
            confidence *= 0.4
        return round(value), round(confidence, 2)

    def view(self, garment: Garment, now: datetime) -> dict[str, Any]:
        """Fit fields for the garment view (the score only when shown)."""
        settings = self.settings(garment.owner)
        state = garment.fit_state or {}
        out: dict[str, Any] = {
            "fit_question": state.get("pending"),
            "fit_hints": list(state.get("hints") or []),
            "retire_suggested": bool(state.get("retire_suggested")),
            "length_label": length_label(garment),
        }
        if settings.get("show_fit_scores"):
            score, confidence = self.score(garment, now)
            out["fit"] = {"score": score, "confidence": confidence}
        return out

    # --- asking ------------------------------------------------------------------

    def _reason(self, garment: Garment, now: datetime) -> str | None:
        """Why to ask now: ``first_wear``, ``still_fits``, ``drift``, ``stale``."""
        settings = self.settings(garment.owner)
        if settings.get("child"):
            last = (
                _parse((garment.fit_state or {}).get("still_fits_at"))
                or garment.created
            )
            return "still_fits" if now - last >= CHILD_CHECK else None
        if not garment.fit_feedback:
            from .hub import wear_entries  # noqa: PLC0415 - avoid import cycle

            return "first_wear" if len(wear_entries(garment)) >= 1 else None
        drift = self.drift_pct(garment, now)
        if drift is not None and abs(drift) >= WEIGHT_DRIFT_PCT:
            return "drift"
        latest = _parse(self._latest(garment, "at"))
        if latest is not None and now - latest >= STALE_AFTER:
            return "stale"
        return None

    def can_ask(self, owner: str | None, now: datetime) -> bool:
        """Opted in, not paused, at most 1 a day and 3 a week."""
        settings = self.settings(owner)
        if not owner or not settings.get("fit_enabled"):
            return False
        paused = _parse(settings.get("fit_paused_until"))
        if paused is not None and now < paused:
            return False
        asks = [t for t in (_parse(a) for a in settings.get("fit_asks") or []) if t]
        today = dt_util.as_local(now).date()
        if any(dt_util.as_local(t).date() == today for t in asks):
            return False
        return sum(1 for t in asks if now - t < timedelta(days=7)) < MAX_PER_WEEK

    def maybe_ask(self, garment: Garment, now: datetime) -> dict[str, Any] | None:
        """Ask about the fit when it's tapped out, if a trigger and limits allow."""
        if (garment.fit_state or {}).get("pending") or not garment.owner:
            return None
        if not self.can_ask(garment.owner, now):
            return None
        reason = self._reason(garment, now)
        if reason is None:
            return None
        kind = "still_fits" if reason == "still_fits" else "tightness"
        question = {
            "asked_at": now.isoformat(),
            "kind": kind,
            "reason": reason,
            "stage": kind,
            "text": self.text(garment, kind),
            "length_label": length_label(garment),
        }
        garment.fit_state = {**(garment.fit_state or {}), "pending": question}
        settings = self.settings(garment.owner)
        asks = [
            a
            for a in settings.get("fit_asks") or []
            if (t := _parse(a)) and now - t < timedelta(days=8)
        ]
        self._save_settings(garment.owner, fit_asks=[*asks, now.isoformat()])
        self.hub.catalog.schedule_save()
        self.hub.notify_changed()
        self.hub.entry.async_create_background_task(
            self.hub.hass,
            self._async_notify(garment, kind),
            f"laundry_hub fit {garment.id}",
        )
        return question

    @staticmethod
    def text(garment: Garment, kind: str) -> str:
        """Neutral wording: never weight, never a direction."""
        if kind == "still_fits":
            return f"Does the {garment.name} still fit?"
        return f"How's the fit on the {garment.name} lately?"

    async def _async_notify(self, garment: Garment, kind: str) -> None:
        target = self.settings(garment.owner).get("notify")
        if not target:
            return
        if kind == "still_fits":
            choices = [("yes", "Yes"), ("no", "No"), ("skip", "Skip")]
        else:
            labels = ("Tight", "Snug", "Just right", "Loose", "Baggy")
            choices = [(str(v), labels[v + 2]) for v in range(-2, 3)]
            choices += [("skip", "Skip"), ("pause", "Pause 30 days")]
        actions = [
            {"action": f"{ACTION_PREFIX}|{garment.id}|{value}", "title": title}
            for value, title in choices
        ]
        await self.hub.async_notify(
            str(target),
            "Laundry Hub",
            self.text(garment, kind),
            actions=actions,
            url=f"/{PANEL_URL}?tab=home",  # the full card (Android shows 3 buttons)
        )

    # --- answers -----------------------------------------------------------------

    def answer(
        self,
        garment: Garment,
        *,
        tightness: int | None = None,
        length: int | None = None,
        look: int | None = None,
        still_fits: bool | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Record an answer; returns hints (shrinkage, retire)."""
        now = now or dt_util.utcnow()
        state = dict(garment.fit_state or {})
        entry: dict[str, Any] = {"id": ulid_now(), "at": now.isoformat()}
        for key, value, low, high in (
            ("tightness", tightness, -2, 2),
            ("length", length, -2, 2),
            ("look", look, 1, 5),
        ):
            if value is not None:
                entry[key] = max(low, min(high, int(value)))
        if still_fits is not None:
            entry["still_fits"] = bool(still_fits)
            state["still_fits_at"] = now.isoformat()
        weight = self.weight_avg(garment.owner, now)
        if weight is not None:
            entry["weight_avg"] = weight
        previous_length = self._latest(garment, "length")
        garment.fit_feedback = [*garment.fit_feedback, entry][-100:]
        pending = state.get("pending")
        if (
            pending
            and pending.get("stage") == "tightness"
            and tightness is not None
            and (length is None or look is None)
        ):
            # The follow-up card asks length and look & feel (optional).
            state["pending"] = {**pending, "stage": "details"}
        else:
            state.pop("pending", None)
        hints = set(state.get("hints") or [])
        if (
            entry.get("length") is not None
            and entry["length"] <= -1
            and garment.wash_count <= SHRINK_WASHES
            and (previous_length is None or previous_length > entry["length"])
            and garment.wash_count >= 1
        ):
            hints.add("shrinkage")
        state["hints"] = sorted(hints)
        if self._two_extremes(garment):
            state["retire_suggested"] = True
        garment.fit_state = state
        score, _confidence = self.score(garment, now)
        garment.fit_score = float(score)
        self.hub.catalog.schedule_save()
        self.hub.notify_changed()
        return {
            "hints": state["hints"],
            "retire_suggested": bool(state.get("retire_suggested")),
            "follow_up": (state.get("pending") or {}).get("stage") == "details",
        }

    @staticmethod
    def _extreme(entry: dict[str, Any]) -> bool:
        return (
            abs(int(entry.get("tightness") or 0)) == 2
            or abs(int(entry.get("length") or 0)) == 2
            or entry.get("look") == 1
            or entry.get("still_fits") is False
        )

    def _two_extremes(self, garment: Garment) -> bool:
        rated = [
            f
            for f in garment.fit_feedback
            if isinstance(f, dict)
            and any(k in f for k in ("tightness", "length", "look", "still_fits"))
        ]
        return len(rated) >= 2 and all(self._extreme(f) for f in rated[-2:])

    def skip(self, garment: Garment) -> None:
        """Skip this question."""
        state = dict(garment.fit_state or {})
        state.pop("pending", None)
        garment.fit_state = state
        self.hub.catalog.schedule_save()
        self.hub.notify_changed()

    def pause(self, owner: str, now: datetime | None = None) -> str:
        """Pause fit questions for 30 days."""
        until = ((now or dt_util.utcnow()) + PAUSE).isoformat()
        self._save_settings(owner, fit_paused_until=until)
        for garment in self.hub.catalog.garments.values():
            if garment.owner == owner and (garment.fit_state or {}).get("pending"):
                self.skip(garment)
        self.hub.notify_changed()
        return until

    def dismiss_retire(self, garment: Garment) -> None:
        """Keep it, on the retire card."""
        state = dict(garment.fit_state or {})
        state["retire_suggested"] = False
        garment.fit_state = state
        self.hub.catalog.schedule_save()
        self.hub.notify_changed()

    def handle_action(self, action: str) -> bool:
        """A notification button: ``LH_FIT|<garment id>|<value>``."""
        parts = action.split("|")
        if len(parts) != 3 or parts[0] != ACTION_PREFIX:
            return False
        garment = self.hub.catalog.garments.get(parts[1])
        if garment is None:
            return True
        value = parts[2]
        if value == "skip":
            self.skip(garment)
        elif value == "pause" and garment.owner:
            self.pause(garment.owner)
        elif value in ("yes", "no"):
            self.answer(garment, still_fits=value == "yes")
        else:
            try:
                self.answer(garment, tightness=int(value))
            except ValueError:
                _LOGGER.debug("Ignored an unknown fit action")
        return True

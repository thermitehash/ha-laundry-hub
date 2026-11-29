"""Day types for suggestions (v0.3.1): work, off, uniform, away.

Each person has a ``schedule`` in their owner settings:

* ``source``: ``schedule`` (a weekly plan, or a rotation such as 24 on / 48 off),
  ``calendar`` (an HA calendar: event titles decide the day) or ``inferred``
  (from what they wore on the same weekday over the last 8 weeks).
* ``overrides``: ``{"2026-12-03": "away"}`` beats everything.

``shift_start`` (local "HH:MM") is when work starts on a work/uniform day; the
"before the shift" push goes out an hour earlier. A calendar event's own start
time is used when there is one.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
import logging
import re
from typing import TYPE_CHECKING, Any

from homeassistant.util import dt as dt_util

if TYPE_CHECKING:
    from .hub import LaundryHub

_LOGGER = logging.getLogger(__name__)

DAY_TYPES = ("work", "off", "uniform", "away")
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
SOURCES = ("schedule", "calendar", "inferred")
DELIVERY = ("off", "morning", "before_shift")
CALENDAR_REFRESH = timedelta(hours=1)
CALENDAR_DAYS = 14
INFER_WEEKS = 8
# Calendar event titles (whole words, any case). Away wins over work.
AWAY_WORDS = ("dmat", "deploy", "deployed", "deployment", "travel", "trip",
              "vacation", "holiday", "away", "pto", "leave")  # fmt: skip
WORK_WORDS = ("shift", "work", "duty", "on call", "on-call", "24")

DEFAULT_SCHEDULE: dict[str, Any] = {
    "source": "schedule",
    "calendar": None,
    "week": {
        "mon": "work",
        "tue": "work",
        "wed": "work",
        "thu": "work",
        "fri": "work",
        "sat": "off",
        "sun": "off",
    },
    "rotation": None,  # {"anchor": "2026-11-29", "pattern": ["uniform", "off", "off"]}
    "shift_start": "07:00",
    "shift_hours": 12,  # v0.3.5: how long a work/uniform day keeps you out
    "uniform": False,  # work days are uniform days (calendar/inferred work → uniform)
    "deliver": "off",
    "morning": "07:00",
    "evening": "21:00",  # v0.3.6: when a day off's "out" window ends
    "overrides": {},
}


def _words(words: tuple[str, ...]) -> re.Pattern[str]:
    return re.compile(
        r"(?<![\w])(" + "|".join(re.escape(w) for w in words) + r")(?![\w])", re.I
    )


_AWAY = _words(AWAY_WORDS)
_WORK = _words(WORK_WORDS)


def classify_event(summary: str, *, uniform: bool) -> str | None:
    """A calendar event title → day type (None: doesn't decide the day)."""
    if _AWAY.search(summary or ""):
        return "away"
    if _WORK.search(summary or ""):
        return "uniform" if uniform else "work"
    return None


def parse_hhmm(value: Any, default: str = "07:00") -> time:
    """Parse "07:30" into time(7, 30); anything invalid gives the default."""
    for text in (str(value or ""), default):
        hour, _, minute = text.partition(":")
        try:
            return time(int(hour), int(minute or 0))
        except ValueError:
            continue
    return time(7, 0)


class Schedules:
    """Day types per person."""

    def __init__(self, hub: LaundryHub) -> None:
        """Initialize."""
        self.hub = hub
        self._events: dict[str, list[dict[str, Any]]] = {}
        self._fetched: dict[str, datetime] = {}

    def config(self, owner: str | None) -> dict[str, Any]:
        """The person's schedule with defaults filled in."""
        stored = (
            self.hub.catalog.owner_settings(owner).get("schedule") if owner else None
        )
        out = {**DEFAULT_SCHEDULE, **(stored if isinstance(stored, dict) else {})}
        out["week"] = {**DEFAULT_SCHEDULE["week"], **(out.get("week") or {})}
        out["overrides"] = dict(out.get("overrides") or {})
        return out

    # --- calendars -------------------------------------------------------------

    async def async_refresh(self, now: datetime, *, force: bool = False) -> None:
        """Fetch calendar events for people whose source is a calendar (hourly)."""
        for owner in list(self.hub.catalog.owners):
            cfg = self.config(owner)
            entity = cfg.get("calendar")
            if cfg["source"] != "calendar" or not entity:
                continue
            last = self._fetched.get(owner)
            if not force and last is not None and now - last < CALENDAR_REFRESH:
                continue
            self._fetched[owner] = now
            start = dt_util.start_of_local_day(dt_util.as_local(now))
            try:
                response = await self.hub.hass.services.async_call(
                    "calendar",
                    "get_events",
                    {
                        "entity_id": entity,
                        "start_date_time": start.isoformat(),
                        "end_date_time": (
                            start + timedelta(days=CALENDAR_DAYS)
                        ).isoformat(),
                    },
                    blocking=True,
                    return_response=True,
                )
            except Exception as err:
                _LOGGER.debug("Calendar %s unavailable: %s", entity, err)
                continue
            found: Any = (
                (response or {}).get(entity) if isinstance(response, dict) else None
            )
            events = found.get("events") if isinstance(found, dict) else None
            self._events[owner] = [
                e
                for e in (events if isinstance(events, list) else [])
                if isinstance(e, dict)
            ]

    def set_events(self, owner: str, events: list[dict[str, Any]]) -> None:
        """Replace the cached events (tests, and a manual refresh)."""
        self._events[owner] = events

    def _calendar_day(
        self, owner: str, day: date, cfg: dict[str, Any]
    ) -> tuple[str, datetime | None, datetime | None]:
        """(day type, event start, event end) from the calendar.

        A timed work event belongs to the day it starts (overnight and 24 h
        shifts included). Its tail only makes the next day a work day if it
        runs past noon. An all-day event covers each of its dates. Away wins.
        """
        found: str | None = None
        shift: tuple[datetime, datetime] | None = None
        for event in self._events.get(owner, []):
            begin = _event_time(event.get("start"), start=True)
            end = _event_time(event.get("end"), start=False)
            if begin is None or end is None:
                continue
            day_start = datetime.combine(day, time(0), tzinfo=begin.tzinfo)
            if not (begin < day_start + timedelta(days=1) and end > day_start):
                continue
            kind = classify_event(
                str(event.get("summary") or ""), uniform=cfg["uniform"]
            )
            if kind == "away":
                return "away", None, None
            if kind is None:
                continue
            timed = "T" in str(event.get("start"))
            if timed and begin < day_start and end <= day_start + timedelta(hours=12):
                continue  # just the tail of yesterday's shift
            found = kind
            if timed and (shift is None or begin < shift[0]):
                shift = (begin, end)
        if shift is None:
            return (found or "off"), None, None
        return (found or "off"), shift[0], shift[1]

    # --- inference ---------------------------------------------------------------

    def _inferred(self, owner: str, day: date) -> str:
        """The day type this person usually has on this weekday (by what they wore)."""
        votes: dict[str, int] = {}
        for week in range(1, INFER_WEEKS + 1):
            past = day - timedelta(days=7 * week)
            worn = [
                g
                for g in self.hub.catalog.garments.values()
                if g.owner == owner and _worn_on(g, past)
            ]
            if not worn:
                continue
            if any(g.uniform for g in worn):
                kind = "uniform"
            elif any(g.wear_for == "work" for g in worn):
                kind = "work"
            else:
                kind = "off"
            votes[kind] = votes.get(kind, 0) + 1
        if not votes:
            return "off"
        return max(votes, key=lambda k: (votes[k], k != "off"))

    # --- the answer -----------------------------------------------------------------

    def day_type(self, owner: str | None, day: date) -> dict[str, Any]:
        """``{type, source, shift_start}`` for one person and local date."""
        if owner is None:
            return {
                "type": "off",
                "source": "default",
                "shift_start": None,
                "shift_end": None,
                "shift_from": None,
            }
        cfg = self.config(owner)
        shift = parse_hhmm(cfg.get("shift_start"))
        tz = dt_util.get_default_time_zone()
        default_start = datetime.combine(day, shift, tzinfo=tz)
        override = cfg["overrides"].get(day.isoformat())
        event_end: datetime | None = None
        if override in DAY_TYPES:
            kind, source, start = override, "override", default_start
        elif cfg["source"] == "calendar" and cfg.get("calendar"):
            kind, event_start, event_end = self._calendar_day(owner, day, cfg)
            source = "calendar"
            start = event_start or default_start
        elif cfg["source"] == "inferred":
            kind, source, start = self._inferred(owner, day), "inferred", default_start
            if kind == "work" and cfg["uniform"]:
                kind = "uniform"
        else:
            kind, source, start = _planned(cfg, day), "schedule", default_start
        working = kind in ("work", "uniform")
        hours = cfg.get("shift_hours") or DEFAULT_SCHEDULE["shift_hours"]
        try:
            span = timedelta(hours=max(1, min(48, float(hours))))
        except (TypeError, ValueError):
            span = timedelta(hours=12)
        end = event_end if event_end is not None else start + span
        return {
            "type": kind,
            "source": source,
            "shift_start": start.isoformat() if working else None,
            "shift_end": end.isoformat() if working else None,
            # v0.3.6: the calendar event's own times, or the shift length fallback.
            "shift_from": (
                ("calendar" if event_end is not None else "shift_length")
                if working
                else None
            ),
        }


def _planned(cfg: dict[str, Any], day: date) -> str:
    rotation = cfg.get("rotation")
    if isinstance(rotation, dict) and rotation.get("pattern"):
        pattern = [p for p in rotation["pattern"] if p in DAY_TYPES]
        try:
            anchor = date.fromisoformat(str(rotation.get("anchor")))
        except ValueError:
            anchor = None
        if pattern and anchor is not None:
            return str(pattern[(day - anchor).days % len(pattern)])
    value = str(cfg["week"].get(WEEKDAYS[day.weekday()], "off"))
    return value if value in DAY_TYPES else "off"


def _event_time(value: Any, *, start: bool) -> datetime | None:
    """A calendar event's start/end as an aware datetime (all-day = local midnight)."""
    if not value:
        return None
    text = str(value)
    if "T" in text:
        parsed = dt_util.parse_datetime(text)
        return dt_util.as_local(parsed) if parsed else None
    try:
        day = date.fromisoformat(text)
    except ValueError:
        return None
    del start  # all-day ends are exclusive in HA: midnight either way
    return datetime.combine(day, time(0), tzinfo=dt_util.get_default_time_zone())


def _worn_on(garment: Any, day: date) -> bool:
    for entry in garment.wear_log:
        if not isinstance(entry, dict) or not entry.get("at"):
            continue
        when = dt_util.parse_datetime(str(entry["at"]))
        if when is not None and dt_util.as_local(when).date() == day:
            return True
    return False

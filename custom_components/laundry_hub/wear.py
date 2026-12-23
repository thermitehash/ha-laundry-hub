"""Wear tracking (v0.3.0): outings, station wears, the bedside pile.

An *outing* is a garment's time out of the closet: it starts with a closet
"out" tap (a tap at the closet it's already put away in), a pile tap, a
phone "wearing"/"out" action or an untapped grab. One outing records at most
one wear (plus up to ``PILE_WEARS_MAX`` re-wears from the pile, one a day):

* back in the closet within ``WEAR_AFTER`` → tried on / packed: no wear;
* into a hamper or wash bin (a laundry tap) → a wear, dated when it left;
* still out after ``WEAR_AFTER`` → a wear (the periodic check);
* a laundry tap of a garment still "in the closet" → an untapped grab: a wear.

"Wore it" during an outing marks that outing's wear, so the station never
adds a second one. Wear-log entries are ``{id, at, source, station?}``.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.util import dt as dt_util
from homeassistant.util.ulid import ulid_now

from .closets import is_closet
from .const import (
    CLOSET_STATIONS,
    CONF_STATION_ROLES,
    EVENT_PILE,
    EVENT_WEARING,
    ROLE_CLOSET,
    ROLE_PILE,
    STATE_IN_WASH,
    STATE_PUT_AWAY,
    STATE_WEARING,
    STATION_LAUNDRY,
)

if TYPE_CHECKING:
    from .hub import LaundryHub
    from .models import Garment

_LOGGER = logging.getLogger(__name__)

WEAR_AFTER = timedelta(hours=4)  # out this long without a closet return = worn
OUT_DEBOUNCE = timedelta(seconds=60)  # a second tap right after putting away
PILE_WEARS_MAX = 3  # wears per out period from the pile
MAX_WEAR_LOG = 1000


def _iso(when: datetime) -> str:
    return when.isoformat()


def _parse(value: Any) -> datetime | None:
    return dt_util.parse_datetime(str(value)) if value else None


class WearTracker:
    """Outings and wears for one hub."""

    def __init__(self, hub: LaundryHub) -> None:
        """Initialize."""
        self.hub = hub

    # --- roles -----------------------------------------------------------

    def role(self, station: str) -> str:
        """``closet`` or ``pile`` for a closet station (laundry is laundry)."""
        roles = self.hub.options.get(CONF_STATION_ROLES) or {}
        value = roles.get(station, ROLE_CLOSET)
        return (
            ROLE_PILE
            if value == ROLE_PILE and station in CLOSET_STATIONS
            else ROLE_CLOSET
        )

    # --- the log -----------------------------------------------------------

    def add_entry(
        self,
        garment: Garment,
        *,
        source: str,
        station: str | None = None,
        at: datetime | None = None,
    ) -> dict[str, Any]:
        """Append one wear-log entry (no outing bookkeeping)."""
        when = at or dt_util.utcnow()
        entry: dict[str, Any] = {"id": ulid_now(), "at": _iso(when), "source": source}
        if station:
            entry["station"] = station
        garment.wear_log = [*garment.wear_log, entry][-MAX_WEAR_LOG:]
        self.hub.suggest.on_wear(garment)
        self.hub.catalog.schedule_save()
        return entry

    def outing_wear(
        self, garment: Garment, *, station: str | None, at: datetime | None = None
    ) -> dict[str, Any] | None:
        """The current outing's wear, logged now if it wasn't (never twice)."""
        outing = garment.outing
        if outing is None:
            return None
        if outing.get("wear_id"):
            return None
        when = at or _parse(outing.get("since")) or dt_util.utcnow()
        entry = self.add_entry(
            garment, source="station", station=station or outing.get("from"), at=when
        )
        outing["wear_id"] = entry["id"]
        return entry

    def worn_since(self, garment: Garment, since: datetime | None) -> bool:
        """A wear was logged at or after ``since`` (e.g. a manual "Wore it")."""
        if since is None:
            return False
        for entry in garment.wear_log:
            when = _parse(entry.get("at")) if isinstance(entry, dict) else None
            if when is not None and when >= since:
                return True
        return False

    # --- outings -------------------------------------------------------------

    def start_outing(
        self,
        garment: Garment,
        now: datetime,
        *,
        source: str | None,
        pile_station: str | None = None,
    ) -> None:
        """Take the garment out (state wearing)."""
        garment.outing = {
            "since": _iso(now),
            "from": source,
            "wear_id": None,
            "pile": pile_station is not None,
            "pile_wears": 0,
            "pile_days": [],
        }
        garment.state = STATE_WEARING
        garment.location = pile_station
        garment.out_since = now

    def end_outing(self, garment: Garment) -> None:
        """Back in the laundry cycle or the closet: the outing is over."""
        garment.outing = None
        garment.out_since = None

    def on_tap(
        self,
        garment: Garment,
        station: str,
        now: datetime,
        origin: str | None,
    ) -> str | None:
        """Wear bookkeeping for a station tap of a known garment.

        Returns an event type when the tap was fully handled here (an "out"
        tap or a pile tap); otherwise None, and the normal state machine runs
        after any wear has been logged.
        """
        if self.role(station) == ROLE_PILE:
            return self._pile_tap(garment, station, now)
        if is_closet(station):
            if (
                garment.state == STATE_PUT_AWAY
                and garment.location == station
                and not self._just_put_away(garment, station, now)
            ):
                self.start_outing(garment, now, source=station)
                return EVENT_WEARING
            if garment.state == STATE_WEARING:
                since = _parse((garment.outing or {}).get("since"))
                if since is not None and now - since >= WEAR_AFTER:
                    self.outing_wear(garment, station=None)  # the check missed it
            return None
        if station == STATION_LAUNDRY:
            if garment.state == STATE_WEARING:
                self.outing_wear(garment, station=None)
            elif garment.state == STATE_PUT_AWAY and not self.worn_since(
                garment, garment.state_updated
            ):
                # Taken from the closet without a tap: it was worn.
                self.add_entry(garment, source="station", station=station, at=now)
        return None

    def _just_put_away(self, garment: Garment, station: str, now: datetime) -> bool:
        """A second tap moments after putting it away is a repeat, not "out"."""
        last = garment.recent_taps[-1] if garment.recent_taps else None
        if (
            not last
            or last.get("event") != "put_away"
            or last.get("station") != station
        ):
            return False
        when = _parse(last.get("time"))
        return when is not None and now - when < OUT_DEBOUNCE

    def _pile_tap(self, garment: Garment, station: str, now: datetime) -> str:
        """Bedside pile: "out, could wear again"; a re-wear is one a day, max 3."""
        if garment.state == STATE_WEARING and garment.location == station:
            outing = garment.outing or {}
            today = now.date().isoformat()
            days: list[str] = outing.setdefault("pile_days", [])
            if (
                today not in days
                and int(outing.get("pile_wears") or 0) < PILE_WEARS_MAX
            ):
                self.add_entry(garment, source="station", station=station, at=now)
                outing["pile_wears"] = int(outing.get("pile_wears") or 0) + 1
                days.append(today)
            garment.out_since = now
            return EVENT_PILE
        if garment.state == STATE_WEARING and garment.outing is not None:
            entry = self.outing_wear(garment, station=None)
            outing = garment.outing
            since = _parse(outing.get("since")) or now
            if entry is not None or outing.get("wear_id"):
                outing["pile_wears"] = max(1, int(outing.get("pile_wears") or 0))
                day = since.date().isoformat()
                if day not in outing.setdefault("pile_days", []):
                    outing["pile_days"].append(day)
            outing["pile"] = True
            garment.location = station
            return EVENT_PILE
        worn = garment.state == STATE_PUT_AWAY
        self.start_outing(garment, now, source=station, pile_station=station)
        if worn:  # straight from the closet to the pile: it was worn
            entry = self.add_entry(garment, source="station", station=station, at=now)
            garment.outing["wear_id"] = entry["id"]  # type: ignore[index]
            garment.outing["pile_wears"] = 1  # type: ignore[index]
            garment.outing["pile_days"] = [now.date().isoformat()]  # type: ignore[index]
        return EVENT_PILE

    def check_outings(self, now: datetime) -> int:
        """Log the wear of anything out for ``WEAR_AFTER`` (periodic)."""
        logged = 0
        for garment in self.hub.catalog.garments.values():
            if garment.state != STATE_WEARING or garment.outing is None:
                continue
            since = _parse(garment.outing.get("since"))
            if (
                since is not None
                and now - since >= WEAR_AFTER
                and self.outing_wear(garment, station=None)
            ):
                logged += 1
        if logged:
            self.hub.catalog.schedule_save()
            self.hub.notify_changed()
        return logged

    def after_state_change(
        self, garment: Garment, new_state: str, changed: bool
    ) -> None:
        """After the state machine moved the garment: end outings, count washes."""
        if new_state != STATE_WEARING:
            self.end_outing(garment)
        if new_state == STATE_IN_WASH and changed:
            garment.wash_count += 1

    # --- phone and manual ------------------------------------------------------

    def phone_out(self, garment: Garment, now: datetime, *, pile: bool) -> None:
        """Phone "wearing" (taken out) or "out" (out, could wear again)."""
        if garment.state == STATE_WEARING and garment.outing is not None:
            if pile:
                self.outing_wear(garment, station=None)
                garment.outing["pile"] = True
            return
        worn = garment.state == STATE_PUT_AWAY and pile
        self.start_outing(garment, now, source="phone")
        if pile:
            garment.outing["pile"] = True  # type: ignore[index]
        if worn:
            self.outing_wear(garment, station=None, at=now)

    def summary(self, owner: str | None) -> dict[str, Any]:
        """Out items for one owner, not what they have on (the pile reminder)."""
        now = dt_util.utcnow()
        out = [
            g
            for g in self.hub.catalog.garments.values()
            if g.state == STATE_WEARING
            and (owner is None or g.owner == owner)
            and not self.hub.wearing.is_worn(g, now)
        ]
        out.sort(key=lambda g: g.out_since or now)
        oldest = out[0].out_since if out and out[0].out_since else None
        return {
            "count": len(out),
            "oldest_days": (now - oldest).days if oldest else 0,
            "garments": out,
        }

"""What a person is wearing today (v0.3.28).

A person picks the garments they have on, suggested or not. Until local
midnight the outfit card and Home show those instead of the suggestions. The
pick is stored apart from the suggestions, so making new ones never clears it.

Picking also keeps the laundry flow true: a garment that wasn't out goes out
(state wearing, the Standby pile), so the usual outing rules log its wear
after ``WEAR_AFTER``. Taking it off the list again before that puts it back
where it was. A garment that moves on during the day (a bin, a closet, the
pile) is no longer worn and leaves the list by itself.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from homeassistant.util import dt as dt_util

from .closets import is_closet
from .const import EVENT_PILE, EVENT_WEARING, STATE_WEARING
from .suggest import slot_of

if TYPE_CHECKING:
    from .hub import LaundryHub
    from .models import Garment

KEY = "wearing_today"  # in the owner's settings
MAX_WORN = 20
# Main pieces first, so a small card shows what matters.
_ORDER = {"one": 0, "top": 1, "bottom": 2, "outer": 3, "shoes": 4}


class WearingToday:
    """Today's picks for one hub."""

    def __init__(self, hub: LaundryHub) -> None:
        """Initialize."""
        self.hub = hub

    def _record(self, owner: str, now: datetime) -> dict[str, Any] | None:
        """The stored pick, only while it is still the day it was made."""
        record = (self.hub.catalog.owners.get(owner) or {}).get(KEY)
        if (
            not isinstance(record, dict)
            or record.get("date") != dt_util.as_local(now).date().isoformat()
        ):
            return None
        return record

    def _still_on(self, garment: Garment, owner: str, since: datetime) -> bool:
        if (
            garment.owner != owner
            or garment.lifecycle != "active"
            or garment.state != STATE_WEARING
        ):
            return False
        # Put on the pile after the pick: taken off.
        for tap in garment.recent_taps:
            when = dt_util.parse_datetime(str(tap.get("time") or ""))
            if tap.get("event") == EVENT_PILE and when is not None and when > since:
                return False
        return True

    def view(self, owner: str, now: datetime | None = None) -> dict[str, Any] | None:
        """``{garment_ids, set_at}`` for today, or None (show suggestions)."""
        record = self._record(owner, now or dt_util.utcnow())
        if record is None:
            return None
        since = dt_util.parse_datetime(str(record.get("set_at") or ""))
        if since is None:
            return None
        worn = [
            g
            for gid in record.get("garment_ids") or []
            if (g := self.hub.catalog.garments.get(gid)) is not None
            and self._still_on(g, owner, since)
        ]
        if not worn:
            return None
        worn.sort(key=lambda g: _ORDER.get(slot_of(g) or "", 5))
        return {"garment_ids": [g.id for g in worn], "set_at": record["set_at"]}

    def set(self, owner: str, garment_ids: list[str]) -> dict[str, Any] | None:
        """Replace today's pick; an empty list goes back to suggestions."""
        from .hub import validation_error  # noqa: PLC0415 - avoid an import cycle

        picked: dict[str, Garment] = {}
        for gid in garment_ids:
            garment = self.hub.resolve_garment(gid)
            if garment.owner != owner or garment.lifecycle != "active":
                raise validation_error(
                    "not_wearable",
                    f"{garment.name} isn't one of this person's active garments",
                    name=garment.name,
                )
            picked[garment.id] = garment
        now = dt_util.utcnow()
        moved: dict[str, Any] = dict(
            (self._record(owner, now) or {}).get("moved") or {}
        )
        for gid in [g for g in moved if g not in picked]:
            self._put_back(gid, moved.pop(gid))
        for gid, garment in picked.items():
            if garment.state != STATE_WEARING:
                moved[gid] = self._take_out(garment, now)
        self.hub.catalog.set_owner_settings(
            owner,
            **{
                KEY: {
                    "date": dt_util.as_local(now).date().isoformat(),
                    "set_at": now.isoformat(),
                    "garment_ids": list(picked),
                    "moved": moved,
                }
                if picked
                else None
            },
        )
        self.hub.notify_changed()
        return self.view(owner, now)

    def forget(self, owner: str) -> None:
        """A newer choice replaced the pick; the garments stay out."""
        if (self.hub.catalog.owners.get(owner) or {}).get(KEY):
            self.hub.catalog.set_owner_settings(owner, **{KEY: None})

    # --- the laundry flow --------------------------------------------------------

    def _take_out(self, garment: Garment, now: datetime) -> dict[str, Any]:
        before = {
            "state": garment.state,
            "location": garment.location,
            "source": garment.state_source,
            "updated": garment.state_updated.isoformat()
            if garment.state_updated
            else None,
            "out_since": garment.out_since.isoformat() if garment.out_since else None,
            "since": now.isoformat(),
        }
        came_from = garment.location if is_closet(garment.location) else None
        self.hub.wear.start_outing(garment, now, source=came_from)
        garment.state_source = "manual"
        garment.state_updated = now
        self.hub.catalog.record_garment_tap(
            garment,
            {"time": now.isoformat(), "station": "manual", "event": EVENT_WEARING,
             "mode": "manual", "repeat": False},
        )  # fmt: skip
        return before

    def _put_back(self, garment_id: str, before: dict[str, Any]) -> None:
        """Undo ``_take_out``, unless it was worn or moved since."""
        garment = self.hub.catalog.garments.get(garment_id)
        if garment is None or garment.state != STATE_WEARING:
            return
        outing = garment.outing or {}
        if (
            outing.get("since") != before.get("since")
            or outing.get("wear_id")
            or outing.get("pile")
        ):
            return
        self.hub.wear.end_outing(garment)
        garment.state = before["state"]
        garment.location = before["location"]
        garment.state_source = before["source"]
        garment.state_updated = dt_util.parse_datetime(str(before["updated"] or ""))
        garment.out_since = dt_util.parse_datetime(str(before["out_since"] or ""))
        garment.recent_taps = [
            t for t in garment.recent_taps if t.get("time") != before["since"]
        ]

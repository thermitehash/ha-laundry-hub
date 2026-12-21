"""v0.3.19: closets you can add, rename and delete.

Before v0.3.19 a closet was one of two fixed tap stations (``closet_1``,
``closet_2``). Closets now live in the catalog as ``[{id, name, order}]``.
The two seeded closets keep the station ids, so stored garment locations,
tap stations and phone actions keep working unchanged. New closets get an id
``closet_<ulid>``: every closet id starts with ``closet_``, which is how stored
data is validated without knowing the list (see ``is_closet``).

A tap at a closet station puts the garment away in the closet with that id;
when that closet was deleted, in the first closet (``for_station``).

Deleting a closet first moves what is put away in it (tagged or not) to
another closet or to "not put away", and points every other reference
(garments out from it, phone defaults) at the destination.

v0.3.20 (closet_people): a closet can be assigned to people (``people``:
person entity ids). It is their default closet: "Back to closet" from the
standby pile puts their clothes there when the garment didn't come out of a
known closet, and it is listed first for them. A person has at most one
default closet.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.util import dt as dt_util
from homeassistant.util.ulid import ulid_now

from .const import (
    CLOSET_STATIONS,
    STATE_PUT_AWAY,
    STATE_WEARING,
    STATION_LAUNDRY,
)

if TYPE_CHECKING:
    from .hub import LaundryHub

CLOSET_PREFIX = "closet_"
NAME_MAX = 40
MAX_CLOSETS = 30
DEFAULT_CLOSETS: tuple[tuple[str, str], ...] = (
    ("closet_1", "Closet 1"),
    ("closet_2", "Closet 2"),
)
# delete(move_to=NOT_PUT_AWAY): clean, but in no closet ("Clean (to put away)").
NOT_PUT_AWAY = ""
PERSON_PREFIX = "person."
MAX_PEOPLE = 50


def clean_people(raw: Any) -> list[str]:
    """Person entity ids, deduplicated, in the order given."""
    out: list[str] = []
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, str) and item.startswith(PERSON_PREFIX) and item not in out:
            out.append(item)
    return out[:MAX_PEOPLE]


def is_closet(value: Any) -> bool:
    """True for a closet id (seeded or added), whether or not it still exists."""
    return (
        isinstance(value, str)
        and value.startswith(CLOSET_PREFIX)
        and value != CLOSET_PREFIX
    )


def default_closets() -> list[dict[str, Any]]:
    """The two closets every install had before v0.3.19."""
    return [
        {"id": cid, "name": name, "order": order}
        for order, (cid, name) in enumerate(DEFAULT_CLOSETS)
    ]


def clean_closets(raw: Any) -> list[dict[str, Any]]:
    """Stored closets, validated; the defaults when missing or empty."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict) or not is_closet(item.get("id")):
            continue
        cid = str(item["id"])
        if cid in seen:
            continue
        seen.add(cid)
        name = " ".join(str(item.get("name") or "").split())[:NAME_MAX] or cid
        try:
            order = int(item.get("order", len(out)))
        except (TypeError, ValueError):
            order = len(out)
        closet = {**item, "id": cid, "name": name, "order": order}
        people = clean_people(item.get("people"))
        if people:
            closet["people"] = people
        else:
            closet.pop("people", None)
        out.append(closet)
    # A person has one default closet: the first (stored order) wins.
    taken: set[str] = set()
    for closet in out:
        if "people" in closet:
            mine = [p for p in closet["people"] if p not in taken]
            taken.update(mine)
            if mine:
                closet["people"] = mine
            else:
                del closet["people"]
    return out or default_closets()


class ClosetError(ValueError):
    """A closet change that can't be made (translation key + placeholders)."""

    def __init__(self, key: str, message: str, **placeholders: Any) -> None:
        """Initialize."""
        super().__init__(message)
        self.key = key
        self.placeholders = placeholders


class Closets:
    """The household's closets (stored in the catalog)."""

    def __init__(self, hub: LaundryHub) -> None:
        """Initialize."""
        self.hub = hub

    # --- reads -----------------------------------------------------------

    @property
    def items(self) -> list[dict[str, Any]]:
        """Closets in display order."""
        return sorted(self.hub.catalog.closets, key=lambda c: (c["order"], c["name"]))

    def ids(self) -> list[str]:
        """Closet ids in display order."""
        return [c["id"] for c in self.items]

    def get(self, closet_id: str) -> dict[str, Any] | None:
        """One closet by id."""
        return next((c for c in self.hub.catalog.closets if c["id"] == closet_id), None)

    def resolve(self, ref: str) -> dict[str, Any]:
        """A closet by id or (case-insensitive) name."""
        closet = self.get(ref)
        if closet is None:
            wanted = " ".join(str(ref).split()).casefold()
            closet = next(
                (c for c in self.items if c["name"].casefold() == wanted), None
            )
        if closet is None:
            raise ClosetError("unknown_closet", f"Unknown closet: {ref}", closet=ref)
        return closet

    def name(self, closet_id: str | None) -> str | None:
        """Display name, or None for an unknown id."""
        closet = self.get(closet_id) if closet_id else None
        return closet["name"] if closet else None

    def default_for(self, owner: str | None) -> str | None:
        """v0.3.20: the closet assigned to this person, if any."""
        if not owner:
            return None
        return next(
            (c["id"] for c in self.items if owner in (c.get("people") or [])), None
        )

    def ids_for(self, owner: str | None) -> list[str]:
        """Closet ids with this person's default closet first."""
        ids = self.ids()
        mine = self.default_for(owner)
        return [mine, *(i for i in ids if i != mine)] if mine else ids

    def for_station(self, station: str) -> str:
        """Where a tap at a closet station (or a stale closet id) puts a garment."""
        if self.get(station) is not None:
            return station
        return self.ids()[0]

    def usage(self, closet_id: str) -> int:
        """Garments put away in it, tagged or not (active or not)."""
        return sum(
            1
            for g in self.hub.catalog.garments.values()
            if g.state == STATE_PUT_AWAY and g.location == closet_id
        )

    def view(self, closet: dict[str, Any]) -> dict[str, Any]:
        """Serializable closet (the ``closets`` list and zone-shaped sync)."""
        cid = closet["id"]
        return {
            "id": cid,
            "type": "closet",
            "name": closet["name"],
            "order": closet["order"],
            "usage": self.usage(cid),
            # Which tap station puts garments here (None: by app or panel only).
            "station": cid if cid in CLOSET_STATIONS else None,
            # v0.3.20: whose default closet this is (person entity ids).
            "people": list(closet.get("people") or []),
            # Zone-shaped for older app builds, which ignore unknown types.
            "color": [128, 128, 128],
            "light_entity": None,
        }

    def views(self) -> list[dict[str, Any]]:
        """Every closet, in order."""
        return [self.view(c) for c in self.items]

    # --- writes ----------------------------------------------------------

    @staticmethod
    def _clean_name(name: Any) -> str:
        text = " ".join(str(name or "").split())
        if not text:
            raise ClosetError("closet_name_required", "Give the closet a name")
        if len(text) > NAME_MAX:
            raise ClosetError(
                "closet_name_too_long",
                f"Closet names are at most {NAME_MAX} characters",
                max=NAME_MAX,
            )
        return text

    def _check_unique(self, name: str, closet_id: str | None = None) -> None:
        for other in self.hub.catalog.closets:
            if other["id"] != closet_id and other["name"].casefold() == name.casefold():
                raise ClosetError(
                    "closet_name_taken",
                    f"There's already a closet called {name}",
                    name=name,
                )

    def create(self, name: Any) -> dict[str, Any]:
        """Add a closet at the end."""
        text = self._clean_name(name)
        self._check_unique(text)
        if len(self.hub.catalog.closets) >= MAX_CLOSETS:
            raise ClosetError(
                "too_many_closets", f"At most {MAX_CLOSETS} closets", max=MAX_CLOSETS
            )
        order = max((c["order"] for c in self.hub.catalog.closets), default=-1) + 1
        closet = {
            "id": f"{CLOSET_PREFIX}{ulid_now().lower()}",
            "name": text,
            "order": order,
        }
        self.hub.catalog.closets.append(closet)
        self._saved()
        return closet

    def rename(self, closet_id: str, name: Any) -> dict[str, Any]:
        """Rename a closet; garments stay where they are."""
        closet = self.resolve(closet_id)
        text = self._clean_name(name)
        self._check_unique(text, closet["id"])
        closet["name"] = text
        self._saved()
        return closet

    def reorder(self, closet_ids: list[str]) -> list[dict[str, Any]]:
        """Put closets in this order (ids not listed keep their place after)."""
        known = {c["id"]: c for c in self.hub.catalog.closets}
        unknown = [cid for cid in closet_ids if cid not in known]
        if unknown:
            raise ClosetError(
                "unknown_closet", f"Unknown closet: {unknown[0]}", closet=unknown[0]
            )
        ordered = [known[cid] for cid in dict.fromkeys(closet_ids)]
        ordered += [c for c in self.items if c["id"] not in closet_ids]
        for order, closet in enumerate(ordered):
            closet["order"] = order
        self._saved()
        return self.items

    def assign(self, closet_id: str, people: Any) -> dict[str, Any]:
        """v0.3.20: make this closet the default for exactly these people.

        Each person listed stops being assigned to any other closet; people
        left out of the list stop being assigned to this one.
        """
        closet = self.resolve(closet_id)
        wanted = clean_people(people)
        known = {s.entity_id for s in self.hub.hass.states.async_all("person")}
        given = [str(p) for p in people] if isinstance(people, list) else []
        unknown = [p for p in given if p not in known]
        if unknown:
            raise ClosetError(
                "unknown_person", f"Unknown person: {unknown[0]}", person=unknown[0]
            )
        for other in self.hub.catalog.closets:
            if other is closet or "people" not in other:
                continue
            rest = [p for p in other["people"] if p not in wanted]
            if rest:
                other["people"] = rest
            else:
                del other["people"]
        if wanted:
            closet["people"] = wanted
        else:
            closet.pop("people", None)
        self._saved()
        return closet

    def delete(self, closet_id: str, move_to: str | None) -> dict[str, Any]:
        """Move what's in a closet, then delete it.

        ``move_to`` is another closet's id, or ``NOT_PUT_AWAY`` ("") for clean
        but in no closet. It may be left out only when the closet is empty.
        Returns ``{closet, moved, move_to}``.
        """
        closet = self.resolve(closet_id)
        cid = closet["id"]
        if len(self.hub.catalog.closets) <= 1:
            raise ClosetError(
                "last_closet", "Keep at least one closet", name=closet["name"]
            )
        inside = [
            g
            for g in self.hub.catalog.garments.values()
            if g.state == STATE_PUT_AWAY and g.location == cid
        ]
        if move_to is None:
            if inside:
                raise ClosetError(
                    "closet_not_empty",
                    f"{closet['name']} holds {len(inside)} garment(s); "
                    "choose where they go first",
                    name=closet["name"],
                    count=len(inside),
                )
            move_to = next(i for i in self.ids() if i != cid)
        elif move_to != NOT_PUT_AWAY:
            target = self.resolve(move_to)
            if target["id"] == cid:
                raise ClosetError(
                    "closet_move_same",
                    "Choose a different closet to move them to",
                    name=closet["name"],
                )
            move_to = target["id"]
        now = dt_util.utcnow()
        for garment in inside:
            if move_to == NOT_PUT_AWAY:
                # Clean, waiting to be put away (v0.3.9); untagged: just clean.
                garment.location = STATION_LAUNDRY if garment.tagged else None
            else:
                garment.location = move_to
            garment.state_updated = now
        self.hub.catalog.closets.remove(closet)
        # v0.3.20: its people get the destination closet as their default
        # (none when its garments become "not put away").
        people = closet.get("people") or []
        if people and move_to != NOT_PUT_AWAY:
            dest = self.get(move_to)
            if dest is not None:
                merged = [*(dest.get("people") or []), *people]
                dest["people"] = list(dict.fromkeys(merged))
        # Out from it: comes back to the destination (or the first closet).
        back = move_to or self.ids()[0]
        for garment in self.hub.catalog.garments.values():
            outing = garment.outing
            if isinstance(outing, dict) and outing.get("from") == cid:
                outing["from"] = back
            if garment.state == STATE_WEARING and garment.location == cid:
                garment.location = None
        self._saved()
        return {"closet": closet, "moved": len(inside), "move_to": move_to}

    def _saved(self) -> None:
        self.hub.catalog.schedule_save()
        self.hub.notify_changed()

"""v0.3.15: the progress flow (Standby pile → Laundry bin → Drying → Closet).

One mapping, used by the panel, the app (``data.flow``, ``garment/list``)
and the garment views. Every active garment with a tracked state is in
exactly one step; garments never tapped (``new``) are "untracked", and
archived ones (donated, sold, drafts…) aren't counted at all.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .const import (
    STATE_DRYING,
    STATE_IN_WASH,
    STATE_PUT_AWAY,
    STATE_WEARING,
    STATION_LAUNDRY,
)
from .models import Garment

STANDBY = "standby"
BIN = "bin"
DRYING = "drying"
CLOSET = "closet"
UNTRACKED = "untracked"
STEPS = (STANDBY, BIN, DRYING, CLOSET)


def step_of(garment: Garment) -> str | None:
    """The garment's step, ``untracked``, or None when it isn't counted.

    - Standby pile: worn and not in a bin (``wearing``).
    - Laundry bin: in a wash bin or a washer load (``in_wash``).
    - Drying: in the dryer or on a rack (``drying``), or clean and not yet
      put away (``put_away`` at the laundry station: "to put away").
    - Closet: clean and put away anywhere else (a closet, or by hand).
    """
    if garment.lifecycle != "active":
        return None
    state = garment.state
    if state == STATE_WEARING:
        return STANDBY
    if state == STATE_IN_WASH:
        return BIN
    if state == STATE_DRYING:
        return DRYING
    if state == STATE_PUT_AWAY:
        return DRYING if garment.location == STATION_LAUNDRY else CLOSET
    return UNTRACKED


def to_put_away(garment: Garment) -> bool:
    """Clean after a load, still in the laundry room (shown under Drying)."""
    return (
        garment.lifecycle == "active"
        and garment.state == STATE_PUT_AWAY
        and garment.location == STATION_LAUNDRY
    )


def counts(garments: Iterable[Garment]) -> dict[str, Any]:
    """``{standby, bin, drying, drying_put_away, closet, untracked}``.

    ``drying`` includes ``drying_put_away``.
    """
    out = dict.fromkeys((*STEPS, "drying_put_away", UNTRACKED), 0)
    for g in garments:
        step = step_of(g)
        if step is None:
            continue
        out[step] += 1
        if to_put_away(g):
            out["drying_put_away"] += 1
    return out

"""v0.3.15: the progress flow (Standby pile → Laundry bin → Drying → Closet).

v0.3.31: a garment someone has on right now is ``wearing``, not on the pile.

One mapping, used by the panel, the app (``data.flow``, ``garment/list``)
and the garment views. Every active garment with a tracked state is in
exactly one step; garments never tapped (``new``) are "untracked", and
archived ones (donated, sold, drafts…) aren't counted at all.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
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
WEARING = "wearing"  # v0.3.31: on someone now; not one of the steps
STEPS = (STANDBY, BIN, DRYING, CLOSET)


def step_of(garment: Garment, *, worn: bool = False) -> str | None:
    """The garment's step, ``wearing``, ``untracked``, or None (not counted).

    ``worn``: someone has it on right now (``WearingToday.worn_since``).

    - Standby pile: out, not in a bin and not being worn.
    - Laundry bin: in a wash bin or a washer load (``in_wash``).
    - Drying: in the dryer or on a rack (``drying``), or clean and not yet
      put away (``put_away`` at the laundry station: "to put away").
    - Closet: clean and put away anywhere else (a closet, or by hand).
    """
    if garment.lifecycle != "active":
        return None
    state = garment.state
    if state == STATE_WEARING:
        return WEARING if worn else STANDBY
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


def counts(
    garments: Iterable[Garment], worn: Callable[[Garment], bool] = lambda _: False
) -> dict[str, Any]:
    """``{standby, bin, drying, drying_put_away, closet, untracked, wearing}``.

    ``drying`` includes ``drying_put_away``.
    """
    out = dict.fromkeys((*STEPS, "drying_put_away", UNTRACKED, WEARING), 0)
    for g in garments:
        step = step_of(g, worn=worn(g))
        if step is None:
            continue
        out[step] += 1
        if to_put_away(g):
            out["drying_put_away"] += 1
    return out

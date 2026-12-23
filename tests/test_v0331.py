"""v0.3.31: what someone is wearing isn't on the Standby pile.

Heather 2026-12-23: "If I'm wearing an item it should not show as in pile."
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from .test_app_api import SAM, Client
from .test_v031 import make, setup


@pytest.fixture(autouse=True)
def _now(freezer) -> None:
    freezer.move_to("2026-11-30 17:00:00+00:00")  # Monday 09:00 local (US/Pacific)


def step(hub: Any, garment: Any) -> tuple[str, bool | None]:
    """The flow step and ``out.pile``, as the panel and the app get them."""
    view = hub.garment_view(garment)
    return view["flow"], (view["out"] or {}).get("pile")


WORN = ("wearing", False)
PILE = ("standby", True)


async def test_picked_garments_leave_the_pile_until_midnight(
    hass: HomeAssistant, hass_ws_client, hass_admin_user, freezer
) -> None:
    hub = await setup(hass)
    hass.states.async_set(SAM, "home", {"user_id": hass_admin_user.id})
    client = Client(await hass_ws_client(hass))
    top, jeans, piled = (
        make(hub, "Top", "top"),
        make(hub, "Jeans", "bottom"),
        make(hub, "Hoodie", "top"),
    )
    hub.to_standby(jeans)
    hub.to_standby(piled)
    assert step(hub, jeans) == PILE
    freezer.tick(3600)
    rev = hub.garment_view(jeans)["rev"]
    await client("wearing/set", owner=SAM, garment_ids=[top.id, jeans.id])
    # From the closet and from the pile alike.
    assert step(hub, top) == step(hub, jeans) == WORN
    assert step(hub, piled) == PILE
    # Worn since the pick, not since it went on the pile.
    assert hub.garment_view(jeans)["out"]["since"] == dt_util.utcnow().isoformat()
    # The app reads only garments with a new rev: the jeans need one too.
    assert hub.garment_view(jeans)["rev"] > rev
    flow = (await client("data"))["result"]["flow"]
    assert (flow["standby"], flow["wearing"], flow["untracked"]) == (1, 2, 0)
    for state, want in (("standby", ["Hoodie"]), ("wearing", ["Jeans", "Top"])):
        res = (await client("garment/list", state=state))["result"]
        assert [g["name"] for g in res["garments"]] == want
    assert "flow_wearing" in (await client("api_info"))["result"]["capabilities"]

    # At midnight they're on the pile, and clients hear about it.
    rev = hub.garment_view(top)["rev"]
    freezer.move_to("2026-12-01 08:00:00+00:00")
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert hub.revs.meta("garment", top.id)["rev"] > rev
    assert step(hub, top) == step(hub, jeans) == PILE


async def test_taken_off_goes_to_the_pile(hass: HomeAssistant, freezer) -> None:
    hub = await setup(hass)
    top, jeans, coat = (
        make(hub, "Top", "top"),
        make(hub, "Jeans", "bottom"),
        make(hub, "Coat", "outerwear"),
    )
    hub.wearing.set(SAM, [top.id, jeans.id, coat.id])
    freezer.tick(timedelta(hours=5))
    hub.wear.check_outings(dt_util.utcnow())  # worn: it won't go back by itself
    hub.to_standby(coat)  # the Standby pile button
    assert step(hub, coat) == PILE
    hub.wearing.set(SAM, [jeans.id])  # changed
    assert step(hub, top) == PILE and step(hub, jeans) == WORN
    freezer.tick(60)
    hub.wearing.set(SAM, [])  # cleared
    assert step(hub, jeans) == PILE


async def test_wear_this_counts_as_wearing(
    hass: HomeAssistant, hass_ws_client, freezer
) -> None:
    hub = await setup(hass)
    top, jeans, other = (
        make(hub, "Top", "top"),
        make(hub, "Jeans", "bottom"),
        make(hub, "Other", "outerwear"),
    )
    hub.to_standby(top)
    client = Client(await hass_ws_client(hass))
    hub.wearing.set(SAM, [other.id])
    freezer.tick(60)
    answer = await hub.suggest.async_suggest(SAM, use_ai=False)
    outfit = next(o for o in answer["outfits"] if top.id in o["garment_ids"])
    await client("suggest/respond", owner=SAM, outfit_id=outfit["id"], response="wear")
    assert step(hub, top) == WORN
    assert step(hub, jeans) == ("closet", None)  # not taken out by choosing
    assert step(hub, other) == PILE  # what the new choice replaced
    freezer.tick(60)
    hub.to_standby(top)
    assert step(hub, top) == PILE
    # A pick made later wins over the chosen outfit.
    freezer.tick(60)
    hub.wearing.set(SAM, [other.id])
    assert step(hub, other) == WORN and step(hub, top) == PILE


async def test_taken_out_by_tap_is_worn_that_day(hass: HomeAssistant, freezer) -> None:
    hub = await setup(hass)
    top = make(hub, "Top", "top")
    coat = make(hub, "Coat", "outerwear")
    uid = top.uids[0]
    await hub.async_handle_tap("closet_1", uid)
    await hass.async_block_till_done()
    assert step(hub, top) == WORN
    # Picking other clothes later says what's on instead.
    freezer.tick(60)
    hub.wearing.set(SAM, [coat.id])
    assert step(hub, top) == PILE
    # Off the pile and on again with the phone's "Wearing".
    hub.to_standby(top)
    freezer.tick(60)
    hub._phone_wear(top, "wearing", dt_util.utcnow(), "phone:test")
    assert step(hub, top) == WORN
    freezer.move_to("2026-12-01 17:00:00+00:00")
    assert step(hub, top) == PILE


async def test_pile_reminder_skips_what_is_worn(hass: HomeAssistant, freezer) -> None:
    hub = await setup(hass)
    top, piled = make(hub, "Top", "top"), make(hub, "Hoodie", "top")
    hub.to_standby(piled)
    hub.wearing.set(SAM, [top.id])
    assert [g.name for g in hub.wear.summary(SAM)["garments"]] == ["Hoodie"]
    freezer.move_to("2026-12-01 17:00:00+00:00")
    assert hub.wear.summary(SAM)["count"] == 2

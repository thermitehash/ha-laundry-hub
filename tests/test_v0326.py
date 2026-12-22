# ruff: noqa: F811  (the screen fixture is imported from test_v0323)
"""v0.3.26: pick what you're wearing today; the Standby pile is suggested first.

Heather 2026-12-22: "Allow me to select what I'm currently wearing today from
the laundry hub, and then update the outfit card to show what I'm wearing
instead of what's proposed", and "Clothes pile should be first source of
suggestions. Closet second."
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
import pytest

from custom_components.laundry_hub.const import (
    CONF_OUTFIT_DISPLAYS,
    STATE_IN_WASH,
    STATE_PUT_AWAY,
    STATE_WEARING,
)

from .test_app_api import ALEX, SAM, Client
from .test_v031 import GEN, make, schedule, setup
from .test_v0323 import screen, wardrobe  # noqa: F401  (fixture)


@pytest.fixture(autouse=True)
def _now(freezer) -> None:
    freezer.move_to("2026-11-30 17:00:00+00:00")  # Monday 09:00 local (US/Pacific)


async def _card(client: Client, owner: str = SAM) -> dict[str, Any]:
    return (await client("outfit_card", people=[owner]))["result"]["people"][0]


# --- what I'm wearing ------------------------------------------------------------


async def test_pick_shows_on_the_card_until_midnight(
    hass: HomeAssistant, hass_ws_client, hass_client_no_auth, screen, freezer
) -> None:
    hub = await setup(hass)
    hass.states.async_set(SAM, "home", {"friendly_name": "Sam Smith"})
    items = wardrobe(hub, hass)
    socks = make(hub, "Wool socks", "socks")  # never suggested, still wearable
    hass.config_entries.async_update_entry(
        hub.entry, options={**hub.options, CONF_OUTFIT_DISPLAYS: {screen[0].id: [SAM]}}
    )
    await hass.async_block_till_done()
    admin = Client(await hass_ws_client(hass))
    display = Client(await hass_ws_client(hass, screen[1]))
    assert (await _card(display))["wearing"] is None

    ids = [socks.id, items["sam_jeans"].id, items["sam_top"].id]
    res = (await admin("wearing/set", owner=SAM, garment_ids=ids))["result"]
    # Main pieces first, whatever order they were picked in.
    want = [items["sam_top"].id, items["sam_jeans"].id, socks.id]
    assert res["wearing"]["garment_ids"] == want
    assert (await admin("data"))["result"]["wearing"][SAM]["garment_ids"] == want

    # The bath display shows it, photos included, but can't pick.
    shown = await _card(display)
    assert shown["wearing"]["garment_ids"] == want
    assert shown["garments"][socks.id]["name"] == "Wool socks"
    assert shown["can_pick"] is False
    assert (await _card(admin))["can_pick"] is True
    client = await hass_client_no_auth()
    thumb = shown["garments"][items["sam_top"].id]["thumb"]
    assert (await client.get(thumb)).status == 200
    denied = await display("wearing/set", owner=SAM, garment_ids=[])
    assert denied["error"]["code"] == "unauthorized"

    # New suggestions, asked for or in the background, don't clear it.
    await hub.suggest.async_suggest(SAM, use_ai=False)
    schedule(hub, overrides={"2026-11-30": "off"})  # the day type changed
    assert await hub.suggest.async_refresh_stale(dt_util.utcnow()) == [SAM]
    assert (await _card(display))["wearing"]["garment_ids"] == want

    freezer.move_to("2026-12-01 07:59:00+00:00")  # 23:59 local
    assert hub.wearing.view(SAM)["garment_ids"] == want
    freezer.move_to("2026-12-01 08:00:00+00:00")  # midnight
    assert hub.wearing.view(SAM) is None
    # What was worn is on the Standby pile now, so it comes first today.
    answer = await hub.suggest.async_suggest(SAM, use_ai=False)
    assert set(answer["outfits"][0]["garment_ids"]) == set(want[:2])


async def test_picking_moves_the_garment_out_and_logs_one_wear(
    hass: HomeAssistant, freezer
) -> None:
    hub = await setup(hass)
    top = make(hub, "Top", "top")
    hub.wearing.set(SAM, [top.id])
    assert (top.state, top.location) == (STATE_WEARING, None)
    assert top.wear_log == []
    freezer.tick(timedelta(hours=5))
    hub.wear.check_outings(dt_util.utcnow())
    assert len(top.wear_log) == 1
    # Changed after wearing it: it was worn, so it stays on the pile.
    hub.wearing.set(SAM, [])
    assert top.state == STATE_WEARING
    assert hub.wearing.view(SAM) is None


async def test_unpicking_puts_it_back_where_it_was(
    hass: HomeAssistant, freezer
) -> None:
    hub = await setup(hass)
    top, other, piled = (make(hub, n, "top") for n in ("Top", "Other", "Piled"))
    other.state, other.location = STATE_IN_WASH, "laundry"
    hub.to_standby(piled)
    before = [g.to_dict() for g in (top, other)]
    hub.wearing.set(SAM, [top.id, other.id, piled.id])
    freezer.tick(60)
    hub.wearing.set(SAM, [piled.id])  # a mistake, corrected
    assert [g.to_dict() for g in (top, other)] == before
    hub.wearing.set(SAM, [])
    assert piled.state == STATE_WEARING  # was out already
    # A garment that moved on since then is left alone.
    hub.wearing.set(SAM, [top.id, other.id])
    hub.pile_action(top, "laundry")
    hub.wear.phone_out(other, dt_util.utcnow(), pile=True)
    hub.wearing.set(SAM, [])
    assert top.state == STATE_IN_WASH
    assert other.state == STATE_WEARING


async def test_taking_it_off_drops_it_from_the_card(
    hass: HomeAssistant, freezer
) -> None:
    hub = await setup(hass)
    top, jeans, coat = (
        make(hub, "Top", "top"),
        make(hub, "Jeans", "bottom"),
        make(hub, "Coat", "outerwear"),
    )
    hub.to_standby(jeans)  # already on the pile: that isn't "taken off"
    freezer.tick(60)
    hub.wearing.set(SAM, [top.id, jeans.id, coat.id])
    assert len(hub.wearing.view(SAM)["garment_ids"]) == 3
    freezer.tick(60)
    hub.pile_action(top, "laundry")
    assert hub.wearing.view(SAM)["garment_ids"] == [jeans.id, coat.id]
    hub.to_standby(coat)
    assert hub.wearing.view(SAM)["garment_ids"] == [jeans.id]
    hub.set_lifecycle(jeans, "stored")
    assert hub.wearing.view(SAM) is None  # nothing left: suggestions again


async def test_a_newer_wear_this_replaces_the_pick(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    items = wardrobe(hub, hass)
    admin = Client(await hass_ws_client(hass))
    answer = (await admin("suggest/get", owner=SAM))["result"]
    await admin("wearing/set", owner=SAM, garment_ids=[items["sam_top2"].id])
    first = answer["outfits"][0]["id"]
    await admin("suggest/respond", owner=SAM, outfit_id=first, response="skip")
    assert hub.wearing.view(SAM) is not None  # skipping an idea changes nothing
    await admin("suggest/respond", owner=SAM, outfit_id=first, response="wear")
    assert hub.wearing.view(SAM) is None


async def test_members_pick_only_for_themselves_and_only_their_garments(
    hass: HomeAssistant, hass_ws_client, screen
) -> None:
    hub = await setup(hass, app_access="household")
    hass.states.async_set(ALEX, "home", {"user_id": screen[0].id})
    items = wardrobe(hub, hass)
    member = Client(await hass_ws_client(hass, screen[1]))
    mine, theirs = items["alex_top"].id, items["sam_top"].id
    res = (await member("wearing/set", garment_ids=[mine]))["result"]
    assert (res["owner"], res["wearing"]["garment_ids"]) == (ALEX, [mine])
    bad = await member("wearing/set", owner=SAM, garment_ids=[theirs])
    assert bad["error"]["code"] == "unauthorized"
    bad = await member("wearing/set", garment_ids=[theirs])
    assert bad["error"]["code"] == "not_wearable"
    assert hub.wearing.view(ALEX)["garment_ids"] == [mine]  # unchanged
    hub.wearing.set(SAM, [theirs])
    data = (await member("data"))["result"]
    assert set(data["wearing"]) == {ALEX}
    assert "wearing_today" not in data["owners"][ALEX]
    assert "wearing_today" in (await member("api_info"))["result"]["capabilities"]


async def test_no_morning_suggestion_once_dressed(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    top, jeans = make(hub, "Top", "top"), make(hub, "Jeans", "bottom")
    schedule(hub, morning="07:00", deliver="morning")
    hub.catalog.set_owner_settings(SAM, notify="notify.sam")
    with patch.object(hub, "async_notify", AsyncMock()) as push:
        hub.wearing.set(SAM, [top.id, jeans.id])
        await hub.async_suggestion_push(dt_util.utcnow())
        assert not push.called
        hub.wearing.set(SAM, [])
        await hub.async_suggestion_push(dt_util.utcnow())
        assert push.called


# --- the Standby pile first ----------------------------------------------------------


async def test_pile_first_then_the_closet_fills_the_gaps(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    # The closet's clothes score better: long unworn.
    closet_top = make(hub, "Closet top", "top", worn_days_ago=80)
    closet_jeans = make(hub, "Closet jeans", "bottom", worn_days_ago=80)
    pile_tops = [make(hub, f"Pile top {n}", "top", worn_days_ago=1) for n in (1, 2)]
    pile_jeans = make(hub, "Pile jeans", "bottom", worn_days_ago=1)
    dirty = make(hub, "Dirty top", "top", worn_days_ago=1)
    dirty.state, dirty.location = STATE_IN_WASH, "laundry"
    for g in (*pile_tops, pile_jeans):
        hub.to_standby(g)
    # Taken out by a closet tap also counts: Home shows it on the Standby pile.
    pile_jeans.outing["pile"] = False
    outfits = (await hub.suggest.async_suggest(SAM, use_ai=False))["outfits"]
    pile = {g.id for g in (*pile_tops, pile_jeans)}
    assert set(outfits[0]["garment_ids"]) <= pile
    assert len(set(outfits[1]["garment_ids"]) & pile) == 1  # one gap, filled
    assert closet_jeans.id in outfits[1]["garment_ids"]
    shown = {i for o in outfits for i in o["garment_ids"]}
    assert dirty.id not in shown  # a bin is never a source
    # Skipped: the pile's outfit isn't pushed to the front again.
    hub.suggest.respond(SAM, outfits[0]["id"], "skip")
    again = (await hub.suggest.async_suggest(SAM, use_ai=False))["outfits"]
    assert again[0]["id"] != outfits[0]["id"]
    assert closet_top.state == STATE_PUT_AWAY


async def test_closet_only_when_the_pile_is_empty_or_unsuitable(
    hass: HomeAssistant,
) -> None:
    hub = await setup(hass)
    top, jeans = make(hub, "Top", "top"), make(hub, "Jeans", "bottom")
    gym = make(hub, "Gym top", "activewear", subtype="athletic top")
    gym.wear_for = "athletic"
    hub.to_standby(gym)
    outfits = (await hub.suggest.async_suggest(SAM, use_ai=False))["outfits"]
    assert set(outfits[0]["garment_ids"]) == {top.id, jeans.id}


async def test_ai_gets_the_pile_first_and_enough_of_every_slot(
    hass: HomeAssistant,
) -> None:
    hub = await setup(hass, ai_task_entity="ai_task.test")
    tops = [make(hub, f"Pile top {n}", "top", worn_days_ago=1) for n in range(18)]
    for g in tops:
        hub.to_standby(g)
    jeans = make(hub, "Closet jeans", "bottom", worn_days_ago=30)
    ranked = [*tops, jeans]
    pool = hub.suggest.ai_pool(ranked)
    assert len(pool) == 15 and jeans in pool and pool[0] is tops[0]

    result = AsyncMock(return_value=type("R", (), {"data": {}})())
    with patch(GEN, result):
        await hub.suggest.async_suggest(SAM)
    text = result.call_args.kwargs["instructions"]
    line = next(x for x in text.splitlines() if x.startswith("Use these first"))
    alias = next(x for x in text.splitlines() if "Closet jeans" in x).split(":")[0]
    assert alias not in line.replace(".", "").replace(",", "").split()

"""v0.3.16: review one purchase card at a time; whose it is is the first step."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant

from custom_components.laundry_hub.purchases import order_key

from .test_app_api import ALEX, SAM, Client, clients
from .test_v026 import stored_card
from .test_v028 import CLIENT_ID
from .test_v037 import GEN, bin_id, dry_id, setup

NO_AI = AsyncMock(side_effect=RuntimeError("no AI"))


def add(hub: Any, cid: str, name: str, **kw: Any) -> dict[str, Any]:
    c = stored_card(cid, name, "lands_end", **kw)
    hub.catalog.purchases[cid] = c
    return c


def waiting(data: dict[str, Any]) -> list[str]:
    return [c["id"] for c in data["purchases"]["cards"]]


async def member_clients(hass: HomeAssistant, hass_ws_client) -> tuple[Client, Client]:
    user = await hass.auth.async_create_user("Alex Kid", group_ids=["system-users"])
    refresh = await hass.auth.async_create_refresh_token(user, CLIENT_ID)
    hass.states.async_set(ALEX, "home", {"user_id": user.id})
    return await clients(
        hass, hass_ws_client, (user, hass.auth.async_create_access_token(refresh))
    )


async def test_single_card_review_wardrobe_only_and_tag_it_now(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass, app_access="household")
    add(hub, "c1", "Supima tee", size="M")  # unassigned: reviews normally
    add(hub, "c2", "Flannel shirt", owner=SAM)
    admin, _kid = await member_clients(hass, hass_ws_client)
    before = (await admin("data"))["result"]
    assert waiting(before) == ["c1", "c2"]
    with patch(GEN, NO_AI):
        # Wardrobe only: owner picked in the review (Alex), size changed, care picked.
        g = (await admin("purchases/new_garment", card_id="c1", owner=ALEX, size="L",
                         care={"wash_bin": bin_id(hub, "Darks"),
                               "dry_type": dry_id(hub, "Hang rod")}))["result"]  # fmt: skip
    assert g["owner"] == ALEX and g["size"]["label"] == "L"
    assert g["wash_bin"] == bin_id(hub, "Darks") and g["care_status"] == "confirmed"
    assert g["tagged"] is False and g["state"] == "new"
    after = (await admin("data"))["result"]
    assert waiting(after) == ["c2"]  # out of To review, count down by one
    assert any(x["id"] == g["id"] for x in after["garments"])  # in the closet
    # Tag it now: the garment, then the usual attach session (a station or phone tap).
    with patch(GEN, NO_AI):
        g2 = (await admin("purchases/new_garment", card_id="c2", owner=None))["result"]
    assert g2["owner"] is None  # the review's choice wins over the card's owner
    link = (await admin("garment/attach_tag", garment_id=g2["id"]))["result"]
    assert link["linked"] is False and link["waiting_until"]
    await hub.async_handle_tap("laundry", "A1B2C3D4")
    await hass.async_block_till_done()
    assert hub.catalog.garments[g2["id"]].uids == ["A1B2C3D4"]
    assert waiting((await admin("data"))["result"]) == []


async def test_members_review_only_for_themselves(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass, app_access="household")
    add(hub, "m1", "Kids hoodie", owner=ALEX)
    add(hub, "m2", "Kids socks", owner=ALEX)
    _admin, kid = await member_clients(hass, hass_ws_client)
    with patch(GEN, NO_AI):
        # The owner step is skipped: no owner sent, the garment is theirs.
        g = (await kid("purchases/new_garment", card_id="m1"))["result"]
        assert g["owner"] == ALEX
        refused = await kid("purchases/new_garment", card_id="m2", owner=SAM)
        assert refused["success"] is False
        assert (await kid("purchases/new_garment", card_id="m2", owner=ALEX))["success"]
    bad = await _admin("purchases/new_garment", card_id="m2", owner="light.kitchen")
    assert bad["error"]["code"] == "invalid_owner"


async def test_multi_quantity_and_next_in_order(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    add(hub, "q1", "RUMIA dress", quantity=2, order_ref="113-2")
    add(hub, "q2", "Belt", order_ref="113-2")
    add(hub, "q3", "Scarf", order_ref="LE-9")
    add(hub, "q4", "Socks", source_message_id="<mail-1@x>")
    add(hub, "q5", "Tights", source_message_id="<mail-1@x>")
    client = Client(await hass_ws_client(hass))
    cards = {c["id"]: c for c in (await client("data"))["result"]["purchases"]["cards"]}
    # Cards of one order share an order key (order number, else the email).
    assert (
        cards["q1"]["order_key"] == cards["q2"]["order_key"] != cards["q3"]["order_key"]
    )
    assert cards["q4"]["order_key"] == cards["q5"]["order_key"] is not None
    assert order_key({"store_key": "x"}) is None
    with patch(GEN, NO_AI):
        a = (await client("purchases/new_garment", card_id="q1", owner=SAM))["result"]
        left = (await client("data"))["result"]["purchases"]["cards"]
        assert (
            next(c for c in left if c["id"] == "q1")["remaining"] == 1
        )  # still to review
        b = (await client("purchases/new_garment", card_id="q1", owner=ALEX))["result"]
    assert (a["owner"], b["owner"]) == (SAM, ALEX)  # one garment at a time, own owner
    assert waiting((await client("data"))["result"]) == ["q2", "q3", "q4", "q5"]
    # Stopping any time leaves the rest of the order in To review.
    assert hub.catalog.purchases["q2"]["status"] == "new"


async def test_review_without_owner_or_size_keeps_old_behaviour(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    add(hub, "o1", "Jeans", owner=SAM, size="8 Tall")
    client = Client(await hass_ws_client(hass))
    with patch(GEN, NO_AI):
        g = (await client("purchases/new_garment", card_id="o1"))["result"]
    assert g["owner"] == SAM  # the card's owner, as before

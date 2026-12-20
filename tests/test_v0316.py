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


# --- v0.3.16 (revised): review fields from the order email ------------------------

import pytest  # noqa: E402

from custom_components.laundry_hub import extract, grouping, prefill  # noqa: E402

from .test_v031 import make  # noqa: E402


@pytest.mark.parametrize(
    ("raw", "name", "label", "system", "cut", "note", "shown"),
    [
        ("M Tall", "Tee", "M", "letter", "tall", None, "M Tall"),
        ("XL Petite", "Blouse", "XL", "letter", "petite", None, "XL Petite"),
        ("Large", "Hoodie", "L", "letter", None, None, "L"),
        ("32x30", "Jeans", "32x30", "waist-inseam", None, None, "32x30"),
        ("32/30", "Chinos", "32x30", "waist-inseam", None, None, "32x30"),
        ("W32 L30", "Jeans", "32x30", "waist-inseam", None, None, "32x30"),
        ("8.5 W", "Sneakers", "8.5", "shoe-us", None, "W", "8.5 W"),
        ("8.5", "Loafers", "8.5", "shoe-us", None, None, "8.5"),
        ("38", "Ankle boots", "38", "shoe-eu", None, None, "38"),
        ("8", "Wrap dress", "8", "numeric", None, None, "8"),
        ("8 Tall", "Wow Jeans", "8", "numeric", "tall", None, "8 Tall"),
        ("One Size", "Beanie", "One size", "one-size", None, None, "One size"),
        ("2T", "Toddler tee", "2T", "other", None, None, "2T"),
    ],
)
def test_sizes_are_normalized_with_the_raw_text_kept(
    raw: str, name: str, label: str, system: str, cut: Any, note: Any, shown: str
) -> None:
    size = prefill.normalize_size(raw, name=name)
    assert size is not None
    assert (size["label"], size["system"], size.get("cut"), size.get("note")) == (
        label, system, cut, note,
    )  # fmt: skip
    assert size["raw"] == raw
    fields = prefill.extracted(stored_card("x", name, "old_navy", size=raw))
    assert fields["size"]["value"] == shown and fields["size"]["raw"] == raw
    assert prefill.normalize_size("") is None


# One hand-written fixture per email shape the shared extraction sees (every
# store's email goes through the same AI read). Field table:
# docs/purchase-email-fields.md.
EMAILS: dict[str, dict[str, Any]] = {
    "old_navy_suffix": {  # colour / size / cut folded into the name
        "items": [
            {
                "name": "Wow Jeans - Black / 8 / Tall",
                "quantity": "1",
                "unit_price": "$44.99",
                "is_apparel": True,
            }
        ],
        "expect": {
            "name": "Wow Jeans",
            "color": "Black",
            "size": "8 Tall",
            "quantity": 1,
        },
    },  # fmt: skip
    "amazon_fields": {  # separate fields, ×2
        "items": [
            {
                "name": "RUMIA Dress",
                "brand": "RUMIA",
                "colour": "Green",
                "size": "L",
                "cut": "Tall",
                "quantity": "2",
                "is_apparel": True,
            }
        ],
        "expect": {
            "name": "RUMIA Dress",
            "brand": "RUMIA",
            "color": "Green",
            "size": "L Tall",
            "quantity": 2,
        },
    },  # fmt: skip
    "target_minimal": {  # only a name: everything else stays blank
        "items": [{"name": "Short Sleeve T-Shirt", "is_apparel": True}],
        "expect": {"name": "Short Sleeve T-Shirt", "quantity": 1},
    },
    "lands_end_care": {  # hypothetical: no real sample prints material/care
        "items": [
            {
                "name": "Supima Tee",
                "colour": "Navy",
                "size": "M",
                "is_apparel": True,
                "material": "100% Supima cotton",
                "care": "Machine wash cold, tumble dry low",
            }
        ],
        "expect": {
            "name": "Supima Tee",
            "color": "Navy",
            "size": "M",
            "material": "100% Supima cotton",
            "care": "Machine wash cold, tumble dry low",
            "quantity": 1,
        },
    },  # fmt: skip
    "shopify_variant": {  # a Shopify store's "size / colour" variant line
        "items": [{"name": "Merino Crew - M / Heather Grey", "is_apparel": True}],
        # Size first, as Shopify writes it: read the right way round.
        "expect": {
            "name": "Merino Crew",
            "color": "Heather Grey",
            "size": "M",
            "material": "merino",  # v0.3.18: merino is a material of its own
            "quantity": 1,
        },
    },
    "shoes_width": {
        "items": [
            {
                "name": "Trail Runner",
                "size": "8.5 W",
                "colour": "Blue",
                "is_apparel": True,
            }
        ],
        "expect": {
            "name": "Trail Runner",
            "size": "8.5 W",
            "color": "Blue",
            "quantity": 1,
        },
    },  # fmt: skip
}


@pytest.mark.parametrize("shape", sorted(EMAILS))
def test_review_fields_from_each_email_shape(shape: str) -> None:
    fixture = EMAILS[shape]
    order = extract.validate(
        {"is_order": True, "order_ref": "A-1", "items": fixture["items"]},
        "email text", clothing_only=True,
    )  # fmt: skip
    (item,) = order.items
    card = stored_card("c", item.name, "store", brand=item.brand, color=item.color,
                       size=item.size, cut=item.cut, quantity=item.quantity,
                       material=item.material, care=item.care)  # fmt: skip
    fields = prefill.extracted(card)
    got = {k: v["value"] for k, v in fields.items()}
    assert got == fixture["expect"]
    assert all(v["source"] == "email" for v in fields.values())


def test_multi_item_order_and_mixed_sizes_get_their_own_values() -> None:
    order = extract.validate(
        {"is_order": True, "order_ref": "113-2", "items": [
            {"name": "Ribbed Tank", "size": "S", "colour": "White", "quantity": "1"},
            {"name": "Ribbed Tank", "size": "M", "colour": "White", "quantity": "1"},
            {"name": "Linen Pants", "size": "32x30", "material": "100% linen"},
        ]},
        "email text", clothing_only=False,
    )  # fmt: skip
    tank_s, tank_m, pants = order.items
    # Two sizes of one product in one order are two purchases, not one.
    line_s = {"order_ref": "113-2", "size": "S", "color": "White", "quantity": 1}
    assert not grouping.same_purchase(
        line_s, {}, {"size": "M", "color": "White"},
        order_ref="113-2", order_date="2026-11-20", kind="confirmation",
    )  # fmt: skip
    assert grouping.same_purchase(
        line_s, {}, {"size": "S", "color": "White"},
        order_ref="113-2", order_date="2026-11-20", kind="shipping",
    )  # fmt: skip
    # The group card (x2, mixed sizes): each unit is prefilled with its own size.
    card = stored_card("t", "Ribbed Tank", "amazon", size="S", color="White",
                       quantity=2, order_ref="113-2",
                       history=[{**line_s, "id": "h1"},
                                {**line_s, "id": "h2", "size": "M"}])  # fmt: skip
    assert prefill.extracted(card)["size"]["value"] == "S"
    card["matches"] = [{"garment_id": "g1", "units": 1}]
    assert prefill.extracted(card)["size"]["value"] == "M"
    other = stored_card("p", pants.name, "amazon", size=pants.size,
                        material=pants.material, order_ref="113-2")  # fmt: skip
    assert prefill.extracted(other)["size"]["value"] == "32x30"
    assert prefill.extracted(other)["material"]["value"] == "100% linen"
    assert "material" not in prefill.extracted(card)
    assert order_key(card) == order_key(other)  # one order: "Next item"
    # Fabric named only in the product name still counts as from the email.
    named = prefill.extracted(stored_card("w", "Wool Hiking Socks", "amazon"))
    assert named["material"] == {"value": "wool", "source": "email", "from": "name"}
    assert (tank_s.size, tank_m.size) == ("S", "M")


async def test_backfill_and_suggestions_per_owner(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass, app_access="household")
    old = add(hub, "b1", "Silk blouse", care="Hand wash, lay flat to dry", size="M")
    add(hub, "b2", "Wow Jeans", brand="Old Navy", size="8 Tall")
    add(hub, "b3", "Mystery item")
    done = add(hub, "b4", "Matched", status="matched")
    assert "review" not in old
    assert hub.purchases.backfill_review() == 3  # To review cards only
    assert old["review"]["care"]["value"] == "Hand wash, lay flat to dry"
    assert "review" not in done
    assert hub.purchases.backfill_review() == 0  # once
    # Care text → a suggestion; unknown fields stay out.
    f = prefill.view(hub, old, None)
    assert f["wash_bin"] == {"value": bin_id(hub, "Delicates"), "source": "suggested",
                             "basis": "care"}  # fmt: skip
    assert f["dry_type"]["value"] == dry_id(hub, "Lay flat")
    assert f["material"]["value"] == "silk"  # fabric from the name
    # v0.3.18: a single-brand store names the brand.
    assert f["brand"] == {"value": "Lands' End", "source": "store"}
    # No care text: the owner's past choices for the same brand and kind.
    for n in range(2):
        g = make(hub, f"Old jeans {n}", "bottom", owner=SAM)
        g.brand, g.wash_bin, g.dry_type = (
            "Old Navy",
            bin_id(hub, "Darks"),
            dry_id(hub, "Hang rod"),
        )
    admin, kid = await member_clients(hass, hass_ws_client)
    sam = (await admin("purchases/review_values", card_id="b2", owner=SAM))["result"]
    assert sam["fields"]["wash_bin"] == {"value": bin_id(hub, "Darks"),
                                         "source": "suggested", "basis": "history"}  # fmt: skip
    alex = (await admin("purchases/review_values", card_id="b2", owner=ALEX))["result"]
    assert "wash_bin" not in alex["fields"]  # Alex has no history: "Suggest for me"
    assert "wash_bin" not in prefill.view(hub, hub.catalog.purchases["b3"], SAM)
    # The card view carries the fields; the capability says so.
    data = (await admin("data"))["result"]
    card = next(c for c in data["purchases"]["cards"] if c["id"] == "b1")
    assert card["review_fields"]["size"] == {
        "value": "M", "label": "M", "system": "letter", "cut": None, "note": None,
        "raw": "M", "source": "email",
    }  # fmt: skip
    assert "purchase_prefill" in (await admin("api_info"))["result"]["capabilities"]
    # Members get the prefill for themselves only.
    hub.catalog.purchases["b2"]["owner"] = ALEX
    mine = (await kid("purchases/review_values", card_id="b2", owner=SAM))["result"]
    assert mine["owner"] == ALEX


async def test_prefilled_values_are_saved_as_edited(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    add(hub, "e1", "Supima Tee", brand="Lands' End", color="Navy", size="M",
        material="100% cotton", care="Machine wash cold")  # fmt: skip
    client = Client(await hass_ws_client(hass))
    with patch(GEN, NO_AI):
        g = (await client("purchases/new_garment", card_id="e1", owner=SAM,
                          size="L Tall",
                          fields={"name": "Supima crew tee", "brand": "Lands' End",
                                  "color": "Light blue", "material": "cotton, linen",
                                  "care": "Hand wash"}))["result"]  # fmt: skip
    garment = hub.catalog.garments[g["id"]]
    assert garment.name == "Supima crew tee"
    assert garment.size["label"] == "L" and garment.size["system"] == "letter"
    assert garment.size["cut"] == "tall"
    assert garment.care == "Hand wash"
    assert garment.description["colors"] == [{"name": "light blue"}]
    assert garment.description["material"] == ["cotton", "linen"]
    assert garment.description_provenance["material"] == "user"
    assert garment.brand == "Lands' End"

"""v0.3.2: try-ons and returns."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
import pytest

from custom_components.laundry_hub import extract, mailbox
from custom_components.laundry_hub.photos import photo_dir
from custom_components.laundry_hub.tryons import email_is_return, order_number

from .fake_imap import FakeImap, load
from .test_app_api import ALEX, SAM, Client
from .test_purchases import PASSWORD, setup_hub
from .test_v026 import setup as _setup, stored_card
from .test_v028 import CLIENT_ID

GEN = "custom_components.laundry_hub.describe._generate_data"


async def setup(hass: HomeAssistant, **options: Any) -> Any:
    """The v0.2.6 test setup without purchase emails (no background IMAP check)."""
    return await _setup(hass, connected=False, **options)


@pytest.fixture(autouse=True)
def _now(freezer) -> None:
    freezer.move_to("2026-11-29 12:00:00+00:00")


@pytest.fixture
async def kid(hass: HomeAssistant) -> Any:
    user = await hass.auth.async_create_user("Alex Kid", group_ids=["system-users"])
    refresh = await hass.auth.async_create_refresh_token(user, CLIENT_ID)
    return user, hass.auth.async_create_access_token(refresh)


def card(hub: Any, cid: str, name: str, **kw: Any) -> dict[str, Any]:
    c = stored_card(cid, name, kw.pop("store_key", "old_navy"), **kw)
    hub.catalog.purchases[cid] = c
    return c


def jpeg() -> bytes:
    import io  # noqa: PLC0415

    from PIL import Image  # noqa: PLC0415

    out = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 10, 10)).save(out, "JPEG")
    return out.getvalue()


# --- creating try-ons ------------------------------------------------------------


async def test_card_tried_returning_then_returned_and_size_notes(
    hass: HomeAssistant,
) -> None:
    hub = await setup(hass)
    c = card(hub, "c1", "Wow Jeans", brand="Old Navy", size="M", unit_price=34.99,
             order_ref="ON-1", owner=SAM)  # fmt: skip
    rec = hub.tryons.from_card(c, reasons=["too_small"])
    assert rec["outcome"] == "returning" and rec["store_key"] == "old_navy"
    assert c["status"] == "archived" and c["tryon_id"] == rec["id"]
    assert hub.tryons.from_card(c)["id"] == rec["id"]  # never twice
    hub.tryons.update(rec["id"], outcome="returned")
    assert rec["returned_at"]
    notes = hub.tryons.size_notes(SAM)
    assert notes["Old Navy"][0]["size"] == "M"
    assert notes["Old Navy"][0]["reasons"] == ["too_small"]
    summary = hub.tryons.summary(SAM)
    assert summary["count"] == 1 and summary["waiting_refund"] == 34.99


async def test_garment_returned_frees_the_tag(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    g = hub.enroll(uid="04A1B2C3", name="Blue blouse", owner=SAM)
    g.brand, g.size = "J.Crew", {"label": "S"}
    g.purchase = {"store": "J.Crew", "price": 60.0, "currency": "USD"}
    rec = hub.tryons.from_garment(g, reasons=["too_big"])
    assert g.lifecycle == "returned" and g.uids == [] and rec["outcome"] == "returned"
    view = hub.garment_view(g)
    assert view["tryon"]["outcome"] == "returned"


async def test_tried_before_badge_and_fit_prior(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    c = card(hub, "c1", "Wow Jeans", brand="Old Navy", size="M", owner=SAM,
             product_url="https://oldnavy.example/p/1")  # fmt: skip
    hub.tryons.from_card(c, reasons=["too_small"])
    again = card(hub, "c2", "Wow  jeans", brand="old navy", owner=SAM)
    badge = hub.purchases.view(again)["tried_before"]
    assert badge["size"] == "M" and badge["reasons"] == ["too_small"]
    assert hub.purchases.view(c)["tried_before"] is None  # not its own try-on
    # Someone else's try-on isn't "tried before" for Alex.
    other = card(hub, "c3", "Wow Jeans", brand="Old Navy", owner=ALEX)
    assert hub.purchases.view(other)["tried_before"] is None
    # A garment of that brand and size starts below 50 (M ran small).
    g = hub.enroll(uid=None, name="Other jeans", owner=SAM)
    g.brand, g.size = "Old Navy", {"label": "M"}
    score, confidence = hub.fit.score(g)
    assert score < 50 and confidence == 0.3


# --- return and refund emails ------------------------------------------------------


def test_return_subjects_and_order_numbers() -> None:
    assert email_is_return("Your refund for order ON-99812 has been issued") == "refund"
    assert email_is_return("We received your return") == "return"
    assert email_is_return("Return label for order #A12345") == "return"
    assert email_is_return("Your order has shipped!") is None
    assert email_is_return("Returning customer offer") is None
    assert order_number("Your return for order #A1234") == "A1234"
    assert order_number("Refund issued - Order No. 9012345678") == "9012345678"


async def test_return_email_matches_by_store_and_order_never_creates_cards(
    hass: HomeAssistant,
) -> None:
    hub = await setup(hass)
    jeans = card(
        hub, "c1", "Wow Jeans", order_ref="ON-99812", unit_price=34.99, owner=SAM
    )
    tee = card(hub, "c2", "Tee", order_ref="ON-99812", unit_price=10.0, owner=SAM)
    other = card(hub, "c3", "Jeans", order_ref="ON-55555", owner=SAM)
    wrong_store = card(hub, "c4", "Wow Jeans", order_ref="ON-99812", store_key="gap")
    before = set(hub.catalog.purchases)
    out = await hub.tryons.async_return_email(
        store_key="old_navy",
        subject="We received your return for order ON-99812",
        order_ref=None,  # taken from the subject
        item_names=["Wow Jeans"],
    )
    assert [r["card_id"] for r in out] == ["c1"]  # narrowed by item name
    assert out[0]["outcome"] == "returned" and jeans["status"] == "archived"
    assert tee.get("tryon_id") is None and other.get("tryon_id") is None
    assert wrong_store.get("tryon_id") is None
    out = await hub.tryons.async_return_email(
        store_key="old_navy",
        subject="Your refund has been issued",
        order_ref="ON-99812",
        amount=34.99,
        item_names=["Wow Jeans"],
    )
    assert out[0]["outcome"] == "refunded" and out[0]["refund"]["amount"] == 34.99
    assert set(hub.catalog.purchases) == before  # no new cards, ever
    assert hub.tryons.summary(SAM)["refunded"] == 34.99
    assert (
        await hub.tryons.async_return_email(
            store_key="old_navy", subject="Your return", order_ref=None
        )
        == []
    )  # no order number: nothing


async def test_refund_email_end_to_end_asks_the_reason(
    hass: HomeAssistant,
) -> None:
    server = FakeImap({1: load("old_navy_refund.eml")}, password=PASSWORD)
    sent: list[dict[str, Any]] = []

    async def capture(call: Any) -> None:
        sent.append(dict(call.data))

    hass.services.async_register("notify", "mobile_app_sam", capture)
    answer = {"is_order": False, "order_ref": "ON-99812", "items": [
        {"name": "High-Waisted Wow Jeans", "unit_price": 34.99, "is_apparel": True}]}  # fmt: skip
    ai = AsyncMock(return_value=SimpleNamespace(data=answer, conversation_id="c"))
    with (
        patch.object(mailbox, "_create_client", server),
        patch.object(extract, "_generate_data", ai),
    ):
        hub = await setup_hub(hass)
        hass.states.async_set(SAM, "home", {"user_id": None})
        hub.catalog.set_owner_settings(SAM, notify="notify.mobile_app_sam")
        jeans = card(hub, "c1", "High-Waisted Wow Jeans", order_ref="ON-99812",
                     unit_price=34.99, owner=SAM, status="matched")  # fmt: skip
        g = hub.enroll(uid="04A1B2C3", name="Wow jeans", owner=SAM)
        jeans["garment_id"] = g.id
        before = set(hub.catalog.purchases)
        result = await hub.purchases.async_check(manual=True)
        await hass.async_block_till_done()
    assert result.get("returns") == 1, result
    assert set(hub.catalog.purchases) == before
    rec = hub.tryons.for_garment(g)
    assert rec is not None and rec["outcome"] == "refunded"
    assert g.lifecycle == "returned" and g.uids == []
    assert sent and sent[0]["message"] == "Why did the Wow jeans go back?"
    actions = [a["action"] for a in sent[0]["data"]["actions"]]
    hass.bus.async_fire("mobile_app_notification_action", {"action": actions[0]})
    await hass.async_block_till_done()
    assert rec["reasons"] == ["too_small"]


# --- in store ----------------------------------------------------------------------------


async def test_in_store_quick_add_and_label_read(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    client = Client(await hass_ws_client(hass))
    seen: list[dict[str, Any]] = []

    async def fake(_hass: Any, **kwargs: Any) -> Any:
        attachment = kwargs["attachments"][0]["media_content_id"]
        name = attachment.rsplit("/", 1)[-1]
        assert hub.scans.known(name)
        assert (photo_dir(hass) / name).is_file()
        seen.append({"name": name})
        return SimpleNamespace(
            data={
                "brand": "Madewell",
                "name": "Perfect Vintage Jean",
                "size": "27",
                "price": 138,
                "material": "99% cotton",
                "care": "",
            }  # fmt: skip
        )

    import base64  # noqa: PLC0415

    with patch(GEN, fake):
        res = await client(
            "tryon/read_label",
            content_type="image/jpeg",
            data=base64.b64encode(jpeg()).decode(),
            owner=SAM,
        )
    label = res["result"]
    assert label["brand"] == "Madewell" and label["size"] == "27"
    assert label["price"] == 138 and label["care"] is None
    assert not (photo_dir(hass) / seen[0]["name"]).exists()  # the scan is gone
    assert not hub.scans.known(seen[0]["name"])
    # Left it in the store, with a reason.
    res = await client("tryon/add", owner=SAM, store="Madewell", brand="Madewell",
                       name="Perfect Vintage Jean", size="27", reasons=["too_short"])  # fmt: skip
    assert res["result"]["tryon"]["outcome"] == "not_bought"
    assert res["result"]["garment"] is None
    # Bought one: an untagged garment with the details.
    res = await client("tryon/add", owner=SAM, store="Madewell", brand="Madewell",
                       name="Perfect Vintage Jean", size="28", price=138, outcome="kept")  # fmt: skip
    garment = res["result"]["garment"]
    assert garment["tagged"] is False and garment["size"]["label"] == "28"
    assert garment["purchase"]["price"] == 138
    summary = (await client("tryon/list", owner=SAM))["result"]
    assert summary["tried_in_store"][0]["reason_labels"] == ["Too short"]
    assert summary["size_notes"]["Madewell"][0]["size"] in ("27", "28")


async def test_label_read_needs_ai(hass: HomeAssistant, hass_ws_client) -> None:
    hub = await setup(hass, ai_task_entity=None)
    assert not hub.wardrobe.ai_entity
    client = Client(await hass_ws_client(hass))
    import base64  # noqa: PLC0415

    res = await client("tryon/read_label", content_type="image/jpeg",
                       data=base64.b64encode(jpeg()).decode(), owner=SAM)  # fmt: skip
    assert res["error"]["code"] == "ai_not_configured"


# --- the 14-day reminder ------------------------------------------------------------------


async def test_fourteen_day_reminder_once(hass: HomeAssistant, freezer) -> None:
    hub = await setup(hass)
    sent: list[dict[str, Any]] = []

    async def capture(call: Any) -> None:
        sent.append(dict(call.data))

    hass.services.async_register("notify", "mobile_app_sam", capture)
    hub.catalog.set_owner_settings(SAM, notify="notify.mobile_app_sam")
    c = card(hub, "c1", "Wow Jeans", owner=SAM, store="Old Navy")
    rec = hub.tryons.from_card(c)
    freezer.tick(timedelta(days=13))
    assert await hub.tryons.async_reminders(dt_util.utcnow()) == 0
    freezer.tick(timedelta(days=1, minutes=1))
    assert hub.tryons.summary(SAM)["overdue"] == 1
    assert await hub.tryons.async_reminders(dt_util.utcnow()) == 1
    assert await hub.tryons.async_reminders(dt_util.utcnow()) == 0
    await hass.async_block_till_done()
    assert sent[0]["message"].startswith("Still returning the Wow Jeans to Old Navy?")
    hub.tryons.update(rec["id"], outcome="returned")
    assert hub.tryons.summary(SAM)["overdue"] == 0


# --- members ------------------------------------------------------------------------------


async def test_members_only_their_own_tryons(
    hass: HomeAssistant, hass_ws_client, kid
) -> None:
    hub = await setup(hass, app_access="household")
    hass.states.async_set(ALEX, "home", {"user_id": kid[0].id})
    sams = hub.tryons.in_store(SAM, store="Gap", name="Sam tee")
    member = Client(await hass_ws_client(hass, kid[1]))
    mine = (await member("tryon/add", store="Gap", name="Alex tee"))["result"]["tryon"]
    assert mine["owner"] == ALEX
    data = (await member("data"))["result"]
    assert set(data["tryons"]) == {ALEX}
    res = await member("tryon/update", tryon_id=sams["id"], outcome="kept")
    assert res["error"]["code"] == "unauthorized"
    assert (await member("tryon/delete", tryon_id=mine["id"]))["success"]
    assert (await member("tryon/list", owner=SAM))["error"]["code"] == "unauthorized"

"""v0.3.4: the easiest possible adding."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.laundry_hub import importer
from custom_components.laundry_hub.importer import (
    parse_product,
    parse_shopify,
    strip_tracking,
)
from custom_components.laundry_hub.photos import photo_dir

from .test_app_api import ALEX, SAM, Client
from .test_v026 import setup as _setup, stored_card
from .test_v028 import CLIENT_ID
from .test_v031 import make
from .test_wardrobe import jpeg

FIX = Path(__file__).parent / "fixtures" / "smartadd"
GEN = "custom_components.laundry_hub.describe._generate_data"
HTML = {"content-type": "text/html; charset=utf-8"}
JSON = {"content-type": "application/json"}
JPEG = {"content-type": "image/jpeg"}
PUBLIC = ["93.184.216.34"]
SHOP = "https://shop.example.com"


async def setup(hass: HomeAssistant, **options: Any) -> Any:
    return await _setup(hass, connected=False, **options)


@pytest.fixture(autouse=True)
def public_dns():
    with patch.object(importer, "_resolve", AsyncMock(return_value=PUBLIC)) as mock:
        yield mock


@pytest.fixture(autouse=True)
def _now(freezer) -> None:
    freezer.move_to("2026-11-30 12:00:00+00:00")


@pytest.fixture
async def kid(hass: HomeAssistant) -> Any:
    user = await hass.auth.async_create_user("Alex Kid", group_ids=["system-users"])
    refresh = await hass.auth.async_create_refresh_token(user, CLIENT_ID)
    return user, hass.auth.async_create_access_token(refresh)


def fixture(name: str) -> str:
    return (FIX / name).read_text()


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def shopify_mocks(aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(
        f"{SHOP}/products/ferrosi-pants.js",
        text=fixture("shopify_product.js"),
        headers=JSON,
    )
    aioclient_mock.get(
        f"{SHOP}/recommendations/products.json?product_id=7001&limit=8",
        text=fixture("recommendations.json"),
        headers=JSON,
    )
    for name in ("front", "model1", "model2"):
        aioclient_mock.get(
            f"https://cdn.shop.example/{name}.jpg", content=jpeg(), headers=JPEG
        )


# --- link reading ------------------------------------------------------------------------


def test_strip_tracking_keeps_the_variant() -> None:
    url = f"{SHOP}/products/x?utm_source=ig&variant=112&fbclid=abc&gclid=1&color=navy"
    assert strip_tracking(url) == f"{SHOP}/products/x?variant=112&color=navy"
    assert strip_tracking(f"{SHOP}/p#reviews") == f"{SHOP}/p"


def test_shopify_parse_with_variant_selection() -> None:
    doc = json.loads(fixture("shopify_product.js"))
    by_url = parse_shopify(doc, f"{SHOP}/products/ferrosi-pants?variant=113")
    assert (by_url.name, by_url.brand) == ("Ferrosi Pants", "Outdoor Research")
    assert by_url.size == "L" and by_url.color == "Navy" and by_url.price == 109.0
    assert by_url.sizes == ["S", "M", "L"]
    assert by_url.care == "Machine wash cold. Tumble dry low."
    by_size = parse_shopify(doc, f"{SHOP}/products/ferrosi-pants", size="m")
    assert by_size.size == "M" and by_size.price == 99.0
    unknown = parse_shopify(doc, f"{SHOP}/products/ferrosi-pants")
    assert unknown.size is None  # ask with the size list
    dot_json = parse_shopify(
        {"product": {**doc, "variants": [{"id": 1, "option2": "S", "price": "99.00"}]}},
        f"{SHOP}/products/ferrosi-pants",
    )
    assert dot_json.price == 99.0  # .json prices are in units, not cents


def test_related_items_from_json_ld() -> None:
    data = parse_product(fixture("related.html"), f"{SHOP}/p/cardigan")
    assert data.name == "Cropped Cardigan"
    assert data.images == ["https://cdn.example.com/cardigan.jpg"]  # not related ones
    pairs, similar = data.related
    assert pairs["kind"] == "pairs_with" and pairs["name"] == "Wide-Leg Trousers"
    assert pairs["url"] == f"{SHOP}/p/trousers?color=black"  # utm stripped
    assert pairs["price"] == 98.0
    assert similar["kind"] == "similar" and similar["name"] == "Navy Cardigan"
    assert "https://cdn.example.com/model-a.jpg" in data.gallery
    assert not any("logo" in g for g in data.gallery)


async def test_shopify_import_preview_related_styling_and_apply(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, hass_ws_client
) -> None:
    hub = await setup(hass)
    shopify_mocks(aioclient_mock)
    trousers = make(hub, "Black wide-leg trousers", "bottom", subtype="trousers")
    seen: list[dict[str, Any]] = []

    async def fake(_hass: Any, **kwargs: Any) -> Any:
        seen.append(kwargs)
        for a in kwargs.get("attachments") or []:
            name = a["media_content_id"].rsplit("/", 1)[-1]
            assert hub.scans.known(name)
        return SimpleNamespace(
            data={
                "styling_notes": "Cuffed at the ankle with a tucked tee",
                "styled_with": "fitted tee, wide-leg trousers, denim jacket",
                "occasion": "weekend",
                "fit_as_worn": "relaxed",
            }  # fmt: skip
        )

    client = Client(await hass_ws_client(hass))
    url = f"{SHOP}/products/ferrosi-pants?variant=112&utm_campaign=x"
    with patch(GEN, fake):
        res = await client("import/preview", url=url, owner=SAM)
    p = res["result"]
    assert p["method"] == "store_data" and p["method_label"] == "Read from store data"
    assert p["size"]["label"] == "M" and p["size_needed"] is False
    assert p["purchase"]["product_url"] == f"{SHOP}/products/ferrosi-pants?variant=112"
    assert p["care"] == "Machine wash cold. Tumble dry low."
    assert p["styled_with"] == ["fitted tee", "wide-leg trousers", "denim jacket"]
    assert len(seen) == 1 and len(seen[0]["attachments"]) == 2  # model photos only
    assert all(not (photo_dir(hass) / a["media_content_id"].rsplit("/", 1)[-1]).exists()
               for a in seen[0]["attachments"])  # discarded  # fmt: skip
    assert [r["name"] for r in p["related_items"]] == [
        "Ferrosi Hoodie",
        "Wool Crew Socks",
    ]
    assert len(p["images"]) == 3
    res = await client("import/save", token=p["token"], owner=SAM,
                       edits={"name": "Ferrosi pants (black)", "size": "M"})  # fmt: skip
    g = res["result"]
    assert g["name"] == "Ferrosi pants (black)" and g["tagged"] is False
    assert g["care"] == "Machine wash cold. Tumble dry low."
    assert g["styling_notes"].startswith("Cuffed at the ankle")
    assert g["related_items"][0]["kind"] == "similar"
    owned = {o["descriptor"]: o["name"] for o in g["styled_owned"]}
    assert owned["wide-leg trousers"] == trousers.name  # you already own this
    assert len(g["photos"]) == 3


async def test_ai_text_fallback_and_screenshot(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, hass_ws_client
) -> None:
    await setup(hass)
    aioclient_mock.get(f"{SHOP}/dress", text=fixture("text_only.html"), headers=HTML)
    aioclient_mock.get(f"{SHOP}/blocked", status=403)
    prompts: list[str] = []

    async def fake(_hass: Any, **kwargs: Any) -> Any:
        prompts.append(kwargs["instructions"])
        return SimpleNamespace(
            data={
                "name": "The Linen Wrap Dress",
                "brand": "Seaside Co.",
                "color": "navy",
                "material": "100% linen",
                "sizes": "XS, S, M, L",
                "care": "Hand wash cold. Line dry.",
                "currency": "usd",
                "price": 88,
            }  # fmt: skip
        )

    client = Client(await hass_ws_client(hass))
    with patch(GEN, fake):
        p = (await client("import/preview", url=f"{SHOP}/dress", owner=SAM))["result"]
    assert p["method"] == "ai_text" and p["method_label"] == "Read by AI"
    assert "Hand wash cold" in prompts[0] and "SECRET-SCRIPT" not in prompts[0]
    assert p["sizes"] == ["XS", "S", "M", "L"] and p["size_needed"] is True
    assert p["purchase"]["price"] == 88 and p["purchase"]["currency"] == "USD"
    assert p["material"] == ["linen"]
    # Blocked: the panel offers a screenshot instead.
    with patch(GEN, fake):
        blocked = await client("import/preview", url=f"{SHOP}/blocked", owner=SAM)
    assert blocked["error"]["code"] == "import_needs_screenshot"
    with patch(GEN, fake):
        shot = await client("import/screenshot", content_type="image/jpeg",
                            data=b64(jpeg()), url=f"{SHOP}/blocked?utm_source=a", owner=SAM)  # fmt: skip
    s = shot["result"]
    assert s["method"] == "ai_screenshot" and s["name"] == "The Linen Wrap Dress"
    assert s["purchase"]["product_url"] == f"{SHOP}/blocked"
    assert not list(photo_dir(hass).glob("scan-*.jpg"))


async def test_ssrf_guard_on_every_new_fetch(hass: HomeAssistant, public_dns) -> None:
    from homeassistant.exceptions import ServiceValidationError  # noqa: PLC0415

    hub = await setup(hass)
    for url in ("http://127.0.0.1/products/x", "http://localhost/products/x",
                "http://10.0.0.5/products/x", "file:///etc/passwd"):  # fmt: skip
        with pytest.raises(ServiceValidationError):
            await hub.smart.async_read_link(url)
    # A public name that resolves to a private address: refused for .js too.
    public_dns.return_value = ["192.168.1.10"]
    with pytest.raises(ServiceValidationError):
        await hub.smart.async_read_link(f"{SHOP}/products/ferrosi-pants")
    # Gallery images go through the same guard (a private one is skipped).
    from custom_components.laundry_hub.importer import ProductData  # noqa: PLC0415

    with patch(GEN, AsyncMock()) as ai:
        notes, styled = await hub.smart._styling(
            ProductData(name="x", gallery=["http://192.168.1.10/a.jpg"])
        )
    assert (notes, styled) == (None, []) and not ai.called


# --- refresh ---------------------------------------------------------------------------------


async def test_refresh_fills_empty_fields_and_never_overwrites_edits(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, hass_ws_client
) -> None:
    hub = await setup(hass)
    shopify_mocks(aioclient_mock)
    g = hub.enroll(uid=None, name="My pants", owner=SAM)
    g.brand = "My own brand"
    g.description_provenance["brand"] = "user"
    g.description = {"colors": None, "material": None}
    g.purchase = {
        "product_url": f"{SHOP}/products/ferrosi-pants?variant=111",
        "price": None,
    }
    client = Client(await hass_ws_client(hass))
    with patch(GEN, AsyncMock(side_effect=RuntimeError("no AI"))):
        res = (await client("garment/refresh_from_link", garment_id=g.id))["result"]
    assert g.brand == "My own brand"  # the user's edit is kept
    assert g.name == "My pants"
    assert g.size["label"] == "S" and g.purchase["price"] == 99.0
    assert g.care == "Machine wash cold. Tumble dry low."
    assert len(g.photos) == 3 and "photos" in res["filled"]
    g.care = "Dry clean only"
    with patch(GEN, AsyncMock(side_effect=RuntimeError("no AI"))):
        res = (await client("garment/refresh_from_link", garment_id=g.id))["result"]
    assert g.care == "Dry clean only" and len(g.photos) == 3 and res["filled"] == []
    no_link = hub.enroll(uid=None, name="No link", owner=SAM)
    err = await client("garment/refresh_from_link", garment_id=no_link.id)
    assert err["error"]["code"] == "no_link"


# --- purchase emails ---------------------------------------------------------------------------


async def test_new_garment_from_card_auto_imports_and_merges(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, hass_ws_client
) -> None:
    hub = await setup(hass)
    shopify_mocks(aioclient_mock)
    card = stored_card(
        "c1", "Ferrosi Pants", "outdoor_research", owner=SAM, size="M", color="Black",
        unit_price=89.0, order_date="2026-11-20",
        product_url=f"{SHOP}/products/ferrosi-pants?utm_source=email",
    )  # fmt: skip
    hub.catalog.purchases["c1"] = card
    client = Client(await hass_ws_client(hass))
    with patch(GEN, AsyncMock(side_effect=RuntimeError("no AI"))):
        g = (await client("purchases/new_garment", card_id="c1"))["result"]
    garment = hub.catalog.garments[g["id"]]
    # The card wins: size, price, order date; the link adds photos and care.
    assert garment.size["label"] == "M" and garment.purchase["price"] == 89.0
    assert garment.purchase["purchased_on"] == "2026-11-20"
    assert garment.care == "Machine wash cold. Tumble dry low."
    assert garment.photos and garment.owner == SAM
    assert card["status"] == "matched"


# --- photos, drafts ------------------------------------------------------------------------------


async def test_photo_first_reads_the_label_keeps_the_front(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    make(hub, "Old navy cardigan", "top", subtype="cardigan")
    hub.catalog.garments[next(iter(hub.catalog.garments))].description["colors"] = [
        {"name": "navy", "hex": "#1E2A5A"}
    ]

    async def fake(_hass: Any, **kwargs: Any) -> Any:
        assert len(kwargs["attachments"]) == 2
        return SimpleNamespace(
            data={
                "name": "Navy cardigan",
                "brand": "J.Crew",
                "size": "M",
                "material": "80% wool, 20% nylon",
                "care": "Hand wash cold",
                "color": "navy",
                "subtype": "cardigan",
                "type": "top",
            }  # fmt: skip
        )

    client = Client(await hass_ws_client(hass))
    with patch(GEN, fake):
        p = (await client("garment/from_photos", owner=SAM, photos=[
            {"content_type": "image/jpeg", "data": b64(jpeg())},
            {"content_type": "image/jpeg", "data": b64(jpeg((50, 80)))}]))["result"]  # fmt: skip
    assert p["brand"] == "J.Crew" and p["size"]["label"] == "M"
    assert p["material"] == ["wool", "nylon"] and p["care"] == "Hand wash cold"
    assert p["duplicates"]["text"] == "You have 1 navy cardigan"
    assert len(p["images"]) == 1  # only the front is kept
    assert not list(photo_dir(hass).glob("scan-*.jpg"))
    g = (await client("import/save", token=p["token"], owner=SAM))["result"]
    assert g["brand"] == "J.Crew" and len(g["photos"]) == 1


async def test_bulk_drafts_hidden_until_kept(
    hass: HomeAssistant, hass_ws_client, kid
) -> None:
    hub = await setup(hass, app_access="household")
    hass.states.async_set(ALEX, "home", {"user_id": kid[0].id})
    admin = Client(await hass_ws_client(hass))
    photos = [{"content_type": "image/jpeg", "data": b64(jpeg())} for _ in range(3)]
    with patch(GEN, AsyncMock(side_effect=RuntimeError("no AI"))):
        res = await admin("garment/drafts", action="create", photos=photos, owner=SAM)
    drafts = res["result"]["drafts"]
    assert len(drafts) == 3 and all(d["lifecycle"] == "draft" for d in drafts)
    data = (await admin("data"))["result"]
    assert not any(g["lifecycle"] == "draft" for g in data["garments"])
    assert len(data["drafts"]) == 3
    assert hub.stats(SAM)["garments"] == 0  # invisible to stats and suggestions
    changes = (await admin("changes", since_rev=0))["result"]
    assert not any(g.get("lifecycle") == "draft" for g in changes.get("garments", []))
    member = Client(await hass_ws_client(hass, kid[1]))
    assert (await member("data"))["result"]["drafts"] == []  # not Alex's
    bad = await member("garment/drafts", action="keep", garment_ids=[drafts[0]["id"]])
    assert bad["error"]["code"] == "unauthorized"
    res = await admin("garment/drafts", action="keep", garment_ids=[drafts[0]["id"]])
    assert len(res["result"]["drafts"]) == 2
    res = await admin("garment/drafts", action="discard", garment_ids=[drafts[1]["id"]])
    assert (
        len(res["result"]["drafts"]) == 1
        and drafts[1]["id"] not in hub.catalog.garments
    )
    data = (await admin("data"))["result"]
    assert any(g["id"] == drafts[0]["id"] for g in data["garments"])


# --- the wardrobe checks -----------------------------------------------------------------------------


async def test_owned_match_duplicates_and_smart_owner(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    for _ in range(3):
        g = make(hub, "Navy cardigan", "top", subtype="cardigan")
        g.description["colors"] = [{"name": "navy", "hex": "#1E2A5A"}]
    jeans = make(hub, "Black wide-leg jeans", "bottom", subtype="jeans")
    assert hub.smart.owned_like("wide-leg jeans", SAM).id == jeans.id
    assert hub.smart.owned_like("denim jacket", SAM) is None
    dup = hub.smart.duplicates(SAM, "cardigan", [{"name": "navy"}])
    assert dup["count"] == 3 and dup["text"] == "You have 3 navy cardigans"
    assert hub.smart.duplicates(SAM, "cardigan", [{"name": "red"}]) is None
    # Smart default owner: the person adding, or the size line's person.
    hub.catalog.purchases["k1"] = stored_card(
        "k1", "Kids Fleece", "old_navy", owner=ALEX
    )
    hub.catalog.purchases["k2"] = stored_card("k2", "Girls Leggings", "gap", owner=ALEX)
    assert hub.smart.default_owner(SAM, True, "Kids Puffer Jacket") == ALEX
    assert hub.smart.default_owner(SAM, True, "Linen shirt") == SAM
    assert hub.smart.default_owner(ALEX, False, "Mens shirt") == ALEX  # members: self


async def test_suggestions_prefer_a_styled_with_match(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    top = make(hub, "Cropped cardigan", "top", subtype="cardigan", worn_days_ago=10)
    top.styled_with = ["wide-leg trousers", "white sneakers"]
    trousers = make(
        hub, "Black trousers", "bottom", subtype="trousers", worn_days_ago=10
    )
    jeans = make(hub, "Blue jeans", "bottom", subtype="jeans", worn_days_ago=9)
    answer = await hub.suggest.async_suggest(SAM, use_ai=False)
    first = answer["outfits"][0]
    assert set(first["garment_ids"]) >= {top.id, trousers.id}
    assert first["styled"] is True and first["note"] == "Styled like the store photos"
    assert jeans.id not in first["garment_ids"]

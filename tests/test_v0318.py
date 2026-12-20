"""v0.3.18: review suggestions, structured pickers and care symbols."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
import pytest

from custom_components.laundry_hub import (
    extract,
    importer,
    mailbox,
    prefill,
    review,
    wardrobe,
)
from custom_components.laundry_hub.models import Garment
from custom_components.laundry_hub.stores import house_brand

from .fake_imap import FakeImap
from .test_app_api import ALEX, SAM, Client
from .test_purchases import ai_answer, cards_by_name, mailbox_of, setup_hub
from .test_v026 import stored_card
from .test_v031 import make
from .test_v037 import GEN, setup

NO_AI = AsyncMock(side_effect=RuntimeError("no AI"))
VOCAB = Path(__file__).parent / "panel" / "vocabulary.json"


def add(hub: Any, cid: str, name: str, **kw: Any) -> dict[str, Any]:
    c = stored_card(cid, name, "lands_end", **kw)
    hub.catalog.purchases[cid] = c
    return c


def bad(fn: Any, *args: Any) -> str:
    with pytest.raises(review.ReviewValueError) as err:
        fn(*args)
    return str(err.value)


# --- vocabulary ----------------------------------------------------------------------


def test_panel_fixture_matches_the_vocabulary() -> None:
    """tests/panel/vocabulary.json is what the server sends (regenerate on change):

    python -c "import json; from custom_components.laundry_hub import review;
    print(json.dumps(review.vocabulary(), ensure_ascii=False, indent=1))"
    > tests/panel/vocabulary.json
    """
    assert json.loads(VOCAB.read_text("utf-8")) == json.loads(
        json.dumps(review.vocabulary())
    )


def test_vocabulary_shape_and_us_english() -> None:
    v = review.vocabulary()
    kinds = {k["key"]: k for k in v["kinds"]}
    assert set(kinds) == set(review.KINDS)
    assert kinds["bottom"]["size_systems"][0] == "waist-inseam"
    assert kinds["shoes"]["size_systems"] == ["shoe"] and not kinds["shoes"]["length"]
    assert "rise" in [r["key"] for r in kinds["bottom"]["shape"]]
    assert "sleeve_length" in [r["key"] for r in kinds["top"]["shape"]]
    rise = next(r for r in kinds["bottom"]["shape"] if r["key"] == "rise")
    assert "ultra high" in [c["value"] for c in rise["choices"]]
    assert v["size"]["shoe_sizes"]["womens"][-1] == "15"
    labels = json.dumps(v)
    for uk in ("Colour", 'colour"', "Grey", "Multicolour"):
        assert f'"label": "{uk}' not in labels
    fams = {f["key"]: f["label"] for f in v["colors"]["families"]}
    assert fams["grey"] == "Gray" and fams["multicolour"] == "Multicolor"
    temps = [s for s in v["care"]["symbols"] if s["row"] == "temperature"]
    assert [s["word"] for s in temps][:4] == ["Hand", "Cold", "Warm", "Hot"]
    assert v["care"]["turns_off"]["hand"] == ["normal", "perm", "gentle"]


# --- size ----------------------------------------------------------------------------


def test_clean_size_by_system() -> None:
    assert review.clean_size(
        {"system": "letter", "label": "xxl", "length": "tall"}, "top"
    ) == {
        "kind": "top", "label": "2XL", "system": "letter", "length": "tall",
        "cut": "tall",
    }  # fmt: skip
    num = review.clean_size({"system": "numeric", "label": "18", "region": "UK"}, "top")
    assert (num["label"], num["region"], num["cut"]) == ("18", "UK", "n/a")
    pants = review.clean_size(
        {"system": "waist-inseam", "waist": 32, "inseam": 30, "length": "tall"},
        "bottom",
    )
    assert pants["label"] == "32x30" and "length" not in pants  # inseam is length
    shoe = review.clean_size(
        {"system": "shoe", "label": "15", "gender": "womens", "width": "wide"}, "shoes"
    )
    assert shoe["system"] == "shoe-us" and shoe["brand_size_note"] == "W"
    kid = review.clean_size(
        {"system": "shoe", "label": "4y", "gender": "kids", "region": "EU"}, "shoes"
    )
    assert kid["label"] == "4y" and kid["region"] == "US"
    eu = review.clean_size({"system": "shoe", "label": "41.5", "region": "EU"}, "shoes")
    assert eu["system"] == "shoe-eu"
    one = review.clean_size({"system": "one-size", "length": "tall"}, "accessory")
    assert one["label"] == "One size" and "length" not in one
    other = review.clean_size({"system": "other", "label": "0/3M"}, "other")
    assert other["system"] == "other" and other["label"] == "0/3M"
    # Length only where the kind has one.
    socks = review.clean_size(
        {"system": "letter", "label": "M", "length": "tall"}, "socks"
    )
    assert "length" not in socks
    assert review.clean_size(None, "top") is None
    assert "object" in bad(review.clean_size, "M", "top")
    assert "how" in bad(review.clean_size, {"label": "M"}, "top")
    assert "letter" in bad(review.clean_size, {"system": "letter", "label": "Q"}, "top")
    assert "number" in bad(review.clean_size, {"system": "numeric", "label": "x"}, None)
    assert "waist" in bad(
        review.clean_size, {"system": "waist-inseam", "waist": 99, "inseam": 30}, None
    )
    assert "inseam" in bad(
        review.clean_size, {"system": "waist-inseam", "waist": 32, "inseam": 9}, None
    )
    assert "shoe" in bad(review.clean_size, {"system": "shoe", "label": "16"}, None)
    assert "shoe" in bad(
        review.clean_size, {"system": "shoe", "label": "x", "region": "UK"}, None
    )
    assert "printed" in bad(review.clean_size, {"system": "other", "label": ""}, None)


def test_size_conversions_and_labels() -> None:
    assert review.convert("18", "numeric", None, "UK") == "22"
    assert review.convert("18", "numeric", None, "EU") == "50"
    assert review.convert("8", "shoe", "womens", "EU") == "38.5"
    assert review.convert("8", "shoe", "womens", "US") == "8"
    assert review.convert("x", "shoe", "womens", "UK") is None
    assert review.convert("4C", "shoe", "kids", "UK") is None

    def picked(raw: str, kind: str) -> Any:
        return review.size_from(prefill.normalize_size(raw), kind)

    assert picked("L Tall", "dress") == {
        "system": "letter",
        "label": "L",
        "length": "tall",
    }
    assert picked("32x30", "bottom") == {
        "system": "waist-inseam",
        "waist": 32,
        "inseam": 30,
    }
    assert picked("8.5 W", "shoes")["width"] == "wide"
    assert picked("18", "top")["system"] == "numeric"
    assert review.size_from(None, "top") is None
    assert review.size_from({"system": "waist-inseam", "label": "bad"}, "bottom") == {
        "system": "other",
        "label": "bad",
    }


def test_wardrobe_keeps_structured_size_extras(hass: HomeAssistant) -> None:
    w = SimpleNamespace()
    clean = wardrobe.Wardrobe.clean_size(w, {  # type: ignore[arg-type]
        "label": "15", "system": "shoe-us", "cut": "n/a", "gender": "womens",
        "width": "wide", "region": "US", "waist": True, "inseam": 99, "kind": "shoes",
        "bogus": 1,
    })  # fmt: skip
    assert clean == {
        "label": "15", "system": "shoe-us", "cut": "n/a", "brand_size_note": None,
        "region": "US", "gender": "womens", "width": "wide", "kind": "shoes",
    }  # fmt: skip


# --- colors, materials, shape --------------------------------------------------------


def test_colors_materials_and_shape() -> None:
    assert review.color_from_text("Estate Green") == {"family": "green", "shade": None}
    assert review.color_from_text("Heather Grey")["family"] == "grey"
    assert review.color_from_text("Navy")["shade"] == "navy"
    assert review.color_from_text("Zzz") is None
    colors = review.clean_colors([
        {"family": "green", "name": "Estate Green"}, {"family": "blue", "shade": "navy"},
        {"family": "green"},  # the same again: ignored
    ])  # fmt: skip
    assert [c["family"] for c in colors] == ["green", "blue"]
    assert colors[0]["name"] == "Estate Green"
    assert "shade" in bad(review.clean_colors, [{"family": "red", "shade": "navy"}])
    assert "Pick a color" in bad(review.clean_colors, [{"family": "tartan"}])
    four = [{"family": f} for f in ("red", "blue", "green", "black")]
    assert "up to 3" in bad(review.clean_colors, four)
    assert "list" in bad(review.clean_colors, "red")
    mats = review.clean_materials(
        [{"name": "cotton", "percent": 95}, {"name": "spandex blend", "percent": 5}]
    )
    assert mats[1] == {"name": "spandex blend", "percent": 5}
    assert review.clean_materials(["merino"]) == [{"name": "merino", "percent": None}]
    assert "100" in bad(
        review.clean_materials, [{"name": "cotton", "percent": 50}, {"name": "silk"}]
    )
    assert "Not a material" in bad(review.clean_materials, ["unobtanium"])
    assert "whole" in bad(review.clean_materials, [{"name": "silk", "percent": 0}])
    five = ["cotton", "silk", "wool", "linen", "down"]
    assert "up to 4" in bad(review.clean_materials, five)
    assert review.clean_shape({"rise": "ultra high", "fit": None}, "bottom") == {
        "rise": "ultra high"
    }
    assert "doesn't apply" in bad(review.clean_shape, {"rise": "high"}, "top")
    assert review.shape_from_name("High-Rise Wide Leg Jeans", "bottom") == {
        "rise": "high", "leg_shape": "wide-leg",
    }  # fmt: skip
    assert review._blend_percents("95% cotton, 5% spandex", ["cotton", "spandex blend"])


# --- care symbols --------------------------------------------------------------------


def test_care_symbols_rules_and_words() -> None:
    codes = review.clean_care_symbols(
        ["nodryclean", "w30", "gentle", "nobleach", "tlow", "noiron"]
    )
    assert codes == ["w30", "gentle", "nobleach", "tlow", "noiron", "nodryclean"]
    assert review.care_text(codes) == (
        "Machine wash cold (30°C), gentle cycle; do not bleach; tumble dry low; "
        "do not iron; do not dry clean"
    )
    assert "one symbol per row" in bad(review.clean_care_symbols, ["w30", "w40"])
    assert "contradict" in bad(review.clean_care_symbols, ["hand", "gentle"])
    assert "contradict" in bad(review.clean_care_symbols, ["noiron", "nosteam"])
    assert "Unknown" in bad(review.clean_care_symbols, ["w31"])
    assert "list" in bad(review.clean_care_symbols, "w30")
    # Add-ons sit beside a pick in their row.
    assert review.clean_care_symbols(["line", "shade"]) == ["line", "shade"]
    assert review.care_symbols_from_text(
        "Machine wash warm; do not tumble dry; line dry in shade"
    ) == ["w40", "notumble", "line", "shade"]
    assert review.care_symbols_from_text("Dry clean only") == ["nowash", "dryclean"]
    assert review.care_symbols_from_text("Hand wash, lay flat to dry") == [
        "hand",
        "flat",
    ]
    assert review.care_symbols_from_text("") == []
    assert review.care_text([]) is None


# --- house brands and suggestions ----------------------------------------------------


def test_house_brand_fills_brand_from_the_store() -> None:
    assert house_brand("lands_end") == "Lands' End"
    assert house_brand("amazon") is None
    card = stored_card("c", "Tall FeatherFree Vest", "lands_end", color="Estate Green")
    fields = prefill.extracted(card)
    assert fields["brand"] == {"value": "Lands' End", "source": "store"}
    card["brand"] = "Other"
    assert prefill.extracted(card)["brand"]["source"] == "email"


async def test_card_view_has_structured_values_and_closet_options(
    hass: HomeAssistant,
) -> None:
    hub = await setup(hass)
    for n in range(2):
        g = make(hub, f"Old vest {n}", "outerwear", owner=SAM)
        g.brand = "Lands' End"
        g.size = {"label": "XL", "system": "letter", "cut": "tall", "length": "tall"}
        g.description = {**(g.description or {}), "colors": [{"name": "green"}]}
    c = add(hub, "v1", "Tall FeatherFree Quilted Insulated Vest", color="Estate Green",
            size="XL", care="Machine wash cold, tumble dry low", owner=SAM)  # fmt: skip
    view = hub.purchases.view(c)
    s = view["review_structured"]
    values = {k: v["value"] for k, v in s["values"].items()}
    assert values["kind"] == "outerwear"
    assert values["size"] == {"system": "letter", "label": "XL", "length": "tall"}
    assert values["colors"] == [
        {"family": "green", "shade": None, "name": "Estate Green"}
    ]
    assert values["care_symbols"] == ["w30", "tlow"]
    assert s["values"]["shape"]["value"]["warmth"] == "mid"
    assert s["options"]["brand"][0] == "Lands' End"
    assert s["options"]["size"][0]["label"] == "XL Tall"
    assert s["options"]["basis"] == "brand and kind"
    assert hub.snapshot()["review_vocabulary"]["version"] == 1


# --- purchases/new_garment with `review` ---------------------------------------------


async def test_new_garment_saves_structured_review(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    add(hub, "c1", "Tall FeatherFree Quilted Insulated Vest", size="XL", owner=SAM)
    admin = Client(await hass_ws_client(hass))
    info = (await admin("api_info"))["result"]
    caps = set(info["capabilities"])
    assert {"review_suggestions", "structured_review", "care_symbols"} <= caps
    assert "purchase_reread" not in caps  # no mailbox connected
    review_values = {
        "kind": "outerwear",
        "size": {"system": "letter", "label": "XL", "length": "tall"},
        "colors": [{"family": "green", "shade": "forest", "name": "Estate Green"}],
        "pattern": "solid",
        "materials": [{"name": "nylon", "percent": None}, {"name": "down"}],
        "shape": {"hood": "none", "warmth": "mid"},
        "care_symbols": ["w30", "gentle", "nobleach", "tlow", "noiron", "nodryclean"],
    }
    with patch(GEN, NO_AI):
        g = (await admin("purchases/new_garment", card_id="c1", owner=SAM,
                         size="M", care="accept", fields={"brand": "Lands' End"},
                         review=review_values))["result"]  # fmt: skip
    garment = hub.catalog.garments[g["id"]]
    assert garment.size["label"] == "XL" and garment.size["length"] == "tall"
    assert garment.brand == "Lands' End"
    assert garment.description["type"] == "outerwear"
    assert garment.description["colors"][0]["name"] in ("forest", "green")
    assert garment.description["material"] == ["nylon", "down"]
    assert garment.description["warmth"] == 3
    assert garment.details["care_symbols"][0] == "w30"
    assert garment.details["colors"][0]["name"] == "Estate Green"
    assert garment.care.startswith("Machine wash cold (30°C), gentle cycle")
    assert garment.description_provenance["colors"] == "user"
    assert g["details"]["materials"][1]["name"] == "down"
    # Contradicting symbols are refused with the field named.
    add(hub, "c2", "Another vest", owner=SAM)
    refused = await admin("purchases/new_garment", card_id="c2", owner=SAM,
                          review={"care_symbols": ["hand", "gentle"]})  # fmt: skip
    assert refused["success"] is False
    assert refused["error"]["code"] == "invalid_review_value"
    assert "contradict" in refused["error"]["message"]
    assert "c2" in hub.catalog.purchases  # nothing was added
    # A garment saved and loaded again keeps its details.
    again = Garment.from_dict(garment.to_dict())
    assert again.details == garment.details


async def test_member_can_send_review_for_themselves(
    hass: HomeAssistant, hass_ws_client
) -> None:
    from .test_v0316 import member_clients  # noqa: PLC0415

    hub = await setup(hass, app_access="household")
    hub.catalog.purchases["m1"] = stored_card("m1", "Wow Jeans", "old_navy", owner=ALEX)
    _admin, kid = await member_clients(hass, hass_ws_client)
    with patch(GEN, NO_AI):
        g = (await kid("purchases/new_garment", card_id="m1", care="later",
                       review={"kind": "bottom", "size": {
                           "system": "waist-inseam", "waist": 30, "inseam": 32},
                           "shape": {"rise": "ultra high"}}))["result"]  # fmt: skip
    assert g["owner"] == ALEX and g["size"]["label"] == "30x32"
    assert hub.catalog.garments[g["id"]].description["rise"] == "ultra high"


# --- reading an email again ----------------------------------------------------------


@pytest.fixture
def mail() -> Any:
    """The recorded order emails, the mocked AI Task and no photo downloads."""
    server = mailbox_of("amazon_multi.eml", "old_navy.eml", "old_navy_shipped.eml")
    with (
        patch.object(mailbox, "_create_client", server),
        patch.object(extract, "_generate_data", AsyncMock(
            side_effect=lambda hass, **kw: ai_answer(**kw))),
        patch.object(importer, "_resolve", AsyncMock(side_effect=OSError("offline"))),
    ):  # fmt: skip
        yield server


async def test_reread_fills_a_card_whose_look_call_failed(
    hass: HomeAssistant, mail: FakeImap, hass_ws_client
) -> None:
    fake = mail
    hub = await setup_hub(hass)
    await hub.purchases.async_check(manual=True)
    jeans = cards_by_name(hub)["High-Waisted Wow Jeans"]
    color = jeans["color"]
    assert color
    jeans["color"] = None  # as if the look call had failed on import
    jeans["size"] = None
    admin = Client(await hass_ws_client(hass))
    assert "purchase_reread" in (await admin("api_info"))["result"]["capabilities"]
    res = (await admin("purchases/reread", card_ids=[jeans["id"]]))["result"]
    assert res["cards"] == 1 and res["found"] == 2  # the order and shipping emails
    assert any(c[0] == "UID SEARCH" and c[1] == "HEADER" for c in fake.commands)
    assert jeans["color"] == color and jeans["size"]
    # Every waiting card when none are named; a card with no email finds nothing.
    assert (await admin("purchases/reread"))["result"]["cards"] >= 1
    hub.catalog.purchases["x"] = {
        **stored_card("x", "No email", "old_navy"),
        "source_message_id": None,
    }
    res = (await admin("purchases/reread", card_ids=["x"]))["result"]
    assert res["found"] == 0


async def test_reread_needs_a_mailbox_and_an_ai(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    with pytest.raises(Exception, match="Connect purchase emails"):
        await hub.purchases.async_reread()


# --- extract: the look call is retried and logged ------------------------------------


async def test_look_call_retried_then_logged(caplog: pytest.LogCaptureFixture) -> None:
    with patch.object(extract, "_ask", AsyncMock(side_effect=RuntimeError("busy"))):
        rows = await extract._look(None, "ai_task.x", "p", ["Vest"], None)
    assert rows == [{}]
    assert "Couldn't read colour and size" in caplog.text

    answers = [RuntimeError("busy"), {"items": [{"name": "Vest", "colour": "Green"}]}]

    async def flaky(*args: Any) -> Any:
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a

    with patch.object(extract, "_ask", side_effect=flaky):
        rows = await extract._look(None, "ai_task.x", "p", ["Vest"], None)
    assert rows[0]["colour"] == "Green"


async def test_combined_answer_without_look_asks_the_look_call() -> None:
    asked: list[str] = []

    async def ask(hass: Any, entity: str, prompt: str, name: str, hook: Any) -> Any:
        asked.append(name)
        if name == "item":
            return {"items": [{"name": "Vest", "is_apparel": True, "colour": ""}]}
        if name == "item_fabric":
            return {"items": [{"name": "Vest", "material": "nylon"}]}
        return {"items": [{"name": "Vest", "colour": "Estate Green", "size": "XL"}]}

    with patch.object(extract, "_ask", side_effect=ask):
        rows = await extract._details(
            None, "ai_task.x", "p", ["Vest"], clothing_only=True, hook=None
        )
    assert asked == ["item", "item_fabric", "item_look"]
    assert rows[0]["colour"] == "Estate Green" and rows[0]["material"] == "nylon"

"""v0.3.29: the review's pickers on a garment's page (`garment_structured`).

Heather 2026-12-23: the garment page's pickers opened without what was chosen
and didn't match the review's; saving could wipe values.
"""

from __future__ import annotations

from homeassistant.core import HomeAssistant

from custom_components.laundry_hub import review

from .test_app_api import ALEX, SAM, Client
from .test_v037 import setup

VEST = {
    "kind": "outerwear",
    "size": {"system": "letter", "label": "XL", "length": "tall"},
    "colors": [{"family": "green", "shade": None, "name": "Estate Green"}],
    "pattern": "solid",
    "materials": [{"name": "polyester", "percent": None}],
    "shape": {"hood": "none", "warmth": "mid", "sleeve_length": "sleeveless"},
    "care_symbols": ["w30", "gentle", "nonchlor", "tlow", "nodryclean"],
}


def _vest(hub, owner: str = SAM):
    g = hub.enroll(uid=None, name="FeatherFree Quilted Insulated Vest", owner=owner)
    review.apply(g, review.clean(VEST))
    g.description["neckline"] = "collared"  # an AI row outerwear doesn't pick
    g.description["fit"] = "regular"
    return g


async def test_garment_opens_with_what_the_review_saved(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    g = _vest(hub)
    admin = Client(await hass_ws_client(hass))
    assert "garment_structured" in (await admin("api_info"))["result"]["capabilities"]
    data = (await admin("data"))["result"]
    view = next(x for x in data["garments"] if x["id"] == g.id)
    s = view["structured"]
    assert s["kind"] == "outerwear"
    assert s["size"] == {"system": "letter", "label": "XL", "length": "tall"}
    assert s["colors"] == [{"family": "green", "shade": None, "name": "Estate Green"}]
    assert s["materials"] == [{"name": "polyester", "percent": None}]
    assert s["shape"] == {
        "hood": "none",
        "warmth": "mid",
        "sleeve_length": "sleeveless",
    }
    assert s["care_symbols"] == VEST["care_symbols"]
    # Saving it unchanged changes nothing (no field locked, nothing wiped).
    before = (g.to_dict(), dict(g.description_provenance))
    g.description_provenance["fit"] = "ai"
    res = await admin("garment/structured", garment_id=g.id, review=s)
    assert res["success"], res
    assert review.changed_sections(g, review.clean(s)) == []
    assert g.size == before[0]["size"] and g.details == before[0]["details"]
    assert g.description_provenance["fit"] == "ai"


async def test_only_what_changed_is_saved_and_emptying_clears(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    g = _vest(hub)
    g.description_provenance["neckline"] = "ai"
    admin = Client(await hass_ws_client(hass))
    s = review.values_of(g)
    s["colors"] = [{"family": "blue", "shade": "navy"}]
    s["care_symbols"] = []
    s["size"] = {"system": "letter", "label": "L", "length": "regular"}
    res = await admin("garment/structured", garment_id=g.id, review=s)
    assert res["success"], res
    assert g.description["colors"][0]["name"] in ("navy", "blue")
    assert g.details["colors"] == [{"family": "blue", "shade": "navy", "name": None}]
    assert g.size["label"] == "L" and g.size["length"] == "regular"
    assert "care_symbols" not in g.details and g.care is None
    # Untouched sections keep their values and provenance.
    assert g.details["materials"] == [{"name": "polyester", "percent": None}]
    assert g.description["neckline"] == "collared"
    assert g.description_provenance["neckline"] == "ai"
    # Clearing a Fit & shape row clears it in the description too.
    s = review.values_of(g)
    s["shape"] = {"hood": "none"}
    assert (await admin("garment/structured", garment_id=g.id, review=s))["success"]
    assert g.description["sleeve_length"] is None and g.description["warmth"] is None
    assert g.details["shape"] == {"hood": "none"}


async def test_old_and_ai_values_open_in_the_pickers(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    g = hub.enroll(uid=None, name="Red polo", owner=SAM)
    g.description = {
        "type": "top",
        "colors": [{"name": "navy", "hex": "#1F2A44"}],
        "material": ["cotton", "spandex blend"],
        "fit": "relaxed",
        "rise": "n/a",
        "pattern": "solid",
        "neckline": "henley-ish",  # not one of the row's choices: left out
    }
    g.size = {"label": "Large", "system": "other", "cut": "n/a"}
    s = review.values_of(g)
    assert s["colors"] == [{"family": "blue", "shade": "navy", "name": None}]
    assert [m["name"] for m in s["materials"]] == ["cotton", "spandex blend"]
    assert s["shape"] == {"fit": "relaxed"}
    assert s["size"] == {"system": "other", "label": "Large"}
    review.clean(s)  # every section opens valid
    g.size = {"label": "32x30", "system": "waist-inseam", "cut": "regular"}
    g.description["type"] = "bottom"
    assert review.values_of(g)["size"] == {
        "system": "waist-inseam",
        "waist": 32,
        "inseam": 30,
    }
    g.size = {"label": "8.5", "system": "shoe-us", "cut": "n/a"}
    g.description["type"] = "shoes"
    assert review.values_of(g)["size"]["system"] == "shoe"


async def test_members_change_only_their_own_sizes(
    hass: HomeAssistant, hass_ws_client
) -> None:
    from .test_v0316 import member_clients  # noqa: PLC0415

    hub = await setup(hass, app_access="household")
    mine = _vest(hub, owner=ALEX)
    _admin, kid = await member_clients(hass, hass_ws_client)
    s = review.values_of(mine)
    s["size"] = {"system": "letter", "label": "M", "length": "tall"}
    assert (await kid("garment/structured", garment_id=mine.id, review=s))["success"]
    assert mine.size["label"] == "M"
    s["colors"] = [{"family": "red"}]
    refused = await kid("garment/structured", garment_id=mine.id, review=s)
    assert refused["success"] is False
    assert mine.details["colors"][0]["family"] == "green"
    bad = await kid("garment/structured", garment_id=mine.id,
                    review={**s, "care_symbols": ["hand", "gentle"]})  # fmt: skip
    assert bad["success"] is False and bad["error"]["code"] == "invalid_review_value"

"""v0.3.7: care suggestions, so reviewing purchase cards never waits on a bin."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
import pytest

from custom_components.laundry_hub.care import TO_CONFIRM

from .test_app_api import SAM, Client
from .test_v026 import setup as _setup, stored_card
from .test_v031 import make
from .test_v036 import notify

GEN = "custom_components.laundry_hub.describe._generate_data"


async def setup(hass: HomeAssistant, **options: Any) -> Any:
    return await _setup(hass, connected=False, **options)


@pytest.fixture(autouse=True)
def _now(freezer) -> None:
    freezer.move_to("2026-11-30 20:00:00+00:00")


def zone(hub: Any, kind: str, name: str) -> str:
    return next(z.id for z in hub.zones_of(kind) if z.name == name)


def bin_id(hub: Any, name: str) -> str:
    return zone(hub, "wash_bin", name)


def dry_id(hub: Any, name: str) -> str:
    return zone(hub, "dry_type", name)


def card(hub: Any, cid: str, name: str, **kw: Any) -> dict[str, Any]:
    c = stored_card(cid, name, "lands_end", owner=SAM, **kw)
    hub.catalog.purchases[cid] = c
    return c


def ai(answer: dict[str, Any], seen: list[dict[str, Any]] | None = None) -> Any:
    async def fake(_hass: Any, **kwargs: Any) -> Any:
        if seen is not None:
            seen.append(kwargs)
        return SimpleNamespace(data=answer)

    return fake


def described(
    hub: Any, name: str, color: str, material: str, kind: str, **kw: Any
) -> Any:
    g = make(hub, name, "top", subtype=kind, **kw)
    g.description = {
        **g.description,
        "colors": [{"name": color}],
        "material": [material],
    }
    g.care_status = TO_CONFIRM
    return g


async def test_review_accepts_a_card_with_no_care_input(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    card(hub, "c1", "Supima tee", color="Red")
    client = Client(await hass_ws_client(hass))
    with patch(
        GEN, ai({"wash_bin": "Reds", "dry_type": "Hang rod", "confidence": 0.9})
    ):
        res = await client("purchases/new_garment", card_id="c1")
    g = res["result"]
    assert g["care_status"] == "confirmed"
    assert g["wash_bin"] == bin_id(hub, "Reds") and g["dry_type"] == dry_id(
        hub, "Hang rod"
    )
    s = g["care_suggestion"]
    assert s["source"] == "ai" and s["confidence"] == 0.9
    assert s["label"] == "Reds · Hang rod"
    # Accepting a low-confidence suggestion still leaves it to confirm.
    card(hub, "c2", "Mystery top")
    with patch(GEN, ai({"wash_bin": "Colors", "dry_type": "Dryer", "confidence": 0.4})):
        g2 = (await client("purchases/new_garment", card_id="c2"))["result"]
    assert g2["care_status"] == "to_confirm"
    # An explicit choice confirms; a different bin from the suggestion teaches a rule.
    card(hub, "c3", "Wool sweater", color="Grey")
    with patch(GEN, AsyncMock(side_effect=RuntimeError("no AI"))):
        g3 = (await client("purchases/new_garment", card_id="c3",
                           care={"wash_bin": bin_id(hub, "Delicates"),
                                 "dry_type": dry_id(hub, "Lay flat")}))["result"]  # fmt: skip
    assert g3["care_status"] == "confirmed" and g3["wash_bin"] == bin_id(
        hub, "Delicates"
    )


async def test_suggestion_mapping_from_colour_material_and_care_text(
    hass: HomeAssistant,
) -> None:
    hub = await setup(hass)
    care = hub.care
    seen: list[dict[str, Any]] = []
    facts = {"name": "Silk blouse", "brand": "Everlane", "colors": ["white"],
             "material": ["silk"], "care": "Hand wash cold. Line dry.", "kind": "blouse"}  # fmt: skip
    with patch(
        GEN,
        ai({"wash_bin": "Delicates", "dry_type": "Hang rod", "confidence": 0.85}, seen),
    ):
        s = await care.async_suggest(facts)
    assert (s["wash_bin"], s["dry_type"], s["source"]) == (
        bin_id(hub, "Delicates"),
        dry_id(hub, "Hang rod"),
        "ai",
    )
    text = seen[0]["instructions"]
    for part in ("Darks", "Lights & whites", "Hang rod", "Lay flat", "white", "silk",
                 "Hand wash cold. Line dry.", "Everlane", "blouse"):  # fmt: skip
        assert part in text
    # A name the household doesn't have falls back to the local guess.
    with patch(GEN, ai({"wash_bin": "Whites", "dry_type": "Rack", "confidence": 1})):
        s = await care.async_suggest(facts)
    assert s["source"] == "local" and s["wash_bin"] == bin_id(hub, "Delicates")
    assert s["dry_type"] == dry_id(hub, "Hang rod")
    # Local guesses: colour families, wool lays flat, tumble care.
    local = care.local
    assert local({"colors": ["navy"]})["wash_bin"] == bin_id(hub, "Darks")
    assert local({"colors": ["burgundy"]})["wash_bin"] == bin_id(hub, "Reds")
    assert local({"colors": ["cream"]})["wash_bin"] == bin_id(hub, "Lights & whites")
    wool = local({"colors": ["grey"], "material": ["wool"]})
    assert wool["wash_bin"] == bin_id(hub, "Delicates")
    assert wool["dry_type"] == dry_id(hub, "Lay flat")
    tumble = local({"colors": ["black"], "care": "Machine wash. Tumble dry low."})
    assert tumble["dry_type"] == dry_id(hub, "Dryer") and tumble["confidence"] == 0.6
    unknown = local({})
    assert unknown["source"] == "default" and unknown["confidence"] < 0.75


async def test_decide_later_status_and_count(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    card(hub, "c1", "Navy chinos", color="Navy")
    client = Client(await hass_ws_client(hass))
    with patch(GEN, ai({"wash_bin": "Darks", "dry_type": "Dryer", "confidence": 0.95})):
        g = (await client("purchases/new_garment", card_id="c1", care="later"))[
            "result"
        ]
    assert g["care_status"] == "to_confirm"
    assert g["wash_bin"] == bin_id(hub, "Darks")  # the suggestion is used meanwhile
    assert g["care_suggestion"]["label"] == "Darks · Dryer"
    data = (await client("data"))["result"]
    listed = [x for x in data["garments"] if x["care_status"] == "to_confirm"]
    assert [x["id"] for x in listed] == [g["id"]]
    assert [x.id for x in hub.care.to_confirm(SAM)] == [g["id"]]
    # Nothing blocks: it can still go to the laundry, sorted by the suggestion.
    assert f"in_wash:{bin_id(hub, 'Darks')}" in hub.available_actions(
        hub.catalog.garments[g["id"]]
    )


async def test_first_station_tap_asks(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    sent = await notify(hass, hub)
    g = described(hub, "Red tee", "red", "cotton", "t-shirt")
    hub.care.apply(g, hub.care.suggest(hub.care.facts(g)), accept=False)
    await hub.async_handle_tap("laundry", g.uids[0], "auto")
    await hass.async_block_till_done()
    assert g.state == "in_wash"
    assert (
        len(sent) == 1
        and sent[0]["message"] == "Red tee: Reds · Dryer (suggested) — right?"
    )
    actions = [a["action"] for a in sent[0]["data"]["actions"]]
    assert actions == [f"LH_CARE|{g.id}|yes", f"LH_CARE|{g.id}|change"]
    # Asked once only.
    g.state = "put_away"
    await hub.async_handle_tap("laundry", g.uids[0], "auto")
    await hass.async_block_till_done()
    assert len(sent) == 1
    hass.bus.async_fire("mobile_app_notification_action", {"action": actions[0]})
    await hass.async_block_till_done()
    assert g.care_status == "confirmed" and hub.catalog.care_rules == []


async def test_phone_tap_into_another_bin_learns_silently_with_undo(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    sent = await notify(hass, hub)
    g = described(hub, "Red tee", "red", "cotton", "t-shirt")
    hub.care.apply(g, hub.care.suggest(hub.care.facts(g)), accept=False)
    assert g.wash_bin == bin_id(hub, "Reds")
    client = Client(await hass_ws_client(hass))
    darks = bin_id(hub, "Darks")
    res = await client("tap", uid=g.uids[0], source="phone", action=f"in_wash:{darks}")
    assert res["success"], res
    await hass.async_block_till_done()
    # v0.3.8: the bin answers the wash bin only; the dry type is still open.
    assert g.wash_bin == darks and g.care_status == "to_confirm"
    assert hub.care.confirmed_fields(g) == {"wash_bin": True, "dry_type": False}
    assert len(hub.catalog.care_rules) == 1
    assert sent[0]["message"] == "Got it: Red tee goes in Darks from now on."
    undo = sent[0]["data"]["actions"][0]["action"]
    assert undo == f"LH_CARE|{g.id}|undo"
    hass.bus.async_fire("mobile_app_notification_action", {"action": undo})
    await hass.async_block_till_done()
    assert g.wash_bin == bin_id(hub, "Reds") and g.care_status == "to_confirm"
    assert hub.catalog.care_rules == []


async def test_bulk_accept_high_confidence(hass: HomeAssistant, hass_ws_client) -> None:
    hub = await setup(hass)
    sure = described(hub, "Navy tee", "navy", "cotton", "t-shirt")
    hub.care.apply(sure, {"wash_bin": bin_id(hub, "Darks"), "dry_type": dry_id(hub, "Dryer"),
                          "confidence": 0.9, "source": "ai"}, accept=False)  # fmt: skip
    unsure = described(hub, "Odd top", "teal", "rayon", "top")
    hub.care.apply(unsure, hub.care.local({}), accept=False)
    other = described(hub, "Grey hoodie", "grey", "cotton", "hoodie")
    hub.care.apply(other, hub.care.local({}), accept=False)
    client = Client(await hass_ws_client(hass))
    res = (await client("care/bulk_confirm", accept_high=True))["result"]
    assert res["done"] == [sure.id] and len(res["to_confirm"]) == 2
    assert sure.care_status == "confirmed" and unsure.care_status == "to_confirm"
    # Per-row chips: an explicit bin for one item.
    res = (await client("care/bulk_confirm", items=[
        {"garment_id": unsure.id, "wash_bin": bin_id(hub, "Colors")}]))["result"]  # fmt: skip
    assert res["done"] == [unsure.id] and unsure.wash_bin == bin_id(hub, "Colors")
    assert len(res["to_confirm"]) == 1


async def test_a_learned_rule_applies_to_the_next_similar_garment(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    first = described(hub, "Red tee", "red", "cotton", "t-shirt")
    hub.care.apply(first, hub.care.suggest(hub.care.facts(first)), accept=False)
    client = Client(await hass_ws_client(hass))
    res = (await client("care/confirm", garment_id=first.id,
                        wash_bin=bin_id(hub, "Colors"), dry_type=dry_id(hub, "Hang rod")))["result"]  # fmt: skip
    assert res["rule"]["text"] == "red cotton t-shirt → Colors · Hang rod"
    second = described(hub, "Another red tee", "red", "cotton", "t-shirt")
    seen: list[dict[str, Any]] = []
    with patch(
        GEN, ai({"wash_bin": "Reds", "dry_type": "Dryer", "confidence": 1}, seen)
    ):
        s = await hub.care.async_suggest(hub.care.facts(second))
    assert s["source"] == "rule" and seen == []  # the household's rule wins, no AI
    assert (s["wash_bin"], s["dry_type"]) == (
        bin_id(hub, "Colors"),
        dry_id(hub, "Hang rod"),
    )
    rules = (await client("care/rules"))["result"]["rules"]
    assert [r["text"] for r in rules] == ["red cotton t-shirt → Colors · Hang rod"]
    assert (await client("care/rule_delete", rule_id=rules[0]["id"]))["success"]
    assert hub.care.suggest(hub.care.facts(second))["source"] != "rule"


async def test_ai_never_receives_fit_or_weight(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    hub.fit._save_settings(SAM, weight_entity="sensor.sam_weight",
                           weight_samples=[{"date": "2026-11-30", "value": 81.7}],
                           measurements={"chest": 97.3, "waist": 84.1})  # fmt: skip
    g = described(hub, "Red tee", "red", "cotton", "t-shirt")
    g.fit_state = {"score": 63, "confidence": 0.8}
    g.size = {"label": "M"}
    seen: list[dict[str, Any]] = []
    with patch(
        GEN, ai({"wash_bin": "Reds", "dry_type": "Dryer", "confidence": 0.9}, seen)
    ):
        await hub.care.async_suggest(hub.care.facts(g))
    sent = seen[0]["instructions"] + repr(seen[0]["structure"].schema.keys())
    for secret in ("81.7", "97.3", "84.1", "63", "weight", "chest", "waist", "score"):
        assert secret not in sent
    assert "attachments" not in seen[0]

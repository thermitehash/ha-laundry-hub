"""v0.3.17: every write accepts `if_rev` / `if_revs` (capability `if_rev_all`).

The iPhone app sends `if_rev` with every queued write that names a record. Before
v0.3.17, "Tried — returning" (`tryon/from_card`) and some other writes added after
v0.2.3 refused it as an unknown key ("not a valid option at 'if_rev'").
"""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from custom_components.laundry_hub.const import DOMAIN

from .test_app_api import SAM, clients, setup
from .test_v026 import stored_card
from .test_v028 import CLIENT_ID

# Commands that only read (or preview): `if_rev` means nothing to them.
READS = {
    "outfit_card",  # v0.3.23
    "outfit_displays",  # v0.3.24
    "data",
    "subscribe",
    "changes",
    "api_info",
    "hello",
    "photo/url",
    "purchases/suggest",
    "purchases/check",
    "purchases/review_values",
    "garment/attach_cancel",
    "garment/list",
    "garment/from_photos",
    "unknown/link_candidates",
    "import_product_url",
    "import/preview",
    "import/screenshot",
    "suggest/get",
    "stats/get",
    "tryon/list",
    "tryon/read_label",
    "care/rules",
    "washer/power_candidates",
    "washer/devices",
    "washer/detect",
    "load/plan",
}


def _keys(schema: Any) -> set[str]:
    mapping = getattr(schema, "schema", None)
    if not isinstance(mapping, dict):  # probatio.All(Schema, ...)
        mapping = schema.validators[0].schema
    return {str(getattr(key, "schema", key)) for key in mapping}


async def test_every_write_accepts_if_rev(hass: HomeAssistant, hass_ws_client) -> None:
    await setup(hass)
    commands = {
        name.removeprefix(f"{DOMAIN}/"): schema
        for name, (_, schema) in hass.data["websocket_api"].items()
        if name.startswith(f"{DOMAIN}/")
    }
    assert set(commands) >= READS, READS - set(commands)
    missing = [
        name
        for name, schema in commands.items()
        if name not in READS and "if_rev" not in _keys(schema)
    ]
    assert not missing, missing


async def test_tried_returning_with_if_rev(hass: HomeAssistant, hass_ws_client) -> None:
    hub = await setup(hass)
    user = await hass.auth.async_create_user("Alex Kid", group_ids=["system-users"])
    refresh = await hass.auth.async_create_refresh_token(user, CLIENT_ID)
    member = (user, hass.auth.async_create_access_token(refresh))
    admin, _ = await clients(hass, hass_ws_client, member)
    info = (await admin("api_info"))["result"]
    assert {"if_rev", "if_rev_all"} <= set(info["capabilities"])
    for cid in ("c1", "c2"):
        hub.catalog.purchases[cid] = stored_card(cid, "Alegria Paloma", "zappos")
        hub.catalog.purchases[cid]["owner"] = SAM
    hub.revs.sync()
    rev = hub.revs.meta("purchase", "c1")["rev"]
    # Heather's tap: the app sends the card's rev. It used to fail validation.
    res = await admin("tryon/from_card", card_id="c1", if_rev=rev)
    assert res["success"], res
    assert res["result"]["tryon"]["outcome"] == "returning"
    # A card that moved on since the app last synced: nothing is written.
    stale = hub.revs.meta("purchase", "c2")["rev"]
    hub.catalog.purchases["c2"]["name"] = "Renamed elsewhere"
    hub.notify_changed()
    hub.revs.sync()
    assert hub.revs.meta("purchase", "c2")["rev"] != stale
    tryons = len(hub.catalog.tryons)
    res = await admin("tryon/from_card", card_id="c2", if_rev=stale)
    err = res["error"]
    assert err["code"] == "conflict" and err["kind"] == "purchase"
    assert err["record_id"] == "c2" and len(hub.catalog.tryons) == tryons
    # Without if_rev (the panel): unchanged.
    assert (await admin("tryon/from_card", card_id="c2"))["success"]

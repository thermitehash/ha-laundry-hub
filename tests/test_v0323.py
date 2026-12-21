"""v0.3.23: the outfit card, and outfit displays (a wall screen's own login)."""

from __future__ import annotations

import os
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest

from custom_components.laundry_hub.const import (
    CONF_OUTFIT_DISPLAYS,
    OUTFIT_CARD_JS,
    PANEL_STATIC_URL,
)
from custom_components.laundry_hub.panel import FRONTEND_DIR

from .test_app_api import ALEX, SAM, Client
from .test_v028 import CLIENT_ID
from .test_v031 import make, setup
from .test_wardrobe import jpeg


@pytest.fixture
async def screen(hass: HomeAssistant) -> Any:
    """A non-admin login that isn't linked to any person (the bath display)."""
    user = await hass.auth.async_create_user(
        "Master Bath Display", group_ids=["system-users"]
    )
    refresh = await hass.auth.async_create_refresh_token(user, CLIENT_ID)
    return user, hass.auth.async_create_access_token(refresh)


def wardrobe(hub: Any, hass: HomeAssistant) -> dict[str, Any]:
    items = {
        "sam_top": make(hub, "Navy cardigan", "top", worn_days_ago=10),
        "sam_top2": make(hub, "Red sweater", "top", worn_days_ago=12),
        "sam_jeans": make(hub, "Grey trousers", "bottom", worn_days_ago=10),
        "alex_top": make(hub, "Alex top", "top", owner=ALEX, worn_days_ago=10),
        "alex_jeans": make(hub, "Alex jeans", "bottom", owner=ALEX, worn_days_ago=9),
    }
    directory = hass.config.path("laundry_hub/photos")
    os.makedirs(directory, exist_ok=True)
    for g in items.values():
        for name in (f"{g.id}.jpg", f"{g.id}.thumb.jpg"):
            with open(os.path.join(directory, name), "wb") as file:  # noqa: ASYNC230
                file.write(jpeg())
        g.photos = [f"{g.id}.jpg"]
    return items


async def test_display_sees_and_answers_only_its_people(
    hass: HomeAssistant, hass_ws_client, hass_client_no_auth, screen
) -> None:
    hub = await setup(hass)  # App access stays "admins only"
    hass.states.async_set(SAM, "home", {"friendly_name": "Sam Smith"})
    items = wardrobe(hub, hass)
    hass.config_entries.async_update_entry(
        hass.config_entries.async_entries("laundry_hub")[0],
        options={
            **hub.options,
            CONF_OUTFIT_DISPLAYS: {screen[0].id: [SAM]},
        },
    )
    await hass.async_block_till_done()
    hub = hass.config_entries.async_entries("laundry_hub")[0].runtime_data
    display = Client(await hass_ws_client(hass, screen[1]))

    res = (await display("outfit_card", people=[SAM, ALEX]))["result"]
    sam, alex = res["people"]
    assert res["enabled"] is True
    assert alex == {"owner": ALEX, "allowed": False}
    assert sam["allowed"] and sam["name"] == "Sam"
    assert sam["answer"]["outfits"]  # made on the spot: there was none today
    shown = {gid for o in sam["answer"]["outfits"] for gid in o["garment_ids"]}
    assert shown <= {items["sam_top"].id, items["sam_top2"].id, items["sam_jeans"].id}
    assert set(sam["garments"]) == shown
    first = sam["answer"]["outfits"][0]
    garment = sam["garments"][first["garment_ids"][0]]
    assert garment["name"] and garment["thumb"]

    # A second load shows the stored answer (no new suggestion).
    again = (await display("outfit_card", people=[SAM]))["result"]["people"][0]
    assert again["answer"]["generated_at"] == sam["answer"]["generated_at"]

    # The display's login can load the thumbnails it was given ...
    client = await hass_client_no_auth()
    assert (await client.get(garment["thumb"])).status == 200
    # ... but nothing else in Laundry Hub.
    assert (await display("data"))["error"]["code"] == "unauthorized"
    assert (await display("suggest/get", owner=SAM))["error"]["code"] == "unauthorized"
    other = (
        await display("outfit_card/respond", owner=ALEX, outfit_id="x", response="wear")
    )["error"]
    assert other["code"] == "unauthorized"

    # Wear this, then Change to another outfit: only one stays chosen.
    outfits = sam["answer"]["outfits"]
    res = await display(
        "outfit_card/respond", owner=SAM, outfit_id=outfits[0]["id"], response="wear"
    )
    assert res["result"]["outfit"]["response"] == "wear"
    if len(outfits) > 1:
        await display(
            "outfit_card/respond",
            owner=SAM,
            outfit_id=outfits[1]["id"],
            response="wear",
        )
        latest = hub.suggest.latest[SAM]["outfits"]
        assert [o.get("response") for o in latest[:2]] == [None, "wear"]
    res = await display(
        "outfit_card/respond", owner=SAM, outfit_id=outfits[-1]["id"], response="skip"
    )
    assert res["result"]["outfit"]["response"] == "skip"


async def test_display_photo_access_is_limited_to_shown_outfits(
    hass: HomeAssistant, hass_ws_client, hass_client, screen
) -> None:
    hub = await setup(hass, outfit_displays={})
    items = wardrobe(hub, hass)
    hass.config_entries.async_update_entry(
        hass.config_entries.async_entries("laundry_hub")[0],
        options={**hub.options, CONF_OUTFIT_DISPLAYS: {screen[0].id: [SAM]}},
    )
    await hass.async_block_till_done()
    display = Client(await hass_ws_client(hass, screen[1]))
    await display("outfit_card", people=[SAM])
    client = await hass_client(screen[1])
    alex = items["alex_top"].id
    resp = await client.get(f"/api/laundry_hub/photos/{alex}.thumb.jpg")
    assert resp.status == 404  # not one of the display's people


async def test_members_and_admins(hass: HomeAssistant, hass_ws_client, screen) -> None:
    hub = await setup(hass, app_access="household")
    hass.states.async_set(ALEX, "home", {"user_id": screen[0].id})  # a member now
    wardrobe(hub, hass)
    member = Client(await hass_ws_client(hass, screen[1]))
    res = (await member("outfit_card", people=[ALEX, SAM]))["result"]["people"]
    assert [p["allowed"] for p in res] == [True, False]
    admin = Client(await hass_ws_client(hass))
    res = (await admin("outfit_card", people=[ALEX, SAM, "person.ghost"]))["result"]
    assert [p["allowed"] for p in res["people"]] == [True, True, False]
    info = (await admin("api_info"))["result"]
    assert "outfit_card" in info["capabilities"]


async def test_wardrobe_off(hass: HomeAssistant, hass_ws_client) -> None:
    await setup(hass, wardrobe_enabled=False)
    admin = Client(await hass_ws_client(hass))
    res = (await admin("outfit_card", people=[SAM]))["result"]
    assert res == {"enabled": False, "people": []}


async def test_options_step_saves_grants_and_settings_keep_them(
    hass: HomeAssistant, hass_admin_user, screen
) -> None:
    hub = await setup(hass)
    entry = hass.config_entries.async_entries("laundry_hub")[0]
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    assert "outfit_displays" in result["menu_options"]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "outfit_displays"}
    )
    keys = [str(k) for k in result["data_schema"].schema]
    assert keys == ["Master Bath Display"]  # non-admin users only
    assert hass_admin_user.is_admin
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"Master Bath Display": [SAM, ALEX]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_OUTFIT_DISPLAYS] == {screen[0].id: [SAM, ALEX]}
    assert entry.options["wardrobe_enabled"] is True  # the rest kept
    # Re-opening shows the current people.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "outfit_displays"}
    )
    key = next(iter(result["data_schema"].schema))
    assert key.description == {"suggested_value": [SAM, ALEX]}
    # Saving Main settings keeps the grants.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "settings"}
    )
    defaults = {
        str(k): k.default() for k in result["data_schema"].schema if callable(k.default)
    }
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], defaults
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options[CONF_OUTFIT_DISPLAYS] == {screen[0].id: [SAM, ALEX]}
    assert hub is not None
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


def test_card_file_is_served_with_the_panel() -> None:
    assert (FRONTEND_DIR / OUTFIT_CARD_JS).is_file()
    assert PANEL_STATIC_URL == "/laundry_hub_static"

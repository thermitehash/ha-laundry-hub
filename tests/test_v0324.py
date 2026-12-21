# ruff: noqa: F811  (the screen fixture is imported from test_v0323)
"""v0.3.24: the outfit card editor shares people with a wall screen's login."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from custom_components.laundry_hub.const import CONF_OUTFIT_DISPLAYS, LIVE_OPTIONS

from .test_app_api import ALEX, SAM, Client
from .test_v031 import setup
from .test_v0323 import screen, wardrobe  # noqa: F401  (fixture)


def _entry(hass: HomeAssistant) -> Any:
    return hass.config_entries.async_entries("laundry_hub")[0]


async def test_editor_lists_screens_and_saves_share_without_reload(
    hass: HomeAssistant, hass_ws_client, hass_admin_user, screen
) -> None:
    hub = await setup(hass)
    hass.states.async_set(SAM, "home", {"friendly_name": "Sam Smith"})
    wardrobe(hub, hass)
    admin = Client(await hass_ws_client(hass))
    display = Client(await hass_ws_client(hass, screen[1]))

    users = (await admin("outfit_displays"))["result"]["users"]
    assert users == [{"id": screen[0].id, "name": "Master Bath Display", "people": []}]
    assert hass_admin_user.id not in {u["id"] for u in users}  # admins never listed

    # Before sharing, the screen sees nobody.
    res = (await display("outfit_card", people=[SAM]))["result"]["people"]
    assert res == [{"owner": SAM, "allowed": False}]

    res = await admin("outfit_displays/set", user_id=screen[0].id, people=[SAM, SAM])
    assert res["result"] == {"user_id": screen[0].id, "people": [SAM]}
    await hass.async_block_till_done()
    assert _entry(hass).options[CONF_OUTFIT_DISPLAYS] == {screen[0].id: [SAM]}
    assert _entry(hass).runtime_data is hub  # saved live, no reload

    res = (await display("outfit_card", people=[SAM, ALEX]))["result"]["people"]
    assert [p["allowed"] for p in res] == [True, False]
    users = (await admin("outfit_displays"))["result"]["users"]
    assert users[0]["people"] == [SAM]

    # Same people again: nothing written.
    before = dict(_entry(hass).options)
    await admin("outfit_displays/set", user_id=screen[0].id, people=[SAM])
    assert dict(_entry(hass).options) == before

    # Empty list removes the share.
    await admin("outfit_displays/set", user_id=screen[0].id, people=[])
    await hass.async_block_till_done()
    assert _entry(hass).options[CONF_OUTFIT_DISPLAYS] == {}
    res = (await display("outfit_card", people=[SAM]))["result"]["people"]
    assert res == [{"owner": SAM, "allowed": False}]
    assert _entry(hass).runtime_data is hub


async def test_screen_cannot_share_with_itself(
    hass: HomeAssistant, hass_ws_client, screen
) -> None:
    await setup(hass)
    display = Client(await hass_ws_client(hass, screen[1]))
    msg = await display("outfit_displays/set", user_id=screen[0].id, people=[SAM])
    assert msg["error"]["code"] == "unauthorized"
    assert (await display("outfit_displays"))["error"]["code"] == "unauthorized"
    assert CONF_OUTFIT_DISPLAYS not in _entry(hass).options


async def test_set_rejects_admins_and_unknown_people(
    hass: HomeAssistant, hass_ws_client, hass_admin_user, screen
) -> None:
    await setup(hass)
    admin = Client(await hass_ws_client(hass))
    msg = await admin("outfit_displays/set", user_id=hass_admin_user.id, people=[SAM])
    assert msg["error"]["code"] == "outfit_display_user"
    msg = await admin("outfit_displays/set", user_id="nobody", people=[SAM])
    assert msg["error"]["code"] == "outfit_display_user"
    msg = await admin(
        "outfit_displays/set", user_id=screen[0].id, people=["person.ghost"]
    )
    assert msg["error"]["code"] == "outfit_display_person"
    msg = await admin("outfit_displays/set", user_id=screen[0].id, people=["light.x"])
    assert msg["error"]["code"] == "outfit_display_person"
    assert CONF_OUTFIT_DISPLAYS not in _entry(hass).options
    info = (await admin("api_info"))["result"]
    assert "outfit_card_editor" in info["capabilities"]


async def test_other_option_changes_still_reload(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    entry = _entry(hass)
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "flash_duration": 7.0}
    )
    await hass.async_block_till_done()
    assert entry.runtime_data is not hub  # reloaded
    assert {CONF_OUTFIT_DISPLAYS} == LIVE_OPTIONS

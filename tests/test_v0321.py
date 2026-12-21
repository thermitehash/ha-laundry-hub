"""v0.3.21: an untagged garment's Clean puts it in its owner's closet
(`clean_to_closet`), Heather's call 2026-12-21."""

from __future__ import annotations

from homeassistant.core import HomeAssistant

from .test_app_api import ALEX, setup
from .test_v0319 import admin_client


async def test_clean_goes_to_the_owners_closet(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    hass.states.async_set(ALEX, "home")
    admin = await admin_client(hass, hass_ws_client)
    assert "clean_to_closet" in (await admin("api_info"))["result"]["capabilities"]
    await admin("closet/assign", closet_id="closet_2", people=[ALEX])
    mine = hub.enroll(uid=None, name="Mine", owner=ALEX)
    nobody = hub.enroll(uid=None, name="Nobody's")

    res = await admin("garment/manual_state", garment_id=mine.id, action="put_away")
    assert (res["result"]["state"], res["result"]["location"]) == (
        "put_away",
        "closet_2",
    )
    # No owner closet: clean, place unknown, as before.
    res = await admin("garment/manual_state", garment_id=nobody.id, action="put_away")
    assert (res["result"]["state"], res["result"]["location"]) == ("put_away", None)
    # A closet given still wins; To laundry takes no closet.
    res = await admin(
        "garment/manual_state", garment_id=mine.id, action="put_away", closet="closet_1"
    )
    assert res["result"]["location"] == "closet_1"
    res = await admin("garment/manual_state", garment_id=mine.id, action="to_laundry")
    assert (res["result"]["state"], res["result"]["location"]) == ("in_wash", None)

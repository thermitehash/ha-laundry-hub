"""v0.3.20: a closet assigned to people is their default closet
(`closet_people`); any garment can be put on the standby pile by hand
(`standby_manual`), so untagged garments and the panel can use it too.
"""

from __future__ import annotations

from homeassistant.core import HomeAssistant

from custom_components.laundry_hub.closets import clean_closets
from custom_components.laundry_hub.flow import step_of
from custom_components.laundry_hub.models import Garment

from .test_app_api import ALEX, SAM, setup
from .test_v0316 import member_clients
from .test_v0319 import admin_client, tagged, untagged


def people(hass: HomeAssistant) -> None:
    hass.states.async_set(ALEX, "home")
    hass.states.async_set(SAM, "home")


# --- default closet per person ------------------------------------------------


async def test_capabilities(hass: HomeAssistant, hass_ws_client) -> None:
    await setup(hass)
    admin = await admin_client(hass, hass_ws_client)
    caps = set((await admin("api_info"))["result"]["capabilities"])
    assert {"closet_people", "standby_manual"} <= caps


async def test_assign_people_one_default_each(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    people(hass)
    admin = await admin_client(hass, hass_ws_client)
    before = (await admin("data"))["result"]["closets"]
    assert all(c["people"] == [] for c in before)

    res = await admin("closet/assign", closet_id="closet_2", people=[ALEX, SAM])
    assert res["success"], res
    views = {c["id"]: c for c in res["result"]["closets"]}
    assert views["closet_2"]["people"] == [ALEX, SAM]
    assert hub.closets.default_for(ALEX) == "closet_2"
    assert hub.closets.ids_for(ALEX) == ["closet_2", "closet_1"]
    assert hub.closets.ids_for(None) == ["closet_1", "closet_2"]

    # Assigning Alex elsewhere moves Alex; Sam stays.
    await admin("closet/assign", closet_id="closet_1", people=[ALEX])
    assert hub.closets.default_for(ALEX) == "closet_1"
    assert hub.closets.default_for(SAM) == "closet_2"
    # An empty list clears the closet.
    await admin("closet/assign", closet_id="closet_2", people=[])
    assert hub.closets.default_for(SAM) is None
    assert "people" not in hub.closets.get("closet_2")

    # The closet's rev moves so apps pick it up.
    rev = hub.closets.view(hub.closets.get("closet_1"))
    data = {c["id"]: c for c in (await admin("data"))["result"]["closets"]}
    assert data["closet_1"]["people"] == rev["people"] == [ALEX]
    assert data["closet_1"]["rev"] > next(
        c["rev"] for c in before if c["id"] == "closet_1"
    )


async def test_assign_rejects_unknown(hass: HomeAssistant, hass_ws_client) -> None:
    await setup(hass)
    people(hass)
    admin = await admin_client(hass, hass_ws_client)
    res = await admin("closet/assign", closet_id="closet_1", people=["person.nobody"])
    assert res["error"]["code"] == "unknown_person"
    res = await admin("closet/assign", closet_id="closet_9", people=[ALEX])
    assert res["error"]["code"] == "unknown_closet"
    res = await admin("closet/assign", closet_id="closet_1", people=["light.x"])
    assert not res["success"]


async def test_members_cannot_assign(hass: HomeAssistant, hass_ws_client) -> None:
    await setup(hass, app_access="household")
    _admin, kid = await member_clients(hass, hass_ws_client)
    res = await kid("closet/assign", closet_id="closet_1", people=[ALEX])
    assert not res["success"]


async def test_back_to_closet_uses_the_default(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    people(hass)
    admin = await admin_client(hass, hass_ws_client)
    await admin("closet/assign", closet_id="closet_2", people=[ALEX])

    # Out from a known closet: goes back there, whatever the default.
    shirt = hub.enroll(uid="11223344", name="Shirt", owner=ALEX, location="closet_1")
    await admin("garment/standby", garment_id=shirt.id)
    await admin("garment/pile_action", garment_id=shirt.id, action="closet")
    assert (shirt.state, shirt.location) == ("put_away", "closet_1")

    # Out with no known closet (a phone "wearing"): the owner's default.
    jeans = hub.enroll(uid="55667788", name="Jeans", owner=ALEX)
    await admin("tap", uid="55667788", source="phone", action="out")
    assert jeans.state == "wearing"
    await admin("garment/pile_action", garment_id=jeans.id, action="closet")
    assert (jeans.state, jeans.location) == ("put_away", "closet_2")

    # Untagged with a default: the default closet (before: no closet).
    sock = untagged(hub, "Socks")
    sock.owner = ALEX
    await admin("garment/standby", garment_id=sock.id)
    await admin("garment/pile_action", garment_id=sock.id, action="closet")
    assert (sock.state, sock.location) == ("put_away", "closet_2")

    # No owner, no default: as before (first closet tagged, none untagged).
    hat = tagged(hub, "99aabbcc", "Hat")
    hat.location = None
    hat.state = "new"
    await admin("garment/standby", garment_id=hat.id)
    await admin("garment/pile_action", garment_id=hat.id, action="closet")
    assert hat.location == "closet_1"
    scarf = untagged(hub, "Scarf")
    await admin("garment/standby", garment_id=scarf.id)
    await admin("garment/pile_action", garment_id=scarf.id, action="closet")
    assert (scarf.state, scarf.location) == ("put_away", None)


async def test_phone_actions_list_the_default_first(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    people(hass)
    hub.closets.assign("closet_2", [ALEX])
    mine = hub.enroll(uid="11223344", name="Shirt", owner=ALEX)
    other = hub.enroll(uid="55667788", name="Tee", owner=SAM)

    def closets(g: Garment) -> list[str]:
        return [a for a in hub.available_actions(g) if a.startswith("put_away:")]

    assert closets(mine) == ["put_away:closet_2", "put_away:closet_1"]
    assert closets(other) == ["put_away:closet_1", "put_away:closet_2"]


async def test_delete_hands_people_to_the_destination(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    people(hass)
    hall = hub.closets.create("Hall")
    hub.closets.assign(hall["id"], [ALEX])
    hub.closets.assign("closet_2", [SAM])
    hub.closets.delete(hall["id"], "closet_2")
    assert hub.closets.get("closet_2")["people"] == [SAM, ALEX]
    # To "not put away": its people get no default.
    hub.closets.delete("closet_2", "")
    assert hub.closets.default_for(ALEX) is None
    assert hub.closets.default_for(SAM) is None


async def test_people_survive_a_restart(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    people(hass)
    hub.closets.assign("closet_2", [ALEX])
    entry = hub.entry
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.closets.default_for(ALEX) == "closet_2"


def test_clean_closets_people() -> None:
    raw = [
        {
            "id": "closet_1",
            "name": "A",
            "order": 0,
            "people": [ALEX, "light.x", ALEX, 3],
        },
        {"id": "closet_2", "name": "B", "order": 1, "people": [ALEX, SAM]},
        {"id": "closet_3", "name": "C", "order": 2, "people": "nope"},
    ]
    out = {c["id"]: c for c in clean_closets(raw)}
    assert out["closet_1"]["people"] == [ALEX]
    assert out["closet_2"]["people"] == [SAM]  # Alex already has a default
    assert "people" not in out["closet_3"]


# --- standby pile by hand --------------------------------------------------------


async def test_untagged_standby_and_back(hass: HomeAssistant, hass_ws_client) -> None:
    hub = await setup(hass)
    admin = await admin_client(hass, hass_ws_client)
    sweater = untagged(hub, "Sweater", closet="closet_2")
    wears = len(sweater.wear_log)
    res = await admin("garment/standby", garment_id=sweater.id)
    assert res["success"], res
    view = res["result"]["garment"]
    assert view["state"] == "wearing" and view["out"]["pile"] is True
    assert view["flow"] == "standby" and step_of(sweater) == "standby"
    assert len(sweater.wear_log) == wears + 1  # taken from a closet: one wear
    assert sweater.recent_taps[-1]["event"] == "pile"

    # Again: still one wear for the outing.
    await admin("garment/standby", garment_id=sweater.id)
    assert len(sweater.wear_log) == wears + 1

    # Back to closet: the closet it came from.
    await admin("garment/pile_action", garment_id=sweater.id, action="closet")
    assert (sweater.state, sweater.location, sweater.outing) == (
        "put_away",
        "closet_2",
        None,
    )

    # Standby again, then the untagged quick action ends the outing.
    await admin("garment/standby", garment_id=sweater.id)
    res = await admin(
        "garment/manual_state", garment_id=sweater.id, action="to_laundry"
    )
    assert res["result"]["state"] == "in_wash"
    assert sweater.outing is None and sweater.out_since is None


async def test_tagged_standby_from_the_panel(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    admin = await admin_client(hass, hass_ws_client)
    shirt = tagged(hub, "11223344", "Shirt", closet="closet_1")
    res = await admin("garment/standby", garment_id=shirt.id)
    assert res["result"]["garment"]["out"]["pile"] is True
    assert shirt.outing["from"] == "closet_1"
    # A tag tap at the laundry still takes it off the pile.
    await hub.async_handle_tap("laundry", "11223344")
    assert shirt.state == "in_wash" and shirt.outing is None


async def test_standby_from_the_wash_logs_no_wear(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    admin = await admin_client(hass, hass_ws_client)
    sock = untagged(hub, "Sock")
    await admin("garment/manual_state", garment_id=sock.id, action="to_laundry")
    wears = len(sock.wear_log)
    await admin("garment/standby", garment_id=sock.id)
    assert sock.state == "wearing" and len(sock.wear_log) == wears


async def test_members_only_their_own(hass: HomeAssistant, hass_ws_client) -> None:
    hub = await setup(hass, app_access="household")
    _admin, kid = await member_clients(hass, hass_ws_client)
    hass.states.async_set(SAM, "home")
    mine = hub.enroll(uid=None, name="Mine", owner=ALEX)
    theirs = hub.enroll(uid=None, name="Theirs", owner=SAM)
    assert (await kid("garment/standby", garment_id=mine.id))["success"]
    assert not (await kid("garment/standby", garment_id=theirs.id))["success"]


async def test_retired_garments_cannot(hass: HomeAssistant, hass_ws_client) -> None:
    hub = await setup(hass)
    admin = await admin_client(hass, hass_ws_client)
    old = untagged(hub, "Old")
    old.lifecycle = "donated"
    res = await admin("garment/standby", garment_id=old.id)
    assert res["error"]["code"] == "invalid_action"

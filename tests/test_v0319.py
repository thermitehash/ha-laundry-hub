"""v0.3.19: add, rename and delete closets and wash bins (`manage_closets`,
`manage_bins`); untagged garments put away in a chosen closet.

Deleting a closet or a bin that holds garments moves them first, tagged or
not, to the place the caller chose.
"""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
import pytest

from custom_components.laundry_hub.closets import clean_closets, is_closet
from custom_components.laundry_hub.const import DOMAIN
from custom_components.laundry_hub.hub import LaundryHub
from custom_components.laundry_hub.models import Garment
from custom_components.laundry_hub.store import sanitize_garment

from .test_app_api import Client, setup
from .test_v028 import CLIENT_ID


async def admin_client(hass: HomeAssistant, hass_ws_client: Any) -> Client:
    return Client(await hass_ws_client(hass))


def tagged(hub: LaundryHub, uid: str, name: str, closet: str = "closet_1") -> Garment:
    return hub.enroll(uid=uid, name=name, location=closet)


def untagged(hub: LaundryHub, name: str, closet: str | None = None) -> Garment:
    g = hub.enroll(uid=None, name=name)
    hub.set_manual_state(g, "put_away", closet=closet)
    return g


# --- closets ------------------------------------------------------------------


async def test_defaults_and_capabilities(hass: HomeAssistant, hass_ws_client) -> None:
    hub = await setup(hass)
    admin = await admin_client(hass, hass_ws_client)
    info = (await admin("api_info"))["result"]
    assert {"manage_closets", "manage_bins"} <= set(info["capabilities"])
    data = (await admin("data"))["result"]
    assert [(c["id"], c["name"], c["station"]) for c in data["closets"]] == [
        ("closet_1", "Closet 1", "closet_1"),
        ("closet_2", "Closet 2", "closet_2"),
    ]
    assert all(c["rev"] > 0 for c in data["closets"])
    assert hub.closets.ids() == ["closet_1", "closet_2"]


async def test_create_rename_and_use_a_closet(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    admin = await admin_client(hass, hass_ws_client)
    made = (await admin("closet/create", name="  Hall   closet "))["result"]
    cid = made["id"]
    assert is_closet(cid) and cid not in ("closet_1", "closet_2")
    assert (made["name"], made["usage"], made["station"]) == ("Hall closet", 0, None)
    # Names are unique (case-insensitive) and not empty.
    dup = await admin("closet/create", name="hall CLOSET")
    assert dup["error"]["code"] == "closet_name_taken"
    blank = await admin("closet/create", name="   ")
    assert blank["error"]["code"] == "closet_name_required"

    shirt = tagged(hub, "11223344", "Shirt")
    res = await admin("garment/set_location", garment_id=shirt.id, location=cid)
    assert res["result"]["location"] == cid and res["result"]["state"] == "put_away"
    assert f"put_away:{cid}" in hub.available_actions(shirt)
    await hass.async_block_till_done()
    state = hass.states.get("sensor.laundry_hub_hall_closet_count")
    assert state is not None and state.state == "1"

    renamed = (await admin("closet/rename", closet_id=cid, name="Coat closet"))[
        "result"
    ]
    assert renamed["name"] == "Coat closet" and renamed["usage"] == 1
    assert shirt.location == cid  # garments stay put
    await hass.async_block_till_done()
    assert (
        hass.states.get("sensor.laundry_hub_hall_closet_count").attributes[
            "friendly_name"
        ]
        == "Laundry Hub Coat closet count"
    )
    # Services take a closet name too.
    await hass.services.async_call(
        DOMAIN,
        "set_location",
        {"garment": shirt.id, "location": "closet 2"},
        blocking=True,
    )
    assert shirt.location == "closet_2"


async def test_reorder(hass: HomeAssistant, hass_ws_client) -> None:
    hub = await setup(hass)
    admin = await admin_client(hass, hass_ws_client)
    cid = (await admin("closet/create", name="Hall"))["result"]["id"]
    res = (await admin("closet/reorder", closet_ids=[cid, "closet_2"]))["result"]
    assert [c["id"] for c in res["closets"]] == [cid, "closet_2", "closet_1"]
    assert hub.closets.ids()[0] == cid
    bad = await admin("closet/reorder", closet_ids=["closet_9"])
    assert bad["error"]["code"] == "unknown_closet"


async def test_delete_moves_tagged_and_untagged_first(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    admin = await admin_client(hass, hass_ws_client)
    rev0 = hub.revs.rev
    a = tagged(hub, "11223344", "A", "closet_2")
    b = untagged(hub, "B", "closet_2")
    c = tagged(hub, "55667788", "C", "closet_1")
    # Out from closet_2: it comes back to where its things went.
    out = tagged(hub, "99AABBCC", "Out", "closet_2")
    out.state, out.location = "wearing", None
    out.outing = {"since": dt_util.utcnow().isoformat(), "from": "closet_2"}

    refused = await admin("closet/delete", closet_id="closet_2")
    assert refused["error"]["code"] == "closet_not_empty"
    same = await admin("closet/delete", closet_id="closet_2", move_to="closet_2")
    assert same["error"]["code"] == "closet_move_same"

    res = (await admin("closet/delete", closet_id="closet_2", move_to="closet_1"))[
        "result"
    ]
    assert res == {"closet_id": "closet_2", "moved": 2, "move_to": "closet_1"}
    assert (a.state, a.location) == ("put_away", "closet_1")
    assert (b.state, b.location) == ("put_away", "closet_1")
    assert c.location == "closet_1"
    assert out.outing["from"] == "closet_1"
    assert hub.closets.ids() == ["closet_1"]
    assert "put_away:closet_2" not in hub.available_actions(a)
    # The app learns through changes: a closet tombstone.
    changes = (await admin("changes", since_rev=rev0))["result"]
    assert {"id": "closet_2", "kind": "closet"}.items() <= next(
        t for t in changes["deleted"] if t["kind"] == "closet"
    ).items()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.laundry_hub_closet_2_count") is None
    # The last closet stays.
    last = await admin("closet/delete", closet_id="closet_1", move_to="")
    assert last["error"]["code"] == "last_closet"


async def test_delete_to_not_put_away(hass: HomeAssistant, hass_ws_client) -> None:
    hub = await setup(hass)
    admin = await admin_client(hass, hass_ws_client)
    a = tagged(hub, "11223344", "A", "closet_2")
    b = untagged(hub, "B", "closet_2")
    res = (await admin("closet/delete", closet_id="closet_2", move_to=""))["result"]
    assert res["moved"] == 2 and res["move_to"] == ""
    # Tagged: clean, waiting to be put away. Untagged: clean, place unknown.
    assert (a.state, a.location) == ("put_away", "laundry")
    assert a in hub.clean_to_put_away()
    assert (b.state, b.location) == ("put_away", None)


async def test_empty_closet_deletes_without_a_choice(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    admin = await admin_client(hass, hass_ws_client)
    cid = (await admin("closet/create", name="Spare"))["result"]["id"]
    res = (await admin("closet/delete", closet_id=cid))["result"]
    assert res["moved"] == 0
    assert cid not in hub.closets.ids()


async def test_untagged_put_away_in_a_closet(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    admin = await admin_client(hass, hass_ws_client)
    g = hub.enroll(uid=None, name="Cardigan")
    res = (
        await admin(
            "garment/manual_state",
            garment_id=g.id,
            action="put_away",
            closet="closet_2",
        )
    )["result"]
    assert (res["state"], res["location"]) == ("put_away", "closet_2")
    # Without a closet: clean, place unknown (as before).
    res = (await admin("garment/manual_state", garment_id=g.id, action="put_away"))[
        "result"
    ]
    assert res["location"] is None
    bad = await admin(
        "garment/manual_state", garment_id=g.id, action="to_laundry", closet="closet_1"
    )
    assert bad["error"]["code"] == "invalid_action"
    nowhere = await admin(
        "garment/manual_state", garment_id=g.id, action="put_away", closet="attic"
    )
    assert nowhere["error"]["code"] == "invalid_location"


async def test_phone_and_station_taps(hass: HomeAssistant, hass_ws_client) -> None:
    hub = await setup(hass)
    admin = await admin_client(hass, hass_ws_client)
    cid = (await admin("closet/create", name="Hall"))["result"]["id"]
    g = tagged(hub, "11223344", "Shirt", "closet_1")
    res = (
        await admin("tap", uid="11223344", source="phone", action=f"put_away:{cid}")
    )["result"]
    assert res["garment"]["location"] == cid
    # A station whose closet was deleted puts away in the first closet.
    await admin("closet/delete", closet_id="closet_2", move_to="closet_1")
    now = dt_util.utcnow()
    await hub._process_tap("closet_2", "11223344", "auto", now)
    assert (g.state, g.location) == ("put_away", "closet_1")


async def test_closets_survive_a_restart(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    cid = hub.closets.create("Hall")["id"]
    hub.closets.rename("closet_1", "Main")
    a = tagged(hub, "11223344", "A", cid)
    clean = tagged(hub, "55667788", "Clean", "closet_1")
    clean.location = "laundry"  # v0.3.9 clean, not put away yet
    entry = hub.entry
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    hub = entry.runtime_data
    assert [c["name"] for c in hub.closets.items] == ["Main", "Closet 2", "Hall"]
    assert hub.catalog.garments[a.id].location == cid
    # Fixed in v0.3.19: clean-at-the-laundry used to turn "new" on load.
    assert (
        hub.catalog.garments[clean.id].state,
        hub.catalog.garments[clean.id].location,
    ) == ("put_away", "laundry")


async def test_dangling_closet_repaired_on_load(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    a = tagged(hub, "11223344", "A", "closet_2")
    hub.catalog.closets[:] = [c for c in hub.catalog.closets if c["id"] != "closet_2"]
    hub._repair_dangling_closets()
    assert a.location == "closet_1"


def test_clean_closets_and_sanitize() -> None:
    assert [c["id"] for c in clean_closets(None)] == ["closet_1", "closet_2"]
    raw = [
        {"id": "closet_x", "name": " A  b ", "order": 2},
        {"id": "closet_x", "name": "dup"},
        {"id": "laundry", "name": "nope"},
        "junk",
    ]
    assert clean_closets(raw) == [{"id": "closet_x", "name": "A b", "order": 2}]
    assert not is_closet("closet_") and not is_closet(None) and is_closet("closet_9")
    g = Garment(
        id="g",
        uids=["11223344"],
        name="x",
        wash_bin="b",
        dry_type="d",
        created=dt_util.utcnow(),
    )
    g.state, g.location = "put_away", "closet_01abc"
    assert sanitize_garment(g) == []
    g.location = "laundry"
    assert sanitize_garment(g) == []
    g.location = "attic"
    assert sanitize_garment(g) and g.state == "new"


# --- wash bins ----------------------------------------------------------------


def bins(hub: LaundryHub) -> dict[str, str]:
    return {z.name: z.id for z in hub.zones_of("wash_bin")}


async def test_bin_create_copies_settings(hass: HomeAssistant, hass_ws_client) -> None:
    hub = await setup(hass)
    admin = await admin_client(hass, hass_ws_client)
    darks = hub.zones[bins(hub)["Darks"]]
    hub.catalog.zone_settings[darks.id] = {
        **hub.laundry.settings(darks),
        "water_temperature": "warm",
    }
    entry = hub.entry
    res = await admin(
        "zone/create",
        zone_type="wash_bin",
        name="Towels",
        color=[240, 160, 90],
        copy_from=darks.id,
    )
    new_id = res["result"]["zone_id"]
    await hass.async_block_till_done()
    hub = entry.runtime_data  # reloaded
    towels = hub.zones[new_id]
    assert (towels.name, towels.color) == ("Towels", (240, 160, 90))
    assert (
        hub.laundry.settings(towels)["water_temperature"] == "warm"
    )  # not Towels' hot
    admin = await admin_client(hass, hass_ws_client)
    dup = await admin("zone/create", zone_type="wash_bin", name="towels")
    assert dup["error"]["code"] == "zone_name_taken"


async def test_bin_rename_keeps_settings(hass: HomeAssistant, hass_ws_client) -> None:
    hub = await setup(hass)
    admin = await admin_client(hass, hass_ws_client)
    reds = hub.zones[bins(hub)["Reds"]] if "Reds" in bins(hub) else None
    zone = reds or hub.zones_of("wash_bin")[0]
    before = hub.laundry.settings(zone)
    entry = hub.entry
    res = await admin("zone/update", zone_id=zone.id, name="Towels", color=[1, 2, 3])
    assert res["success"], res
    await hass.async_block_till_done()
    hub = entry.runtime_data
    renamed = hub.zones[zone.id]
    assert (renamed.name, renamed.color) == ("Towels", (1, 2, 3))
    assert hub.entry.subentries[zone.id].title == "Towels"
    assert hub.laundry.settings(renamed) == before


async def test_bin_delete_moves_everything(hass: HomeAssistant, hass_ws_client) -> None:
    hub = await setup(hass)
    admin = await admin_client(hass, hass_ws_client)
    names = bins(hub)
    first, second = list(names.values())[:2]
    a = hub.enroll(uid="11223344", name="A", wash_bin=first)
    b = hub.enroll(uid=None, name="B", wash_bin=first)
    b.state = "in_wash"  # in the wash now
    hub.catalog.care_rules.append({"id": "r", "wash_bin": first, "dry_type": None})
    refused = await admin("zone/remove", zone_id=first)
    assert refused["error"]["code"] == "zone_in_use"
    entry = hub.entry
    res = await admin("zone/remove", zone_id=first, move_to=second)
    assert res["result"] == {"moved": 2}
    await hass.async_block_till_done()
    hub = entry.runtime_data
    assert first not in hub.zones
    assert hub.catalog.garments[a.id].wash_bin == second
    assert hub.catalog.garments[b.id].wash_bin == second
    assert hub.catalog.garments[b.id].state == "in_wash"
    assert hub.catalog.care_rules[0]["wash_bin"] == second


async def test_care_suggestions_follow_a_deleted_bin(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    a = hub.enroll(uid="11223344", name="A")
    a.care_suggestion = {"wash_bin": "old", "undo_bin": "old", "dry_type": "keep"}
    hub.care.remap_zone("old", "new")
    assert a.care_suggestion == {
        "wash_bin": "new",
        "undo_bin": "new",
        "dry_type": "keep",
    }


async def test_last_bin_stays(hass: HomeAssistant, hass_ws_client) -> None:
    hub = await setup(hass)
    entry = hub.entry
    ids = [z.id for z in hub.zones_of("dry_type")]
    for zid in ids[1:]:
        admin = await admin_client(hass, hass_ws_client)
        assert (await admin("zone/remove", zone_id=zid, move_to=ids[0]))["success"]
        await hass.async_block_till_done()
    hub = entry.runtime_data
    admin = await admin_client(hass, hass_ws_client)
    last = await admin("zone/remove", zone_id=ids[0])
    assert last["error"]["code"] == "last_zone"


@pytest.mark.parametrize("command", ["closet/create", "zone/create"])
async def test_members_cannot_manage(
    hass: HomeAssistant, hass_ws_client, hass_read_only_user, command: str
) -> None:
    await setup(hass, app_access="household")
    token = hass_read_only_user  # a non-admin user
    token_str = await hass.auth.async_create_refresh_token(token, CLIENT_ID)
    kid = Client(
        await hass_ws_client(hass, hass.auth.async_create_access_token(token_str))
    )
    payload: dict[str, Any] = {"name": "X"}
    if command == "zone/create":
        payload["zone_type"] = "wash_bin"
    res = await kid(command, **payload)
    assert not res["success"]

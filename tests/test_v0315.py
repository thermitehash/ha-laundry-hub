"""v0.3.15: the progress flow (Standby pile → Laundry bin → Drying → Closet)."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from custom_components.laundry_hub import flow

from .test_app_api import ALEX, SAM, Client, clients
from .test_v028 import CLIENT_ID
from .test_v031 import make
from .test_v037 import bin_id, dry_id, setup
from .test_v038 import dirty


def wardrobe(hub: Any, owner: str = SAM) -> dict[str, Any]:
    """One garment in every state, for one person."""
    darks = bin_id(hub, "Darks")
    g = {
        "worn": make(hub, f"{owner} worn tee", "top", owner=owner),
        "bin": dirty(
            hub, f"{owner} bin jeans", darks, dry_id(hub, "Dryer"), owner=owner
        ),
        "drying": make(hub, f"{owner} drying shirt", "top", owner=owner),
        "clean": make(hub, f"{owner} clean socks", "accessory", owner=owner),
        "closet": make(hub, f"{owner} closet coat", "outer", owner=owner),
        "by_hand": make(
            hub, f"{owner} untagged scarf", "accessory", owner=owner, tagged=False
        ),
        "new": make(hub, f"{owner} new hat", "accessory", owner=owner),
        "donated": make(hub, f"{owner} donated top", "top", owner=owner),
    }
    g["worn"].state, g["worn"].location = "wearing", None
    g["drying"].state, g["drying"].location = "drying", "laundry"
    g["clean"].state, g["clean"].location = "put_away", "laundry"
    g["new"].state, g["new"].location = "new", None
    g["donated"].lifecycle = "donated"
    return g


async def test_each_state_maps_to_exactly_one_step(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    g = wardrobe(hub)
    assert flow.step_of(g["worn"]) == "standby"
    assert flow.step_of(g["bin"]) == "bin"
    assert flow.step_of(g["drying"]) == "drying"
    assert flow.step_of(g["clean"]) == "drying" and flow.to_put_away(g["clean"])
    assert flow.step_of(g["closet"]) == "closet" and not flow.to_put_away(g["closet"])
    assert flow.step_of(g["by_hand"]) == "closet"  # put away by hand, no station
    assert flow.step_of(g["new"]) == "untracked"
    assert flow.step_of(g["donated"]) is None  # archived: not counted at all
    counts = hub.flow_counts(SAM)
    assert counts == {"standby": 1, "bin": 1, "drying": 2, "drying_put_away": 1,
                      "closet": 2, "untracked": 1, "wearing": 0}  # fmt: skip
    tracked = [x for x in g.values() if x.lifecycle == "active" and x.state != "new"]
    assert sum(counts[s] for s in flow.STEPS) == len(tracked) == 6
    # The garment views carry the step.
    view = hub.garment_view(g["clean"])
    assert view["flow"] == "drying" and view["to_put_away"] is True


async def test_flow_is_the_callers_own_garments_only(
    hass: HomeAssistant, hass_ws_client, hass_admin_user
) -> None:
    hub = await setup(hass, app_access="household")
    wardrobe(hub, SAM)
    alex = wardrobe(hub, ALEX)
    alex["worn2"] = make(hub, "Alex hoodie", "top", owner=ALEX)
    alex["worn2"].state, alex["worn2"].location = "wearing", None
    user = await hass.auth.async_create_user("Alex Kid", group_ids=["system-users"])
    refresh = await hass.auth.async_create_refresh_token(user, CLIENT_ID)
    hass.states.async_set(ALEX, "home", {"user_id": user.id})
    hass.states.async_set(SAM, "home", {"user_id": hass_admin_user.id})
    admin, kid = await clients(
        hass, hass_ws_client, (user, hass.auth.async_create_access_token(refresh))
    )
    assert "flow" in (await admin("api_info"))["result"]["capabilities"]
    a = (await admin("data"))["result"]["flow"]
    k = (await kid("data"))["result"]["flow"]
    assert a["standby"] == 1  # the admin's own, not the household's 3
    assert k["standby"] == 2  # Alex's own
    # The list filter: only the caller's garments in that step.
    names = [
        g["name"]
        for g in (await kid("garment/list", state="standby"))["result"]["garments"]
    ]
    assert names == ["Alex hoodie", f"{ALEX} worn tee"]
    names = [
        g["name"]
        for g in (await admin("garment/list", state="standby"))["result"]["garments"]
    ]
    assert names == [f"{SAM} worn tee"]
    drying = (await admin("garment/list", state="drying"))["result"]
    assert {g["name"]: g["to_put_away"] for g in drying["garments"]} == {
        f"{SAM} clean socks": True, f"{SAM} drying shirt": False,
    }  # fmt: skip
    assert drying["flow"] == a
    closet = (await kid("garment/list", state="closet"))["result"]["garments"]
    assert {g["owner"] for g in closet} == {ALEX}
    every = (await kid("garment/list"))["result"]["garments"]
    assert len(every) == 8 and all(g["owner"] == ALEX for g in every)  # no archived
    assert (await kid("garment/list", state="nope"))["success"] is False


async def test_admin_without_a_person_gets_no_flow(
    hass: HomeAssistant, hass_ws_client
) -> None:
    hub = await setup(hass)
    wardrobe(hub)
    hass.states.async_set(SAM, "home", {"user_id": None})
    client = Client(await hass_ws_client(hass))
    data = (await client("data"))["result"]
    assert data["me"] is None and data["flow"] is None
    assert (await client("garment/list", state="closet"))["result"]["garments"] == []


async def test_flow_follows_taps_and_loads(
    hass: HomeAssistant, hass_ws_client, hass_admin_user
) -> None:
    hub = await setup(hass)
    hass.states.async_set(SAM, "home", {"user_id": hass_admin_user.id})
    darks = bin_id(hub, "Darks")
    tee = make(hub, "Tee", "top")
    tee.wash_bin, tee.dry_type = darks, dry_id(hub, "Dryer")
    client = Client(await hass_ws_client(hass))

    async def counts() -> dict[str, Any]:
        return (await client("data"))["result"]["flow"]

    assert (await counts())["closet"] == 1
    await hub.async_handle_tap("laundry", tee.uids[0])  # into its wash bin
    await hass.async_block_till_done()
    assert (await counts())["bin"] == 1 and (await counts())["closet"] == 0
    await hub.laundry.async_start(darks, by=SAM)
    assert (await counts())["bin"] == 1  # a running load is still "Laundry bin"
    await hub.laundry.async_advance("all")  # machine-dried: clean, to put away
    flow_now = await counts()
    assert (flow_now["drying"], flow_now["drying_put_away"], flow_now["bin"]) == (
        1,
        1,
        0,
    )
    await hub.async_handle_tap("closet_1", tee.uids[0])
    await hass.async_block_till_done()
    assert (await counts())["closet"] == 1

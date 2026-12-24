"""v0.3.0: wears (outings, the pile, phone actions), attach sessions, fit."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
import pytest

from custom_components.laundry_hub.const import (
    STATE_IN_WASH,
    STATE_PUT_AWAY,
    STATE_WEARING,
)
from custom_components.laundry_hub.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.laundry_hub.fit import FitTracker
from custom_components.laundry_hub.hub import cost_per_wear, wear_entries

from .test_app_api import ALEX, SAM, Client
from .test_v026 import setup as _setup
from .test_v028 import CLIENT_ID, zones

UID = "04A1B2C3"


async def setup(hass: HomeAssistant, **options: Any) -> Any:
    """The v0.2.6 test setup without purchase emails (no background IMAP check)."""
    return await _setup(hass, connected=False, **options)


@pytest.fixture(autouse=True)
def _now(freezer) -> None:
    freezer.move_to("2026-11-29 12:00:00+00:00")


@pytest.fixture
async def kid(hass: HomeAssistant) -> Any:
    user = await hass.auth.async_create_user("Alex Kid", group_ids=["system-users"])
    refresh = await hass.auth.async_create_refresh_token(user, CLIENT_ID)
    return user, hass.auth.async_create_access_token(refresh)


async def closet_garment(hub: Any, freezer: Any, *, owner: str = SAM) -> Any:
    """A tagged garment put away in closet 1 (and not just now)."""
    garment = hub.enroll(uid=UID, name="Blue shirt", owner=owner)
    await hub.async_handle_tap("closet_1", UID)
    assert garment.state == STATE_PUT_AWAY and garment.location == "closet_1"
    garment.wear_log = []
    freezer.tick(timedelta(minutes=5))
    return garment


def station_wears(garment: Any) -> list[dict[str, Any]]:
    return [e for e in wear_entries(garment) if e.get("source") == "station"]


# --- wears ---------------------------------------------------------------------


async def test_out_then_hamper_logs_one_wear_dated_when_it_left(
    hass: HomeAssistant, freezer
) -> None:
    hub = await setup(hass)
    garment = await closet_garment(hub, freezer)
    left = dt_util.utcnow()
    await hub.async_handle_tap("closet_1", UID)  # out
    assert garment.state == STATE_WEARING and garment.location is None
    assert hub.garment_view(garment)["out"]["wear_logged"] is False
    freezer.tick(timedelta(hours=2))
    await hub.async_handle_tap("laundry", UID)  # into the hamper
    assert garment.state == STATE_IN_WASH and garment.outing is None
    wears = station_wears(garment)
    assert len(wears) == 1 and wears[0]["at"] == left.isoformat()
    assert {"id", "at", "source", "station"} <= set(wears[0])
    assert garment.wash_count == 1


async def test_out_four_hours_is_a_wear_and_back_within_four_is_not(
    hass: HomeAssistant, freezer
) -> None:
    hub = await setup(hass)
    garment = await closet_garment(hub, freezer)
    # Back within 4 h: tried on / packed, no wear.
    await hub.async_handle_tap("closet_1", UID)
    freezer.tick(timedelta(hours=3, minutes=59))
    await hub.async_handle_tap("closet_1", UID)
    assert garment.state == STATE_PUT_AWAY and station_wears(garment) == []
    # Out 4 h with no return: the periodic check logs it, once.
    freezer.tick(timedelta(minutes=5))
    await hub.async_handle_tap("closet_1", UID)
    freezer.tick(timedelta(hours=4))
    assert hub.wear.check_outings(dt_util.utcnow()) == 1
    assert hub.wear.check_outings(dt_util.utcnow()) == 0
    await hub.async_handle_tap("laundry", UID)  # never two wears per outing
    assert len(station_wears(garment)) == 1


async def test_a_put_away_double_tap_is_not_out(hass: HomeAssistant, freezer) -> None:
    hub = await setup(hass)
    garment = hub.enroll(uid=UID, name="Blue shirt", owner=SAM)
    await hub.async_handle_tap("closet_1", UID)
    freezer.tick(timedelta(seconds=10))
    await hub.async_handle_tap("closet_1", UID)
    assert garment.state == STATE_PUT_AWAY


async def test_wore_it_during_an_outing_is_the_outings_wear(
    hass: HomeAssistant, freezer
) -> None:
    hub = await setup(hass)
    garment = await closet_garment(hub, freezer)
    await hub.async_handle_tap("closet_1", UID)
    manual = hub.record_wear(garment)
    again = hub.record_wear(garment)
    assert again.get("already") is True and again["id"] == manual["id"]
    freezer.tick(timedelta(hours=5))
    hub.wear.check_outings(dt_util.utcnow())
    await hub.async_handle_tap("laundry", UID)
    assert len(wear_entries(garment)) == 1


async def test_untapped_grab_counts_as_a_wear(hass: HomeAssistant, freezer) -> None:
    hub = await setup(hass)
    garment = await closet_garment(hub, freezer)
    freezer.tick(timedelta(days=1))
    await hub.async_handle_tap("laundry", UID)  # never tapped out
    wears = station_wears(garment)
    assert len(wears) == 1 and wears[0]["station"] == "laundry"
    assert garment.state == STATE_IN_WASH


async def test_pile_one_wear_a_day_max_three(hass: HomeAssistant, freezer) -> None:
    hub = await setup(hass, station_roles={"closet_2": "pile"})
    garment = await closet_garment(hub, freezer)
    await hub.async_handle_tap("closet_2", UID)  # straight to the pile: worn
    assert garment.state == STATE_WEARING and garment.location == "closet_2"
    assert len(station_wears(garment)) == 1
    await hub.async_handle_tap("closet_2", UID)  # same day: no second wear
    assert len(station_wears(garment)) == 1
    for _ in range(4):
        freezer.tick(timedelta(days=1))
        await hub.async_handle_tap("closet_2", UID)
    assert len(station_wears(garment)) == 3  # capped per out period
    view = hub.garment_view(garment)
    assert view["out"]["pile"] is True
    hub.pile_action(garment, "laundry")
    assert garment.state == STATE_IN_WASH and len(station_wears(garment)) == 3


async def test_phone_wore_wearing_and_out(
    hass: HomeAssistant, hass_ws_client, freezer
) -> None:
    hub = await setup(hass)
    await closet_garment(hub, freezer)
    client = Client(await hass_ws_client(hass))
    res = (await client("tap", uid=UID, source="phone"))["result"]
    assert {"wore", "wearing", "out"} <= set(res["available_actions"])
    res = (await client("tap", uid=UID, source="phone", action="wore"))["result"]
    assert res["applied"] == "wore" and res["garment"]["wear_count"] == 1
    res = (await client("tap", uid=UID, source="phone", action="wearing"))["result"]
    assert res["garment"]["state"] == STATE_WEARING
    assert res["garment"]["out"]["wear_logged"] is False
    res = (await client("tap", uid=UID, source="phone", action="out"))["result"]
    assert res["garment"]["out"]["pile"] is True
    assert res["garment"]["out"]["wear_logged"] is True
    assert res["garment"]["wear_count"] == 2


async def test_cost_per_wear(hass: HomeAssistant, freezer) -> None:
    hub = await setup(hass)
    garment = await closet_garment(hub, freezer)
    assert cost_per_wear(garment) is None
    garment.purchase = {"price": 30.0}
    hub.record_wear(garment)
    freezer.tick(timedelta(days=1))
    hub.record_wear(garment)
    assert cost_per_wear(garment) == 15.0
    assert hub.garment_view(garment)["cost_per_wear"] == 15.0


# --- attach sessions -------------------------------------------------------------


async def test_attach_refuses_a_second_session(
    hass: HomeAssistant, hass_ws_client, kid, freezer
) -> None:
    hub = await setup(hass, app_access="household")
    hass.states.async_set(ALEX, "home", {"user_id": kid[0].id})
    bin_id, dry_id = zones(hub)
    hat = hub.enroll(uid=None, name="Hat", wash_bin=bin_id, dry_type=dry_id, owner=ALEX)
    scarf = hub.enroll(uid=None, name="Scarf", wash_bin=bin_id, dry_type=dry_id)
    member = Client(await hass_ws_client(hass, kid[1]))
    admin = Client(await hass_ws_client(hass))
    res = (await member("garment/attach_tag", garment_id=hat.id))["result"]
    assert res["by"] == "alex"  # the person's display name
    freezer.tick(timedelta(seconds=30))
    busy = await admin("garment/attach_tag", garment_id=scarf.id)
    assert busy["error"]["code"] == "link_busy"
    assert busy["error"]["message"] == "alex is linking a tag — try again in 90s"
    # The panel shows "waiting for <name>" (without the other garment).
    link = (await admin("data"))["result"]["link"]
    assert link["by"] == "alex" and link["garment_id"] == hat.id
    # The same person restarting their own session is fine.
    assert (await member("garment/attach_tag", garment_id=hat.id))["success"]
    freezer.tick(timedelta(seconds=121))
    assert (await admin("garment/attach_tag", garment_id=scarf.id))["success"]
    assert (await member("data"))["result"]["link"]["garment_id"] is None


# --- fit -------------------------------------------------------------------------


def opt_in(hub: Any, owner: str = SAM, **extra: Any) -> None:
    hub.catalog.set_owner_settings(owner, fit_enabled=True, **extra)


async def test_fit_score_maths(hass: HomeAssistant, freezer) -> None:
    hub = await setup(hass)
    garment = await closet_garment(hub, freezer)
    fit: FitTracker = hub.fit
    assert fit.score(garment) == (50, 0.2)  # unrated: 50, low confidence
    fit.answer(garment, tightness=0, length=0, look=5)
    assert fit.score(garment) == (100, 0.9)
    fit.answer(garment, tightness=-1, length=0, look=5)
    # 0.45*70 + 0.30*100 + 0.25*100 = 86.5
    assert fit.score(garment)[0] == 86
    fit.answer(garment, tightness=-2, length=2, look=1)
    assert fit.score(garment)[0] == round(0.45 * 20 + 0.30 * 20 + 0.25 * 0)


async def test_weight_adjusts_tightness_only_and_drops_confidence(
    hass: HomeAssistant, freezer
) -> None:
    hub = await setup(hass)
    garment = await closet_garment(hub, freezer)
    opt_in(hub, weight_entity="sensor.weight")
    for _ in range(14):
        hass.states.async_set("sensor.weight", "80")
        hub.fit.sample_weights(dt_util.utcnow())
        freezer.tick(timedelta(days=1))
    hub.fit.answer(garment, tightness=0, length=0, look=5)
    before = hub.fit.score(garment)
    for _ in range(14):
        hass.states.async_set("sensor.weight", "84")  # +5 %
        hub.fit.sample_weights(dt_util.utcnow())
        freezer.tick(timedelta(days=1))
    after = hub.fit.score(garment)
    assert after[0] < before[0] and after[1] < before[1]
    # Length and look are unchanged by weight: the drop is all tightness.
    assert before[0] - after[0] <= 45


async def test_ask_triggers_limits_skip_and_pause(hass: HomeAssistant, freezer) -> None:
    hub = await setup(hass)
    opt_in(hub)
    garments = [
        hub.enroll(uid=f"0{i}0{i}0{i}0{i}", name=f"Shirt {i}", owner=SAM)
        for i in range(1, 6)
    ]
    now = dt_util.utcnow()
    assert hub.fit.maybe_ask(garments[0], now) is None  # never worn
    for g in garments:
        hub.record_wear(g)
    # After the first wear (record_wear asks): one a day.
    asked = [g for g in garments if (g.fit_state or {}).get("pending")]
    assert len(asked) == 1
    assert asked[0].fit_state["pending"]["text"] == (
        f"How's the fit on the {asked[0].name} lately?"
    )
    for _day in range(1, 8):
        freezer.tick(timedelta(days=1))
        for g in garments:
            hub.fit.maybe_ask(g, dt_util.utcnow())
            hub.fit.skip(g)
    asks = sorted(
        dt_util.parse_datetime(a) for a in hub.catalog.owner_settings(SAM)["fit_asks"]
    )
    assert asks  # some were asked
    for start in asks:  # never more than 3 in any 7 days, at most 1 a day
        assert sum(1 for a in asks if start <= a < start + timedelta(days=7)) <= 3
    assert len({a.date() for a in asks}) == len(asks)
    hub.fit.pause(SAM)
    freezer.tick(timedelta(days=1))
    fresh = hub.enroll(uid="0A0A0A0A", name="New", owner=SAM)
    hub.record_wear(fresh)
    assert not (fresh.fit_state or {}).get("pending")  # paused 30 days


async def test_tightness_then_details_follow_up(hass: HomeAssistant, freezer) -> None:
    hub = await setup(hass)
    opt_in(hub)
    garment = await closet_garment(hub, freezer)
    hub.record_wear(garment)
    assert garment.fit_state["pending"]["stage"] == "tightness"
    res = hub.fit.answer(garment, tightness=0)
    assert res["follow_up"] is True
    assert garment.fit_state["pending"]["stage"] == "details"
    hub.fit.answer(garment, length=0, look=4)
    assert "pending" not in garment.fit_state


async def test_neutral_wording_and_no_numbers_in_notifications(
    hass: HomeAssistant, freezer
) -> None:
    hub = await setup(hass)
    opt_in(hub, notify="notify.mobile_app_sam", weight_entity="sensor.weight")
    sent: list[dict[str, Any]] = []

    async def capture(call: Any) -> None:
        sent.append(dict(call.data))

    hass.services.async_register("notify", "mobile_app_sam", capture)
    garment = await closet_garment(hub, freezer)
    hub.record_wear(garment)
    await hass.async_block_till_done()
    assert len(sent) == 1
    text = sent[0]["message"]
    assert text == "How's the fit on the Blue shirt lately?"
    for word in ("weight", "kg", "lb", "score", "gain", "lose", "%"):
        assert word not in text.lower()
    titles = [a["title"] for a in sent[0]["data"]["actions"]]
    assert "Just right" in titles and "Skip" in titles


async def test_child_mode_still_fits_every_three_months_no_weight(
    hass: HomeAssistant, freezer
) -> None:
    hub = await setup(hass)
    opt_in(hub, owner=ALEX, child=True, weight_entity="sensor.weight")
    hass.states.async_set("sensor.weight", "40")
    hub.fit.sample_weights(dt_util.utcnow())
    assert hub.catalog.owner_settings(ALEX)["weight_samples"] == []
    garment = hub.enroll(uid=UID, name="Kid jeans", owner=ALEX)
    hub.record_wear(garment)
    assert not (garment.fit_state or {}).get("pending")  # too new
    freezer.tick(timedelta(days=92))
    hub.fit.maybe_ask(garment, dt_util.utcnow())
    assert garment.fit_state["pending"]["kind"] == "still_fits"
    assert garment.fit_state["pending"]["text"] == "Does the Kid jeans still fit?"
    hub.fit.answer(garment, still_fits=True)
    freezer.tick(timedelta(days=30))
    assert hub.fit.maybe_ask(garment, dt_util.utcnow()) is None


async def test_shrinkage_hint_and_retire_suggestion(
    hass: HomeAssistant, freezer
) -> None:
    hub = await setup(hass)
    garment = await closet_garment(hub, freezer)
    garment.wash_count = 2
    hub.fit.answer(garment, tightness=0, length=0, look=4)
    res = hub.fit.answer(garment, tightness=0, length=-1, look=4)
    assert res["hints"] == ["shrinkage"] and res["retire_suggested"] is False
    hub.fit.answer(garment, tightness=-2)
    res = hub.fit.answer(garment, tightness=2)
    assert res["retire_suggested"] is True
    assert garment.lifecycle == "active"  # never automatic
    hub.fit.dismiss_retire(garment)
    assert hub.garment_view(garment)["retire_suggested"] is False


# --- privacy ----------------------------------------------------------------------


async def test_fit_privacy_views_members_and_diagnostics(
    hass: HomeAssistant, hass_ws_client, kid, freezer
) -> None:
    hub = await setup(hass, app_access="household")
    hass.states.async_set(ALEX, "home", {"user_id": kid[0].id})
    garment = await closet_garment(hub, freezer)
    hub.catalog.set_owner_settings(
        SAM, fit_enabled=True, weight_entity="sensor.w", measurements={"waist": 77.75}
    )
    hub.fit.answer(garment, tightness=-1, length=0, look=3)
    view = hub.garment_view(garment)
    assert "fit" not in view and "fit_feedback" not in view  # scores hidden
    hub.catalog.set_owner_settings(SAM, show_fit_scores=True)
    assert hub.garment_view(garment)["fit"]["score"] == 74  # 31.5 + 30 + 12.5
    # Members never see someone else's settings, and change only their own.
    member = Client(await hass_ws_client(hass, kid[1]))
    data = (await member("data"))["result"]
    assert SAM not in data["owners"]
    res = await member("owner/settings", owner=SAM, fit_enabled=False)
    assert res["error"]["code"] == "unauthorized"
    res = (await member("owner/settings", fit_enabled=True, child=True))["result"]
    assert res["fit_enabled"] is True and res["weight_entity"] is None
    # Diagnostics: no answers, scores, weight or measurements.
    diag = await async_get_config_entry_diagnostics(hass, hub.entry)
    text = str(diag)
    assert "sensor.w" not in text and "77.75" not in text
    entry = next(g for g in diag["garments"] if g["id"] == garment.id)
    assert entry["fit_feedback"] == "**REDACTED**"
    assert entry["fit_score"] == "**REDACTED**"


async def test_pile_stations_option_is_stored_as_station_roles(
    hass: HomeAssistant,
) -> None:
    from custom_components.laundry_hub.config_flow import (  # noqa: PLC0415
        settings_schema,
        validate_settings,
    )

    form = settings_schema({})(
        {"pile_stations": ["closet_2"], "wardrobe_enabled": False}
    )
    options, errors = validate_settings(hass, form)
    assert errors == {} and options["station_roles"] == {"closet_2": "pile"}
    again = settings_schema(options)({})
    assert again["pile_stations"] == ["closet_2"]


async def test_pile_reminder_daily_with_buttons(hass: HomeAssistant, freezer) -> None:
    hub = await setup(hass)
    sent: list[dict[str, Any]] = []

    async def capture(call: Any) -> None:
        sent.append(dict(call.data))

    hass.services.async_register("notify", "mobile_app_sam", capture)
    hub.catalog.set_owner_settings(
        SAM,
        notify="notify.mobile_app_sam",
        pile_reminder={"enabled": True, "time": "00:00", "last_sent": None},
    )
    garment = await closet_garment(hub, freezer)
    await hub.async_handle_tap("closet_1", UID)  # out
    hub.to_standby(garment)  # v0.3.31: and taken off (what's worn isn't counted)
    await hub.async_pile_reminders(dt_util.utcnow())
    await hub.async_pile_reminders(dt_util.utcnow())  # once a day
    await hass.async_block_till_done()
    assert len(sent) == 1
    assert sent[0]["message"].startswith("1 item out, oldest 0 days: Blue shirt")
    actions = [a["action"] for a in sent[0]["data"]["actions"]]
    assert actions == [f"LH_PILE|{garment.id}|closet", f"LH_PILE|{garment.id}|laundry"]
    hass.bus.async_fire(
        "mobile_app_notification_action", {"action": f"LH_PILE|{garment.id}|laundry"}
    )
    await hass.async_block_till_done()
    assert garment.state == STATE_IN_WASH

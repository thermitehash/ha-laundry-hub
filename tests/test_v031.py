"""v0.3.1: day types, suggestions, "Still want this?", listings, stats."""

from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
import pytest

from custom_components.laundry_hub.const import STATE_PUT_AWAY, STATE_WEARING
from custom_components.laundry_hub.schedule import classify_event
from custom_components.laundry_hub.suggest import slot_of

from .test_app_api import ALEX, SAM, Client
from .test_v026 import setup as _setup
from .test_v028 import CLIENT_ID

GEN = "custom_components.laundry_hub.describe._generate_data"


async def setup(hass: HomeAssistant, **options: Any) -> Any:
    """The v0.2.6 test setup without purchase emails (no background IMAP check)."""
    return await _setup(hass, connected=False, **options)


@pytest.fixture(autouse=True)
def _now(freezer) -> None:
    freezer.move_to("2026-11-30 12:00:00+00:00")  # a Monday


@pytest.fixture
async def kid(hass: HomeAssistant) -> Any:
    user = await hass.auth.async_create_user("Alex Kid", group_ids=["system-users"])
    refresh = await hass.auth.async_create_refresh_token(user, CLIENT_ID)
    return user, hass.auth.async_create_access_token(refresh)


_n = 0


def make(
    hub: Any,
    name: str,
    type_: str,
    *,
    owner: str = SAM,
    subtype: str | None = None,
    warmth: int | None = None,
    wear_for: str = "any",
    uniform: bool = False,
    worn_days_ago: float | None = None,
    created_days_ago: float = 200,
    tagged: bool = True,
) -> Any:
    """A put-away garment with a description."""
    global _n  # noqa: PLW0603
    _n += 1
    g = hub.enroll(uid=f"{_n:08X}" if tagged else None, name=name, owner=owner)
    now = dt_util.utcnow()
    g.state, g.location = STATE_PUT_AWAY, ("closet_1" if tagged else None)
    g.state_updated = now
    g.created = now - timedelta(days=created_days_ago)
    g.description = {"type": type_, "subtype": subtype, "warmth": warmth}
    g.wear_for, g.uniform = wear_for, uniform
    if worn_days_ago is not None:
        at = (now - timedelta(days=worn_days_ago)).isoformat()
        g.wear_log = [{"id": f"w{_n}", "at": at, "source": "manual"}]
    return g


def schedule(hub: Any, owner: str = SAM, **cfg: Any) -> None:
    hub.catalog.set_owner_settings(owner, schedule=cfg)


# --- day types -----------------------------------------------------------------


async def test_day_types_week_rotation_override_and_inferred(
    hass: HomeAssistant,
) -> None:
    hub = await setup(hass)
    monday = date(2026, 11, 30)
    assert hub.schedule.day_type(SAM, monday)["type"] == "work"  # default week
    assert hub.schedule.day_type(SAM, monday + timedelta(days=5))["type"] == "off"
    # Heather-style: 24 h shifts, 24 on / 48 off, uniform.
    schedule(
        hub,
        rotation={"anchor": "2026-11-30", "pattern": ["uniform", "off", "off"]},
        shift_start="07:00",
    )
    kinds = [hub.schedule.day_type(SAM, monday + timedelta(days=d)) for d in range(4)]
    assert [k["type"] for k in kinds] == ["uniform", "off", "off", "uniform"]
    assert kinds[0]["shift_start"].endswith("07:00:00-08:00")  # local time
    schedule(hub, overrides={"2026-12-01": "away"})
    assert hub.schedule.day_type(SAM, monday + timedelta(days=1))["type"] == "away"
    # Inferred: uniform worn on the last few Mondays.
    schedule(hub, source="inferred")
    shirt = make(hub, "Uniform shirt", "top", uniform=True)
    shirt.wear_log = [
        {"id": f"u{w}", "at": f"{monday - timedelta(days=7 * w)}T16:00:00+00:00"}
        for w in (1, 2, 3)
    ]
    assert hub.schedule.day_type(SAM, monday)["type"] == "uniform"
    assert hub.schedule.day_type(SAM, monday + timedelta(days=2))["type"] == "off"


async def test_calendar_titles_decide_the_day(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    assert classify_event("DMAT deployment", uniform=True) == "away"
    assert classify_event("24 hr shift", uniform=True) == "uniform"
    assert classify_event("Shift", uniform=False) == "work"
    assert classify_event("Dentist", uniform=True) is None
    assert classify_event("Networking", uniform=False) is None  # "work" whole word
    schedule(hub, source="calendar", calendar="calendar.heather", uniform=True)
    hub.schedule.set_events(
        SAM,
        [
            {
                "summary": "Shift",
                "start": "2026-11-30T06:30:00-08:00",
                "end": "2026-12-01T06:30:00-08:00",
            },
            {"summary": "DMAT", "start": "2026-12-03", "end": "2026-12-06"},
        ],
    )
    monday = date(2026, 11, 30)
    first = hub.schedule.day_type(SAM, monday)
    assert first["type"] == "uniform" and "06:30" in first["shift_start"]
    assert hub.schedule.day_type(SAM, monday + timedelta(days=2))["type"] == "off"
    for d in (3, 4, 5):
        assert hub.schedule.day_type(SAM, monday + timedelta(days=d))["type"] == "away"
    assert hub.schedule.day_type(SAM, monday + timedelta(days=6))["type"] == "off"


async def test_calendar_refresh_reads_events(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    schedule(hub, source="calendar", calendar="calendar.heather")

    async def get_events(call: Any) -> dict[str, Any]:
        return {"calendar.heather": {"events": [{"summary": "Vacation",
                "start": "2026-11-30", "end": "2026-12-01"}]}}  # fmt: skip

    hass.services.async_register(
        "calendar", "get_events", get_events, supports_response="only"
    )
    await hub.schedule.async_refresh(dt_util.utcnow(), force=True)
    assert hub.schedule.day_type(SAM, date(2026, 11, 30))["type"] == "away"


# --- candidates and ranking ---------------------------------------------------------


async def test_context_filters_wear_for_and_uniforms(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    work_top = make(hub, "Work blouse", "top", wear_for="work")
    off_top = make(hub, "Band tee", "top", wear_for="off_duty")
    any_bottom = make(hub, "Jeans", "bottom")
    uni_top = make(hub, "Uniform shirt", "top", uniform=True)
    uni_bottom = make(hub, "Uniform pants", "bottom", uniform=True)
    gym = make(
        hub, "Gym top", "activewear", subtype="athletic top", wear_for="athletic"
    )
    gym_b = make(
        hub, "Gym shorts", "activewear", subtype="athletic shorts", wear_for="athletic"
    )
    party = make(hub, "Party dress", "dress", wear_for="occasion")
    make(hub, "Socks", "socks")
    now = dt_util.utcnow()

    def names(context: str) -> set[str]:
        plan = hub.suggest.plan(SAM, context=context)
        return {g.name for g in hub.suggest.candidates(plan, now)}

    assert names("work") == {work_top.name, any_bottom.name}
    assert names("off") == {off_top.name, any_bottom.name}
    assert names("uniform") == {uni_top.name, uni_bottom.name}
    assert names("athletic") == {gym.name, gym_b.name}
    assert names("occasion") == {party.name}
    assert slot_of(gym_b) == "bottom"


async def test_outfits_valid_weather_pile_and_recent(
    hass: HomeAssistant, freezer
) -> None:
    hub = await setup(hass, weather_entity="weather.home")
    hass.states.async_set(
        "weather.home", "rainy", {"temperature": 39, "temperature_unit": "°F"}
    )
    tee = make(hub, "Light tee", "top", warmth=1, worn_days_ago=10)
    sweater = make(hub, "Wool sweater", "top", warmth=4, worn_days_ago=10)
    jeans = make(hub, "Jeans", "bottom", warmth=3, worn_days_ago=10)
    make(hub, "Chinos", "bottom", warmth=3, worn_days_ago=1)  # worn yesterday
    shell = make(hub, "Rain shell", "outerwear", subtype="rain shell", worn_days_ago=5)
    make(hub, "Fleece", "outerwear", subtype="fleece", worn_days_ago=5)
    answer = await hub.suggest.async_suggest(SAM, use_ai=False)
    assert answer["day_type"] == "work" and answer["weather"]["warmth"] == 5
    assert answer["weather"]["temperature_c"] == 3.9 and answer["weather"]["rain"]
    first = answer["outfits"][0]["garment_ids"]
    assert sweater.id in first and jeans.id in first  # warm, not worn yesterday
    assert shell.id in first  # rain: the rain shell
    assert tee.id not in first
    for outfit in answer["outfits"]:
        items = [hub.catalog.garments[i] for i in outfit["garment_ids"]]
        assert hub.suggest._valid_with_extras(items)
    # On the pile: wear it again soon.
    hub.wear.start_outing(tee, dt_util.utcnow(), source="closet_2")
    tee.outing["pile"] = True
    hass.states.async_set(
        "weather.home", "sunny", {"temperature": 26, "temperature_unit": "°C"}
    )
    answer = await hub.suggest.async_suggest(SAM, use_ai=False)
    assert tee.id in answer["outfits"][0]["garment_ids"]
    assert tee.state == STATE_WEARING


async def test_neglect_boost_and_wildcard(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    fresh = make(hub, "New top", "top", worn_days_ago=3)
    old = make(hub, "Forgotten top", "top", worn_days_ago=200)
    make(hub, "Jeans", "bottom", worn_days_ago=3)
    month = make(hub, "Month top", "top", worn_days_ago=30)
    party = make(hub, "Party dress", "dress", wear_for="occasion", worn_days_ago=100)
    uni = make(hub, "Uniform", "top", uniform=True, worn_days_ago=300)
    now = dt_util.utcnow()
    assert hub.suggest.neglect(fresh, now) == 0
    assert hub.suggest.neglect(old, now) == 1
    assert 0 < hub.suggest.neglect(month, now) < 0.2  # 21..90 days
    assert 0 < hub.suggest.neglect(party, now) < 0.6  # occasion: full at 180
    assert hub.suggest.neglect(uni, now) == 0  # uniforms have no clock
    answer = await hub.suggest.async_suggest(SAM, use_ai=False)
    wild = [o for o in answer["outfits"] if o["wildcard"]]
    assert len(wild) == 1  # exactly one wildcard
    others = {
        i for o in answer["outfits"] if not o["wildcard"] for i in o["garment_ids"]
    }
    # The wildcard is built around the most neglected piece not shown otherwise.
    pick = old if old.id not in others else month
    assert pick.id in wild[0]["garment_ids"]
    assert uni.id not in {i for o in answer["outfits"] for i in o["garment_ids"]}


async def test_neglect_counts_only_eligible_in_season_days(
    hass: HomeAssistant, freezer
) -> None:
    hub = await setup(hass)
    winter = make(hub, "Wool coat", "outerwear", worn_days_ago=40)
    winter.description["seasons"] = ["winter"]
    summer = make(hub, "Linen top", "top", worn_days_ago=40)
    summer.description["seasons"] = ["summer"]
    washing = make(hub, "Jeans", "bottom", worn_days_ago=40)
    now = dt_util.utcnow()  # 30 Nov: fall
    hub.suggest.count_eligible_day(now)  # first count: seeded with 40 days
    assert summer.suggest_state["eligible_days"] == 40  # out of season: no +1
    freezer.move_to("2026-12-02 12:00:00+00:00")  # winter
    washing.state = "in_wash"
    for day in range(10):
        hub.suggest.count_eligible_day(dt_util.utcnow() + timedelta(days=day))
    assert winter.suggest_state["eligible_days"] == 50  # 40 + 10 winter days
    assert summer.suggest_state["eligible_days"] == 40  # never in season
    assert washing.suggest_state["eligible_days"] == 41  # in the wash: no clock
    n_winter = hub.suggest.neglect(winter, dt_util.utcnow())
    n_summer = hub.suggest.neglect(summer, dt_util.utcnow())
    assert n_winter > n_summer > 0
    hub.record_wear(winter)
    assert hub.suggest.neglect(winter, dt_util.utcnow()) == 0


async def test_closet_tap_suggests_around_the_garment(
    hass: HomeAssistant, freezer
) -> None:
    hub = await setup(hass)
    top = make(hub, "Blue shirt", "top", worn_days_ago=10)
    make(hub, "Jeans", "bottom", worn_days_ago=10)
    make(hub, "Chinos", "bottom", worn_days_ago=10)
    top.recent_taps = []
    await hub.async_handle_tap("closet_1", top.uids[0])
    await hass.async_block_till_done()
    assert top.state == STATE_WEARING
    latest = hub.suggest.latest[SAM]
    assert latest["anchor"] == top.id
    assert latest["outfits"] and all(
        top.id in o["garment_ids"] for o in latest["outfits"]
    )


# --- AI combinations -------------------------------------------------------------------


async def test_ai_combines_from_names_and_attributes_only(
    hass: HomeAssistant,
) -> None:
    hub = await setup(hass)
    top = make(hub, "Blue shirt", "top", worn_days_ago=10)
    bottom = make(hub, "Black jeans", "bottom", worn_days_ago=10)
    other = make(hub, "Grey chinos", "bottom", worn_days_ago=10)
    top.fit_feedback = [{"id": "f", "tightness": -2}]
    top.fit_score = 20.0
    hub.catalog.set_owner_settings(
        SAM, weight_entity="sensor.w", measurements={"waist": 77.75}
    )
    calls: list[dict[str, Any]] = []

    async def fake(_hass: Any, **kwargs: Any) -> Any:
        calls.append(kwargs)
        text = kwargs["instructions"]
        alias = {
            name: line.split(":")[0]
            for line in text.splitlines()
            for name in (top.name, bottom.name, other.name)
            if f": {name} (" in line
        }
        return SimpleNamespace(
            data={
                "outfit_1": [alias[top.name], alias[bottom.name]],
                "reason_1": "Classic navy and black",
                "outfit_2": [alias[bottom.name], alias[other.name]],  # invalid
                "reason_2": "",
                "outfit_3": ["c99"],
                "reason_3": "",
            }
        )

    with patch(GEN, fake):
        answer = await hub.suggest.async_suggest(SAM)
    prompt = calls[0]["instructions"]
    assert "attachments" not in calls[0] or not calls[0].get("attachments")
    for secret in ("77.75", "sensor.w", "tight", "fit_", "fit score", "weight", "20.0"):
        assert secret not in prompt.lower()
    ai = [o for o in answer["outfits"] if o["source"] == "ai"]
    assert len(ai) == 1 and set(ai[0]["garment_ids"]) == {top.id, bottom.id}
    assert ai[0]["note"] == "Classic navy and black"

    async def broken(_hass: Any, **kwargs: Any) -> Any:
        raise RuntimeError("provider down")

    with patch(GEN, broken):
        answer = await hub.suggest.async_suggest(SAM)
    assert answer["outfits"] and all(o["source"] == "local" for o in answer["outfits"])


# --- skips, "Still want this?", listings ---------------------------------------------------


async def test_skips_raise_still_want_max_two_a_week(
    hass: HomeAssistant, freezer
) -> None:
    hub = await setup(hass)
    tops = [make(hub, f"Top {i}", "top", worn_days_ago=150) for i in range(3)]
    for g in tops:
        g.skip_count = 8
        g.suggest_state = {"eligible_days": 119, "eligible_on": "2026-11-29"}
    hub.suggest.count_eligible_day(dt_util.utcnow())
    hub.suggest.count_eligible_day(dt_util.utcnow())  # once per day
    assert all(g.suggest_state["eligible_days"] == 120 for g in tops)
    raised = hub.suggest.ask_still_want(dt_util.utcnow())
    assert len(raised) == 2  # max 2 cards a week
    assert hub.garment_view(raised[0])["still_want"]["skips"] == 8
    freezer.tick(timedelta(days=8))
    assert len(hub.suggest.ask_still_want(dt_util.utcnow())) == 1
    # A wear resets everything.
    hub.record_wear(tops[0])
    assert tops[0].skip_count == 0 and "still_want" not in tops[0].suggest_state


async def test_respond_skip_counts_and_keep_snoozes(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    top = make(hub, "Top", "top", worn_days_ago=10)
    make(hub, "Jeans", "bottom", worn_days_ago=10)
    answer = await hub.suggest.async_suggest(SAM, use_ai=False)
    oid = answer["outfits"][0]["id"]
    hub.suggest.respond(SAM, oid, "skip")
    assert top.skip_count == 1 and top.suggest_state["last_skipped"]
    top.skip_count, top.suggest_state = 9, {"eligible_days": 130, "still_want": {}}
    await hub.async_still_want(top, "keep")
    assert top.skip_count == 0 and top.suggest_state["snooze_until"]
    assert hub.suggest.ask_still_want(dt_util.utcnow()) == []


async def test_donate_frees_the_tag_and_sell_writes_a_listing(
    hass: HomeAssistant,
) -> None:
    hub = await setup(hass)
    jacket = make(hub, "Rain jacket", "outerwear")
    jacket.brand, jacket.size = "Outdoor Research", {"label": "M"}
    jacket.purchase = {"price": 120.0, "currency": "USD"}
    uid = jacket.uids[0]
    await hub.async_still_want(jacket, "sell")
    assert jacket.lifecycle == "for_sale" and jacket.uids == [uid]  # still here
    listing = jacket.listing
    assert listing["method"] == "local" and listing["price"] == 42
    assert listing["title"] == "Outdoor Research Rain jacket size M"
    hub.set_lifecycle(jacket, "sold")
    assert jacket.uids == [] and hub.catalog.by_uid(uid) is None
    shirt = make(hub, "Old shirt", "top")
    suid = shirt.uids[0]
    await hub.async_still_want(shirt, "donate")
    assert shirt.lifecycle == "donated" and hub.catalog.by_uid(suid) is None
    coat = make(hub, "Winter coat", "outerwear")
    await hub.async_still_want(coat, "store")
    assert coat.lifecycle == "stored" and coat.uids  # stored keeps its tag


async def test_ai_listing(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    top = make(hub, "Silk blouse", "top")
    top.fit_feedback = [{"id": "f", "tightness": 2}]

    async def fake(_hass: Any, **kwargs: Any) -> Any:
        assert "tightness" not in kwargs["instructions"]
        return SimpleNamespace(
            data={"title": "Silk blouse, size S", "text": "Lovely.", "price": 25}
        )

    with patch(GEN, fake):
        listing = await hub.async_make_listing(top)
    assert listing["method"] == "ai" and listing["price"] == 25
    assert top.sale_price == 25.0


# --- the daily push ------------------------------------------------------------------------


async def test_push_before_the_shift_once_and_never_when_away(
    hass: HomeAssistant, freezer
) -> None:
    hub = await setup(hass)
    sent: list[dict[str, Any]] = []

    async def capture(call: Any) -> None:
        sent.append(dict(call.data))

    hass.services.async_register("notify", "mobile_app_sam", capture)
    hub.catalog.set_owner_settings(SAM, notify="notify.mobile_app_sam")
    schedule(hub, deliver="before_shift", shift_start="07:00", uniform=True,
             week={"mon": "uniform", "tue": "away"})  # fmt: skip
    make(hub, "Uniform shirt", "top", uniform=True)
    make(hub, "Uniform pants", "bottom", uniform=True)
    freezer.move_to("2026-11-30 13:30:00+00:00")  # 05:30 local: too early
    await hub.async_suggestion_push(dt_util.utcnow())
    assert sent == []
    freezer.move_to("2026-11-30 14:05:00+00:00")  # 06:05 local
    await hub.async_suggestion_push(dt_util.utcnow())
    await hub.async_suggestion_push(dt_util.utcnow())
    await hass.async_block_till_done()
    assert len(sent) == 1 and sent[0]["message"].startswith("Today (uniform day): ")
    actions = [a["action"] for a in sent[0]["data"]["actions"]]
    assert actions[0].startswith(f"LH_SUG|{SAM}|") and actions[0].endswith("|wear")
    hass.bus.async_fire("mobile_app_notification_action", {"action": actions[1]})
    await hass.async_block_till_done()
    assert all(g.skip_count == 1 for g in hub.catalog.garments.values() if g.uniform)
    freezer.move_to("2026-12-01 15:00:00+00:00")  # Tuesday: away
    await hub.async_suggestion_push(dt_util.utcnow())
    assert len(sent) == 1


# --- stats and privacy -------------------------------------------------------------------


async def test_stats_sensors_exclude_uniforms(hass: HomeAssistant) -> None:
    hub = await setup(hass)
    make(hub, "Worn", "top", worn_days_ago=10)
    make(hub, "Unworn", "top", worn_days_ago=100)
    make(hub, "Never", "bottom")
    make(hub, "Uniform", "top", uniform=True)
    hub.notify_changed()
    await hass.async_block_till_done()
    stats = hub.stats(SAM)
    assert (stats["garments"], stats["worn_90d"], stats["unworn_90d"]) == (3, 1, 2)
    pct = hass.states.get("sensor.laundry_hub_sam_worn_90d_pct")
    unworn = hass.states.get("sensor.laundry_hub_sam_unworn_90d")
    assert pct is not None and pct.state == "33"
    assert unworn is not None and unworn.state == "2"
    assert set(unworn.attributes["garments"]) == {"Unworn", "Never"}


async def test_members_get_only_their_own_suggestions_and_stats(
    hass: HomeAssistant, hass_ws_client, kid
) -> None:
    hub = await setup(hass, app_access="household")
    hass.states.async_set(ALEX, "home", {"user_id": kid[0].id})
    make(hub, "Sam top", "top", worn_days_ago=10)
    make(hub, "Sam jeans", "bottom", worn_days_ago=10)
    make(hub, "Alex top", "top", owner=ALEX, worn_days_ago=10)
    make(hub, "Alex jeans", "bottom", owner=ALEX, worn_days_ago=10)
    await hub.suggest.async_suggest(SAM, use_ai=False)
    member = Client(await hass_ws_client(hass, kid[1]))
    res = (await member("suggest/get"))["result"]
    assert res["owner"] == ALEX and res["outfits"]
    assert (await member("suggest/get", owner=SAM))["error"]["code"] == "unauthorized"
    data = (await member("data"))["result"]
    assert set(data["suggestions"]) == {ALEX} and set(data["stats"]) == {ALEX}
    assert (await member("stats/get"))["result"]["garments"] == 2
    res = await member("owner/settings", schedule={"source": "inferred"})
    assert res["result"]["schedule"]["source"] == "inferred"
    res = await member("owner/settings", schedule={"overrides": {"2026-12-24": "away"}})
    assert res["result"]["schedule"]["overrides"] == {"2026-12-24": "away"}
    res = await member("owner/settings", schedule={"overrides": {"2026-12-24": None}})
    assert res["result"]["schedule"]["overrides"] == {}

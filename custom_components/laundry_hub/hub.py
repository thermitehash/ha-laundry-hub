"""Laundry Hub runtime: tap handling, catalog operations, lights, feedback."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
import logging
import re
from types import MappingProxyType
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import (
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
)
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util
from homeassistant.util.ulid import ulid_now

from . import flow, review, taxonomy
from .access import Caller, Forbidden, can_see_garment
from .care import TO_CONFIRM, CareAdvisor
from .closets import ClosetError, Closets, is_closet
from .const import (
    CHECK_FIRMWARE,
    CONF_COLOR,
    CONF_FEEDBACK_TIMEOUT,
    CONF_FLASH_DURATION,
    CONF_FOLLOW_HA_THEME,
    CONF_LIGHT_ENTITY,
    CONF_MISSING_AFTER,
    CONF_NAME,
    CONF_NOTIFY_TARGET,
    CONF_ORDER,
    CONF_STATION_DEVICES,
    DEFAULT_FEEDBACK_TIMEOUT,
    DEFAULT_FLASH_DURATION,
    DEFAULT_MISSING_AFTER,
    DOMAIN,
    EVENT_PILE,
    EVENT_UNKNOWN,
    EVENT_WEARING,
    FEEDBACK_CHECK,
    FEEDBACK_ERROR,
    FEEDBACK_KNOWN,
    FEEDBACK_UNKNOWN,
    MAX_NAME_LEN,
    MAX_NOTES_LEN,
    MIN_WINDOW_HOURS,
    MODE_AUTO,
    MODE_DRY,
    MODE_SORT,
    MODES,
    PANEL_URL,
    PHOTOS_URL,
    SIGNAL_TAP,
    SIGNAL_UPDATE,
    STATE_DRYING,
    STATE_IN_WASH,
    STATE_NEW,
    STATE_PUT_AWAY,
    STATE_WEARING,
    STATION_LAUNDRY,
    STATIONS,
    SUBENTRY_DRY_TYPE,
    SUBENTRY_WASH_BIN,
    TAP_EVENT,
    VERSION,
    ZONE_TYPES,
)
from .fit import FitTracker
from .laundry import Laundry
from .lights import FlashController
from .models import Garment, InvalidUid, Zone, garment_problems, normalize_uid
from .photos import PhotoError, decode_photo, thumb_name
from .purchases import PurchaseInbox, rank_cards
from .revs import RevTracker
from .scans import Scans
from .schedule import Schedules, parse_hhmm
from .smartadd import DRAFT, SmartAdd
from .statemachine import Decision, InvalidTap, TapInput, decide, is_missing
from .store import Catalog, CatalogError
from .suggest import KEEP_SNOOZE, Suggester, weather_units
from .taxonomy import LIFECYCLES
from .tryons import TryOns
from .wardrobe import Wardrobe
from .wear import WEAR_AFTER, WearTracker
from .wearing import WearingToday

_LOGGER = logging.getLogger(__name__)

NOTIFY_THROTTLE = timedelta(hours=1)
BASE_VIEW_KEYS = (
    "id", "uids", "name", "owner", "wash_bin", "dry_type", "notes", "photos", "state",
    "location", "last_seen", "last_laundry_tap", "created", "recent_taps", "lifecycle",
)  # fmt: skip
MISSING_REFRESH = timedelta(hours=1)
OUTING_CHECK = timedelta(minutes=15)  # "out 4 h without a closet return = worn"
LINK_WINDOW = timedelta(minutes=2)  # "Attach tag": the next unknown tap links
# How much a manually set state is trusted as it ages (v0.2.8). Station taps
# are trusted fully; a hand-set state is fresh for FRESH_FOR, then fades to
# STALE_WEIGHT at STALE_AFTER. Future suggestions multiply by this weight.
FRESH_FOR = timedelta(days=2)
STALE_AFTER = timedelta(days=30)
STALE_WEIGHT = 0.25
UNKNOWN_WEIGHT = 0.5  # an untagged garment nobody has updated yet
MAX_WEAR_LOG = 1000  # oldest wears are dropped beyond this
# Availability for outfit ranking (v0.2.8 foundation; no UI until v0.3).
AVAILABILITY = {STATE_PUT_AWAY: 1.0, "new": 0.6, STATE_IN_WASH: 0.0, STATE_DRYING: 0.0}
ZONE_NAME_MAX = 40  # v0.3.19 in-app add / rename
WORN_AVAILABILITY = 0.3  # worn and not yet back in the laundry or closet
NEUTRAL = 0.5  # what an untrusted state fades towards
RECENTLY_WORN = timedelta(days=2)
RECENTLY_WORN_FACTOR = 0.7


def wear_entries(garment: Garment) -> list[dict[str, Any]]:
    """The garment's wear log entries (anything malformed is skipped)."""
    return [w for w in garment.wear_log if isinstance(w, dict) and w.get("at")]


def cost_per_wear(garment: Garment) -> float | None:
    """Purchase price / wears (None without a price or a wear)."""
    price = (garment.purchase or {}).get("price")
    wears = len(wear_entries(garment))
    if not isinstance(price, (int, float)) or isinstance(price, bool) or not wears:
        return None
    return round(float(price) / wears, 2)


def last_worn(garment: Garment) -> str | None:
    """ISO time of the latest wear, or None."""
    times = [str(w["at"]) for w in wear_entries(garment)]
    return max(times) if times else None


def availability(garment: Garment, now: datetime) -> float:
    """How likely the garment is ready to wear now (0..1). Internal; for v0.3.

    The laundry state gives a base (put away 1, new 0.6, in the wash or
    drying 0; worn and not back yet 0.3). An untrusted state (an untagged
    garment updated long ago) fades towards a neutral 0.5 instead of being
    believed, and anything worn in the last 2 days is a little less likely.
    """
    base = (
        WORN_AVAILABILITY if garment.out_since else AVAILABILITY.get(garment.state, 0.5)
    )
    trust = state_confidence(garment, now)
    score = trust * base + (1 - trust) * NEUTRAL
    worn = last_worn(garment)
    when = dt_util.parse_datetime(worn) if worn else None
    if when is not None and now - when < RECENTLY_WORN:
        score *= RECENTLY_WORN_FACTOR
    return round(score, 3)


def rank_available(
    garments: Iterable[Garment], now: datetime
) -> list[tuple[Garment, float]]:
    """Active garments, most likely ready to wear first (internal, tested)."""
    scored = [(g, availability(g, now)) for g in garments if g.lifecycle == "active"]
    return sorted(scored, key=lambda item: (-item[1], item[0].name.lower()))


def state_confidence(garment: Garment, now: datetime) -> float:
    """How much to trust the garment's laundry state (0..1).

    Tagged garments are tracked by stations: 1.0. An untagged garment's state
    is only as good as its last manual update, so it fades with age; never
    updated at all, it's a coin toss.
    """
    if garment.tagged:
        return 1.0
    if garment.state_updated is None:
        return UNKNOWN_WEIGHT
    age = now - garment.state_updated
    if age <= FRESH_FOR:
        return 1.0
    if age >= STALE_AFTER:
        return STALE_WEIGHT
    span = (STALE_AFTER - FRESH_FOR).total_seconds()
    fade = (age - FRESH_FOR).total_seconds() / span
    return round(1.0 - fade * (1.0 - STALE_WEIGHT), 3)


@dataclass(slots=True)
class LinkSession:
    """Waiting for an unknown tap to link to a garment (v0.2.8)."""

    garment_id: str
    replace: bool
    expires: datetime
    user_id: str | None


def validation_error(
    key: str, message: str, **placeholders: Any
) -> ServiceValidationError:
    """Build a translatable validation error with an English fallback."""
    return ServiceValidationError(
        message,
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders={k: str(v) for k, v in placeholders.items()},
    )


def zone_from_subentry(sub: ConfigSubentry) -> Zone:
    """Build a Zone from a config subentry (tolerates partial data)."""
    data = sub.data
    raw_color = data.get(CONF_COLOR) or (255, 255, 255)
    try:
        color = tuple(max(0, min(255, int(c))) for c in raw_color)[:3]
    except (TypeError, ValueError):
        color = (255, 255, 255)
    if len(color) != 3:
        color = (255, 255, 255)
    try:
        order = int(data.get(CONF_ORDER, 0))
    except (TypeError, ValueError):
        order = 0
    return Zone(
        id=sub.subentry_id,
        type=sub.subentry_type,
        name=str(data.get(CONF_NAME) or sub.title),
        color=(color[0], color[1], color[2]),
        light_entity=data.get(CONF_LIGHT_ENTITY) or None,
        order=order,
    )


@dataclass(frozen=True, slots=True)
class TapResult:
    """Outcome of a processed tap (for tests and the event entity)."""

    uid: str
    station: str
    feedback: str
    event_type: str
    garment_id: str | None = None
    decision: Decision | None = None


class LaundryHub:
    """Runtime object stored in entry.runtime_data."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize."""
        self.hass = hass
        self.entry = entry
        self.reload_basis: Any = None  # set in async_setup_entry (v0.3.24)
        self.catalog = Catalog(hass)
        self.flash = FlashController(hass)
        self._tap_lock = asyncio.Lock()
        self._unsubs: list[Callable[[], None]] = []
        self._notified: dict[str, datetime] = {}
        self._link: LinkSession | None = None
        self._user_names: dict[str, str] = {}
        self._wear_undo: dict[str, datetime | None] = {}
        self.zone_snapshot: dict[str, ConfigSubentry] = dict(entry.subentries)
        self.wardrobe = Wardrobe(self)
        self.purchases = PurchaseInbox(self)
        self.wear = WearTracker(self)
        self.fit = FitTracker(self)
        self.schedule = Schedules(self)  # v0.3.1
        self.suggest = Suggester(self)
        self.wearing = WearingToday(self)  # v0.3.28
        self.scans = Scans(hass)  # v0.3.2
        self.tryons = TryOns(self)
        self.smart = SmartAdd(self)  # v0.3.4
        self.care = CareAdvisor(self)  # v0.3.7
        self.laundry = Laundry(self)  # v0.3.8 settings, washer, loads
        self._daily_done: str | None = None
        self.closets = Closets(self)  # v0.3.19
        self.revs = RevTracker(self)

    # --- settings ------------------------------------------------------

    @property
    def options(self) -> dict[str, Any]:
        """Entry options merged over data (data used by older entries)."""
        return {**self.entry.data, **self.entry.options}

    @property
    def flash_duration(self) -> float:
        """Seconds a zone light stays on."""
        return float(self.options.get(CONF_FLASH_DURATION, DEFAULT_FLASH_DURATION))

    @property
    def feedback_timeout(self) -> float:
        """Seconds to wait for a station feedback action."""
        return float(self.options.get(CONF_FEEDBACK_TIMEOUT, DEFAULT_FEEDBACK_TIMEOUT))

    @property
    def missing_after(self) -> timedelta:
        """Not seen for this long → missing."""
        return timedelta(
            days=float(self.options.get(CONF_MISSING_AFTER, DEFAULT_MISSING_AFTER))
        )

    # --- zones ---------------------------------------------------------

    @property
    def zones(self) -> dict[str, Zone]:
        """All zones keyed by subentry id."""
        return {
            sid: zone_from_subentry(sub)
            for sid, sub in self.entry.subentries.items()
            if sub.subentry_type in ZONE_TYPES
        }

    def zones_of(self, zone_type: str) -> list[Zone]:
        """Zones of one type, sorted by order then name."""
        return sorted(
            (z for z in self.zones.values() if z.type == zone_type),
            key=lambda z: (z.order, z.name.lower()),
        )

    def resolve_zone(self, value: str, zone_type: str | None = None) -> Zone:
        """Resolve a zone by subentry id or (case-insensitive) name."""
        zones = self.zones
        zone = zones.get(value)
        if zone is None:
            matches = [
                z
                for z in zones.values()
                if z.name.casefold() == str(value).casefold()
                and (zone_type is None or z.type == zone_type)
            ]
            zone = matches[0] if len(matches) == 1 else None
        if zone is None or (zone_type is not None and zone.type != zone_type):
            kind = zone_type or "zone"
            raise validation_error(
                "unknown_zone", f"Unknown {kind}: {value}", zone=value, kind=kind
            )
        return zone

    # --- lifecycle -----------------------------------------------------

    async def async_setup(self) -> None:
        """Load the catalog and start listening for taps."""
        await self.catalog.async_load()
        self.suggest.load()  # v0.3.5: the latest suggestions survive a restart
        self._repair_dangling_zones()
        self._repair_dangling_closets()
        self.revs.sync()
        self.entry.async_create_background_task(
            self.hass,
            self.wardrobe.async_ensure_thumbnails(),
            "laundry_hub thumbnails",
        )
        self.entry.async_create_background_task(
            self.hass, self.scans.async_cleanup(), "laundry_hub scans"
        )
        self._unsubs.append(self.hass.bus.async_listen(TAP_EVENT, self._handle_event))
        self._unsubs.append(
            async_track_time_interval(self.hass, self._refresh_missing, MISSING_REFRESH)
        )
        self._unsubs.append(
            async_track_time_interval(self.hass, self._check_outings, OUTING_CHECK)
        )
        # v0.3.31: at local midnight what was worn today goes on the Standby pile.
        self._unsubs.append(
            async_track_time_change(
                self.hass, self._refresh_missing, hour=0, minute=0, second=0
            )
        )
        self._unsubs.append(
            self.hass.bus.async_listen(
                "mobile_app_notification_action", self._notification_action
            )
        )
        await self.purchases.async_setup()
        self.laundry.setup()  # v0.3.8: follow a load across restarts

    async def async_unload(self) -> None:
        """Stop listeners, turn off lights and flush storage."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self.laundry.unload()
        await self.purchases.async_unload()
        await self.flash.async_stop()
        await self.catalog.async_flush()

    def _repair_dangling_closets(self) -> None:
        """v0.3.19: garments in a closet that no longer exists go to the first."""
        known = set(self.closets.ids())
        first = self.closets.ids()[0]
        changed = False
        for garment in self.catalog.garments.values():
            if is_closet(garment.location) and garment.location not in known:
                if garment.state == STATE_PUT_AWAY:
                    _LOGGER.warning(
                        "Garment %s was in a deleted closet; moved to %s",
                        garment.name,
                        self.closets.name(first),
                    )
                    garment.location = first
                else:
                    garment.location = None
                changed = True
        if changed:
            self.catalog.schedule_save()

    def _repair_dangling_zones(self) -> None:
        """Fix garments whose zone vanished while HA was not running.

        Normally removal of an in-use zone is blocked/undone; this is a last line
        of defence (e.g. a restored backup) so no garment points at a deleted zone.
        """
        bins = self.zones_of(SUBENTRY_WASH_BIN)
        dries = self.zones_of(SUBENTRY_DRY_TYPE)
        zone_ids = set(self.zones)
        changed = False
        for garment in self.catalog.garments.values():
            if garment.wash_bin not in zone_ids and bins:
                _LOGGER.warning(
                    "Garment %s pointed at missing wash bin; moved to %s",
                    garment.name,
                    bins[0].name,
                )
                garment.wash_bin = bins[0].id
                changed = True
            if garment.dry_type not in zone_ids and dries:
                _LOGGER.warning(
                    "Garment %s pointed at missing dry type; moved to %s",
                    garment.name,
                    dries[0].name,
                )
                garment.dry_type = dries[0].id
                changed = True
        if changed:
            self.catalog.schedule_save()

    @callback
    def _check_outings(self, now: datetime) -> None:
        now = dt_util.as_utc(now)
        self.wear.check_outings(now)
        self.fit.sample_weights(now)
        self.entry.async_create_background_task(
            self.hass, self.async_pile_reminders(now), "laundry_hub pile reminders"
        )
        self.entry.async_create_background_task(
            self.hass, self.async_suggestion_jobs(now), "laundry_hub suggestions"
        )

    async def async_suggestion_jobs(self, now: datetime) -> None:
        """v0.3.1: calendars (hourly), daily counts and cards, the daily push."""
        await self.schedule.async_refresh(now)
        today = dt_util.as_local(now).date().isoformat()
        if self._daily_done != today:
            self._daily_done = today
            self.suggest.count_eligible_day(now)
            self.suggest.ask_still_want(now)
        await self.async_suggestion_push(now)
        await self.suggest.async_refresh_stale(now)  # v0.3.5: day, day type, weather
        await self.tryons.async_reminders(now)  # v0.3.2: still returning after 14 days

    def person_window(
        self, owner: str, now: datetime
    ) -> tuple[datetime, datetime, str] | None:
        """The hours a refreshed suggestion should cover (v0.3.25).

        The same hours as the morning suggestion: today's shift on a work day,
        else the day. None when the person is away or less than
        ``MIN_WINDOW_HOURS`` of those hours are left (then: the next 12 hours).
        """
        local = dt_util.as_local(now)
        day = self.schedule.day_type(owner, local.date())
        if day["type"] == "away":
            return None
        start, end, label = self._out_window(
            owner, local, day, self.schedule.config(owner)
        )
        if end - max(start, local) < timedelta(hours=MIN_WINDOW_HOURS):
            return None
        return start, end, label

    @staticmethod
    def _out_window(
        owner: str, local: datetime, day: dict[str, Any], cfg: dict[str, Any]
    ) -> tuple[datetime, datetime, str]:
        """The hours the person will be out today, and a label for them.

        Work/uniform days: the shift (a calendar event's own start and end, or
        the shift length). Other days: the morning to "Evening ends at".
        """
        del owner
        start = dt_util.parse_datetime(day.get("shift_start") or "")
        end = dt_util.parse_datetime(day.get("shift_end") or "")
        if start is not None and end is not None and end > local:
            source = (
                "from calendar"
                if day.get("shift_from") == "calendar"
                else "shift length"
            )
            label = (
                f"Shift {dt_util.as_local(start):%H:%M}–{dt_util.as_local(end):%H:%M} "
                f"{source}"
            )
            return max(start, local), end, label
        morning = datetime.combine(
            local.date(), parse_hhmm(cfg.get("morning")), tzinfo=local.tzinfo
        )
        evening = datetime.combine(
            local.date(), parse_hhmm(cfg.get("evening"), "21:00"), tzinfo=local.tzinfo
        )
        begin = max(morning, local)
        finish = max(evening, local + timedelta(hours=1))
        return begin, finish, f"Day {begin:%H:%M}–{finish:%H:%M}"

    async def async_suggestion_push(self, now: datetime) -> None:
        """Push today's suggestion: in the morning or an hour before the shift."""
        local = dt_util.as_local(now)
        today = local.date().isoformat()
        for owner in list(self.catalog.owners):
            settings = self.catalog.owner_settings(owner)
            cfg = self.schedule.config(owner)
            if cfg["deliver"] == "off" or not settings.get("notify"):
                continue
            if settings.get("suggest_last_push") == today:
                continue
            if self.wearing.view(owner, now) is not None:
                continue  # v0.3.28: already dressed
            day = self.schedule.day_type(owner, local.date())
            if day["type"] == "away":
                continue
            due = datetime.combine(
                local.date(), parse_hhmm(cfg.get("morning")), tzinfo=local.tzinfo
            )
            if cfg["deliver"] == "before_shift" and day["shift_start"]:
                start = dt_util.parse_datetime(day["shift_start"])
                if start is not None:
                    due = dt_util.as_local(start) - timedelta(hours=1)
            if local < due:
                continue
            self.catalog.set_owner_settings(owner, suggest_last_push=today)
            start, end, label = self._out_window(owner, local, day, cfg)
            answer = await self.suggest.async_suggest(
                owner, now=now, window=(start, end), window_label=label
            )
            if not answer["outfits"]:
                continue
            first = answer["outfits"][0]
            names = [
                self.catalog.garments[g].name
                for g in first["garment_ids"]
                if g in self.catalog.garments
            ]
            labels = {"work": settings["work_label"], "uniform": "uniform day"}
            labels["off"] = "day off"
            label = labels.get(answer["context"], answer["context"])
            cover = next(
                (
                    self.catalog.garments[g].photo
                    for g in first["garment_ids"]
                    if g in self.catalog.garments and self.catalog.garments[g].photo
                ),
                None,
            )
            await self.async_notify(
                str(settings["notify"]),
                "Laundry Hub",
                f"Today ({label}): " + " + ".join(names),
                actions=[
                    {
                        "action": f"LH_SUG|{owner}|{first['id']}|wear",
                        "title": "Wear this",
                    },
                    {"action": f"LH_SUG|{owner}|{first['id']}|skip", "title": "Skip"},
                ],
                url=f"/{PANEL_URL}?tab=home",
                image=f"{PHOTOS_URL}/{thumb_name(cover)}" if cover else None,
            )

    async def async_notify(
        self,
        target: str,
        title: str,
        message: str,
        *,
        actions: list[dict[str, Any]] | None = None,
        url: str | None = None,
        image: str | None = None,
    ) -> None:
        """Send a notification to a notify entity or a notify service (mobile app).

        Never include weight, measurements or fit scores in ``message``.
        """
        try:
            if target.startswith("notify.") and self.hass.states.get(target):
                await self.hass.services.async_call(
                    "notify",
                    "send_message",
                    {"entity_id": target, "title": title, "message": message},
                    blocking=True,
                )
                return
            service = target.removeprefix("notify.")
            if not self.hass.services.has_service("notify", service):
                _LOGGER.warning("Notify target %s not found", target)
                return
            data: dict[str, Any] = {}
            if actions:
                data["actions"] = actions
            if url:
                data.update(url=url, clickAction=url)
            if image:
                data["image"] = image
            payload: dict[str, Any] = {"title": title, "message": message}
            if data:
                payload["data"] = data
            await self.hass.services.async_call(
                "notify", service, payload, blocking=True
            )
        except (HomeAssistantError, ValueError) as err:
            _LOGGER.warning("Notification failed: %s", err)

    @callback
    def _notification_action(self, event: Event) -> None:
        """Buttons on our notifications (mobile app): fit answers, pile actions."""
        action = str(event.data.get("action") or "")
        if (
            self.fit.handle_action(action)
            or self.tryons.handle_action(action)
            or self.care.handle_action(action)
            or self.laundry.handle_action(action)
        ):
            return
        parts = action.split("|")
        if len(parts) == 4 and parts[0] == "LH_SUG":
            try:
                self.suggest.respond(parts[1], parts[2], parts[3])
            except HomeAssistantError as err:
                _LOGGER.debug("Suggestion action ignored: %s", err)
            return
        if len(parts) == 3 and parts[0] == "LH_PILE":
            garment = self.catalog.garments.get(parts[1])
            if garment is not None:
                try:
                    self.pile_action(garment, parts[2])
                except HomeAssistantError as err:
                    _LOGGER.debug("Pile action ignored: %s", err)

    def stat_owners(self) -> list[str]:
        """v0.3.9: people with a stats sensor: own a garment and still exist."""
        return sorted(
            {
                g.owner
                for g in self.catalog.garments.values()
                if g.owner and g.lifecycle != DRAFT
            }
            - self._known_gone_owners()
        )

    def _known_gone_owners(self) -> set[str]:
        """Person entities that were removed from Home Assistant."""
        return {
            g.owner
            for g in self.catalog.garments.values()
            if g.owner
            and g.owner.startswith("person.")
            and self.hass.states.get(g.owner) is None
            and self.hass.is_running
        }

    def assign_unowned(self, owner: str) -> int:
        """v0.3.10: every active garment without an owner goes to ``owner``."""
        person = self.validate_owner(owner)
        if person is None:
            raise validation_error("invalid_owner", "Choose a person")
        count = 0
        for g in self.catalog.garments.values():
            if not g.owner and g.lifecycle == "active":
                g.owner = person
                count += 1
        if count:
            self.catalog.schedule_save()
            self.notify_changed()
        return count

    def clean_to_put_away(self) -> list[Garment]:
        """v0.3.9: clean after a load (put away, location laundry), not in a closet."""
        return [
            g
            for g in self.catalog.garments.values()
            if g.state == STATE_PUT_AWAY
            and g.location == STATION_LAUNDRY
            and g.lifecycle == "active"
        ]

    def flow_garments(
        self, owner: str | None, step: str | None = None
    ) -> list[Garment]:
        """v0.3.15: one person's active garments, optionally in one flow step."""
        if owner is None:
            return []
        return [
            g
            for g in self.catalog.garments.values()
            if g.owner == owner
            and (at := self.flow_step(g)) is not None
            and step in (None, at)
        ]

    def flow_step(self, garment: Garment, now: datetime | None = None) -> str | None:
        """v0.3.31: the flow step, with what someone has on now as ``wearing``."""
        return flow.step_of(garment, worn=self.wearing.is_worn(garment, now))

    def flow_counts(self, owner: str | None) -> dict[str, Any] | None:
        """v0.3.15: the progress flow for one person (None: not linked to one)."""
        if owner is None:
            return None
        return flow.counts(self.flow_garments(owner), self.wearing.is_worn)

    def clean_counts(self) -> dict[str, Any]:
        """v0.3.14: the Clean (to put away) count for data: total and per person."""
        clean = self.clean_to_put_away()
        people: dict[str, int] = {}
        for g in clean:
            if g.owner:
                people[g.owner] = people.get(g.owner, 0) + 1
        return {"total": len(clean), "by_person": people}

    def pile_action(self, garment: Garment, action: str) -> Garment:
        """From the pile (reminder or panel): ``closet`` or ``laundry``."""
        if garment.state != STATE_WEARING:
            raise validation_error(
                "not_out", f"{garment.name} isn't out", name=garment.name
            )
        now = dt_util.utcnow()
        if action == "laundry":
            self.wear.outing_wear(garment, station=None)
            target = STATE_IN_WASH
            location = STATION_LAUNDRY if garment.tagged else None
        elif action == "closet":
            since = dt_util.parse_datetime(
                str((garment.outing or {}).get("since") or "")
            )
            if since is not None and now - since >= WEAR_AFTER:
                self.wear.outing_wear(garment, station=None)
            target = STATE_PUT_AWAY
            location = self.back_to_closet(garment)
        else:
            raise validation_error("invalid_action", f"{action} isn't a pile action")
        garment.state, garment.location = target, location
        self.wear.after_state_change(garment, target, True)
        garment.state_source = "manual"
        garment.state_updated = now
        self.catalog.record_garment_tap(
            garment,
            {"time": now.isoformat(), "station": "manual", "event": target,
             "mode": "manual", "repeat": False},
        )  # fmt: skip
        self.catalog.schedule_save()
        self.notify_changed()
        return garment

    def back_to_closet(self, garment: Garment) -> str | None:
        """Where "Back to closet" puts an out garment.

        The closet it came out of; else (v0.3.20) its owner's default closet;
        else the first closet for a tagged garment, and no closet for an
        untagged one (clean, place unknown), as before.
        """
        came_from = (garment.outing or {}).get("from")
        if is_closet(came_from) and self.closets.get(str(came_from)) is not None:
            return str(came_from)
        mine = self.closets.default_for(garment.owner)
        if mine is not None:
            return mine
        if is_closet(came_from):  # its closet was deleted
            return self.closets.for_station(str(came_from)) if garment.tagged else None
        return self.closets.ids()[0] if garment.tagged else None

    def to_standby(self, garment: Garment) -> Garment:
        """v0.3.20 (standby_manual): put a garment on the standby pile by hand.

        Same as the phone's "Out (could wear again)", for any garment, tagged
        or not (the panel and untagged garments have no tag to scan). Taken
        from a closet, it counts as one wear; already out, it is marked as on
        the pile (its outing's wear logged once).
        """
        if garment.lifecycle != "active":
            raise validation_error(
                "invalid_action", f"{garment.name} isn't active", action="standby"
            )
        now = dt_util.utcnow()
        if garment.state == STATE_WEARING and garment.outing is not None:
            self.wear.outing_wear(garment, station=None)
            garment.outing["pile"] = True
        else:
            worn = garment.state == STATE_PUT_AWAY
            came_from = garment.location if is_closet(garment.location) else None
            self.wear.start_outing(garment, now, source=came_from)
            garment.outing["pile"] = True  # type: ignore[index]
            if worn:
                self.wear.outing_wear(garment, station=None, at=now)
        garment.state_source = "manual"
        garment.state_updated = now
        self.catalog.record_garment_tap(
            garment,
            {"time": now.isoformat(), "station": "manual", "event": EVENT_PILE,
             "mode": "manual", "repeat": False},
        )  # fmt: skip
        self.catalog.schedule_save()
        self.notify_changed()
        return garment

    async def async_pile_reminders(self, now: datetime) -> None:
        """Daily per person: "6 items out, oldest 9 days" with buttons (opt-in)."""
        local = dt_util.as_local(now)
        for owner in list(self.catalog.owners):
            settings = self.catalog.owner_settings(owner)
            reminder = dict(settings.get("pile_reminder") or {})
            if not reminder.get("enabled") or not settings.get("notify"):
                continue
            hour, _, minute = str(reminder.get("time") or "20:00").partition(":")
            due = local.replace(
                hour=int(hour), minute=int(minute or 0), second=0, microsecond=0
            )
            today = local.date().isoformat()
            if local < due or reminder.get("last_sent") == today:
                continue
            summary = self.wear.summary(owner)
            reminder["last_sent"] = today
            self.catalog.set_owner_settings(owner, pile_reminder=reminder)
            if not summary["count"]:
                continue
            items = summary["garments"]
            count, days = summary["count"], summary["oldest_days"]
            message = (
                f"{count} item{'s' if count != 1 else ''} out, "
                f"oldest {days} day{'s' if days != 1 else ''}: "
                + ", ".join(g.name for g in items[:5])
            )
            actions = []
            for garment in items[:3]:
                actions += [
                    {
                        "action": f"LH_PILE|{garment.id}|closet",
                        "title": f"{garment.name}: back to closet",
                    },
                    {
                        "action": f"LH_PILE|{garment.id}|laundry",
                        "title": f"{garment.name}: to laundry",
                    },
                ]
            cover = next((g.photo for g in items if g.photo), None)
            await self.async_notify(
                str(settings["notify"]),
                "Laundry Hub",
                message,
                actions=actions,
                url=f"/{PANEL_URL}?tab=closet",
                image=f"{PHOTOS_URL}/{thumb_name(cover)}" if cover else None,
            )

    @callback
    def _refresh_missing(self, _now: datetime) -> None:
        self.revs.sync()  # "missing" and "worn" follow the clock: so do revs
        async_dispatcher_send(self.hass, SIGNAL_UPDATE)

    @callback
    def fit_changed(self, garment: Garment) -> None:
        """A fit answer/skip/dismiss changed this garment: save and tell."""
        self.catalog.schedule_save()
        self.notify_changed()

    def notify_changed(self) -> None:
        """Tell entities and panel subscribers the catalog changed.

        Revs are assigned first, so every "changed" message carries the rev
        that includes the change.
        """
        self.revs.sync()
        async_dispatcher_send(self.hass, SIGNAL_UPDATE)

    # --- taps ----------------------------------------------------------

    @callback
    def _handle_event(self, event: Event) -> None:
        """Validate a tap event and process it in a background task."""
        data = event.data
        station = data.get("station_id")
        if station not in STATIONS:
            _LOGGER.warning("Ignoring tap from unknown station %r", station)
            return
        try:
            uid = normalize_uid(data.get("uid"))
        except InvalidUid as err:
            _LOGGER.warning("Ignoring tap with bad UID from %s: %s", station, err)
            return
        mode = data.get("mode", MODE_AUTO)
        if mode not in MODES:
            _LOGGER.warning("Unknown tap mode %r from %s; using auto", mode, station)
            mode = MODE_AUTO
        expected_device = (self.options.get(CONF_STATION_DEVICES) or {}).get(station)
        device_id = data.get("device_id")
        if expected_device and device_id and device_id != expected_device:
            _LOGGER.warning(
                "Ignoring tap claiming station %s from another device (%s)",
                station,
                device_id,
            )
            return
        self.entry.async_create_background_task(
            self.hass,
            self.async_handle_tap(
                str(station), uid, str(mode), dt_util.as_utc(event.time_fired)
            ),
            f"laundry_hub tap {uid}",
        )

    async def async_handle_tap(
        self,
        station: str,
        uid: str,
        mode: str = MODE_AUTO,
        tapped_at: datetime | None = None,
    ) -> TapResult:
        """Process one tap. Never raises into the event loop.

        ``tapped_at`` is the event's fire time, so taps queued behind the lock
        are judged by when they happened, not when they were processed.
        """
        try:
            async with self._tap_lock:
                result = await self._process_tap(
                    station, uid, mode, tapped_at or dt_util.utcnow()
                )
        except Exception:
            _LOGGER.exception("Unexpected error handling tap %s at %s", uid, station)
            result = TapResult(uid, station, FEEDBACK_ERROR, EVENT_UNKNOWN)
        feedback = result.feedback
        garment = self.catalog.garments.get(result.garment_id or "")
        if (
            feedback == FEEDBACK_KNOWN
            and garment is not None
            and garment.care_status == TO_CONFIRM
            and result.decision is not None
            and result.decision.new_state == STATE_IN_WASH
            and self.station_supports_check(station)
        ):
            # v0.3.9: "check me" at the station, with the phone's "— right?".
            feedback = FEEDBACK_CHECK
        self._send_feedback(station, feedback)
        return result

    async def _process_tap(
        self,
        station: str,
        uid: str,
        mode: str,
        now: datetime,
        origin: str | None = None,
    ) -> TapResult:
        """Run one tap through the state machine.

        ``origin`` names a phone ("phone:<device>"): it is what recent taps and
        the tap event show, while ``station`` is the station it acts as. A
        phone tap doesn't count towards station health.
        """
        garment = self.catalog.by_uid(uid)
        if garment is None:
            linked = self._link_pending(uid, origin or station, now)
            if linked is not None:
                return linked
            return self._unknown_tap(origin or station, uid, now)

        event = self.wear.on_tap(garment, station, now, origin)
        if event is not None:
            return self._wear_tap_done(
                garment, uid, station, event, now, origin=origin, mode=mode
            )

        try:
            decision = decide(
                TapInput(
                    station=station,
                    mode=mode,
                    state=garment.state,
                    location=garment.location,
                    last_laundry_tap=garment.last_laundry_tap,
                    now=now,
                )
            )
        except InvalidTap as err:
            _LOGGER.error("Cannot process tap of %s: %s", garment.name, err)
            return TapResult(uid, station, FEEDBACK_ERROR, EVENT_UNKNOWN, garment.id)

        garment.state = decision.new_state
        garment.location = decision.location
        if decision.new_state == STATE_PUT_AWAY and is_closet(decision.location):
            # v0.3.19: a station whose closet was deleted puts away in the first.
            garment.location = self.closets.for_station(str(decision.location))
        self.wear.after_state_change(garment, decision.new_state, decision.changed)
        if (
            decision.new_state == STATE_IN_WASH
            and garment.care_status == TO_CONFIRM
            and not str(origin or "").startswith("phone:")
        ):
            # v0.3.7: the natural moment to confirm care (station taps).
            self.entry.async_create_background_task(
                self.hass,
                self.care.async_on_laundry(garment),
                f"laundry_hub care {garment.id}",
            )
        garment.state_source = "tap"
        garment.state_updated = now
        garment.last_seen = now
        garment.last_seen_station = station
        if decision.laundry_tap:
            garment.last_laundry_tap = now
        if origin is None:
            self.catalog.record_station_tap(station, now)
        self.catalog.record_garment_tap(
            garment,
            {
                "time": now.isoformat(),
                "station": origin or station,
                "event": decision.event_type,
                "mode": mode,
                "repeat": decision.repeat,
            },
        )
        self.catalog.schedule_save()

        feedback = decision.feedback
        zone: Zone | None = None
        if decision.zone_type is not None:
            zone_id = (
                garment.wash_bin
                if decision.zone_type == SUBENTRY_WASH_BIN
                else garment.dry_type
            )
            zone = self.zones.get(zone_id)
            if zone is None:
                _LOGGER.error(
                    "Garment %s points at missing zone %s", garment.name, zone_id
                )
                feedback = FEEDBACK_ERROR

        self.notify_changed()
        async_dispatcher_send(
            self.hass,
            SIGNAL_TAP,
            decision.event_type,
            {
                "garment_id": garment.id,
                "name": garment.name,
                "owner": garment.owner,
                "uid": uid,
                "station": origin or station,
                "mode": mode,
                "zone": zone.name if zone else None,
                "repeat": decision.repeat,
                "time": now.isoformat(),
            },
        )
        if zone is not None:
            # Flash in the background so lights never delay the next tap.
            self.entry.async_create_background_task(
                self.hass,
                self.flash.async_flash(zone, self.flash_duration),
                f"laundry_hub flash {zone.name}",
            )
        return TapResult(
            uid, station, feedback, decision.event_type, garment.id, decision
        )

    def _phone_wear(
        self, garment: Garment, action: str, now: datetime, origin: str
    ) -> str:
        """Phone wear actions (v0.3.0): ``wore``, ``wearing``, ``out``."""
        if action == "wore":
            self.record_wear(garment, at=now)
            return "wore"
        self.wear.phone_out(garment, now, pile=action == "out")
        garment.state_source = "tap"
        garment.state_updated = now
        self.catalog.record_garment_tap(
            garment,
            {"time": now.isoformat(), "station": origin,
             "event": EVENT_WEARING if action == "wearing" else EVENT_PILE,
             "mode": "phone", "repeat": False},
        )  # fmt: skip
        self.catalog.schedule_save()
        self.notify_changed()
        if action == "wearing":
            self.fit.maybe_ask(garment, now)
            self._suggest_for(garment)
        return EVENT_WEARING if action == "wearing" else EVENT_PILE

    def _suggest_for(self, garment: Garment) -> None:
        """Taken out: suggest what goes with it (local only, so it's instant)."""
        if not garment.owner or not self.wardrobe.enabled:
            return

        async def run() -> None:
            await self.suggest.async_suggest(
                str(garment.owner), anchor=garment.id, use_ai=False
            )
            self.notify_changed()

        self.entry.async_create_background_task(
            self.hass, run(), f"laundry_hub suggest {garment.id}"
        )

    def _wear_tap_done(
        self,
        garment: Garment,
        uid: str,
        station: str,
        event: str,
        now: datetime,
        *,
        origin: str | None,
        mode: str,
    ) -> TapResult:
        """Finish an "out" or pile tap (v0.3.0): history, events, fit question."""
        garment.state_source = "tap"
        garment.state_updated = now
        garment.last_seen = now
        garment.last_seen_station = station
        if origin is None:
            self.catalog.record_station_tap(station, now)
        self.catalog.record_garment_tap(
            garment,
            {
                "time": now.isoformat(),
                "station": origin or station,
                "event": event,
                "mode": mode,
                "repeat": False,
            },
        )
        self.catalog.schedule_save()
        self.notify_changed()
        async_dispatcher_send(
            self.hass,
            SIGNAL_TAP,
            event,
            {
                "garment_id": garment.id,
                "name": garment.name,
                "owner": garment.owner,
                "uid": uid,
                "station": origin or station,
                "mode": mode,
                "zone": None,
                "repeat": False,
                "time": now.isoformat(),
            },
        )
        if event == EVENT_WEARING:
            self.fit.maybe_ask(garment, now)
            self._suggest_for(garment)  # v0.3.1: suggestions on a closet tap
        return TapResult(uid, station, FEEDBACK_KNOWN, event, garment.id)

    def _unknown_tap(
        self, station: str, uid: str, now: datetime, tapped_by: str | None = None
    ) -> TapResult:
        self.catalog.record_unknown(uid, station, now, tapped_by)
        if station in STATIONS:  # a phone isn't a station (health)
            self.catalog.record_station_tap(station, now)
        self.notify_changed()
        async_dispatcher_send(
            self.hass,
            SIGNAL_TAP,
            EVENT_UNKNOWN,
            {"uid": uid, "station": station, "time": now.isoformat()},
        )
        last = self._notified.get(uid)
        if last is None or now - last >= NOTIFY_THROTTLE:
            self._notified = {
                k: v for k, v in self._notified.items() if now - v < NOTIFY_THROTTLE
            }
            self._notified[uid] = now
            self.entry.async_create_background_task(
                self.hass,
                self._async_notify_unknown(uid, station),
                f"laundry_hub notify {uid}",
            )
        return TapResult(uid, station, FEEDBACK_UNKNOWN, EVENT_UNKNOWN)

    # --- phone taps (v0.2.3) ----------------------------------------------

    def available_actions(self, garment: Garment) -> list[str]:
        """What a phone tap can do with this garment.

        v0.3.0 adds ``wore`` (log a wear now), ``wearing`` (taken out) and
        ``out`` (out, could wear again: the pile). v0.3.7: while its care is
        still a suggestion, every bin is offered (the choice is the answer).
        """
        bins = (
            [z.id for z in self.zones_of(SUBENTRY_WASH_BIN)]
            if garment.care_status == TO_CONFIRM
            else [garment.wash_bin]
        )
        return [
            # v0.3.20: the owner's default closet first.
            *(f"put_away:{closet}" for closet in self.closets.ids_for(garment.owner)),
            *(f"in_wash:{b}" for b in bins),
            f"drying:{garment.dry_type}",
            "wore",
            "wearing",
            "out",
        ]

    async def async_phone_tap(
        self,
        raw_uid: str,
        *,
        device_name: str | None,
        action: str | None,
        caller: Caller,
    ) -> dict[str, Any]:
        """A phone acting as a tap station.

        Without ``action``: an unknown tag is recorded like a station tap
        (event + Add); a known garment comes back with its available actions.
        With ``action``: applied through the same state machine as a station
        tap, recorded as ``phone:<device_name>``.
        """
        uid = self._uid(raw_uid)
        name = " ".join(str(device_name or "").split())[:60] or "phone"
        origin = f"phone:{name}"
        now = dt_util.utcnow()
        garment = self.catalog.by_uid(uid)
        if garment is None:
            if action:
                raise validation_error(
                    "tag_not_enrolled", "That tag isn't on a garment yet"
                )
            async with self._tap_lock:
                linked = self._link_pending(uid, origin, now, caller=caller)
                if linked is not None:
                    tagged = self.catalog.garments[str(linked.garment_id)]
                    return {
                        "known": True,
                        "uid": uid,
                        "linked": True,
                        "garment": self.garment_view(tagged),
                        "available_actions": self.available_actions(tagged),
                        "rev": self.revs.rev,
                    }
                self._unknown_tap(origin, uid, now, caller.user_id)
            # The tapper may enrol it (members: for themselves, within 30 min).
            can_enrol = caller.is_admin or (
                caller.household and caller.owner is not None
            )
            return {
                "known": False,
                "uid": uid,
                "can_enroll": can_enrol,
                "owner": None if caller.is_admin else caller.owner,
                "rev": self.revs.rev,
            }
        if not can_see_garment(caller, garment):
            raise Forbidden("That tag belongs to someone else's garment")
        actions = self.available_actions(garment)
        if action is None:
            return {
                "known": True,
                "uid": uid,
                "garment": self.garment_view(garment),
                "available_actions": actions,
                "rev": self.revs.rev,
            }
        if action not in actions:
            raise validation_error(
                "invalid_action",
                f"{action} isn't possible for this garment",
                action=action,
            )
        if action in ("wore", "wearing", "out"):
            async with self._tap_lock:
                event = self._phone_wear(garment, action, now, origin)
            return {
                "known": True,
                "uid": uid,
                "applied": action,
                "event_type": event,
                "repeat": False,
                "garment": self.garment_view(garment),
                "available_actions": self.available_actions(garment),
                "rev": self.revs.rev,
            }
        kind, _, target = action.partition(":")
        if kind == "put_away":
            station, mode = target, MODE_AUTO
        elif kind == "in_wash":
            station, mode = STATION_LAUNDRY, MODE_SORT
        else:
            station, mode = STATION_LAUNDRY, MODE_DRY
        async with self._tap_lock:
            result = await self._process_tap(station, uid, mode, now, origin=origin)
        if kind == "in_wash" and garment.care_status == TO_CONFIRM:
            learned = await self.care.async_on_laundry(garment, chosen_bin=target)
        else:
            learned = None
        return {
            "known": True,
            "uid": uid,
            "applied": action,
            # v0.3.11: what this tap learned (for care/undo_learned), else null.
            "event_id": learned["event_id"] if learned else None,
            "learned": learned,
            "event_type": result.event_type,
            "repeat": bool(result.decision and result.decision.repeat),
            "garment": self.garment_view(garment),
            "available_actions": self.available_actions(garment),
            "rev": self.revs.rev,
        }

    # --- untagged garments and tag linking (v0.2.8) --------------------

    def set_manual_state(
        self, garment: Garment, action: str, *, closet: str | None = None
    ) -> Garment:
        """Change an untagged garment's laundry state by hand.

        ``to_laundry`` → in the wash, ``put_away`` → clean and put away. The
        location stays unknown (None) unless ``closet`` names where it was put
        (v0.3.19: untagged garments can be moved between closets by hand).
        v0.3.21: without ``closet``, ``put_away`` uses the owner's closet
        (``closet_people``) when there is one.
        """
        if closet is not None and action != "put_away":
            raise validation_error(
                "invalid_action", "Only put_away takes a closet", action=action
            )
        target = self._closet_ref(closet) if closet is not None else None
        if target is None and action == "put_away":
            # v0.3.21 (clean_to_closet): Clean puts it in its owner's closet.
            target = self.closets.default_for(garment.owner)
        if garment.tagged:
            raise validation_error(
                "garment_has_tag", "Tap its tag at a station to change its state"
            )
        states = {"to_laundry": STATE_IN_WASH, "put_away": STATE_PUT_AWAY}
        if action not in states:
            raise validation_error(
                "invalid_action", f"{action} isn't a manual action", action=action
            )
        now = dt_util.utcnow()
        garment.state = states[action]
        garment.location = target
        # v0.3.20: an untagged garment can be on the standby pile now.
        self.wear.end_outing(garment)
        garment.state_source = "manual"
        garment.state_updated = now
        self.catalog.record_garment_tap(
            garment,
            {
                "time": now.isoformat(),
                "station": "manual",
                "event": garment.state,
                "mode": "manual",
                "repeat": False,
            },
        )
        self.catalog.schedule_save()
        self.notify_changed()
        return garment

    def record_wear(
        self,
        garment: Garment,
        *,
        source: str = "manual",
        station: str | None = None,
        at: datetime | None = None,
    ) -> dict[str, Any]:
        """Wore it: add a wear-log entry and mark the garment worn.

        Entries are ``{id, at, source}`` (+ ``station`` for v0.3's station
        wears). The id lets a wear be undone or edited without a migration.
        Worn lasts until the garment's laundry state next changes.
        """
        when = at or dt_util.utcnow()
        outing = garment.outing
        if outing is not None and outing.get("wear_id"):
            # Never two wears for one outing (v0.3.0).
            existing = next(
                (w for w in wear_entries(garment) if w.get("id") == outing["wear_id"]),
                None,
            )
            if existing is not None:
                return {**existing, "already": True}
        entry: dict[str, Any] = {
            "id": ulid_now(),
            "at": when.isoformat(),
            "source": source,
        }
        self._wear_undo[entry["id"]] = garment.out_since
        if station:
            entry["station"] = station
        garment.wear_log = [*garment.wear_log, entry][-MAX_WEAR_LOG:]
        self.suggest.on_wear(garment)
        if outing is not None:
            outing["wear_id"] = entry["id"]
        else:
            garment.out_since = when
        self.catalog.schedule_save()
        self.notify_changed()
        if source == "manual":
            self.fit.maybe_ask(garment, when)
        return entry

    def undo_wear(self, garment: Garment, wear_id: str) -> Garment:
        """Remove a manual wear (the toast's Undo); "worn" goes back as it was."""
        entry = next((w for w in wear_entries(garment) if w.get("id") == wear_id), None)
        if entry is None or entry.get("source") != "manual":
            raise validation_error("unknown_wear", "That wear isn't in the log")
        garment.wear_log = [w for w in garment.wear_log if w is not entry]
        if garment.outing is not None and garment.outing.get("wear_id") == wear_id:
            garment.outing["wear_id"] = None
            self._wear_undo.pop(wear_id, None)
        elif wear_id in self._wear_undo:
            garment.out_since = self._wear_undo.pop(wear_id)
        elif garment.out_since and garment.out_since.isoformat() == entry["at"]:
            garment.out_since = None
        self.catalog.schedule_save()
        self.notify_changed()
        return garment

    def start_link(
        self, garment: Garment, *, replace: bool = False, user_id: str | None = None
    ) -> datetime:
        """Link the next unknown tap (any station or phone) to this garment.

        One session at a time; a new one replaces the old. Returns the expiry.
        """
        now = dt_util.utcnow()
        current = self._link
        if (
            current is not None
            and now <= current.expires
            and (current.garment_id != garment.id or current.user_id != user_id)
        ):
            # v0.3.0: one session at a time; never replace someone else's.
            seconds = max(1, int((current.expires - now).total_seconds()))
            name = self._user_name(current.user_id)
            raise validation_error(
                "link_busy",
                f"{name} is linking a tag — try again in {seconds}s",
                name=name,
                seconds=seconds,
            )
        expires = now + LINK_WINDOW
        self._link = LinkSession(garment.id, replace, expires, user_id)
        self.notify_changed()
        return expires

    def remember_user_name(self, user_id: str | None, name: str | None) -> None:
        """Cache an HA user's display name (filled by the websocket layer)."""
        if user_id and name:
            self._user_names[user_id] = name

    def _user_name(self, user_id: str | None) -> str:
        """A person's display name for "waiting for <name>"."""
        if user_id:
            for state in self.hass.states.async_all("person"):
                if state.attributes.get("user_id") == user_id:
                    return str(state.name)
            user = self._user_names.get(user_id)
            if user:
                return user
        return "Someone"

    def cancel_link(self) -> None:
        """Stop waiting for a tap."""
        self._link = None
        self.notify_changed()

    def link_status(self) -> dict[str, Any] | None:
        """The active link session, for the panel (None when there is none)."""
        session = self._link
        if session is None or dt_util.utcnow() > session.expires:
            return None
        return {
            "garment_id": session.garment_id,
            "replace": session.replace,
            "expires": session.expires.isoformat(),
            "by": self._user_name(session.user_id),  # "waiting for <name>" (v0.3.0)
        }

    def _link_pending(
        self, uid: str, origin: str, now: datetime, caller: Caller | None = None
    ) -> TapResult | None:
        """An unknown tap during a link session links to that garment."""
        session = self._link
        if session is None:
            return None
        if now > session.expires:
            self._link = None
            return None
        if (
            caller is not None
            and not caller.is_admin
            and session.user_id
            not in (
                None,
                caller.user_id,
            )
        ):
            return None  # a member's phone only completes their own session
        garment = self.catalog.garments.get(session.garment_id)
        self._link = None
        if garment is None:
            return None
        self._apply_tag(garment, uid, replace=session.replace)
        _LOGGER.info("Linked a tag tapped at %s to %s", origin, garment.name)
        return TapResult(uid, origin, FEEDBACK_KNOWN, EVENT_UNKNOWN, garment.id)

    def attach_tag(
        self,
        garment: Garment,
        raw_uid: str,
        *,
        replace: bool = False,
        move: bool = False,
    ) -> Garment:
        """Attach a known tag UID to a garment now.

        A tag on another garment is refused (``tag_in_use``) unless ``move``.
        ``replace`` removes the garment's current tags first (a lost tag).
        """
        uid = self._uid(raw_uid)
        other = self.catalog.by_uid(uid)
        if other is not None and other.id != garment.id:
            if not move:
                raise validation_error(
                    "tag_in_use",
                    f"That tag belongs to {other.name}; move it here instead?",
                    name=other.name,
                    garment_id=other.id,
                )
            self.catalog.remove_uid(other.id, uid, allow_last=True)
        self._apply_tag(garment, uid, replace=replace)
        return garment

    def _apply_tag(self, garment: Garment, uid: str, *, replace: bool) -> None:
        if replace:
            for old in list(garment.uids):
                if old != uid:
                    self.catalog.remove_uid(garment.id, old, allow_last=True)
        self.catalog.add_uid(garment.id, uid)
        self.catalog.schedule_save()
        self.notify_changed()

    def remove_tag(self, garment: Garment, raw_uid: str | None = None) -> Garment:
        """Remove one tag, or all (back to untagged; history is kept)."""
        uids = [self._uid(raw_uid)] if raw_uid else list(garment.uids)
        for uid in uids:
            self.catalog.remove_uid(garment.id, uid, allow_last=True)
        if not garment.tagged:
            garment.location = None  # no station can vouch for it any more
        self.catalog.schedule_save()
        self.notify_changed()
        return garment

    def link_candidates(
        self, uid: str | None = None, *, owner: str | None = None
    ) -> list[Garment]:
        """Untagged garments, most likely match first.

        The tag itself says nothing about the garment, so the clues are who
        tapped it (their owner first), then the newest garments, grouped by
        type and colour so similar ones sit together.
        """
        tag = self.catalog.unknown_tags.get(self._uid(uid)) if uid else None
        if owner is None and tag and tag.get("tapped_by"):
            from .access import owner_for  # noqa: PLC0415 - avoid import cycle

            owner = owner_for(self, str(tag["tapped_by"]))
        untagged = [
            g
            for g in self.catalog.garments.values()
            if not g.tagged and g.lifecycle == "active"
        ]

        def key(g: Garment) -> tuple[int, float, str, str, str]:
            desc = g.description or {}
            colors = desc.get("colors") or []
            color = (
                colors[0].get("name") if colors and isinstance(colors[0], dict) else ""
            )
            return (
                0 if owner and g.owner == owner else 1,
                -g.created.timestamp(),
                str(desc.get("type") or ""),
                str(color or ""),
                g.name.lower(),
            )

        return sorted(untagged, key=key)

    # --- feedback & notifications ----------------------------------------

    def feedback_service(self, station: str) -> str | None:
        """Return the ESPHome feedback service name for a station, if known."""
        device_id = (self.options.get(CONF_STATION_DEVICES) or {}).get(station)
        if not device_id:
            return None
        device = dr.async_get(self.hass).async_get(device_id)
        if device is None:
            return None
        esp_entry = self.hass.config_entries.async_get_entry(device.config_entry_id)
        if esp_entry is None or esp_entry.domain != "esphome":
            return None
        name = esp_entry.data.get("device_name")
        if not name:
            return None
        return f"{str(name).replace('-', '_')}_feedback"

    def station_supports_check(self, station: str) -> bool:
        """The station's firmware knows the "check" pattern (0.3.9 or newer)."""
        device_id = (self.options.get(CONF_STATION_DEVICES) or {}).get(station)
        device = dr.async_get(self.hass).async_get(device_id) if device_id else None
        found = re.search(
            r"(\d+)\.(\d+)\.(\d+)", str(getattr(device, "sw_version", "") or "")
        )
        if found is None:
            return False
        return tuple(int(x) for x in found.groups()) >= CHECK_FIRMWARE

    def _send_feedback(self, station: str, result: str) -> None:
        service = self.feedback_service(station)
        if service is None:
            _LOGGER.debug("No feedback target for station %s", station)
            return
        self.entry.async_create_background_task(
            self.hass,
            self._async_feedback(service, result),
            f"laundry_hub feedback {station}",
        )

    async def _async_feedback(self, service: str, result: str) -> None:
        if not self.hass.services.has_service("esphome", service):
            _LOGGER.warning(
                "Feedback action esphome.%s not available (station offline?)", service
            )
            return
        try:
            async with asyncio.timeout(self.feedback_timeout):
                await self.hass.services.async_call(
                    "esphome", service, {"result": result}, blocking=True
                )
        except (HomeAssistantError, TimeoutError) as err:
            _LOGGER.warning("Feedback esphome.%s failed: %s", service, err)

    async def _async_notify_unknown(self, uid: str, station: str) -> None:
        target = self.options.get(CONF_NOTIFY_TARGET)
        if not target:
            return
        url = f"/{PANEL_URL}?page=enroll&uid={uid}"
        link_url = f"/{PANEL_URL}?page=link&uid={uid}"
        untagged = any(not g.tagged for g in self.catalog.garments.values())
        title = "New laundry tag"
        message = f"Unknown tag {uid} tapped at {station.replace('_', ' ')}."
        actions = [{"action": "URI", "title": "Enroll", "uri": url}]
        if untagged:
            message += (
                " Add it as a new garment, or link it to a garment without a tag."
            )
            actions.append(
                {
                    "action": "URI",
                    "title": "Link to an untagged garment…",
                    "uri": link_url,
                }
            )
        try:
            if str(target).startswith("notify.") and self.hass.states.get(target):
                await self.hass.services.async_call(
                    "notify",
                    "send_message",
                    {"entity_id": target, "title": title, "message": message},
                    blocking=True,
                )
                return
            service = str(target).removeprefix("notify.")
            if not self.hass.services.has_service("notify", service):
                _LOGGER.warning("Notify target %s not found", target)
                return
            await self.hass.services.async_call(
                "notify",
                service,
                {
                    "title": title,
                    "message": message,
                    "data": {
                        "url": url,
                        "clickAction": url,
                        "actions": actions,
                    },
                },
                blocking=True,
            )
        except (HomeAssistantError, ValueError) as err:
            _LOGGER.warning("Enrollment notification failed: %s", err)

    # --- catalog operations (shared by services and websocket) -----------

    def _validate_name(self, name: object) -> str:
        if not isinstance(name, str) or not name.strip():
            raise validation_error("invalid_name", "Name is required")
        name = name.strip()
        if len(name) > MAX_NAME_LEN:
            raise validation_error(
                "invalid_name", f"Name longer than {MAX_NAME_LEN} characters"
            )
        return name

    def validate_owner(self, owner: object) -> str | None:
        """Return a valid person entity id (or None) or raise."""
        if owner in (None, ""):
            return None
        if not isinstance(owner, str) or not owner.startswith("person."):
            raise validation_error(
                "invalid_owner", f"Owner must be a person entity: {owner}", owner=owner
            )
        if self.hass.states.get(owner) is None:
            raise validation_error(
                "invalid_owner", f"Unknown person: {owner}", owner=owner
            )
        return owner

    def _validate_notes(self, notes: object) -> str:
        if notes is None:
            return ""
        if not isinstance(notes, str) or len(notes) > MAX_NOTES_LEN:
            raise validation_error(
                "invalid_notes", f"Notes must be text up to {MAX_NOTES_LEN} characters"
            )
        return notes

    def _uid(self, raw: object) -> str:
        try:
            return normalize_uid(raw)
        except InvalidUid as err:
            raise validation_error("invalid_uid", str(err), uid=raw) from err

    def resolve_garment(self, ref: str) -> Garment:
        """Find a garment by id or by one of its tag UIDs."""
        garment = self.catalog.garments.get(ref)
        if garment is None:
            try:
                garment = self.catalog.by_uid(normalize_uid(ref))
            except InvalidUid:
                garment = None
        if garment is None:
            raise validation_error(
                "unknown_garment", f"Unknown garment: {ref}", garment=ref
            )
        return garment

    def _catalog_error(self, err: CatalogError) -> ServiceValidationError:
        messages = {
            "duplicate_uid": f"Tag {err} already belongs to another garment",
            "unknown_garment": f"Unknown garment: {err}",
            "last_tag": f"Tag {err} is the garment's only tag",
        }
        key = err.translation_key
        return validation_error(key, messages.get(key, str(err)), uid=err, garment=err)

    def _closet_ref(self, ref: str) -> str:
        """A closet id from an id or name (validation error if unknown)."""
        try:
            return str(self.closets.resolve(ref)["id"])
        except ClosetError as err:
            raise validation_error(
                "invalid_location", f"Invalid location: {ref}", location=ref
            ) from err

    def _location_state(self, location: str | None) -> tuple[str, str | None]:
        if location in (None, ""):
            return STATE_NEW, None
        if location in (STATE_IN_WASH, STATE_DRYING):
            return location, STATION_LAUNDRY
        # v0.3.19: any closet, by id (or by name, for services).
        return STATE_PUT_AWAY, self._closet_ref(str(location))

    def enroll(
        self,
        *,
        uid: str | None,
        name: str,
        wash_bin: str | None = None,
        dry_type: str | None = None,
        owner: str | None = None,
        notes: str | None = None,
        location: str | None = None,
    ) -> Garment:
        """Create a garment (``uid`` None or empty: untagged, v0.2.8)."""
        norm_uid = self._uid(uid) if uid else None
        if norm_uid is None and location not in (None, ""):
            raise validation_error(
                "untagged_location",
                "A garment without a tag has no known location; leave it empty",
            )
        clean_name = self._validate_name(name)
        bins = self.zones_of(SUBENTRY_WASH_BIN)
        dries = self.zones_of(SUBENTRY_DRY_TYPE)
        if not bins or not dries:
            raise validation_error(
                "no_zones", "Add at least one wash bin and one dry type first"
            )
        bin_zone = (
            self.resolve_zone(wash_bin, SUBENTRY_WASH_BIN) if wash_bin else bins[0]
        )
        dry_zone = (
            self.resolve_zone(dry_type, SUBENTRY_DRY_TYPE) if dry_type else dries[0]
        )
        # A new garment starts in a closet or nowhere (v0.3.19: any closet).
        state, loc = (
            (STATE_PUT_AWAY, self._closet_ref(location))
            if location
            else (STATE_NEW, None)
        )
        try:
            garment = self.catalog.add(
                uid=norm_uid,
                name=clean_name,
                wash_bin=bin_zone.id,
                dry_type=dry_zone.id,
                owner=self.validate_owner(owner),
                notes=self._validate_notes(notes),
                state=state,
                location=loc,
            )
        except CatalogError as err:
            raise self._catalog_error(err) from err
        self.notify_changed()
        return garment

    def update(self, ref: str, changes: dict[str, Any]) -> Garment:
        """Update a garment; all fields validated before anything changes."""
        garment = self.resolve_garment(ref)
        updates: dict[str, Any] = {}
        if "name" in changes:
            updates["name"] = self._validate_name(changes["name"])
        if "owner" in changes:
            updates["owner"] = self.validate_owner(changes["owner"])
        if "notes" in changes:
            updates["notes"] = self._validate_notes(changes["notes"])
        if changes.get("wash_bin"):
            updates["wash_bin"] = self.resolve_zone(
                changes["wash_bin"], SUBENTRY_WASH_BIN
            ).id
        if changes.get("dry_type"):
            updates["dry_type"] = self.resolve_zone(
                changes["dry_type"], SUBENTRY_DRY_TYPE
            ).id
        add_uid = self._uid(changes["add_uid"]) if changes.get("add_uid") else None
        remove_uid = (
            self._uid(changes["remove_uid"]) if changes.get("remove_uid") else None
        )
        if add_uid is not None:
            owner_garment = self.catalog.by_uid(add_uid)
            if owner_garment is not None and owner_garment.id != garment.id:
                raise validation_error(
                    "duplicate_uid",
                    f"Tag {add_uid} already belongs to {owner_garment.name}",
                    uid=add_uid,
                )
        if remove_uid is not None and remove_uid in garment.uids:
            remaining = [u for u in garment.uids if u != remove_uid]
            if add_uid is not None and add_uid not in remaining:
                remaining.append(add_uid)
            if not remaining:
                raise validation_error(
                    "last_tag",
                    f"Tag {remove_uid} is the garment's only tag",
                    uid=remove_uid,
                )
        try:
            if add_uid is not None:
                self.catalog.add_uid(garment.id, add_uid)
            if remove_uid is not None:
                self.catalog.remove_uid(garment.id, remove_uid)
        except CatalogError as err:  # pragma: no cover - prevalidated above
            raise self._catalog_error(err) from err
        for key, value in updates.items():
            setattr(garment, key, value)
        self.catalog.schedule_save()
        self.notify_changed()
        return garment

    def set_location(self, ref: str, location: str) -> Garment:
        """Manually set where a garment is (counts as seen)."""
        garment = self.resolve_garment(ref)
        state, loc = self._location_state(location)
        if state == STATE_NEW:
            raise validation_error(
                "invalid_location", "A location is required", location=location
            )
        garment.state = state
        garment.location = loc
        garment.last_seen = dt_util.utcnow()
        garment.last_seen_station = None
        self.catalog.schedule_save()
        self.notify_changed()
        return garment

    async def async_remove(self, ref: str) -> Garment:
        """Delete a garment (and its photos)."""
        garment = self.resolve_garment(ref)
        self.catalog.remove(garment.id)
        await self.wardrobe.async_delete_all(garment)
        self.notify_changed()
        return garment

    @staticmethod
    def decode_upload(content_type: str, data: str) -> bytes:
        """A base64 photo upload as bytes (translated errors)."""
        try:
            raw, _ext = decode_photo(content_type, data)
        except PhotoError as err:
            raise validation_error(err.key, str(err)) from err
        return raw

    def quick_add_garment(
        self, owner: str | None, fields: dict[str, Any], *, bought: bool = True
    ) -> Garment:
        """An untagged garment from a few details (v0.3.2 in-store, v0.3.4 adds)."""
        bins = self.zones_of(SUBENTRY_WASH_BIN)
        dries = self.zones_of(SUBENTRY_DRY_TYPE)
        name = fields.get("name") or " ".join(
            p for p in (fields.get("brand"), "item") if p
        )
        garment = self.enroll(
            uid=None,
            name=str(name)[:60] or "New garment",
            owner=owner,
            wash_bin=bins[0].id if bins else None,
            dry_type=dries[0].id if dries else None,
        )
        # v0.3.7: never ask for a bin here; suggest one, to confirm later.
        self.care.apply(
            garment, self.care.suggest(self.care.facts(garment, fields)), accept=False
        )
        if self.wardrobe.enabled and bought:
            garment.brand = fields.get("brand")
            if fields.get("size"):
                garment.size = {"label": fields["size"], "system": None, "cut": None,
                                "brand_size_note": None}  # fmt: skip
            garment.purchase = {
                "store": fields.get("store"),
                "purchased_on": dt_util.now().date().isoformat(),
                "price": fields.get("price"),
                "currency": fields.get("currency") or self.hass.config.currency,
                "product_url": None,
                "order_ref": None,
                "source": "manual",
            }
        self.catalog.schedule_save()
        self.notify_changed()
        return garment

    async def async_set_photo(self, ref: str, content_type: str, data: str) -> Garment:
        """Legacy (v0.1) base64 upload: goes through the v0.2 photo pipeline."""
        garment = self.resolve_garment(ref)
        try:
            raw, _ext = decode_photo(content_type, data)
        except PhotoError as err:
            raise validation_error(err.key, str(err)) from err
        await self.wardrobe.async_add_photo(garment, raw)  # replaces when off
        return garment

    async def async_delete_photo(self, ref: str) -> Garment:
        """Legacy (v0.1): remove the cover photo."""
        garment = self.resolve_garment(ref)
        if garment.photos:
            await self.wardrobe.async_delete_photo(garment, garment.photos[0])
        return garment

    def reassign(
        self,
        field: str,
        to: str,
        garment_refs: list[str] | None = None,
        from_zone: str | None = None,
    ) -> int:
        """Bulk move garments to another wash bin / dry type."""
        if field not in (SUBENTRY_WASH_BIN, SUBENTRY_DRY_TYPE):
            raise validation_error("invalid_field", f"Invalid field: {field}")
        target = self.resolve_zone(to, field)
        if garment_refs:
            garments = [self.resolve_garment(ref) for ref in garment_refs]
        elif from_zone:
            source = self.resolve_zone(from_zone, field)
            garments = [
                g
                for g in self.catalog.garments.values()
                if getattr(g, field) == source.id
            ]
        else:
            raise validation_error(
                "reassign_selection", "Select garments or a source zone"
            )
        for garment in garments:
            setattr(garment, field, target.id)
        self.catalog.schedule_save()
        self.notify_changed()
        for zone_id in self.zones:
            if self.catalog.usage(zone_id) == 0:
                ir.async_delete_issue(self.hass, DOMAIN, f"zone_restored_{zone_id}")
        return len(garments)

    def check_zone_removable(self, zone_id: str) -> Zone:
        """Raise if a zone is still used by garments."""
        zone = self.resolve_zone(zone_id)
        count = self.catalog.usage(zone.id)
        if count:
            raise validation_error(
                "zone_in_use",
                f"{zone.name} is used by {count} garment(s); reassign them first "
                "(Laundry Hub panel → Garments → Bulk reassign)",
                name=zone.name,
                count=count,
            )
        return zone

    def remove_zone(self, zone_id: str, move_to: str | None = None) -> int:
        """Remove a wash bin / dry type subentry.

        v0.3.19: with ``move_to`` (another zone of the same type), every
        garment using it moves there first, garments in the wash included, and
        learned care rules and pending care suggestions follow. Without it the
        zone must be unused. Returns how many garments moved.
        """
        zone = self.resolve_zone(zone_id)
        if len(self.zones_of(zone.type)) <= 1:
            raise validation_error(
                "last_zone", f"Keep at least one besides {zone.name}", name=zone.name
            )
        moved = 0
        if move_to is not None:
            target = self.resolve_zone(move_to, zone.type)
            if target.id == zone.id:
                raise validation_error(
                    "zone_move_same", "Choose a different one to move them to"
                )
            moved = self.reassign(zone.type, target.id, None, zone.id)
            self.care.remap_zone(zone.id, target.id)
        zone = self.check_zone_removable(zone.id)
        ir.async_delete_issue(self.hass, DOMAIN, f"zone_restored_{zone.id}")
        self.catalog.zone_settings.pop(zone.id, None)
        self.catalog.schedule_save()
        self.hass.config_entries.async_remove_subentry(self.entry, zone.id)
        return moved

    def _zone_name(self, zone_type: str, name: Any, zone_id: str | None = None) -> str:
        text = " ".join(str(name or "").split())
        if not text or len(text) > ZONE_NAME_MAX:
            raise validation_error(
                "zone_name_invalid",
                f"Names are 1 to {ZONE_NAME_MAX} characters",
                max=ZONE_NAME_MAX,
            )
        for other in self.zones_of(zone_type):
            if other.id != zone_id and other.name.casefold() == text.casefold():
                raise validation_error(
                    "zone_name_taken", f"{text} already exists", name=text
                )
        return text

    def create_zone(
        self,
        zone_type: str,
        name: Any,
        color: list[int] | None = None,
        copy_from: str | None = None,
    ) -> str:
        """v0.3.19: add a wash bin / dry type; returns its id.

        ``copy_from`` (same type) copies that zone's washer/dryer settings.
        """
        text = self._zone_name(zone_type, name)
        source = self.resolve_zone(copy_from, zone_type) if copy_from else None
        existing = self.zones_of(zone_type)
        sub = ConfigSubentry(
            data=MappingProxyType(
                {
                    CONF_NAME: text,
                    CONF_COLOR: list(color or (128, 128, 128)),
                    CONF_LIGHT_ENTITY: None,
                    CONF_ORDER: max((z.order for z in existing), default=-1) + 1,
                }
            ),
            subentry_type=zone_type,
            title=text,
            unique_id=None,
        )
        if source is not None:
            self.catalog.zone_settings[sub.subentry_id] = dict(
                self.laundry.settings(source)
            )
            self.catalog.schedule_save()
        self.hass.config_entries.async_add_subentry(self.entry, sub)
        return sub.subentry_id

    def update_zone(
        self, zone_id: str, *, name: Any = None, color: list[int] | None = None
    ) -> None:
        """v0.3.19: rename a wash bin / dry type or change its color.

        A zone's default settings follow its name, so its current settings
        are kept first: renaming never changes how it washes or dries.
        """
        zone = self.resolve_zone(zone_id)
        sub = self.entry.subentries[zone.id]
        data = dict(sub.data)
        title = sub.title
        if name is not None:
            title = self._zone_name(zone.type, name, zone.id)
            data[CONF_NAME] = title
            self.catalog.zone_settings[zone.id] = dict(self.laundry.settings(zone))
            self.catalog.schedule_save()
        if color is not None:
            data[CONF_COLOR] = list(color)
        self.hass.config_entries.async_update_subentry(
            self.entry, sub, data=data, title=title
        )

    async def async_flash_zone(self, zone_ref: str) -> bool:
        """Flash a zone's light (test button)."""
        zone = self.resolve_zone(zone_ref)
        if zone.light_entity is None:
            raise validation_error(
                "no_light", f"{zone.name} has no light configured", name=zone.name
            )
        return await self.flash.async_flash(zone, self.flash_duration)

    def dismiss_unknown(self, uid: str) -> None:
        """Forget an unknown tag."""
        self.catalog.dismiss_unknown(self._uid(uid))
        self.notify_changed()

    # --- derived views ---------------------------------------------------

    def is_missing(self, garment: Garment, now: datetime | None = None) -> bool:
        """True when a tagged garment has not been seen for missing_after.

        An untagged garment is never "missing": no station can see it.
        """
        if not garment.tagged:
            return False
        return is_missing(
            garment.last_seen,
            garment.created,
            now or dt_util.utcnow(),
            self.missing_after,
        )

    def missing(self) -> list[Garment]:
        """Garments not seen for missing_after."""
        now = dt_util.utcnow()
        return [g for g in self.catalog.garments.values() if self.is_missing(g, now)]

    def count(self, state: str, location: str | None = None) -> int:
        """Count garments in a state (optionally at a location)."""
        return sum(
            1
            for g in self.catalog.garments.values()
            if g.tagged  # station counts ignore untagged garments (v0.2.8)
            and g.state == state
            and (location is None or g.location == location)
        )

    def per_zone(self, state: str, zone_type: str) -> dict[str, int]:
        """Count garments in `state` per zone of `zone_type` (keyed by zone id)."""
        field = (
            SUBENTRY_WASH_BIN if zone_type == SUBENTRY_WASH_BIN else SUBENTRY_DRY_TYPE
        )
        counts = {z.id: 0 for z in self.zones_of(zone_type)}
        for garment in self.catalog.garments.values():
            if garment.tagged and garment.state == state:
                zone_id = getattr(garment, field)
                if zone_id in counts:
                    counts[zone_id] += 1
        return counts

    def problems(self) -> dict[str, list[str]]:
        """Invariant violations by garment id (should always be empty)."""
        zones = self.zones
        zone_ids = set(zones)
        found: dict[str, list[str]] = {}
        for gid, garment in self.catalog.garments.items():
            issues = garment_problems(garment, zone_ids)
            bin_zone = zones.get(garment.wash_bin)
            dry_zone = zones.get(garment.dry_type)
            if bin_zone is not None and bin_zone.type != SUBENTRY_WASH_BIN:
                issues.append("wash_bin is not a wash bin")
            if dry_zone is not None and dry_zone.type != SUBENTRY_DRY_TYPE:
                issues.append("dry_type is not a dry type")
            if issues:
                found[gid] = issues
        return found

    def garment_view(
        self, garment: Garment, now: datetime | None = None, *, synced: bool = False
    ) -> dict[str, Any]:
        """Serializable garment for the panel / responses.

        Wardrobe fields appear only when the wardrobe is on; v0.3 reserved
        fields are never sent. ``rev``/``updated_at`` are current: revs are
        synced first unless the caller already did (the snapshot).
        """
        if not synced:
            self.revs.sync()
        stored = garment.to_dict()
        data = {key: stored[key] for key in BASE_VIEW_KEYS}
        data["photo"] = garment.photo
        data["missing"] = self.is_missing(garment, now)
        # v0.2.8: tags are optional; untagged states are set by hand.
        data["tagged"] = garment.tagged
        data["state_source"] = garment.state_source
        data["state_updated"] = (
            garment.state_updated.isoformat() if garment.state_updated else None
        )
        data["state_confidence"] = state_confidence(garment, now or dt_util.utcnow())
        # v0.3.15: its step in the progress flow, and "to put away" under Drying.
        worn_since = self.wearing.worn_since(garment, now)
        data["flow"] = flow.step_of(garment, worn=worn_since is not None)
        data["to_put_away"] = flow.to_put_away(garment)
        # v0.2.8: wears ("Wore it"; station wears come in v0.3).
        data["wear_count"] = len(wear_entries(garment))
        data["last_worn"] = last_worn(garment)
        data["worn_since"] = (
            garment.out_since.isoformat() if garment.out_since else None
        )
        # v0.3.0: wear stats, the current outing and fit (no score unless the
        # owner turned "Show fit scores" on; never raw answers or weight).
        moment = now or dt_util.utcnow()
        data["cost_per_wear"] = cost_per_wear(garment)
        data.update(self.care.view(garment))  # v0.3.7
        data["wash_count"] = garment.wash_count
        outing = garment.outing
        data["out"] = (
            {
                # v0.3.31: "Wearing" while it's on, "Out" (the pile) otherwise.
                "since": worn_since.isoformat() if worn_since else outing.get("since"),
                "pile": worn_since is None,
                "wear_logged": bool(outing.get("wear_id")),
            }
            if garment.state == STATE_WEARING and outing
            else None
        )
        data.update(self.fit.view(garment, moment))
        if self.wardrobe.enabled:
            # v0.3.1: suggestions bookkeeping and the sale listing (wardrobe only).
            data["skip_count"] = garment.skip_count
            data["last_suggested"] = (
                garment.last_suggested.isoformat() if garment.last_suggested else None
            )
            data["still_want"] = self.suggest.still_want_view(garment)
            data["listing"] = garment.listing
            data["sale_price"] = garment.sale_price
            data["lifecycle_changed"] = (
                garment.lifecycle_changed.isoformat()
                if garment.lifecycle_changed
                else None
            )
            # v0.3.4: care, styling from the store's photos, related products.
            data["care"] = garment.care
            data["details"] = garment.details  # v0.3.18
            # v0.3.29 (garment_structured): what the review's pickers open with.
            data["structured"] = review.values_of(garment)
            data["styling_notes"] = garment.styling_notes
            data["styled_with"] = list(garment.styled_with)
            data["related_items"] = [
                {
                    **item,
                    "owned_like": (
                        {"id": owned.id, "name": owned.name}
                        if (
                            owned := self.smart.owned_like(
                                str(item.get("name") or ""), garment.owner
                            )
                        )
                        and owned.id != garment.id
                        else None
                    ),
                }
                for item in garment.related_items
            ]
            data["styled_owned"] = [
                {"descriptor": d, "id": owned.id, "name": owned.name}
                for d in garment.styled_with
                if (owned := self.smart.owned_like(d, garment.owner))
                and owned.id != garment.id
            ]
            # v0.3.2: its own try-on, and an earlier one of the same thing.
            own = self.tryons.for_garment(garment)
            data["tryon"] = (
                {"id": own["id"], "outcome": own["outcome"], "reasons": own["reasons"]}
                if own
                else None
            )
            data["tried_before"] = self.tryons.tried_before(
                garment.owner,
                brand=garment.brand,
                name=garment.name,
                product_url=(garment.purchase or {}).get("product_url"),
                exclude=own["id"] if own else None,
            )
        data.update(self.wardrobe.view(garment))
        return self.revs.stamp("garment", garment.id, data)

    def zone_view(self, zone: Zone) -> dict[str, Any]:
        """Serializable zone (with rev once the tracker knows it)."""
        view = {
            "id": zone.id,
            "type": zone.type,
            "name": zone.name,
            "color": list(zone.color),
            "light_entity": zone.light_entity,
            "order": zone.order,
            "usage": self.catalog.usage(zone.id),
            # v0.3.8: washer settings (bins) / dryer settings (dry types).
            "settings": self.laundry.settings(zone),
            "summary": (
                self.laundry.wash_summary(self.laundry.settings(zone))
                if zone.type == SUBENTRY_WASH_BIN
                else self.laundry.dry_summary(self.laundry.settings(zone))
            ),
        }
        meta = self.revs.meta("zone", zone.id)
        if meta is not None:
            view.update(meta)
        return view

    def snapshot(self) -> dict[str, Any]:
        """Everything the panel needs (and the app's full read)."""
        now = dt_util.utcnow()
        self.revs.sync(now)
        return {
            "rev": self.revs.rev,
            "link": self.link_status(),
            # v0.3.4: drafts are invisible here until kept (see "drafts").
            "garments": [
                self.garment_view(g, now, synced=True)
                for g in self.catalog.garments.values()
                if g.lifecycle != DRAFT
            ],
            "drafts": [
                {
                    **self.garment_view(g, now, synced=True),
                    "draft": self.smart.draft_view(g),
                }
                for g in self.catalog.garments.values()
                if g.lifecycle == DRAFT
            ],
            "wash_bins": [self.zone_view(z) for z in self.zones_of(SUBENTRY_WASH_BIN)],
            "closets": [  # v0.3.19
                self.revs.stamp("closet", c["id"], v)
                for c, v in zip(self.closets.items, self.closets.views(), strict=True)
            ],
            "dry_types": [self.zone_view(z) for z in self.zones_of(SUBENTRY_DRY_TYPE)],
            "stations": list(STATIONS),
            "last_unknown": self.catalog.last_unknown,
            "unknown_tags": sorted(
                (
                    self.revs.stamp("unknown_tag", uid, dict(tag))
                    for uid, tag in self.catalog.unknown_tags.items()
                ),
                key=lambda t: t.get("last_seen", ""),
                reverse=True,
            ),
            "missing_after_days": self.missing_after.days,
            "entry_id": self.entry.entry_id,
            "version": VERSION,
            "station_health": self.station_health(),
            "owners": {owner: self.owner_view(owner) for owner in self.all_owners()},
            # v0.3.1: the latest suggestions and wear stats, per person.
            "suggestions": {
                owner: answer
                for owner, answer in self.suggest.latest.items()
                if self.suggest.stale_reason(answer, now) is None
            },
            # v0.3.28: what each person is wearing today (until local midnight).
            "wearing": {
                owner: worn
                for owner in self.all_owners()
                if (worn := self.wearing.view(owner, now)) is not None
            },
            "stats": {owner: self.stats(owner) for owner in self.all_owners()},
            "weather": self.suggest.weather_info(),  # v0.3.6: for Settings
            "units": weather_units(self.hass),  # v0.3.30: to show weather in
            "care_rules": self.care.rules_view(),  # v0.3.7
            # v0.3.9: stats sensors need an owner on the garment.
            "clean_to_put_away": self.clean_counts(),  # v0.3.14
            "unowned_garments": sum(
                1
                for g in self.catalog.garments.values()
                if not g.owner and g.lifecycle == "active"
            ),
            # v0.3.8: the washer link and the load in progress.
            "washer": self.laundry.config_view(),
            "load": self.laundry.view(),
            # v0.3.2: Tried & returned, per person.
            "tryons": {
                owner: self.tryons.summary(owner) for owner in self.all_owners()
            },
            "wardrobe": {
                "enabled": self.wardrobe.enabled,
                "ai_entity": self.wardrobe.ai_entity if self.wardrobe.enabled else None,
                "currency": self.hass.config.currency,
                "photo_limit": self.wardrobe.photo_limit(),
            },
            "follow_ha_theme": bool(self.options.get(CONF_FOLLOW_HA_THEME, False)),
            "taxonomy": taxonomy.vocabulary() if self.wardrobe.enabled else None,
            # v0.3.18: the structured review's choices and rules.
            "review_vocabulary": review.vocabulary() if self.wardrobe.enabled else None,
            "purchases": (
                {
                    **self.purchases.status(),
                    "cards": [
                        self.purchases.view(c)
                        for c in rank_cards(self.purchases.unmatched(), set(), None)
                    ],
                    "archived": [
                        self.purchases.view(c) for c in self.purchases.archived()
                    ],
                    "uniform_offers": self.purchases.uniform_offers(),
                }
                if self.wardrobe.enabled
                else None
            ),
        }

    # --- lifecycle, "Still want this?", stats (v0.3.1) -------------------------

    def set_lifecycle(self, garment: Garment, lifecycle: str) -> Garment:
        """Active, stored, for sale, sold or donated.

        Sold and donated garments leave the house: their tags are freed (the
        history is kept) so the tags can go on something else.
        """
        if lifecycle not in LIFECYCLES:
            raise validation_error(
                "invalid_lifecycle", f"{lifecycle} isn't a lifecycle", value=lifecycle
            )
        if garment.lifecycle != lifecycle:
            garment.lifecycle = lifecycle
            garment.lifecycle_changed = dt_util.utcnow()
        if lifecycle in ("sold", "donated", "returned") and garment.uids:
            for uid in list(garment.uids):
                self.catalog.remove_uid(garment.id, uid, allow_last=True)
            garment.location = None
        if lifecycle != "active":
            self.wear.end_outing(garment)
            if garment.state == STATE_WEARING:
                garment.state = STATE_PUT_AWAY
        state = dict(garment.suggest_state or {})
        state.pop("still_want", None)
        garment.suggest_state = state
        self.catalog.schedule_save()
        self.notify_changed()
        return garment

    async def async_still_want(self, garment: Garment, choice: str) -> Garment:
        """Answer "Still want this?": keep, store, donate or sell."""
        if choice == "keep":
            garment.skip_count = 0
            state = dict(garment.suggest_state or {})
            state.pop("still_want", None)
            state["eligible_days"] = 0
            state["snooze_until"] = (dt_util.utcnow() + KEEP_SNOOZE).isoformat()
            garment.suggest_state = state
            self.catalog.schedule_save()
            self.notify_changed()
            return garment
        if choice == "sell":
            await self.async_make_listing(garment)
            return self.set_lifecycle(garment, "for_sale")
        return self.set_lifecycle(
            garment, {"store": "stored", "donate": "donated"}.get(choice, choice)
        )

    async def async_make_listing(self, garment: Garment) -> dict[str, Any]:
        """Write (or rewrite) a resale listing and price estimate."""
        listing = await self.suggest.async_listing(garment)
        garment.listing = listing
        if listing.get("price") is not None:
            garment.sale_price = float(listing["price"])
        self.catalog.schedule_save()
        self.notify_changed()
        return listing

    def stats(self, owner: str, now: datetime | None = None) -> dict[str, Any]:
        """Wear stats for one person (uniforms left out)."""
        now = now or dt_util.utcnow()
        since = now - timedelta(days=90)
        mine = [
            g
            for g in self.catalog.garments.values()
            if g.owner == owner and g.lifecycle == "active" and not g.uniform
        ]

        def worn_recently(g: Garment) -> bool:
            last = dt_util.parse_datetime(last_worn(g) or "")
            return last is not None and last >= since

        worn = [g for g in mine if worn_recently(g)]
        unworn = [g for g in mine if not worn_recently(g)]
        priced: list[tuple[float, Garment]] = [
            (c, g) for g in mine if (c := cost_per_wear(g)) is not None
        ]
        return {
            "garments": len(mine),
            "worn_90d": len(worn),
            "unworn_90d": len(unworn),
            "worn_90d_pct": round(100 * len(worn) / len(mine)) if mine else None,
            "unworn_ids": [g.id for g in unworn][:50],
            "most_worn": [
                g.id
                for g in sorted(mine, key=lambda g: -len(wear_entries(g)))[:5]
                if wear_entries(g)
            ],
            "best_cost_per_wear": [
                g.id for _c, g in sorted(priced, key=lambda x: x[0])[:5]
            ],
        }

    def all_owners(self) -> list[str]:
        """Every person with garments or settings."""
        return sorted(
            {g.owner for g in self.catalog.garments.values() if g.owner}
            | set(self.catalog.owners)
            | {str(r["owner"]) for r in self.catalog.tryons.values() if r.get("owner")}
        )

    def owner_view(self, owner: str) -> dict[str, Any]:
        """Owner settings for views: internal samples and ask times left out."""
        settings = self.catalog.owner_settings(owner)
        hidden = (
            "weight_samples", "fit_asks", "still_want_asks", "suggest_last_push",
            "suggestions_latest", "wearing_today",
        )  # fmt: skip
        view = {k: v for k, v in settings.items() if k not in hidden}
        view["schedule"] = self.schedule.config(owner)
        view["owner"] = owner  # v0.3.9: whose settings these are
        return view

    def station_health(self) -> list[dict[str, Any]]:
        """Per station: configured device, last tap, online (None = unknown)."""
        devices = self.options.get(CONF_STATION_DEVICES) or {}
        registry = er.async_get(self.hass)
        out = []
        for station in STATIONS:
            device_id = devices.get(station)
            online: bool | None = None
            if device_id:
                states = [
                    self.hass.states.get(e.entity_id)
                    for e in er.async_entries_for_device(registry, device_id)
                ]
                known = [st for st in states if st is not None]
                if known:
                    online = any(st.state != STATE_UNAVAILABLE for st in known)
            out.append(
                {
                    "station": station,
                    "configured": bool(device_id),
                    "online": online,
                    "last_tap": (self.catalog.stations.get(station) or {}).get(
                        "last_tap"
                    ),
                }
            )
        return out

    # --- subentry removal guard -----------------------------------------

    def restore_removed_zones(self) -> list[str]:
        """Re-add in-use zones removed through the generic subentry UI.

        Home Assistant's subentry delete button cannot be vetoed, so an in-use
        zone that disappears is restored with the same id and a repair issue is
        raised explaining how to reassign garments first.
        """
        restored: list[str] = []
        for sid, sub in list(self.zone_snapshot.items()):
            if sid in self.entry.subentries:
                continue
            count = self.catalog.usage(sid)
            if not count:
                continue
            _LOGGER.warning(
                "Restored %s %s: still used by %s garment(s)",
                sub.subentry_type,
                sub.title,
                count,
            )
            self.hass.config_entries.async_add_subentry(self.entry, sub)
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                f"zone_restored_{sid}",
                is_fixable=False,
                is_persistent=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="zone_restored",
                translation_placeholders={"name": sub.title, "count": str(count)},
            )
            restored.append(sid)
        self.zone_snapshot = dict(self.entry.subentries)
        return restored

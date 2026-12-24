"""Websocket API used by the Laundry Hub panel. Every write is validated here."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import timedelta
import functools
from typing import TYPE_CHECKING, Any

from homeassistant.components import websocket_api
from homeassistant.components.http.auth import async_sign_path
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util import dt as dt_util
import probatio as vol

from . import prefill, review
from .access import (
    ACCESS_HOUSEHOLD,
    Caller,
    Forbidden,
    Policy,
    app_access,
    caller_for,
    can_see_card,
    can_see_garment,
    check,
    may_see_outfits,
    member_unknown_tags,
)
from .closets import ClosetError
from .const import (
    API_VERSION,
    API_VERSIONS_SUPPORTED,
    CONF_OUTFIT_DISPLAYS,
    DOMAIN,
    MIN_CLIENT,
    PHOTO_TYPES,
    PHOTO_URL_TTL_HOURS,
    PHOTOS_URL,
    SIGNAL_TAP,
    SIGNAL_UPDATE,
    SUBENTRY_DRY_TYPE,
    SUBENTRY_WASH_BIN,
    VERSION,
)
from .photos import thumb_name
from .schedule import DAY_TYPES, DELIVERY, SOURCES as SCHEDULE_SOURCES, WEEKDAYS
from .suggest import CONTEXTS as SUGGEST_CONTEXTS
from .taxonomy import DESCRIPTION_FIELDS, LIFECYCLES, WEAR_FOR
from .tryons import OUTCOMES as TRYON_OUTCOMES, REASONS as TRYON_REASONS
from .wearing import MAX_WORN

if TYPE_CHECKING:
    from .hub import LaundryHub

type _Msg = dict[str, Any]
type _Handler = Callable[
    [HomeAssistant, websocket_api.ActiveConnection, _Msg, "LaundryHub"], Awaitable[Any]
]

_str = vol.All(str, vol.Length(max=200))
_opt_str = vol.Any(None, _str)


_rev = vol.All(vol.Coerce(int), vol.Range(min=0))
_revs = {_str: _rev}
_CALLER = "_laundry_caller"
# Which record an `if_rev` refers to, by the message key that names it.
_TARGETS = (
    ("garment_id", "garment"),
    ("card_id", "purchase"),
    ("zone_id", "zone"),
    ("uid", "unknown_tag"),
)


def caller_of(msg: _Msg) -> Caller:
    """The Caller the wrapper attached to this message."""
    caller: Caller = msg[_CALLER]
    return caller


class Conflict(HomeAssistantError):
    """An ``if_rev`` didn't match: nothing was written."""

    def __init__(self, kind: str, record_id: str, current: dict[str, Any] | None):
        """Initialize."""
        super().__init__(f"The {kind} changed since revision you sent")
        self.kind = kind
        self.record_id = record_id
        self.current = current


def _current(hub: LaundryHub, kind: str, record_id: str) -> dict[str, Any] | None:
    if kind == "garment":
        garment = hub.catalog.garments.get(record_id)
        return hub.garment_view(garment, synced=True) if garment else None
    if kind == "purchase":
        card = hub.catalog.purchases.get(record_id)
        return hub.purchases.view(card) if card else None
    if kind == "zone":
        zone = hub.zones.get(record_id)
        return hub.zone_view(zone) if zone else None
    tag = hub.catalog.unknown_tags.get(record_id)
    return hub.revs.stamp("unknown_tag", record_id, dict(tag)) if tag else None


def _check_revs(hub: LaundryHub, msg: _Msg) -> None:
    """Raise Conflict if any `if_rev` / `if_revs` is out of date."""
    wanted: list[tuple[str, str, int]] = []
    if "if_rev" in msg and str(msg.get("type", "")).endswith("/tap"):
        garment = hub.catalog.by_uid(str(msg.get("uid", "")).replace(":", "").upper())
        if garment is not None:
            wanted.append(("garment", garment.id, int(msg["if_rev"])))
    elif "if_rev" in msg:
        for key, kind in _TARGETS:
            if key in msg:
                wanted.append((kind, str(msg[key]), int(msg["if_rev"])))
                break
    for record_id, rev in (msg.get("if_revs") or {}).items():
        wanted.append(("garment", str(record_id), int(rev)))
    if not wanted:
        return
    hub.revs.sync()
    for kind, record_id, rev in wanted:
        meta = hub.revs.meta(kind, record_id)
        if meta is None or meta["rev"] != rev:
            raise Conflict(kind, record_id, _current(hub, kind, record_id))


def _with_hub(
    policy: Policy,
) -> Callable[[_Handler], websocket_api.AsyncWebSocketCommandHandler]:
    """Resolve the hub, enforce the command's policy and `if_rev`, map errors."""

    def decorator(func: _Handler) -> websocket_api.AsyncWebSocketCommandHandler:
        @functools.wraps(func)
        async def wrapper(
            hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: _Msg
        ) -> None:
            entries = hass.config_entries.async_loaded_entries(DOMAIN)
            if not entries:
                connection.send_error(
                    msg["id"], "not_loaded", "Laundry Hub is not set up"
                )
                return
            hub: LaundryHub = entries[0].runtime_data
            caller = caller_for(hub, connection.user)
            try:
                check(caller, policy, hub, msg)
                _check_revs(hub, msg)
                result = await func(hass, connection, {**msg, _CALLER: caller}, hub)
            except Forbidden as err:
                connection.send_error(msg["id"], "unauthorized", str(err))
                return
            except Conflict as err:
                connection.send_message(
                    {
                        "id": msg["id"],
                        "type": "result",
                        "success": False,
                        "error": {
                            "code": "conflict",
                            "message": str(err),
                            "kind": err.kind,
                            "record_id": err.record_id,
                            "current": err.current,
                        },
                    }
                )
                return
            except ServiceValidationError as err:
                connection.send_error(
                    msg["id"], err.translation_key or "invalid", str(err)
                )
                return
            except HomeAssistantError as err:
                connection.send_error(msg["id"], "failed", str(err))
                return
            connection.send_result(msg["id"], result)

        wrapper.laundry_policy = policy  # type: ignore[attr-defined]
        return wrapper

    return decorator


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/data"})
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_data(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Return the full catalog snapshot (photo URLs signed for this session)."""
    data = filter_for(caller_of(msg), hub, hub.snapshot())
    data["persons"] = [
        {"entity_id": s.entity_id, "name": s.name}
        for s in hass.states.async_all("person")
    ]
    sign = _signer(hass, connection)
    for garment in [*data["garments"], *data.get("drafts", [])]:
        _sign_garment(garment, sign)
    purchases = data.get("purchases") or {}
    for card in [
        *purchases.get("cards", []),
        *purchases.get("archived", []),
        *purchases.get("mine", []),
    ]:
        _sign_card(card, sign)
    return data


def _sign_garment(garment: dict[str, Any], sign: Callable[[str], str]) -> None:
    garment["photo_urls"] = [
        {"name": name, "full": sign(name), "thumb": sign(thumb_name(name))}
        for name in garment.get("photos", [])
    ]


def _member_tag(tag: dict[str, Any]) -> dict[str, Any]:
    """An unknown tag as a member sees it (no other users' ids)."""
    return {k: v for k, v in tag.items() if k != "tapped_by"}


def filter_for(caller: Caller, hub: LaundryHub, data: dict[str, Any]) -> dict[str, Any]:
    """A member sees only their own owner's garments (and matched cards)."""
    data["role"] = caller.role
    data["me"] = caller.owner  # v0.3.9: the acting person (preselected in pickers)
    # v0.3.15: the progress flow is always the caller's own garments (admins too).
    data["flow"] = hub.flow_counts(caller.owner)
    if caller.is_admin:
        return data
    own = {g["id"] for g in data["garments"] if g.get("owner") == caller.owner}
    data["garments"] = [g for g in data["garments"] if g["id"] in own]
    data["drafts"] = [
        g for g in data.get("drafts") or [] if g.get("owner") == caller.owner
    ]
    data["unknown_tags"] = [
        hub.revs.stamp("unknown_tag", str(t["uid"]), _member_tag(t))
        for t in member_unknown_tags(hub, caller)
    ]
    data["last_unknown"] = None
    session = hub._link
    if session is None or session.user_id != caller.user_id:
        # Someone else's session: only "waiting for <name>", not which garment.
        link = data.get("link")
        data["link"] = (
            {"garment_id": None, "replace": False, "expires": link["expires"],
             "by": link.get("by")}
            if link else None
        )  # fmt: skip
    # v0.3.8: the washer's set-up is for admins; members see its status.
    washer = data.get("washer") or {}
    data["washer"] = {
        k: washer.get(k)
        for k in (
            "mode",
            "combo",
            "status",
            "profile_name",
            "offline_text",
            "can_pause",
            "can_resume",
        )
    }
    data["washer"]["remote_start_allowed"] = False  # v0.3.11: admins only
    data["washer"]["can_resume"] = False  # v0.3.14: resuming is a remote start
    data["load"] = _member_load(caller, data.get("load"))
    # v0.3.14: members see only their own clean-to-put-away count.
    mine = (
        (data.get("clean_to_put_away") or {}).get("by_person", {}).get(caller.owner, 0)
    )
    data["clean_to_put_away"] = {
        "total": mine,
        "by_person": {caller.owner: mine} if caller.owner and mine else {},
    }
    for key in (
        "owners",
        "suggestions",
        "wearing",
        "stats",
        "tryons",
    ):  # v0.3.1+: per person
        data[key] = {
            k: v for k, v in (data.get(key) or {}).items() if k == caller.owner
        }
    if data.get("purchases") is not None:
        visible = [
            c for c in hub.catalog.purchases.values() if can_see_card(caller, hub, c)
        ]
        data["purchases"] = {
            "connected": data["purchases"].get("connected"),
            "cards": [
                hub.purchases.view(c) for c in visible if c.get("status") == "new"
            ],
            "archived": [
                hub.purchases.view(c)
                for c in visible
                if c.get("status") in ("dismissed", "archived")
            ],
            "uniform_offers": [],
            "mine": [
                hub.purchases.view(c) for c in visible if c.get("status") == "matched"
            ],
        }
    return data


def _member_refs(caller: Caller, refs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Garments in a load as a member sees them: only their own by name."""
    return [r for r in refs if r.get("owner") == caller.owner]


def _member_load(caller: Caller, load: dict[str, Any] | None) -> dict[str, Any] | None:
    if load is None or caller.is_admin:
        return load
    out = dict(load)
    for key in ("machine", "take_out"):
        out[f"{key}_count"] = len(load.get(key) or [])
        out[key] = _member_refs(caller, load.get(key) or [])
    out["take_out_text"] = None
    out["can_resume"] = False  # v0.3.14: resuming is a remote start (admins only)
    return out


def _member_plan(caller: Caller, plan: dict[str, Any]) -> dict[str, Any]:
    if caller.is_admin:
        return plan
    plan = {
        **plan,
        "machine": dict(plan["machine"]),
        "take_out": dict(plan["take_out"]),
    }
    plan["machine"]["garments"] = _member_refs(caller, plan["machine"]["garments"])
    plan["machine"]["reason"] = ""  # names other people's garments
    plan["take_out"]["groups"] = [
        {**g, "garments": _member_refs(caller, g["garments"])}
        for g in plan["take_out"]["groups"]
    ]
    return plan


def _sign_refs(obj: dict[str, Any], sign: Callable[[str], str]) -> None:
    """Add ``photo_url`` (thumbnail) to each garment ref in a plan or load."""

    def each(refs: list[dict[str, Any]]) -> None:
        for r in refs:
            r["photo_url"] = sign(thumb_name(r["photo"])) if r.get("photo") else None

    for key in ("machine", "take_out"):
        part = obj.get(key)
        if isinstance(part, list):
            each(part)
        elif isinstance(part, dict):
            each(part.get("garments") or [])
            for grp in part.get("groups") or []:
                each(grp.get("garments") or [])


def _sign_card(card: dict[str, Any], sign: Callable[[str], str]) -> dict[str, Any]:
    card["photo_urls"] = [
        {"name": name, "full": sign(name), "thumb": sign(thumb_name(name))}
        for name in card.get("photos") or []
    ]
    return card


def _signer(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection
) -> Callable[[str], str]:
    ttl = timedelta(hours=PHOTO_URL_TTL_HOURS)
    return lambda name: async_sign_path(
        hass, f"{PHOTOS_URL}/{name}", ttl, refresh_token_id=connection.refresh_token_id
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/purchases/suggest",
        vol.Optional("owner"): _opt_str,
        vol.Optional("wash_bin"): _opt_str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_purchases_suggest(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Unmatched purchase cards, ranked for the Add flow."""
    hub.wardrobe.require()
    sign = _signer(hass, connection)
    cards = hub.purchases.suggest(msg.get("owner"), msg.get("wash_bin"))
    return {"cards": [_sign_card(hub.purchases.view(c), sign) for c in cards]}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/purchases/match",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("card_id"): _str,
        vol.Required("garment_id"): _str,
        vol.Optional("units"): vol.Any(None, vol.All(int, vol.Range(min=1, max=999))),
    }
)
@websocket_api.async_response
@_with_hub(Policy.PURCHASE)
async def ws_purchases_match(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Fill a garment from a purchase card (copies photos).

    ``units``: how many of the card's units this garment takes (default: all
    that are left). A group of N can be matched to up to N garments.
    """
    garment = hub.resolve_garment(msg["garment_id"])
    await hub.purchases.async_match(msg["card_id"], garment, msg.get("units"))
    return hub.garment_view(garment)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/purchases/dismiss",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("card_id"): _str,
        vol.Optional("not_clothing", default=False): bool,
    }
)
@websocket_api.async_response
@_with_hub(Policy.PURCHASE)
async def ws_purchases_dismiss(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Dismiss a card ("Not clothing" also remembers the product for that store)."""
    hub.wardrobe.require()
    card = await hub.purchases.async_dismiss(
        msg["card_id"], not_clothing=msg["not_clothing"]
    )
    return hub.purchases.view(card)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/purchases/restore",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("card_id"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_purchases_restore(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Move a dismissed or archived card back to the inbox."""
    card = await hub.purchases.async_restore(msg["card_id"])
    return _sign_card(hub.purchases.view(card), _signer(hass, connection))


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/purchases/uniform",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("store_key"): _str,
        vol.Optional("accept", default=True): bool,
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_purchases_uniform(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Mark a uniform supplier's matched garments as uniform (or decline)."""
    count = hub.purchases.mark_store_uniform(msg["store_key"], accept=msg["accept"])
    return {"updated": count}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/purchases/retry_unreadable",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_purchases_retry(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Clear the 'couldn't be read' marks and read those emails again."""
    hub.wardrobe.require()
    return await hub.purchases.async_retry_unreadable()


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/purchases/set_quantity",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("card_id"): _str,
        vol.Required("quantity"): vol.Any(
            None, vol.All(int, vol.Range(min=1, max=999))
        ),
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_purchases_set_quantity(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Set (and lock) a group's quantity; null unlocks it."""
    hub.wardrobe.require()
    card = hub.purchases.set_quantity(msg["card_id"], msg["quantity"])
    return _sign_card(hub.purchases.view(card), _signer(hass, connection))


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/purchases/split",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("card_id"): _str,
        vol.Required("purchase_id"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_purchases_split(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Pull one purchase out of a group into its own card."""
    hub.wardrobe.require()
    twin = await hub.purchases.async_split(msg["card_id"], msg["purchase_id"])
    sign = _signer(hass, connection)
    return {
        "card": _sign_card(hub.purchases.view(hub.purchases.get(msg["card_id"])), sign),
        "new_card": _sign_card(hub.purchases.view(twin), sign),
    }


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/purchases/merge",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("card_id"): _str,
        vol.Required("other_id"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_purchases_merge(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Combine two cards into one group (the fuller card is kept)."""
    hub.wardrobe.require()
    card = await hub.purchases.async_merge(msg["card_id"], msg["other_id"])
    return _sign_card(hub.purchases.view(card), _signer(hass, connection))


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/purchases/assign",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Exclusive("card_id", "cards"): _str,
        vol.Exclusive("card_ids", "cards"): vol.All([_str], vol.Length(min=1, max=500)),
        vol.Required("owner"): _opt_str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_purchases_assign(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Assign cards to a household member (owner null = unassigned)."""
    hub.wardrobe.require()
    ids = msg.get("card_ids") or ([msg["card_id"]] if msg.get("card_id") else [])
    if not ids:
        raise hub_validation("invalid_format", "Give card_id or card_ids")
    cards = hub.purchases.assign(ids, msg.get("owner"))
    sign = _signer(hass, connection)
    return {"cards": [_sign_card(hub.purchases.view(c), sign) for c in cards]}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/purchases/cleanup_seen",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_purchases_cleanup_seen(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """The one-time cleanup result was shown; stop showing it."""
    hub.purchases.cleanup_seen()
    return {}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/purchases/reclassify",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_purchases_reclassify(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Settings' "Reclassify old cards": run the cleanup again now."""
    state = await hub.purchases.async_reclassify() or {}
    return {
        "classified": bool(state.get("classified")),
        "cleanup": hub.purchases.status()["cleanup"],
    }


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/purchases/reread",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Optional("card_ids"): vol.All([_str], vol.Length(min=1, max=100)),
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_purchases_reread(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """v0.3.18: read waiting cards' emails again (fills missing details)."""
    return await hub.purchases.async_reread(msg.get("card_ids"))


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/purchases/check"})
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_purchases_check(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Check purchase emails now."""
    hub.wardrobe.require()
    return await hub.purchases.async_check(manual=True)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/subscribe"})
@callback
def ws_subscribe(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: _Msg
) -> None:
    """Push a message whenever the catalog changes (each carries `rev`).

    A member gets taps of their own owner's garments only.
    """
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        connection.send_error(msg["id"], "not_loaded", "Laundry Hub is not set up")
        return
    hub: LaundryHub = entries[0].runtime_data
    caller = caller_for(hub, connection.user)
    if not caller.allowed:
        connection.send_error(
            msg["id"], "unauthorized", "Laundry Hub is limited to administrators"
        )
        return

    def _hub_now() -> LaundryHub | None:
        loaded = hass.config_entries.async_loaded_entries(DOMAIN)
        return loaded[0].runtime_data if loaded else None

    @callback
    def _changed() -> None:
        current = _hub_now()
        connection.send_message(
            websocket_api.event_message(
                msg["id"],
                {"changed": True, "rev": current.revs.rev if current else None},
            )
        )

    @callback
    def _tap(event_type: str, attributes: dict[str, Any]) -> None:
        if not caller.is_admin and (
            caller.owner is None or attributes.get("owner") != caller.owner
        ):
            return
        current = _hub_now()
        connection.send_message(
            websocket_api.event_message(
                msg["id"],
                {
                    "tap": {"event_type": event_type, **attributes},
                    "rev": current.revs.rev if current else None,
                },
            )
        )

    unsubs = [
        async_dispatcher_connect(hass, SIGNAL_UPDATE, _changed),
        async_dispatcher_connect(hass, SIGNAL_TAP, _tap),
    ]

    @callback
    def _unsubscribe() -> None:
        for unsub in unsubs:
            unsub()

    connection.subscriptions[msg["id"]] = _unsubscribe
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/create",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Optional("uid"): vol.Any(None, "", _str),  # v0.2.8: omit for no tag
        vol.Required("name"): _str,
        vol.Required("wash_bin"): _str,
        vol.Required("dry_type"): _str,
        vol.Optional("owner"): _opt_str,
        vol.Optional("notes"): vol.Any(None, vol.All(str, vol.Length(max=1000))),
        vol.Optional("location"): vol.Any(None, "", _str),  # a closet id (v0.3.19)
    }
)
@websocket_api.async_response
@_with_hub(Policy.ENROL)
async def ws_create(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Create a garment, with or without a tag.

    A member creates for their own owner: with the tag they just tapped, or
    untagged (v0.2.8).
    """
    caller = caller_of(msg)
    garment = hub.enroll(
        uid=msg.get("uid") or None,
        name=msg["name"],
        wash_bin=msg["wash_bin"],
        dry_type=msg["dry_type"],
        # v0.3.10: a new garment defaults to the person creating it.
        owner=msg.get("owner", caller.owner) if caller.is_admin else caller.owner,
        notes=msg.get("notes"),
        location=msg.get("location") or None,
    )
    return hub.garment_view(garment)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/manual_state",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
        vol.Required("action"): vol.In(["to_laundry", "put_away"]),
        # v0.3.19 (manage_closets): put away in this closet (else: clean, no closet).
        vol.Optional("closet"): vol.Any(None, "", _str),
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_manual_state(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """An untagged garment's quick actions: To laundry, Clean / put away."""
    garment = hub.resolve_garment(msg["garment_id"])
    hub.set_manual_state(garment, msg["action"], closet=msg.get("closet") or None)
    return hub.garment_view(garment)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/wear",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_wear(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Wore it (any garment): a wear-log entry, and the garment is worn."""
    garment = hub.resolve_garment(msg["garment_id"])
    entry = hub.record_wear(garment)
    return {"wear": entry, "garment": hub.garment_view(garment)}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/wear_undo",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
        vol.Required("wear_id"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_wear_undo(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Undo a manual wear (the toast's Undo)."""
    garment = hub.resolve_garment(msg["garment_id"])
    hub.undo_wear(garment, msg["wear_id"])
    return hub.garment_view(garment)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/attach_tag",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
        vol.Optional("uid"): vol.Any(None, "", _str),
        vol.Optional("replace", default=False): bool,
        vol.Optional("move", default=False): bool,
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_attach_tag(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Attach a tag: a given UID now, or the next unknown tap within 2 minutes.

    ``replace`` swaps out the garment's tags (a lost tag). A tag on another
    garment is refused with ``tag_in_use`` unless ``move``.
    """
    garment = hub.resolve_garment(msg["garment_id"])
    if msg.get("uid"):
        hub.attach_tag(garment, msg["uid"], replace=msg["replace"], move=msg["move"])
        return {"linked": True, "garment": hub.garment_view(garment)}
    user = connection.user
    hub.remember_user_name(user.id, user.name)
    expires = hub.start_link(
        garment, replace=msg["replace"], user_id=caller_of(msg).user_id
    )
    return {
        "linked": False,
        "waiting_until": expires.isoformat(),
        "by": (hub.link_status() or {}).get("by"),
    }


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/attach_cancel",
        vol.Required("garment_id"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_attach_cancel(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Stop waiting for a tap for this garment."""
    garment = hub.resolve_garment(msg["garment_id"])
    status = hub.link_status()
    if status and status["garment_id"] == garment.id:
        hub.cancel_link()
    return {}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/remove_tag",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
        vol.Optional("uid"): vol.Any(None, "", _str),
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_remove_tag(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Remove one tag, or every tag (back to untagged; history is kept)."""
    garment = hub.resolve_garment(msg["garment_id"])
    hub.remove_tag(garment, msg.get("uid") or None)
    return hub.garment_view(garment)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/unknown/link_candidates",
        vol.Optional("uid"): vol.Any(None, "", _str),
    }
)
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_link_candidates(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Untagged garments to link an unknown tag to, most likely first."""
    caller = caller_of(msg)
    garments = hub.link_candidates(
        msg.get("uid") or None, owner=None if caller.is_admin else caller.owner
    )
    sign = _signer(hass, connection)
    out = []
    for garment in garments:
        if not can_see_garment(caller, garment):
            continue
        view = hub.garment_view(garment)
        _sign_garment(view, sign)
        out.append(view)
    return {"garments": out}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/update",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
        vol.Optional("name"): _str,
        vol.Optional("owner"): _opt_str,
        vol.Optional("wash_bin"): _str,
        vol.Optional("dry_type"): _str,
        vol.Optional("notes"): vol.Any(None, vol.All(str, vol.Length(max=1000))),
        vol.Optional("add_uid"): _str,
        vol.Optional("remove_uid"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_update(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Update a garment."""
    changes = {k: v for k, v in msg.items() if k not in ("id", "type", "garment_id")}
    return hub.garment_view(hub.update(msg["garment_id"], changes))


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/delete",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_delete(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Delete a garment."""
    garment = await hub.async_remove(msg["garment_id"])
    return {"garment_id": garment.id}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/set_location",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
        vol.Required("location"): _str,  # a closet id, in_wash or drying
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_set_location(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Manually set a garment's location."""
    return hub.garment_view(hub.set_location(msg["garment_id"], msg["location"]))


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/reassign",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("field"): vol.In([SUBENTRY_WASH_BIN, SUBENTRY_DRY_TYPE]),
        vol.Required("to"): _str,
        vol.Optional("garment_ids"): [_str],
        vol.Optional("from"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_reassign(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Bulk reassign wash bin / dry type."""
    moved = hub.reassign(
        msg["field"], msg["to"], msg.get("garment_ids"), msg.get("from")
    )
    return {"moved": moved}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/zone/remove",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("zone_id"): _str,
        # v0.3.19 (manage_bins): move its garments here first.
        vol.Optional("move_to"): vol.Any(None, _str),
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_zone_remove(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Remove a wash bin / dry type (unused, or after moving its garments)."""
    moved = hub.remove_zone(msg["zone_id"], msg.get("move_to"))
    return {"moved": moved}  # v0.3.19 (was null)


_rgb = vol.All([vol.All(int, vol.Range(min=0, max=255))], vol.Length(min=3, max=3))
_zone_name = vol.All(str, vol.Length(min=1, max=80))


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/zone/create",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("zone_type"): vol.In([SUBENTRY_WASH_BIN, SUBENTRY_DRY_TYPE]),
        vol.Required("name"): _zone_name,
        vol.Optional("color"): _rgb,
        vol.Optional("copy_from"): vol.Any(None, _str),
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_zone_create(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """v0.3.19 (manage_bins): add a wash bin / dry type.

    Home Assistant reloads Laundry Hub after any bin change; clients see the
    new zone in ``changes`` once it is back (a second or two).
    """
    zone_id = hub.create_zone(
        msg["zone_type"], msg["name"], msg.get("color"), msg.get("copy_from")
    )
    return {"zone_id": zone_id}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/zone/update",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("zone_id"): _str,
        vol.Optional("name"): _zone_name,
        vol.Optional("color"): _rgb,
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_zone_update(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """v0.3.19 (manage_bins): rename a wash bin / dry type or change its color."""
    hub.update_zone(msg["zone_id"], name=msg.get("name"), color=msg.get("color"))
    return {"zone_id": msg["zone_id"]}


def _closet_call(func: Callable[[], Any]) -> Any:
    try:
        return func()
    except ClosetError as err:
        raise hub_validation(err.key, str(err), **err.placeholders) from err


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/closet/create",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("name"): _zone_name,
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_closet_create(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """v0.3.19 (manage_closets): add a closet."""
    closet = _closet_call(lambda: hub.closets.create(msg["name"]))
    return hub.revs.stamp("closet", closet["id"], hub.closets.view(closet))


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/closet/rename",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("closet_id"): _str,
        vol.Required("name"): _zone_name,
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_closet_rename(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """v0.3.19 (manage_closets): rename a closet; garments stay put."""
    closet = _closet_call(lambda: hub.closets.rename(msg["closet_id"], msg["name"]))
    return hub.revs.stamp("closet", closet["id"], hub.closets.view(closet))


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/closet/reorder",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("closet_ids"): vol.All([_str], vol.Length(min=1, max=50)),
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_closet_reorder(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """v0.3.19 (manage_closets): put closets in this order."""
    _closet_call(lambda: hub.closets.reorder(msg["closet_ids"]))
    return {"closets": hub.closets.views()}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/closet/assign",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("closet_id"): _str,
        # Exactly the people whose default closet this is (may be empty).
        vol.Required("people"): vol.All(
            [vol.Match(r"^person\.[a-z0-9_]+$")], vol.Length(max=50)
        ),
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_closet_assign(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """v0.3.20 (closet_people): make a closet these people's default closet."""
    _closet_call(lambda: hub.closets.assign(msg["closet_id"], msg["people"]))
    return {"closets": hub.closets.views()}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/closet/delete",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("closet_id"): _str,
        # Another closet's id, or "" for clean but not put away. Required
        # when the closet holds garments.
        vol.Optional("move_to"): vol.Any(None, str),
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_closet_delete(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """v0.3.19 (manage_closets): move what's in a closet, then delete it."""
    result = _closet_call(
        lambda: hub.closets.delete(msg["closet_id"], msg.get("move_to"))
    )
    return {
        "closet_id": result["closet"]["id"],
        "moved": result["moved"],
        "move_to": result["move_to"],
    }


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/zone/flash",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("zone_id"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_zone_flash(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Flash a zone's light."""
    return {"flashed": await hub.async_flash_zone(msg["zone_id"])}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/unknown/dismiss",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("uid"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_dismiss_unknown(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Forget an unknown tag."""
    hub.dismiss_unknown(msg["uid"])
    return None


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/photo/upload",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
        vol.Required("content_type"): vol.In(list(PHOTO_TYPES)),
        vol.Required("data"): str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_photo_upload(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Store a garment photo (base64)."""
    garment = await hub.async_set_photo(
        msg["garment_id"], msg["content_type"], msg["data"]
    )
    return hub.garment_view(garment)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/photo/delete",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_photo_delete(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Delete a garment photo."""
    return hub.garment_view(await hub.async_delete_photo(msg["garment_id"]))


_size = vol.Any(
    None,
    {
        vol.Optional("label"): vol.Any(None, _str),
        vol.Optional("system"): vol.Any(None, _str),
        vol.Optional("cut"): vol.Any(None, _str),
        vol.Optional("brand_size_note"): vol.Any(None, _str),
    },
)
_purchase = vol.Any(
    None,
    {
        vol.Optional("store"): vol.Any(None, _str),
        vol.Optional("purchased_on"): vol.Any(None, _str),
        vol.Optional("price"): vol.Any(None, vol.Coerce(float), ""),
        vol.Optional("currency"): vol.Any(None, _str),
        vol.Optional("product_url"): vol.Any(None, vol.All(str, vol.Length(max=2000))),
        vol.Optional("order_ref"): vol.Any(None, _str),
        vol.Optional("source"): vol.Any(None, _str),
    },
)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/wardrobe",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
        vol.Optional("brand"): _opt_str,
        vol.Optional("size"): _size,
        vol.Optional("purchase"): _purchase,
        vol.Optional("wear_for"): vol.In(list(WEAR_FOR)),
        vol.Optional("uniform"): bool,
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_wardrobe(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Update brand, size, purchase details and wear context."""
    garment = hub.resolve_garment(msg["garment_id"])
    changes = {k: v for k, v in msg.items() if k not in ("id", "type", "garment_id")}
    hub.wardrobe.update_details(garment, changes)
    hub.catalog.schedule_save()
    hub.notify_changed()
    return hub.garment_view(garment)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/describe_fields",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
        vol.Required("fields"): {vol.In(list(DESCRIPTION_FIELDS)): object},
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_describe_fields(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Set description fields by hand (locks them)."""
    garment = hub.resolve_garment(msg["garment_id"])
    hub.wardrobe.set_description(garment, msg["fields"])
    hub.catalog.schedule_save()
    hub.notify_changed()
    return hub.garment_view(garment)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/reset_field",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
        vol.Required("field"): vol.In(list(DESCRIPTION_FIELDS)),
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_reset_field(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Unlock a field and restore the AI value ("Reset to AI")."""
    garment = hub.resolve_garment(msg["garment_id"])
    hub.wardrobe.reset_field(garment, msg["field"])
    hub.catalog.schedule_save()
    hub.notify_changed()
    return hub.garment_view(garment)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/describe",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_describe(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Describe a garment with AI Task (re-describe keeps locked fields)."""
    garment = hub.resolve_garment(msg["garment_id"])
    await hub.wardrobe.async_describe(garment)
    return hub.garment_view(garment)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/set_field",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_ids"): vol.All([_str], vol.Length(min=1, max=1000)),
        vol.Required("field"): _str,
        vol.Required("value"): object,
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_set_field(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Bulk "Set field…" across selected garments."""
    garments = [hub.resolve_garment(ref) for ref in msg["garment_ids"]]
    count = hub.wardrobe.bulk_set(garments, msg["field"], msg["value"])
    hub.catalog.schedule_save()
    hub.notify_changed()
    return {"updated": count}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/photo/remove",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
        vol.Required("photo"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_photo_remove(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Delete one photo of a garment."""
    garment = hub.resolve_garment(msg["garment_id"])
    await hub.wardrobe.async_delete_photo(garment, msg["photo"])
    return hub.garment_view(garment)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/photo/reorder",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
        vol.Required("photos"): [_str],
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_photo_reorder(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Reorder photos; the first is the cover."""
    garment = hub.resolve_garment(msg["garment_id"])
    hub.wardrobe.reorder_photos(garment, msg["photos"])
    return hub.garment_view(garment)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/import_product_url",
        vol.Required("url"): vol.All(str, vol.Length(min=1, max=2000)),
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_import_url(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Preview what a product page says; nothing is saved until import/apply."""
    preview = await hub.wardrobe.async_import_url(msg["url"])
    ttl = timedelta(minutes=30)
    preview["images"] = [
        async_sign_path(
            hass,
            f"{PHOTOS_URL}/pending/{preview['token']}/{index}",
            ttl,
            refresh_token_id=connection.refresh_token_id,
        )
        for index in range(preview.pop("image_count"))
    ]
    return preview


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/import/apply",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
        vol.Required("token"): _str,
        vol.Optional("fields"): [_str],
        vol.Optional("images"): [vol.Coerce(int)],
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_import_apply(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Save the chosen parts of an import preview."""
    garment = hub.resolve_garment(msg["garment_id"])
    await hub.wardrobe.async_apply_import(
        garment, msg["token"], fields=msg.get("fields"), images=msg.get("images")
    )
    return hub.garment_view(garment)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/owner/update",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("owner"): _str,
        vol.Required("work_label"): vol.All(str, vol.Length(min=1, max=30)),
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_owner_update(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Per-owner settings (the label used for "work", e.g. "School")."""
    owner = hub.validate_owner(msg["owner"])
    if owner is None:
        raise hub_validation("invalid_owner", "Choose a person")
    hub.catalog.set_owner_settings(owner, work_label=msg["work_label"].strip())
    hub.notify_changed()
    return hub.owner_view(owner)


# --- wears and fit (v0.3.0) ---

_STEP = vol.All(vol.Coerce(int), vol.Range(min=-2, max=2))


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/fit/answer",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
        vol.Optional("tightness"): _STEP,
        vol.Optional("length"): _STEP,
        vol.Optional("look"): vol.All(vol.Coerce(int), vol.Range(min=1, max=5)),
        vol.Optional("still_fits"): bool,
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_fit_answer(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Answer a fit question: tightness/length -2..2 (0 = right), look 1..5."""
    garment = hub.resolve_garment(msg["garment_id"])
    result = hub.fit.answer(
        garment,
        tightness=msg.get("tightness"),
        length=msg.get("length"),
        look=msg.get("look"),
        still_fits=msg.get("still_fits"),
    )
    hub.fit_changed(garment)
    return {**result, "garment": hub.garment_view(garment)}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/fit/skip",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_fit_skip(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Skip the open fit question."""
    garment = hub.resolve_garment(msg["garment_id"])
    hub.fit.skip(garment)
    hub.fit_changed(garment)
    return {"garment": hub.garment_view(garment)}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/fit/retire_dismiss",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_fit_retire_dismiss(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Keep it: hide the "retire it?" suggestion."""
    garment = hub.resolve_garment(msg["garment_id"])
    hub.fit.dismiss_retire(garment)
    hub.fit_changed(garment)
    return {"garment": hub.garment_view(garment)}


def _own_owner(hub: LaundryHub, msg: _Msg) -> str:
    """The owner a settings call is about; members may only name their own."""
    caller = caller_of(msg)
    owner = hub.validate_owner(msg.get("owner") or caller.owner or "")
    if owner is None:
        raise hub_validation("invalid_owner", "Choose a person")
    if not caller.is_admin and owner != caller.owner:
        raise Forbidden("You can only change your own settings")
    return owner


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/fit/pause",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Optional("owner"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_fit_pause(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Pause fit questions for 30 days (one person)."""
    owner = _own_owner(hub, msg)
    until = hub.fit.pause(owner)
    hub.notify_changed()
    return {"paused_until": until, "owner": hub.owner_view(owner)}


_HHMM = vol.Match(r"^([01]\d|2[0-3]):[0-5]\d$")
_DAY = vol.In(list(DAY_TYPES))
_SCHEDULE = vol.Schema(
    {
        vol.Optional("source"): vol.In(list(SCHEDULE_SOURCES)),
        vol.Optional("calendar"): vol.Any(None, vol.Match(r"^calendar\.[a-z0-9_]+$")),
        vol.Optional("week"): vol.Schema({vol.In(list(WEEKDAYS)): _DAY}),
        vol.Optional("rotation"): vol.Any(
            None,
            vol.Schema(
                {
                    vol.Required("anchor"): vol.Match(r"^\d{4}-\d{2}-\d{2}$"),
                    vol.Required("pattern"): vol.All([_DAY], vol.Length(min=1, max=28)),
                }
            ),
        ),
        vol.Optional("shift_start"): _HHMM,
        vol.Optional("shift_hours"): vol.All(
            vol.Coerce(float), vol.Range(min=1, max=48)
        ),
        vol.Optional("uniform"): bool,
        vol.Optional("deliver"): vol.In(list(DELIVERY)),
        vol.Optional("morning"): _HHMM,
        vol.Optional("evening"): _HHMM,
        vol.Optional("overrides"): vol.Schema(
            {vol.Match(r"^\d{4}-\d{2}-\d{2}$"): vol.Any(None, _DAY)}
        ),
    }
)

_MEASUREMENTS = vol.Schema(
    {
        vol.Optional(key): vol.Any(None, vol.All(vol.Coerce(float), vol.Range(0, 400)))
        for key in ("chest", "waist", "hips", "inseam", "height")
    }
)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/owner/settings",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Optional("owner"): _str,
        vol.Optional("fit_enabled"): bool,
        vol.Optional("child"): bool,
        vol.Optional("show_fit_scores"): bool,
        vol.Optional("weight_entity"): vol.Any(
            None, vol.Match(r"^sensor\.[a-z0-9_]+$")
        ),
        vol.Optional("measurements"): _MEASUREMENTS,
        vol.Optional("notify"): vol.Any(None, vol.Match(r"^notify\.[a-z0-9_]+$")),
        vol.Optional("pile_reminder"): vol.Schema(
            {
                vol.Optional("enabled"): bool,
                vol.Optional("time"): vol.Match(r"^([01]\d|2[0-3]):[0-5]\d$"),
            }
        ),
        vol.Optional("schedule"): _SCHEDULE,
    }
)
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_owner_settings(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Per-person wear/fit settings. Members change only their own."""
    owner = _own_owner(hub, msg)
    current = hub.catalog.owner_settings(owner)
    changes: dict[str, Any] = {
        key: msg[key]
        for key in (
            "fit_enabled", "child", "show_fit_scores", "weight_entity", "notify",
        )
        if key in msg
    }  # fmt: skip
    if "measurements" in msg:
        changes["measurements"] = {
            k: v for k, v in msg["measurements"].items() if v is not None
        }
    if "pile_reminder" in msg:
        changes["pile_reminder"] = {**current["pile_reminder"], **msg["pile_reminder"]}
    if "schedule" in msg:  # v0.3.1; an override of null removes that day's override
        schedule = {**hub.schedule.config(owner), **msg["schedule"]}
        if "week" in msg["schedule"]:
            schedule["week"] = {
                **hub.schedule.config(owner)["week"],
                **msg["schedule"]["week"],
            }
        overrides = dict(hub.schedule.config(owner)["overrides"])
        for day, kind in (msg["schedule"].get("overrides") or {}).items():
            if kind is None:
                overrides.pop(day, None)
            else:
                overrides[day] = kind
        schedule["overrides"] = overrides
        changes["schedule"] = schedule
    if changes.get("child"):
        changes["weight_entity"] = None  # no weight triggers for children
    if "weight_entity" in changes and changes["weight_entity"] != current.get(
        "weight_entity"
    ):
        changes["weight_samples"] = []
    hub.catalog.set_owner_settings(owner, **changes)
    hub.notify_changed()
    return hub.owner_view(owner)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/standby",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_standby(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """v0.3.20 (standby_manual): put a garment on the standby pile by hand."""
    garment = hub.resolve_garment(msg["garment_id"])
    hub.to_standby(garment)
    return {"garment": hub.garment_view(garment)}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/pile_action",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
        vol.Required("action"): vol.In(["closet", "laundry"]),
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_pile_action(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """An out garment: back to the closet, or to the laundry."""
    garment = hub.resolve_garment(msg["garment_id"])
    hub.pile_action(garment, msg["action"])
    return {"garment": hub.garment_view(garment)}


# --- suggestions, "Still want this?", lifecycle, stats (v0.3.1) ---


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/suggest/get",
        vol.Optional("owner"): _str,
        vol.Optional("context", default="auto"): vol.In(list(SUGGEST_CONTEXTS)),
        vol.Optional("refresh", default=True): bool,
    }
)
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_suggest_get(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Today's outfit suggestions for one person (members: their own)."""
    owner = _own_owner(hub, msg)
    if not msg["refresh"] and owner in hub.suggest.latest:
        return hub.suggest.latest[owner]
    answer = await hub.suggest.async_suggest(owner, context=msg["context"])
    hub.notify_changed()
    return answer


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/suggest/respond",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Optional("owner"): _str,
        vol.Required("outfit_id"): _str,
        vol.Required("response"): vol.In(["wear", "skip"]),
    }
)
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_suggest_respond(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Wear this / Skip on a suggested outfit."""
    owner = _own_owner(hub, msg)
    return {"outfit": hub.suggest.respond(owner, msg["outfit_id"], msg["response"])}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/wearing/set",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Optional("owner"): _str,
        vol.Required("garment_ids"): vol.All([_str], vol.Length(max=MAX_WORN)),
    }
)
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_wearing_set(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """v0.3.28 (wearing_today): what a person has on, until local midnight."""
    owner = _own_owner(hub, msg)
    return {"owner": owner, "wearing": hub.wearing.set(owner, msg["garment_ids"])}


# --- the outfit card on a dashboard (v0.3.23) ---


def _first_name(hass: HomeAssistant, owner: str) -> str:
    state = hass.states.get(owner)
    name = str(state.name) if state is not None else owner.removeprefix("person.")
    return name.split()[0] if name.strip() else name


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/outfit_card",
        vol.Required("people"): vol.All([_str], vol.Length(min=1, max=6)),
    }
)
@websocket_api.async_response
@_with_hub(Policy.OUTFIT)
async def ws_outfit_card(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Today's outfits for the card's people, with names and photo thumbnails.

    Shows the stored suggestion; makes one (local ranking, no AI) only when
    there is none or it is out of date. A person the caller may not see comes
    back with ``allowed: false`` and nothing else.
    """
    caller = caller_of(msg)
    if not hub.wardrobe.enabled:
        return {"enabled": False, "people": []}
    sign = _signer(hass, connection)
    now = dt_util.utcnow()
    people = []
    for owner in dict.fromkeys(msg["people"]):
        entry: dict[str, Any] = {"owner": owner, "allowed": False}
        known = owner.startswith("person.") and hass.states.get(owner) is not None
        if not known or not may_see_outfits(caller, owner):
            people.append(entry)
            continue
        answer = hub.suggest.latest.get(owner)
        if answer is None or hub.suggest.stale_reason(answer, now) is not None:
            hours = hub.person_window(owner, now)  # v0.3.25: shift/day hours
            answer = await hub.suggest.async_suggest(
                owner,
                use_ai=False,
                now=now,
                window=hours[:2] if hours else None,
                window_label=hours[2] if hours else None,
            )
            hub.notify_changed()
        garments: dict[str, dict[str, Any]] = {}
        wearing = hub.wearing.view(owner, now)  # v0.3.28: shown instead
        shown = [*(answer.get("outfits") or []), *([wearing] if wearing else [])]
        for outfit in shown:
            for gid in outfit.get("garment_ids") or []:
                garment = hub.catalog.garments.get(gid)
                if garment is None:
                    continue
                photos = garment.photos or ([garment.photo] if garment.photo else [])
                garments[gid] = {
                    "id": gid,
                    "name": garment.name,
                    "thumb": sign(thumb_name(photos[0])) if photos else None,
                }
        entry.update(
            allowed=True,
            name=_first_name(hass, owner),
            answer=answer,
            garments=garments,
            wearing=wearing,
            # Whether this login can open Laundry Hub and pick for this person.
            can_pick=caller.is_admin or (caller.household and caller.owner == owner),
        )
        people.append(entry)
    return {"enabled": True, "people": people}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/outfit_card/respond",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("owner"): _str,
        vol.Required("outfit_id"): _str,
        vol.Required("response"): vol.In(["wear", "skip"]),
    }
)
@websocket_api.async_response
@_with_hub(Policy.OUTFIT)
async def ws_outfit_card_respond(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Wear this / Skip from the outfit card (same as ``suggest/respond``)."""
    owner = msg["owner"]
    if hass.states.get(owner) is None or not may_see_outfits(caller_of(msg), owner):
        raise Forbidden("This screen can't show that person's outfits")
    return {"outfit": hub.suggest.respond(owner, msg["outfit_id"], msg["response"])}


# --- outfit displays from the card editor (v0.3.24) ---


async def _display_users(hass: HomeAssistant) -> list[Any]:
    """Logins that can be an outfit display: active, not admin, not system."""
    users = [
        u
        for u in await hass.auth.async_get_users()
        if not u.system_generated and u.is_active and not u.is_admin
    ]
    return sorted(users, key=lambda u: ((u.name or "").lower(), u.id))


def _grants(hub: LaundryHub) -> dict[str, list[str]]:
    raw: dict[str, Any] = hub.options.get(CONF_OUTFIT_DISPLAYS) or {}
    return {
        str(uid): [str(p) for p in people if isinstance(p, str)]
        for uid, people in raw.items()
        if isinstance(people, list)
    }


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/outfit_displays"})
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_outfit_displays(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Screen logins the card editor can share with, and who each may show."""
    users = await _display_users(hass)
    grants = _grants(hub)
    return {
        "users": [
            {"id": u.id, "name": u.name or "User", "people": grants.get(u.id, [])}
            for u in users
        ]
    }


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/outfit_displays/set",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("user_id"): _str,
        vol.Required("people"): vol.All([_str], vol.Length(max=6)),
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_outfit_displays_set(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Save which people one screen login may show (admins only).

    Called by the card editor when an admin saves the card. An empty list
    removes the share. Saving it does not reload Laundry Hub.
    """
    user_id = msg["user_id"]
    if user_id not in {u.id for u in await _display_users(hass)}:
        raise hub_validation(
            "outfit_display_user",
            "Pick a screen login that isn't an administrator",
        )
    people = list(dict.fromkeys(msg["people"]))
    for owner in people:
        if not owner.startswith("person.") or hass.states.get(owner) is None:
            raise hub_validation(
                "outfit_display_person", f"Unknown person: {owner}", owner=owner
            )
    grants = _grants(hub)
    if grants.get(user_id, []) != people:
        if people:
            grants[user_id] = people
        else:
            grants.pop(user_id, None)
        hass.config_entries.async_update_entry(
            hub.entry, options={**hub.entry.options, CONF_OUTFIT_DISPLAYS: grants}
        )
    return {"user_id": user_id, "people": people}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/still_want",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
        vol.Required("choice"): vol.In(["keep", "store", "donate", "sell"]),
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_still_want(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Answer "Still want this?" (sell writes a listing and a price estimate)."""
    garment = hub.resolve_garment(msg["garment_id"])
    await hub.async_still_want(garment, msg["choice"])
    view = hub.garment_view(garment)
    _sign_garment(view, _signer(hass, connection))
    return {"garment": view}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/lifecycle",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
        vol.Required("lifecycle"): vol.In([x for x in LIFECYCLES if x != "draft"]),
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_lifecycle(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Active, stored, for sale, sold or donated (sold/donated free the tag)."""
    garment = hub.resolve_garment(msg["garment_id"])
    hub.set_lifecycle(garment, msg["lifecycle"])
    view = hub.garment_view(garment)
    _sign_garment(view, _signer(hass, connection))
    return {"garment": view}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/listing",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_listing(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Write (or rewrite) a resale listing with a price estimate."""
    garment = hub.resolve_garment(msg["garment_id"])
    listing = await hub.async_make_listing(garment)
    return {"listing": listing}


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/stats/get", vol.Optional("owner"): _str}
)
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_stats(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Wear stats for one person (uniforms left out)."""
    return hub.stats(_own_owner(hub, msg))


# --- try-ons and returns (v0.3.2) ---

_REASONS = vol.All([vol.In(list(TRYON_REASONS))], vol.Length(max=5))
_NOTE = vol.All(str, vol.Length(max=300))


def _own_tryon(hub: LaundryHub, msg: _Msg) -> dict[str, Any]:
    """A try-on the caller may change (members: their own)."""
    rec = hub.tryons.get(msg["tryon_id"])
    caller = caller_of(msg)
    if not caller.is_admin and rec.get("owner") != caller.owner:
        raise Forbidden("You can only change your own try-ons")
    return rec


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/tryon/list", vol.Optional("owner"): _str}
)
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_tryon_list(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Tried & returned, with totals and size notes (members: their own)."""
    return hub.tryons.summary(_own_owner(hub, msg))


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/tryon/from_card",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("card_id"): _str,
        # v0.3.9: whose it was, for an unassigned card (admins; members: self).
        vol.Optional("owner"): _opt_str,
        vol.Optional("reasons", default=list): _REASONS,
        vol.Optional("note"): _NOTE,
    }
)
@websocket_api.async_response
@_with_hub(Policy.PURCHASE)
async def ws_tryon_from_card(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Tried it, sending it back: a try-on from a purchase card (archived)."""
    hub.wardrobe.require()
    card = hub.purchases.get(msg["card_id"])
    if not card.get("owner") and hub.tryons.for_card(card) is None:
        caller = caller_of(msg)
        wanted = msg.get("owner") or caller.owner
        if not caller.is_admin and wanted != caller.owner:
            raise Forbidden("You can only say a purchase was yours")
        if not wanted:
            from .hub import validation_error  # noqa: PLC0415

            raise validation_error(
                "owner_needed", "Whose was this? Choose the person it was for"
            )
        hub.purchases.assign([card["id"]], wanted)
    rec = hub.tryons.from_card(card, reasons=msg["reasons"], note=msg.get("note"))
    return {"tryon": hub.tryons.view(rec), "card": hub.purchases.view(card)}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/returned",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
        vol.Optional("reasons", default=list): _REASONS,
        vol.Optional("note"): _NOTE,
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_garment_returned(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Returned it: a try-on, and the garment leaves (its tag is freed)."""
    garment = hub.resolve_garment(msg["garment_id"])
    rec = hub.tryons.from_garment(garment, reasons=msg["reasons"], note=msg.get("note"))
    return {"tryon": hub.tryons.view(rec), "garment": hub.garment_view(garment)}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/tryon/update",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("tryon_id"): _str,
        vol.Optional("outcome"): vol.In(list(TRYON_OUTCOMES)),
        vol.Optional("reasons"): _REASONS,
        vol.Optional("note"): _NOTE,
        vol.Optional("size"): vol.All(str, vol.Length(max=30)),
    }
)
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_tryon_update(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Change a try-on's outcome, reasons, note or size."""
    rec = _own_tryon(hub, msg)
    hub.tryons.update(
        rec["id"],
        outcome=msg.get("outcome"),
        reasons=msg.get("reasons"),
        note=msg.get("note"),
        size=msg.get("size"),
    )
    return {"tryon": hub.tryons.view(rec)}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/tryon/delete",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("tryon_id"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_tryon_delete(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Remove a try-on record."""
    rec = _own_tryon(hub, msg)
    hub.tryons.delete(rec["id"])
    return {"deleted": rec["id"]}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/tryon/add",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Optional("owner"): _str,
        vol.Optional("store"): vol.All(str, vol.Length(max=60)),
        vol.Optional("name"): vol.All(str, vol.Length(max=120)),
        vol.Optional("brand"): vol.All(str, vol.Length(max=60)),
        vol.Optional("size"): vol.All(str, vol.Length(max=30)),
        vol.Optional("price"): vol.Any(
            None, vol.All(vol.Coerce(float), vol.Range(0, 100000))
        ),
        vol.Optional("currency"): vol.All(str, vol.Length(min=3, max=3)),
        vol.Optional("outcome", default="not_bought"): vol.In(["not_bought", "kept"]),
        vol.Optional("reasons", default=list): _REASONS,
        vol.Optional("note"): _NOTE,
    }
)
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_tryon_add(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Tried in a store. "Bought it" (kept) also adds an untagged garment."""
    owner = _own_owner(hub, msg)
    fields: dict[str, Any] = {
        k: (msg[k].strip() if isinstance(msg[k], str) else msg[k]) or None
        for k in ("store", "name", "brand", "size", "price", "currency", "note")
        if k in msg
    }
    garment_view = None
    if msg["outcome"] == "kept":
        garment = hub.quick_add_garment(owner, fields)
        fields["garment_id"] = garment.id
        garment_view = hub.garment_view(garment)
    fields["currency"] = fields.get("currency") or hass.config.currency
    rec = hub.tryons.in_store(
        owner, outcome=msg["outcome"], reasons=msg["reasons"], **fields
    )
    return {"tryon": hub.tryons.view(rec), "garment": garment_view}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/tryon/read_label",
        vol.Optional("owner"): _str,
        vol.Required("content_type"): vol.In(list(PHOTO_TYPES)),
        vol.Required("data"): str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_tryon_read_label(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Read a label or price tag photo (base64); the photo isn't kept."""
    owner = _own_owner(hub, msg)
    raw = hub.decode_upload(msg["content_type"], msg["data"])
    label = await hub.tryons.async_read_label(raw)
    label["tried_before"] = hub.tryons.tried_before(
        owner, brand=label.get("brand"), name=label.get("name")
    )
    label["size_notes"] = hub.tryons.size_notes(owner).get(label.get("brand") or "", [])
    return label


# --- the easiest possible adding (v0.3.4) ---

_PHOTO = vol.Schema(
    {vol.Required("content_type"): vol.In(list(PHOTO_TYPES)), vol.Required("data"): str}
)
_EDITS = vol.Schema(
    {
        vol.Optional(k): vol.Any(None, vol.All(str, vol.Length(max=300)))
        for k in ("name", "brand", "size", "color", "material", "care", "store")
    }
    | {
        vol.Optional("price"): vol.Any(
            None, vol.All(vol.Coerce(float), vol.Range(0, 100000))
        )
    }
)


def _add_owner(hub: LaundryHub, msg: _Msg, text: str | None = None) -> str | None:
    """Who a new garment is for.

    Members: always themselves. Admins: as asked, or the smart default (the
    person adding, or the person the size line points to).
    """
    caller = caller_of(msg)
    if not caller.is_admin:
        if caller.owner is None:
            raise Forbidden("Your Home Assistant user isn't linked to a person")
        return caller.owner
    if msg.get("owner"):
        owner = hub.validate_owner(msg["owner"])
        if owner is None:
            raise hub_validation("invalid_owner", "Choose a person")
        return owner
    return hub.smart.default_owner(caller.owner, True, text)


def _signed_preview(
    hass: HomeAssistant, connection: Any, preview: dict[str, Any]
) -> dict[str, Any]:
    ttl = timedelta(minutes=30)
    preview["images"] = [
        async_sign_path(
            hass,
            f"{PHOTOS_URL}/pending/{preview['token']}/{index}",
            ttl,
            refresh_token_id=connection.refresh_token_id,
        )
        for index in range(preview.pop("image_count", 0))
    ]
    return preview


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/import/preview",
        vol.Required("url"): vol.All(str, vol.Length(min=1, max=2000)),
        vol.Optional("size"): vol.All(str, vol.Length(max=30)),
        vol.Optional("owner"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_import_preview(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Read a product link: store data, then AI; nothing is saved until apply."""
    hub.wardrobe.require()
    product = await hub.smart.async_read_link(msg["url"], size=msg.get("size"))
    owner = _add_owner(hub, msg, f"{product.name or ''} {product.size or ''}")
    preview = await hub.smart.async_preview(product, owner=owner)
    return _signed_preview(hass, connection, preview)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/import/screenshot",
        vol.Required("content_type"): vol.In(list(PHOTO_TYPES)),
        vol.Required("data"): str,
        vol.Optional("url"): vol.All(str, vol.Length(max=2000)),
        vol.Optional("owner"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_import_screenshot(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """The last resort: a screenshot of the product page, read by AI."""
    hub.wardrobe.require()
    raw = hub.decode_upload(msg["content_type"], msg["data"])
    product = await hub.smart.async_read_screenshot(raw, msg.get("url"))
    owner = _add_owner(hub, msg, product.name)
    preview = await hub.smart.async_preview(product, owner=owner, with_styling=False)
    return _signed_preview(hass, connection, preview)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/from_photos",
        vol.Required("photos"): vol.All([_PHOTO], vol.Length(min=1, max=3)),
        vol.Optional("owner"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_from_photos(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Photos first: the garment, its label, its care tag → a preview to apply."""
    hub.wardrobe.require()
    raws = [hub.decode_upload(p["content_type"], p["data"]) for p in msg["photos"]]
    preview = await hub.smart.async_read_photos(raws, owner=_add_owner(hub, msg))
    return _signed_preview(hass, connection, preview)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/import/save",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("token"): _str,
        vol.Optional("garment_id"): _str,
        vol.Optional("owner"): _str,
        vol.Optional("edits"): _EDITS,
        vol.Optional("fields"): [_str],
        vol.Optional("images"): [vol.Coerce(int)],
    }
)
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_import_save(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Apply a preview (with the user's edits) onto a garment, or as a new one."""
    caller = caller_of(msg)
    garment = None
    if msg.get("garment_id"):
        garment = hub.resolve_garment(msg["garment_id"])
        if not can_see_garment(caller, garment):
            raise Forbidden("You can only change your own garments")
    owner = None if garment else _add_owner(hub, msg)
    garment = await hub.smart.async_apply(
        msg["token"],
        garment=garment,
        owner=owner,
        edits=msg.get("edits"),
        images=msg.get("images"),
        fields=msg.get("fields"),
    )
    view = hub.garment_view(garment)
    _sign_garment(view, _signer(hass, connection))
    return view


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/refresh_from_link",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_refresh_from_link(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Re-read the garment's link: fill empty fields, never the user's edits."""
    hub.wardrobe.require()
    garment = hub.resolve_garment(msg["garment_id"])
    result = await hub.smart.async_refresh(garment)
    view = hub.garment_view(garment)
    _sign_garment(view, _signer(hass, connection))
    return {**result, "garment": view}


_DRAFT_EDITS = vol.Schema(
    {
        vol.Optional(k): vol.Any(None, vol.All(str, vol.Length(max=300)))
        for k in (
            "name", "brand", "size", "color", "material", "care", "type", "subtype",
            "owner", "wash_bin", "dry_type",
        )
    }
)  # fmt: skip


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/drafts",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("action"): vol.In(["list", "create", "edit", "keep", "discard"]),
        vol.Optional("photos"): vol.All([_PHOTO], vol.Length(min=1, max=20)),
        vol.Optional("garment_ids"): vol.All([_str], vol.Length(min=1, max=20)),
        vol.Optional("edits"): _DRAFT_EDITS,
        vol.Optional("owner"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_drafts(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Bulk add: up to 20 photos become drafts, reviewed one by one.

    ``create`` (photos), ``edit`` (``edits`` on ``garment_ids``), ``keep``
    (optionally with ``edits`` applied first) and ``discard``; every answer
    lists the remaining drafts with signed photos, the AI-read fields, the
    owner and a ``draft`` block (what was read, duplicates).
    """
    hub.wardrobe.require()
    caller = caller_of(msg)
    sign = _signer(hass, connection)
    done: list[str] = []
    if msg["action"] == "create":
        if not msg.get("photos"):
            raise hub_validation("invalid_format", "Add photos")
        raws = [hub.decode_upload(p["content_type"], p["data"]) for p in msg["photos"]]
        created = await hub.smart.async_bulk_drafts(raws, owner=_add_owner(hub, msg))
        done = [g.id for g in created]
    elif msg["action"] in ("edit", "keep", "discard"):
        if not msg.get("garment_ids"):
            raise hub_validation("invalid_format", "Choose drafts")
        if msg["action"] == "edit" and not msg.get("edits"):
            raise hub_validation("invalid_format", "Nothing to change")
        targets = []
        for gid in msg["garment_ids"]:
            garment = hub.resolve_garment(gid)
            if garment.lifecycle != "draft" or not can_see_garment(caller, garment):
                raise Forbidden("That isn't one of your drafts")
            targets.append(garment)
        for garment in targets:
            if msg.get("edits") and msg["action"] in ("edit", "keep"):
                hub.smart.edit_draft(
                    garment, msg["edits"], may_set_owner=caller.is_admin
                )
            if msg["action"] == "keep":
                await hub.smart.async_keep(garment)
            elif msg["action"] == "discard":
                await hub.smart.async_discard(garment)
            done.append(garment.id)
    if caller.is_admin:
        owner = hub.validate_owner(msg["owner"]) if msg.get("owner") else None
    else:
        owner = caller.owner
    views = []
    for garment in hub.smart.drafts(owner):
        view = hub.garment_view(garment)
        _sign_garment(view, sign)
        view["draft"] = hub.smart.draft_view(garment)
        views.append(view)
    views.sort(key=lambda v: v["draft"]["created"])
    return {"drafts": views, "count": len(views), "action": msg["action"], "done": done}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/purchases/new_garment",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("card_id"): _str,
        # v0.3.16: the review's owner step (admins: anyone or None; members:
        # themselves) and size step. Both optional, as before.
        vol.Optional("owner"): vol.Any(None, _str),
        vol.Optional("size"): vol.Any(None, vol.All(str, vol.Length(max=20))),
        # v0.3.16: the review's other values, prefilled from the email and
        # confirmed or edited by the user. Saved as set by the user.
        vol.Optional("fields"): vol.Schema(
            {
                vol.Optional("name"): vol.All(str, vol.Length(max=100)),
                vol.Optional("brand"): vol.Any(None, vol.All(str, vol.Length(max=60))),
                vol.Optional("color"): vol.Any(None, vol.All(str, vol.Length(max=40))),
                vol.Optional("material"): vol.Any(
                    None, vol.All(str, vol.Length(max=80))
                ),
                vol.Optional("care"): vol.Any(None, vol.All(str, vol.Length(max=200))),
            }
        ),
        # v0.3.18 (structured_review): the pickers' values. Checked by
        # review.clean; ``size`` here wins over the plain-text ``size``.
        vol.Optional("review"): dict,
        # v0.3.7: "accept" (the suggestion; confirmed only if sure), "later",
        # or an explicit {wash_bin, dry_type}. Never required.
        vol.Optional("care", default="accept"): vol.Any(
            vol.In(["accept", "later"]),
            vol.Schema(
                {vol.Optional("wash_bin"): _str, vol.Optional("dry_type"): _str}
            ),
        ),
    }
)
@websocket_api.async_response
@_with_hub(Policy.PURCHASE)
async def ws_purchases_new_garment(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """New garment from a card: its details, plus the link's photos, care, styling."""
    hub.wardrobe.require()
    card = hub.purchases.get(msg["card_id"])
    caller = caller_of(msg)
    structured = _clean_review(msg.get("review"))

    def prepare(garment: Any) -> None:
        if msg.get("fields"):
            prefill.apply(garment, msg["fields"], hub)
        if structured is not None:
            review.apply(garment, structured)

    if "owner" in msg:
        owner = hub.validate_owner(msg["owner"])
        if not caller.is_admin and owner != caller.owner:
            raise Forbidden("You can only add a garment for yourself")
        garment = await hub.smart.async_from_card(
            card, owner, care_choice=msg["care"], owner_chosen=True, prepare=prepare
        )
    else:
        owner = card.get("owner") or (None if caller.is_admin else caller.owner)
        garment = await hub.smart.async_from_card(
            card, owner, care_choice=msg["care"], prepare=prepare
        )
    if msg.get("size") and not (structured and structured.get("size")):
        norm = prefill.normalize_size(msg["size"], name=garment.name) or {}
        garment.size = {
            "label": norm.get("label") or msg["size"].strip(),
            "system": norm.get("system") or "other",
            "cut": norm.get("cut"),
            "brand_size_note": norm.get("note"),
        }
        garment.description_provenance["size"] = "user"
    if msg.get("fields"):
        prefill.apply(garment, msg["fields"], hub)  # again: the link import may
    if structured is not None:  # have filled fields the review had set
        review.apply(garment, structured)
    hub.catalog.schedule_save()
    view = hub.garment_view(garment)
    _sign_garment(view, _signer(hass, connection))
    return view


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/structured",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
        vol.Required("review"): dict,
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_garment_structured(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """v0.3.29: save the review's pickers on a garment (only what changed).

    Members may change the size of their own garments, as before; the
    description, materials, fit & shape and care symbols stay admin-only.
    """
    hub.wardrobe.require()
    garment = hub.resolve_garment(msg["garment_id"])
    cleaned = _clean_review(msg["review"])
    assert cleaned is not None
    sections = review.changed_sections(garment, cleaned)
    if not caller_of(msg).is_admin and set(sections) - {"size"}:
        raise Forbidden("Only an admin can change this garment's description")
    if sections:
        review.replace(garment, cleaned, sections)
        hub.catalog.schedule_save()
        hub.notify_changed()
    view = hub.garment_view(garment)
    _sign_garment(view, _signer(hass, connection))
    return view


def _clean_review(value: Any) -> dict[str, Any] | None:
    """v0.3.18: the structured review values, or a validation error."""
    from .hub import validation_error  # noqa: PLC0415

    if value is None:
        return None
    try:
        return review.clean(value)
    except review.ReviewValueError as err:
        raise validation_error(
            "invalid_review_value", str(err), detail=str(err), field=err.field
        ) from None


# --- care suggestions (v0.3.7) ---


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/care/confirm",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
        vol.Optional("wash_bin"): _str,
        vol.Optional("dry_type"): _str,
        # v0.3.8: confirm only one of them (default: both).
        vol.Optional("fields"): vol.All(
            [vol.In(["wash_bin", "dry_type"])], vol.Length(min=1)
        ),
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_care_confirm(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Confirm care as suggested, or with changes (which teach a care rule)."""
    garment = hub.resolve_garment(msg["garment_id"])
    rule = hub.care.confirm(
        garment,
        wash_bin=msg.get("wash_bin"),
        dry_type=msg.get("dry_type"),
        fields=msg.get("fields"),
    )
    view = hub.garment_view(garment)
    _sign_garment(view, _signer(hass, connection))
    return {
        "garment": view,
        "rule": {**rule, "text": hub.care.rule_text(rule)} if rule else None,
    }


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/care/bulk_confirm",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Optional("items"): vol.All(
            [
                vol.Schema(
                    {
                        vol.Required("garment_id"): _str,
                        vol.Optional("wash_bin"): _str,
                        vol.Optional("dry_type"): _str,
                    }
                )
            ],
            vol.Length(max=200),
        ),
        vol.Optional("accept_high", default=False): bool,
        vol.Optional("owner"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_care_bulk_confirm(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """The "Care to confirm" screen: per-row choices and/or accept all sure ones."""
    caller = caller_of(msg)
    done: list[str] = []
    rules = 0
    for item in msg.get("items") or []:
        garment = hub.resolve_garment(item["garment_id"])
        if not can_see_garment(caller, garment):
            raise Forbidden("You can only change your own garments")
        if hub.care.confirm(
            garment, wash_bin=item.get("wash_bin"), dry_type=item.get("dry_type")
        ):
            rules += 1
        done.append(garment.id)
    if msg["accept_high"]:
        owner = (
            caller.owner
            if not caller.is_admin
            else (hub.validate_owner(msg["owner"]) if msg.get("owner") else None)
        )
        done += hub.care.bulk_confirm(hub.care.to_confirm(owner), high_only=True)
    owner = None if caller.is_admin else caller.owner
    sign = _signer(hass, connection)
    remaining = []
    for garment in hub.care.to_confirm(owner):
        view = hub.garment_view(garment)
        _sign_garment(view, sign)
        remaining.append(view)
    hub.notify_changed()
    return {"done": done, "rules_learned": rules, "to_confirm": remaining}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/care/undo_learned",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
        vol.Optional("event_id"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_care_undo_learned(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """v0.3.11: undo a phone tap's learned wash bin (bin back, rule taken back)."""
    garment = hub.resolve_garment(msg["garment_id"])
    undone = hub.care.undo_learned(garment, msg.get("event_id"))
    view = hub.garment_view(garment)
    _sign_garment(view, _signer(hass, connection))
    return {"undone": undone, "garment": view}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/care/suggest",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("garment_id"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.OWN_GARMENT)
async def ws_care_suggest(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Make (or remake) a care suggestion; the garment goes to "to confirm"."""
    garment = hub.resolve_garment(msg["garment_id"])
    suggestion = await hub.care.async_suggest(hub.care.facts(garment))
    hub.care.apply(garment, suggestion, accept=False)
    hub.notify_changed()
    view = hub.garment_view(garment)
    _sign_garment(view, _signer(hass, connection))
    return {"garment": view}


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/care/rules"})
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_care_rules(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Learned care rules (household-wide)."""
    return {"rules": hub.care.rules_view()}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/care/rule_delete",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("rule_id"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_care_rule_delete(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Forget a care rule."""
    hub.care.delete_rule(msg["rule_id"])
    return {"rules": hub.care.rules_view()}


# --- app API (v0.2.3) ---


# --- v0.3.8: washer settings, the washer link and loads ---


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/zone/settings",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("zone_id"): _str,
        vol.Required("settings"): dict,
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_zone_settings(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Change a wash bin's washer settings or a dry type's dryer settings."""
    zone = hub.resolve_zone(msg["zone_id"])
    hub.laundry.set_settings(zone, msg["settings"])
    return hub.zone_view(zone)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/assign_unowned",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("owner"): _str,
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_assign_unowned(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """v0.3.10: give every garment without an owner to one person (one step)."""
    return {"updated": hub.assign_unowned(msg["owner"])}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/washer/calibrate",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("action"): vol.In(
            ["start", "cancel", "from_load", "apply", "discard"]
        ),
        vol.Optional("watts"): vol.All(vol.Coerce(float), vol.Range(min=10, max=10000)),
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_washer_calibrate(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """v0.3.11: calibrate the drying level from a real load's power readings."""
    return hub.laundry.calibrate(msg["action"], msg.get("watts"))


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/washer/power_candidates"}
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_washer_power_candidates(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """v0.3.12: power sensors for the picker (SPAN first, live watts)."""
    return {
        "sensors": [
            {k: p[k] for k in ("entity_id", "name", "watts", "source")}
            for p in hub.laundry.power_sensors()
        ]
    }


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/washer/devices"})
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_washer_devices(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Devices that look like a washer or dryer, with why not (v0.3.12)."""
    return {**hub.laundry.search(), "power_sensors": hub.laundry.power_sensors()}


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/washer/detect", vol.Required("device_id"): _str}
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_washer_detect(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Inspect an appliance and fill the roles (nothing is saved)."""
    return hub.laundry.detect(msg["device_id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/washer/config",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Optional("mode"): _str,
        vol.Optional("device_id"): _opt_str,
        vol.Optional("roles"): {str: vol.Any(None, str)},
        vol.Optional("combo"): bool,
        vol.Optional("apply_settings"): bool,
        vol.Optional("remote_start"): bool,
        vol.Optional("power_entity"): _opt_str,
        vol.Optional("power_quiet_minutes"): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=60)
        ),
        vol.Optional("power_dry_watts"): vol.All(
            vol.Coerce(float), vol.Range(min=10, max=10000)
        ),
        vol.Optional("power_threshold"): vol.All(
            vol.Coerce(float), vol.Range(min=0.1, max=5000)
        ),
    }
)
@websocket_api.async_response
@_with_hub(Policy.ADMIN)
async def ws_washer_config(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Read (no fields) or change the washer link."""
    changes = {k: v for k, v in msg.items() if k not in ("type", "id")}
    if not changes:
        return hub.laundry.config_view()
    return hub.laundry.set_config(changes)


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/load/plan", vol.Required("wash_bin"): _str}
)
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_load_plan(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """The "Wash this bin" plan: wash settings and the split by dry type."""
    plan = _member_plan(caller_of(msg), hub.laundry.plan(msg["wash_bin"]))
    _sign_refs(plan, _signer(hass, connection))
    return plan


def _load_answer(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    view = _member_load(caller_of(msg), hub.laundry.view())
    if view is not None:
        _sign_refs(view, _signer(hass, connection))
    return {"load": view}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/load/start",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Required("wash_bin"): _str,
        # v0.3.11: admins confirm a remote start; ignored for members.
        vol.Optional("confirm_remote_start", default=False): bool,
    }
)
@websocket_api.async_response
@_with_hub(Policy.TAP)
async def ws_load_start(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Start a load ("Start load"); applies the bin's settings to a linked washer."""
    caller = caller_of(msg)
    await hub.laundry.async_start(
        msg["wash_bin"],
        by=caller.owner,
        remote_start=caller.is_admin and msg["confirm_remote_start"],
    )
    return _load_answer(hass, connection, msg, hub)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/load/done",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Optional("step", default="all"): vol.In(["wash", "all"]),
    }
)
@websocket_api.async_response
@_with_hub(Policy.TAP)
async def ws_load_done(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """End the wash phase ("Wash done": take out before drying) or the load."""
    await hub.laundry.async_advance(msg["step"])
    return _load_answer(hass, connection, msg, hub)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/load/pause",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
        vol.Optional("resume", default=False): bool,
    }
)
@websocket_api.async_response
@_with_hub(Policy.TAP)
async def ws_load_pause(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Pause the linked washer (or resume it: admins only); never automatic."""
    await hub.laundry.async_pause(resume=msg["resume"], admin=caller_of(msg).is_admin)
    return _load_answer(hass, connection, msg, hub)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/load/dry_set",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
    }
)
@websocket_api.async_response
@_with_hub(Policy.TAP)
async def ws_load_dry_set(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """v0.3.14: "Done, I set it": drying was set by hand; hide the banner."""
    hub.laundry.dry_set_by_hand()
    return _load_answer(hass, connection, msg, hub)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/load/cancel",
        vol.Optional("if_rev"): _rev,
        vol.Optional("if_revs"): _revs,
    }
)
@websocket_api.async_response
@_with_hub(Policy.TAP)
async def ws_load_cancel(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Forget the load (garment states stay as they are)."""
    hub.laundry.cancel()
    return {"load": None}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/garment/list",
        vol.Optional("state"): vol.In(
            ["standby", "bin", "drying", "closet", "untracked", "wearing"]
        ),
    }
)
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_garment_list(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """v0.3.15: the caller's own garments, optionally in one flow step.

    Admins get their own garments here too, like the flow on Home.
    """
    caller = caller_of(msg)
    garments = sorted(
        hub.flow_garments(caller.owner, msg.get("state")), key=lambda g: g.name.lower()
    )
    views = [hub.garment_view(g) for g in garments]
    sign = _signer(hass, connection)
    for view in views:
        _sign_garment(view, sign)
    return {
        "state": msg.get("state"),
        "garments": views,
        "flow": hub.flow_counts(caller.owner),
    }


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/purchases/review_values",
        vol.Required("card_id"): _str,
        vol.Optional("owner"): vol.Any(None, _str),
    }
)
@websocket_api.async_response
@_with_hub(Policy.PURCHASE)
async def ws_purchases_review_values(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """v0.3.16: the review's prefill for the chosen owner (fields + suggestion)."""
    card = hub.purchases.get(msg["card_id"])
    caller = caller_of(msg)
    owner = msg.get("owner", card.get("owner"))
    if not caller.is_admin:
        owner = caller.owner
    return {"card_id": card["id"], "owner": owner,
            "fields": prefill.view(hub, card, owner),
            "structured": prefill.structured(hub, card, owner)}  # fmt: skip


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/api_info"})
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_api_info(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """What this server supports and who the caller is."""
    caller = caller_of(msg)
    return {
        "api_version": API_VERSION,
        "api_versions_supported": list(API_VERSIONS_SUPPORTED),
        "min_client": MIN_CLIENT,
        "integration_version": VERSION,
        "wardrobe_enabled": hub.wardrobe.enabled,
        "capabilities": capabilities(hub),
        "role": caller.role,
        "owner": caller.owner,
        "app_access": "household" if caller.household else "admins",
        "rev": hub.revs.rev,
    }


def compatibility(
    client_versions: list[int] | None, client_build: int | None
) -> dict[str, Any]:
    """Whether a client can work with this server (see docs/app-api.md).

    * A build below ``MIN_CLIENT`` is too old.
    * Otherwise the newest API version both sides support is used. If they
      share none, the side with only older versions is the one too old.
    """
    supported = set(API_VERSIONS_SUPPORTED)
    wanted = set(client_versions or [API_VERSION])
    common = supported & wanted
    if client_build is not None and client_build < MIN_CLIENT:
        reason: str | None = "client_too_old"
    elif not common:
        reason = "server_too_old" if min(wanted) > max(supported) else "client_too_old"
    else:
        reason = None
    return {
        "compatible": reason is None,
        "reason": reason,
        "api_version": max(common) if reason is None else API_VERSION,
        "min_client": MIN_CLIENT,
        "api_versions_supported": sorted(supported),
    }


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/hello",
        vol.Optional("client_api_versions"): vol.All(
            [vol.All(int, vol.Range(min=1))], vol.Length(min=1, max=20)
        ),
        vol.Optional("client_build"): vol.All(int, vol.Range(min=0)),
    }
)
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_hello(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Optional handshake: the app says what it speaks; the server says if it fits.

    Clients that never call it (the panel, older apps) keep working.
    """
    return compatibility(msg.get("client_api_versions"), msg.get("client_build"))


def capabilities(hub: LaundryHub) -> list[str]:
    """Features the app may show (more arrive in later versions)."""
    caps = ["phone_tap", "changes", "if_rev", "untagged_garments", "wear_log"]
    caps.extend(["wear_tracking", "fit", "care_suggest"])  # v0.3.0, v0.3.7
    caps.extend(["care_fields", "wash_settings", "washer_link", "loads"])  # v0.3.8
    caps.extend(["washer_pause", "washer_fallback", "clean_to_put_away"])  # v0.3.9
    caps.append("assign_unowned")  # v0.3.10
    caps.extend(["calibrate_drying", "care_undo", "remote_start_admin"])  # v0.3.11
    caps.append("power_candidates")  # v0.3.12
    caps.extend(["dry_set_by_hand", "clean_counts"])  # v0.3.14
    caps.append("flow")  # v0.3.15
    caps.append("purchase_prefill")  # v0.3.16
    caps.append("if_rev_all")  # v0.3.17: every write accepts if_rev / if_revs
    # v0.3.18: closet suggestions + brand from store in the review; the
    # structured pickers (size, color, material, fit & shape, care symbols).
    caps.extend(["review_suggestions", "structured_review", "care_symbols"])
    # v0.3.19: add / rename / delete closets and wash bins (moving what's in
    # them first); untagged garments can be put away in a chosen closet.
    caps.extend(["manage_closets", "manage_bins"])
    # v0.3.20: a closet assigned to people is their default closet; any
    # garment (tagged or not) can be put on the standby pile by hand.
    caps.extend(["closet_people", "standby_manual"])
    # v0.3.21: an untagged garment's Clean (no closet given) goes to its
    # owner's closet when it has one.
    caps.append("clean_to_closet")
    # v0.3.29: the review's pickers on any garment's page (garment/structured,
    # and each garment's ``structured`` values to open them with).
    caps.append("garment_structured")
    # v0.3.30: data.units, the units Home Assistant shows weather in.
    caps.append("weather_units")
    # v0.3.31: what someone has on is ``flow: "wearing"``, not ``standby``.
    caps.append("flow_wearing")
    if hub.wardrobe.enabled:
        caps.append("tryon_assign")  # v0.3.9: "Whose was this?" on an unassigned card
    if hub.wardrobe.enabled:
        caps.extend(["suggestions", "donate_sell", "tryons", "smart_add"])  # v0.3.1+
        caps.append("outfit_card")  # v0.3.23: dashboard card + outfit displays
        caps.append("outfit_card_editor")  # v0.3.24: share set from the editor
        caps.append("wearing_today")  # v0.3.28: pick what you have on
    if app_access(hub) == ACCESS_HOUSEHOLD:
        caps.append("member_enroll")
    if hub.wardrobe.enabled:
        caps.append("url_import")
        if hub.wardrobe.ai_entity:
            caps.append("ai_describe")
        if hub.purchases.connected:
            caps.extend(["purchases", "purchase_groups", "purchase_assign"])
            caps.append("purchase_reread")  # v0.3.18
    return caps


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/changes", vol.Required("since_rev"): _rev}
)
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_changes(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Everything with rev > since_rev, plus tombstones (or reset)."""
    caller = caller_of(msg)
    since = int(msg["since_rev"])
    revs = hub.revs
    revs.sync()
    if revs.needs_reset(since):
        return {"reset": True, "rev": revs.rev}
    ids = revs.changed_ids(since)
    sign = _signer(hass, connection)
    garments: list[dict[str, Any]] = []
    hidden: list[dict[str, Any]] = []
    for gid in ids["garment"]:
        garment = hub.catalog.garments.get(gid)
        if garment is None:
            continue
        meta = revs.meta("garment", gid) or {"rev": 0}
        if not can_see_garment(caller, garment):
            # Not (or no longer) the member's: tell the app to drop it.
            hidden.append(
                {"id": gid, "kind": "garment", "rev": meta["rev"], "deleted": True}
            )
            continue
        if garment.lifecycle == "draft":
            continue  # v0.3.4: drafts appear once kept
        view = hub.garment_view(garment, synced=True)
        _sign_garment(view, sign)
        garments.append(view)
    zones = [hub.zone_view(hub.zones[z]) for z in ids["zone"] if z in hub.zones]
    unknown: list[dict[str, Any]] = []
    purchases: list[dict[str, Any]] = []
    if caller.is_admin:
        unknown = [
            revs.stamp("unknown_tag", uid, dict(hub.catalog.unknown_tags[uid]))
            for uid in ids["unknown_tag"]
            if uid in hub.catalog.unknown_tags
        ]
    else:
        mine = {str(t["uid"]) for t in member_unknown_tags(hub, caller)}
        unknown = [
            revs.stamp("unknown_tag", uid, _member_tag(hub.catalog.unknown_tags[uid]))
            for uid in ids["unknown_tag"]
            if uid in mine
        ]
    for cid in ids["purchase"]:
        card = hub.catalog.purchases.get(cid)
        if card is None:
            continue
        if can_see_card(caller, hub, card):
            purchases.append(_sign_card(hub.purchases.view(card), sign))
        else:
            # Not (or no longer) assigned to the member: tell the app to drop it.
            meta = revs.meta("purchase", cid) or {"rev": 0}
            hidden.append(
                {"id": cid, "kind": "purchase", "rev": meta["rev"], "deleted": True}
            )
    closets = [  # v0.3.19
        revs.stamp("closet", c["id"], hub.closets.view(c))
        for cid in ids["closet"]
        if (c := hub.closets.get(cid)) is not None
    ]
    tombstones = revs.tombstones_since(since)
    if not caller.is_admin:
        tombstones = [
            t
            for t in tombstones
            if t["kind"] in ("garment", "zone", "purchase", "closet")
        ]
    return {
        "reset": False,
        "rev": revs.rev,
        "garments": garments,
        "zones": zones,
        "closets": closets,
        "unknown_tags": unknown,
        "purchases": purchases,
        "deleted": sorted([*tombstones, *hidden], key=lambda t: t["rev"]),
    }


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/photo/url",
        vol.Required("garment_id"): _str,
        vol.Required("filename"): _str,
        vol.Optional("size", default="thumb"): vol.In(["thumb", "full"]),
    }
)
@websocket_api.async_response
@_with_hub(Policy.READ)
async def ws_photo_url(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """Sign one photo URL on demand (24 h)."""
    garment = hub.resolve_garment(msg["garment_id"])
    if not can_see_garment(caller_of(msg), garment):
        raise Forbidden("You can only see your own garments")
    if msg["filename"] not in garment.photos:
        raise hub_validation("unknown_photo", "That photo isn't on this garment")
    name = msg["filename"] if msg["size"] == "full" else thumb_name(msg["filename"])
    return {
        "url": _signer(hass, connection)(name),
        "expires_in": PHOTO_URL_TTL_HOURS * 3600,
    }


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/tap",
        vol.Required("uid"): _str,
        vol.Required("source"): "phone",
        vol.Optional("device_name"): vol.All(str, vol.Length(max=60)),
        vol.Optional("action"): _str,
        vol.Optional("if_rev"): _rev,
    }
)
@websocket_api.async_response
@_with_hub(Policy.TAP)
async def ws_tap(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: _Msg,
    hub: LaundryHub,
) -> Any:
    """A phone acting as a tap station."""
    result = await hub.async_phone_tap(
        msg["uid"],
        device_name=msg.get("device_name"),
        action=msg.get("action"),
        caller=caller_of(msg),
    )
    if result.get("garment") and result["garment"].get("photos") is not None:
        _sign_garment(result["garment"], _signer(hass, connection))
    return result


def hub_validation(
    key: str, message: str, **placeholders: Any
) -> ServiceValidationError:
    """Shortcut for a translatable validation error."""
    from .hub import validation_error  # noqa: PLC0415

    return validation_error(key, message, **placeholders)


ws_subscribe.laundry_policy = Policy.READ  # type: ignore[attr-defined]


@callback
def async_setup_websocket(hass: HomeAssistant) -> None:
    """Register websocket commands."""
    for handler in (
        ws_data,
        ws_subscribe,
        ws_create,
        ws_update,
        ws_delete,
        ws_set_location,
        ws_reassign,
        ws_zone_remove,
        ws_zone_create,  # v0.3.19
        ws_zone_update,
        ws_closet_create,
        ws_closet_rename,
        ws_closet_reorder,
        ws_closet_delete,
        ws_closet_assign,
        ws_zone_flash,
        ws_dismiss_unknown,
        ws_photo_upload,
        ws_photo_delete,
        ws_wardrobe,
        ws_describe_fields,
        ws_garment_structured,
        ws_reset_field,
        ws_describe,
        ws_set_field,
        ws_photo_remove,
        ws_photo_reorder,
        ws_import_url,
        ws_import_apply,
        ws_owner_update,
        ws_purchases_suggest,
        ws_hello,
        ws_manual_state,
        ws_wear,
        ws_wear_undo,
        ws_attach_tag,
        ws_attach_cancel,
        ws_remove_tag,
        ws_link_candidates,
        ws_purchases_set_quantity,
        ws_purchases_split,
        ws_purchases_merge,
        ws_purchases_assign,
        ws_purchases_cleanup_seen,
        ws_purchases_reclassify,
        ws_purchases_match,
        ws_purchases_dismiss,
        ws_purchases_check,
        ws_purchases_retry,
        ws_purchases_restore,
        ws_purchases_uniform,
        ws_api_info,
        ws_changes,
        ws_photo_url,
        ws_tap,
        ws_fit_answer,
        ws_fit_skip,
        ws_fit_retire_dismiss,
        ws_fit_pause,
        ws_owner_settings,
        ws_pile_action,
        ws_standby,
        ws_suggest_get,
        ws_suggest_respond,
        ws_wearing_set,
        ws_outfit_card,
        ws_outfit_card_respond,
        ws_outfit_displays,
        ws_outfit_displays_set,
        ws_still_want,
        ws_lifecycle,
        ws_listing,
        ws_stats,
        ws_tryon_list,
        ws_tryon_from_card,
        ws_garment_returned,
        ws_tryon_update,
        ws_tryon_delete,
        ws_tryon_add,
        ws_tryon_read_label,
        ws_import_preview,
        ws_import_screenshot,
        ws_from_photos,
        ws_import_save,
        ws_refresh_from_link,
        ws_drafts,
        ws_purchases_new_garment,
        ws_care_confirm,
        ws_care_bulk_confirm,
        ws_care_suggest,
        ws_care_undo_learned,
        ws_care_rules,
        ws_care_rule_delete,
        ws_zone_settings,
        ws_assign_unowned,
        ws_washer_calibrate,
        ws_washer_power_candidates,
        ws_washer_devices,
        ws_washer_detect,
        ws_washer_config,
        ws_load_plan,
        ws_load_start,
        ws_load_done,
        ws_load_cancel,
        ws_load_pause,
        ws_load_dry_set,
        ws_garment_list,
        ws_purchases_review_values,
        ws_purchases_reread,
    ):
        websocket_api.async_register_command(hass, handler)

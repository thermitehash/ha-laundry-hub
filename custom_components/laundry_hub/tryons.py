"""Try-ons and returns (v0.3.2).

A try-on records something tried: from a purchase card ("Tried — returning"),
from a garment ("Returned it"), or added in a store. Each record:

``{id, owner, at, source, card_id?, garment_id?, store, store_key, order_ref,
name, brand, size, price, currency, photo, product_url, outcome, reasons, note,
returned_at, refund, reminded_at}``

Outcomes: ``returning`` (going back), ``returned`` (sent back), ``refunded``
(money back, seen in an email), ``kept`` and ``not_bought`` (tried in a store,
left there). Reasons: see ``REASONS``.

Return and refund emails are only ever *matched*: by store and order number to a
try-on, a card or a garment from that order. They never create cards. A return
without a reason asks for one by notification.

Try-ons feed sizes: per brand, which sizes were too small or too big ("size
notes"), a "Tried before" badge on cards and garments, and a starting fit
score for an unrated garment of that brand and size.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
import re
from typing import TYPE_CHECKING, Any

from homeassistant.util import dt as dt_util
from homeassistant.util.ulid import ulid_now
import probatio

from .const import PANEL_URL

if TYPE_CHECKING:
    from .hub import LaundryHub
    from .models import Garment

_LOGGER = logging.getLogger(__name__)

OUTCOMES = ("returning", "returned", "refunded", "kept", "not_bought")
OPEN_OUTCOMES = ("returning", "returned")  # money not back yet
REASONS = (
    "too_small", "too_big", "too_short", "too_long", "fit", "quality",
    "colour", "not_as_pictured", "changed_mind", "other",
)  # fmt: skip
REASON_LABELS = {
    "too_small": "Too small", "too_big": "Too big", "too_short": "Too short",
    "too_long": "Too long", "fit": "Didn't fit right", "quality": "Quality",
    "colour": "Colour", "not_as_pictured": "Not as pictured",
    "changed_mind": "Changed my mind", "other": "Other",
}  # fmt: skip
REMIND_AFTER = timedelta(days=14)
ACTION_PREFIX = "LH_RET"
# Return/refund email subjects (whole words).
RETURN_WORDS = re.compile(
    r"(?<![\w])(return|returned|returns|refund|refunded|refunds|"
    r"return label|return request|exchange)(?![\w])",
    re.I,
)
REFUND_WORDS = re.compile(r"(?<![\w])(refund|refunded|refunds|credited)(?![\w])", re.I)
_ORDER_NO = re.compile(
    r"(?:order|#)\s*(?:no\.?|number|#)?\s*:?\s*([A-Z0-9-]{4,})", re.I
)
_WORD = re.compile(r"[a-z0-9]+")


def _norm(text: Any) -> str:
    return " ".join(_WORD.findall(str(text or "").lower()))


def email_is_return(subject: str | None) -> str | None:
    """``refund``, ``return`` or None from an email subject."""
    if REFUND_WORDS.search(subject or ""):
        return "refund"
    if RETURN_WORDS.search(subject or ""):
        return "return"
    return None


def order_number(text: str | None) -> str | None:
    """An order number in a subject line ("Your return for order #A1234")."""
    match = _ORDER_NO.search(text or "")
    return match.group(1) if match else None


def size_label(size: Any) -> str | None:
    """A size as text, from a card (text) or a garment (``{label, …}``)."""
    if isinstance(size, dict):
        size = size.get("label")
    text = str(size or "").strip()
    return text or None


class TryOns:
    """Try-on records and return handling."""

    def __init__(self, hub: LaundryHub) -> None:
        """Initialize."""
        self.hub = hub

    @property
    def records(self) -> dict[str, dict[str, Any]]:
        """All try-ons by id."""
        return self.hub.catalog.tryons

    # --- create --------------------------------------------------------------------

    def _new(self, **fields: Any) -> dict[str, Any]:
        record: dict[str, Any] = {
            "id": ulid_now(),
            "at": dt_util.utcnow().isoformat(),
            "owner": None, "source": "in_store", "card_id": None, "garment_id": None,
            "store": None, "store_key": None, "order_ref": None, "name": None,
            "brand": None, "size": None, "price": None, "currency": None,
            "photo": None, "product_url": None, "outcome": "returning",
            "reasons": [], "note": None, "returned_at": None, "refund": None,
            "reminded_at": None,
        }  # fmt: skip
        record.update({k: v for k, v in fields.items() if k in record})
        record["reasons"] = [r for r in record["reasons"] or [] if r in REASONS]
        if record["outcome"] in ("returned", "refunded") and not record["returned_at"]:
            record["returned_at"] = record["at"]
        self.records[record["id"]] = record
        self.hub.catalog.schedule_save()
        self.hub.notify_changed()
        return record

    def from_card(
        self,
        card: dict[str, Any],
        *,
        outcome: str = "returning",
        reasons: list[str] | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        """Make a "Tried — returning" try-on from a purchase card (archived)."""
        existing = self.for_card(card)
        if existing is not None:
            return existing
        photos = card.get("photos") or []
        record = self._new(
            owner=card.get("owner"),
            source="card",
            card_id=card.get("id"),
            store=card.get("store"),
            store_key=card.get("store_key"),
            order_ref=card.get("order_ref"),
            name=card.get("name"),
            brand=card.get("brand"),
            size=size_label(card.get("size")),
            price=card.get("unit_price"),
            currency=card.get("currency"),
            photo=photos[0] if photos else None,
            product_url=card.get("product_url"),
            outcome=outcome,
            reasons=reasons,
            note=note,
        )
        card["tryon_id"] = record["id"]
        if card.get("status") == "new":
            self.hub.purchases.set_status(card, "archived")
        return record

    def from_garment(
        self,
        garment: Garment,
        *,
        outcome: str = "returned",
        reasons: list[str] | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        """Make a "Returned it" try-on from a garment; the garment leaves."""
        existing = self.for_garment(garment)
        purchase = garment.purchase or {}
        if existing is not None:
            self.update(existing["id"], outcome=outcome, reasons=reasons, note=note)
            record = existing
        else:
            record = self._new(
                owner=garment.owner,
                source="garment",
                garment_id=garment.id,
                store=purchase.get("store"),
                store_key=self._card_store_key(garment),
                order_ref=purchase.get("order_ref"),
                name=garment.name,
                brand=garment.brand,
                size=size_label(garment.size),
                price=purchase.get("price"),
                currency=purchase.get("currency"),
                photo=garment.photos[0] if garment.photos else None,
                product_url=purchase.get("product_url"),
                outcome=outcome,
                reasons=reasons,
                note=note,
            )
        self.hub.set_lifecycle(garment, "returned")
        return record

    def _card_store_key(self, garment: Garment) -> str | None:
        for card in self.hub.purchases.cards.values():
            if any(
                m.get("garment_id") == garment.id for m in card.get("matches") or []
            ):
                return card.get("store_key")
            if card.get("garment_id") == garment.id:
                return card.get("store_key")
        return None

    def in_store(self, owner: str | None, **fields: Any) -> dict[str, Any]:
        """Tried in a store: left there (``not_bought``) or bought (``kept``)."""
        fields.setdefault("outcome", "not_bought")
        return self._new(owner=owner, source="in_store", **fields)

    # --- find ----------------------------------------------------------------------

    def for_card(self, card: dict[str, Any]) -> dict[str, Any] | None:
        """The try-on made from this card."""
        rec = self.records.get(str(card.get("tryon_id") or ""))
        if rec is not None:
            return rec
        return next(
            (r for r in self.records.values() if r.get("card_id") == card.get("id")),
            None,
        )

    def for_garment(self, garment: Garment) -> dict[str, Any] | None:
        """The try-on for this garment."""
        return next(
            (r for r in self.records.values() if r.get("garment_id") == garment.id),
            None,
        )

    def tried_before(
        self,
        owner: str | None,
        *,
        brand: Any = None,
        name: Any = None,
        product_url: Any = None,
        exclude: str | None = None,
    ) -> dict[str, Any] | None:
        """The latest earlier try-on of the same thing (badge), or None."""
        found = []
        for rec in self.records.values():
            if rec["id"] == exclude or rec.get("outcome") == "kept":
                continue
            if owner and rec.get("owner") and rec.get("owner") != owner:
                continue
            same_url = product_url and rec.get("product_url") == product_url
            same_item = (
                _norm(name)
                and _norm(rec.get("name")) == _norm(name)
                and _norm(rec.get("brand")) == _norm(brand)
            )
            if same_url or same_item:
                found.append(rec)
        if not found:
            return None
        rec = max(found, key=lambda r: str(r.get("at")))
        return {
            "tryon_id": rec["id"],
            "at": rec.get("at"),
            "size": rec.get("size"),
            "outcome": rec.get("outcome"),
            "reasons": list(rec.get("reasons") or []),
        }

    # --- update --------------------------------------------------------------------

    def update(
        self,
        tryon_id: str,
        *,
        outcome: str | None = None,
        reasons: list[str] | None = None,
        note: str | None = None,
        size: str | None = None,
    ) -> dict[str, Any]:
        """Change a try-on's outcome, reasons, note or size."""
        rec = self.get(tryon_id)
        if outcome is not None and outcome in OUTCOMES:
            if outcome in ("returned", "refunded") and not rec.get("returned_at"):
                rec["returned_at"] = dt_util.utcnow().isoformat()
            rec["outcome"] = outcome
        if reasons is not None:
            rec["reasons"] = [r for r in reasons if r in REASONS]
        if note is not None:
            rec["note"] = note.strip()[:300] or None
        if size is not None:
            rec["size"] = size.strip()[:30] or None
        self.hub.catalog.schedule_save()
        self.hub.notify_changed()
        return rec

    def get(self, tryon_id: str) -> dict[str, Any]:
        """A try-on, or a translated error."""
        rec = self.records.get(tryon_id)
        if rec is None:
            from .hub import validation_error  # noqa: PLC0415

            raise validation_error("unknown_tryon", "That try-on no longer exists")
        return rec

    def delete(self, tryon_id: str) -> None:
        """Remove a try-on record."""
        self.get(tryon_id)
        del self.records[tryon_id]
        self.hub.catalog.schedule_save()
        self.hub.notify_changed()

    # --- return and refund emails --------------------------------------------------

    async def async_return_email(
        self,
        *,
        store_key: str,
        subject: str,
        order_ref: str | None,
        amount: float | None = None,
        currency: str | None = None,
        item_names: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Match a return/refund email to try-ons (never creates cards).

        Matching is by store and order number. With several items in that
        order, item names narrow it down when the email lists them.
        """
        from . import grouping  # noqa: PLC0415

        kind = email_is_return(subject)
        ref = order_ref or order_number(subject)
        if kind is None or not ref:
            return []
        names = {_norm(n) for n in item_names or [] if _norm(n)}

        def same_order(value: Any) -> bool:
            return bool(value) and grouping.refs_equal(value, ref)

        records = [
            r
            for r in self.records.values()
            if r.get("store_key") == store_key and same_order(r.get("order_ref"))
        ]
        cards = [
            c
            for c in self.hub.purchases.cards.values()
            if c.get("store_key") == store_key
            and any(same_order(h.get("order_ref")) for h in c.get("history") or [c])
        ]
        # Cards of that order without a try-on yet: the return makes one.
        for card in cards:
            if self.for_card(card) is not None:
                continue
            if names and _norm(card.get("name")) not in names:
                continue
            garment = self._card_garment(card)
            if garment is not None:
                records.append(self.from_garment(garment, outcome="returned"))
            elif card.get("status") in ("new", "archived", "dismissed"):
                records.append(self.from_card(card, outcome="returned"))
        if names:
            narrowed = [r for r in records if _norm(r.get("name")) in names]
            records = narrowed or records
        changed = []
        now = dt_util.utcnow().isoformat()
        share = amount / len(records) if amount and records else None
        for rec in {r["id"]: r for r in records}.values():
            if kind == "refund":
                rec["outcome"] = "refunded"
                rec["refund"] = {
                    "amount": round(share, 2) if share else rec.get("price"),
                    "currency": currency or rec.get("currency"),
                    "at": now,
                }
            elif rec.get("outcome") in ("returning", "kept", None):
                rec["outcome"] = "returned"
            rec["returned_at"] = rec.get("returned_at") or now
            changed.append(rec)
            if not rec.get("reasons"):
                await self.async_ask_reason(rec)
        if changed:
            self.hub.catalog.schedule_save()
            self.hub.notify_changed()
        return changed

    def _card_garment(self, card: dict[str, Any]) -> Garment | None:
        gid = card.get("garment_id") or next(
            (m.get("garment_id") for m in card.get("matches") or []), None
        )
        return self.hub.catalog.garments.get(str(gid)) if gid else None

    def _notify_target(self, owner: str | None) -> str | None:
        if owner:
            target = self.hub.catalog.owner_settings(owner).get("notify")
            if target:
                return str(target)
        from .const import CONF_NOTIFY_TARGET  # noqa: PLC0415

        target = self.hub.options.get(CONF_NOTIFY_TARGET)
        return str(target) if target else None

    async def async_ask_reason(self, rec: dict[str, Any]) -> None:
        """Ask why it went back (top 3 reasons as buttons; the rest in the panel)."""
        target = self._notify_target(rec.get("owner"))
        if not target:
            return
        actions = [
            {
                "action": f"{ACTION_PREFIX}|{rec['id']}|{reason}",
                "title": REASON_LABELS[reason],
            }
            for reason in ("too_small", "too_big", "changed_mind")
        ]
        await self.hub.async_notify(
            target,
            "Laundry Hub",
            f"Why did the {rec.get('name') or 'item'} go back?",
            actions=actions,
            url=f"/{PANEL_URL}?tab=closet&view=tryons",
        )

    def handle_action(self, action: str) -> bool:
        """A reason button: ``LH_RET|<try-on id>|<reason>``."""
        parts = action.split("|")
        if len(parts) != 3 or parts[0] != ACTION_PREFIX:
            return False
        rec = self.records.get(parts[1])
        if rec is not None and parts[2] in REASONS:
            self.update(rec["id"], reasons=sorted({*rec.get("reasons", []), parts[2]}))
        return True

    # --- the 14-day reminder -------------------------------------------------------

    async def async_reminders(self, now: datetime) -> int:
        """Still "returning" 14 days on: one reminder each."""
        sent = 0
        for rec in list(self.records.values()):
            if rec.get("outcome") != "returning" or rec.get("reminded_at"):
                continue
            started = dt_util.parse_datetime(str(rec.get("at") or ""))
            if started is None or now - started < REMIND_AFTER:
                continue
            rec["reminded_at"] = now.isoformat()
            self.hub.catalog.schedule_save()
            target = self._notify_target(rec.get("owner"))
            if target:
                await self.hub.async_notify(
                    target,
                    "Laundry Hub",
                    f"Still returning the {rec.get('name') or 'item'}"
                    f"{' to ' + rec['store'] if rec.get('store') else ''}? "
                    "Return windows are often 30 days.",
                    url=f"/{PANEL_URL}?tab=closet&view=tryons",
                )
                sent += 1
        if sent:
            self.hub.notify_changed()
        return sent

    # --- sizes ---------------------------------------------------------------------

    def size_notes(self, owner: str | None) -> dict[str, list[dict[str, Any]]]:
        """Per brand: sizes tried and how they went (newest first)."""
        notes: dict[str, list[dict[str, Any]]] = {}
        for rec in sorted(
            self.records.values(), key=lambda r: str(r.get("at")), reverse=True
        ):
            if owner and rec.get("owner") != owner:
                continue
            if not rec.get("brand") or not rec.get("size"):
                continue
            notes.setdefault(str(rec["brand"]), []).append(
                {
                    "size": rec["size"],
                    "outcome": rec.get("outcome"),
                    "reasons": list(rec.get("reasons") or []),
                    "name": rec.get("name"),
                }
            )
        return notes

    def tightness_prior(self, garment: Garment) -> float | None:
        """A starting tightness (-2..2) from try-ons of this brand and size."""
        brand, size = _norm(garment.brand), _norm(size_label(garment.size))
        if not brand or not size:
            return None
        votes = []
        for rec in self.records.values():
            if rec.get("owner") and garment.owner and rec["owner"] != garment.owner:
                continue
            if _norm(rec.get("brand")) != brand or _norm(rec.get("size")) != size:
                continue
            reasons = rec.get("reasons") or []
            if "too_small" in reasons:
                votes.append(-1.5)
            elif "too_big" in reasons:
                votes.append(1.5)
            elif rec.get("outcome") == "kept":
                votes.append(0.0)
        return round(sum(votes) / len(votes), 2) if votes else None

    # --- views ---------------------------------------------------------------------

    def view(self, rec: dict[str, Any]) -> dict[str, Any]:
        """A try-on for the panel and the app."""
        return {
            **rec,
            "reason_labels": [REASON_LABELS[r] for r in rec.get("reasons", [])],
        }

    def summary(self, owner: str | None) -> dict[str, Any]:
        """The Tried & returned list with totals."""
        mine = [
            r for r in self.records.values() if owner is None or r.get("owner") == owner
        ]
        listed = sorted(
            (
                r
                for r in mine
                if r.get("outcome") in ("returning", "returned", "refunded")
            ),
            key=lambda r: str(r.get("at")),
            reverse=True,
        )

        def total(records: list[dict[str, Any]], key: str) -> float:
            out = 0.0
            for r in records:
                value = (
                    (r.get("refund") or {}).get("amount")
                    if key == "refund"
                    else r.get("price")
                )
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    out += float(value)
            return round(out, 2)

        waiting = [r for r in listed if r.get("outcome") in OPEN_OUTCOMES]
        refunded = [r for r in listed if r.get("outcome") == "refunded"]
        now = dt_util.utcnow()
        return {
            "items": [self.view(r) for r in listed],
            "tried_in_store": [
                self.view(r) for r in mine if r.get("outcome") == "not_bought"
            ][:50],
            "count": len(listed),
            "waiting_refund": total(waiting, "price"),
            "refunded": total(refunded, "refund"),
            "overdue": sum(
                1
                for r in listed
                if r.get("outcome") == "returning"
                and (t := dt_util.parse_datetime(str(r.get("at") or "")))
                and now - t >= REMIND_AFTER
            ),
            "size_notes": self.size_notes(owner),
        }

    # --- the label read ------------------------------------------------------------

    @staticmethod
    def label_structure() -> probatio.Schema:
        """What a clothing label or price tag says."""
        from homeassistant.helpers import selector  # noqa: PLC0415

        text = selector.TextSelector()
        number = selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0, max=10000, mode=selector.NumberSelectorMode.BOX
            )
        )
        return probatio.Schema(
            {
                probatio.Required("brand", description="Brand, or empty"): text,
                probatio.Required("name", description="Product name, or empty"): text,
                probatio.Required(
                    "size", description="Size as printed, or empty"
                ): text,
                probatio.Required("price", description="Price, 0 if none"): number,
                probatio.Required(
                    "material", description="Fibre content, or empty"
                ): text,
                probatio.Required(
                    "care", description="Care symbols as words, or empty"
                ): text,
            },
            extra=probatio.REMOVE_EXTRA,
        )

    async def async_read_label(self, raw: bytes) -> dict[str, Any]:
        """Read a label/price-tag photo with AI. The photo is deleted afterwards."""
        entity = self.hub.wardrobe.ai_entity
        if not entity:
            from .hub import validation_error  # noqa: PLC0415

            raise validation_error(
                "ai_not_configured", "Choose an AI Task entity to read labels"
            )
        from .describe import _generate_data  # noqa: PLC0415

        async with self.hub.scans.temporary(raw) as attachment:
            result = await _generate_data(
                self.hub.hass,
                task_name="Laundry Hub label",
                entity_id=entity,
                instructions=(
                    "Read the clothing label or price tag in the photo. Copy what is "
                    "printed; leave a field empty (or price 0) if it isn't shown. "
                    "Don't guess."
                ),
                structure=self.label_structure(),
                attachments=[attachment],
            )
        data = result.data if isinstance(result.data, dict) else {}

        def text(key: str, limit: int) -> str | None:
            value = str(data.get(key) or "").strip()[:limit]
            return value or None

        price = data.get("price")
        return {
            "brand": text("brand", 60),
            "name": text("name", 120),
            "size": text("size", 30),
            "price": float(price)
            if isinstance(price, (int, float))
            and not isinstance(price, bool)
            and price > 0
            else None,
            "material": text("material", 120),
            "care": text("care", 200),
        }

"""Care suggestions: wash bin and dry type without hunting for the garment.

Adding from a purchase card (or a link, photos, a store) never waits for a
wash bin and dry type. A suggestion is made from what's already known
(colour, material and care text from the email or product page, brand, type)
and mapped to this household's own bins and dry types:

1. a learned **care rule** ("red cotton t-shirts → Reds · Hang dry"), made
   whenever someone changes a suggestion (household-wide, deletable);
2. the **AI**, given only the garment's facts and the bin / dry-type names
   (never photos of people, fit, weight or measurements);
3. a **local** guess from colour words, delicate materials and care text.

A garment saved with a suggestion that wasn't accepted (or was low
confidence) has ``care_status = "to_confirm"``. It is confirmed the first
time it reaches the laundry ("Darks · Hang dry — right?"), when it's opened,
or in bulk. Nothing ever blocks or auto-washes on an unconfirmed suggestion.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from homeassistant.helpers import selector
from homeassistant.util import dt as dt_util
from homeassistant.util.ulid import ulid_now
import probatio

from .const import PANEL_URL, SUBENTRY_DRY_TYPE, SUBENTRY_WASH_BIN

if TYPE_CHECKING:
    from .hub import LaundryHub
    from .models import Garment, Zone

_LOGGER = logging.getLogger(__name__)

CONFIRMED = "confirmed"
TO_CONFIRM = "to_confirm"
HIGH = 0.75  # at or above: "Accept" confirms; below: still to confirm
ACTION_PREFIX = "LH_CARE"
MAX_RULES = 200
FIELDS = ("wash_bin", "dry_type")  # v0.3.8: confirmed independently

# Colour words → laundry families, and the words bins/dry types are named with.
_FAMILY = {
    "black": "dark", "navy": "dark", "grey": "dark", "charcoal": "dark",
    "brown": "dark", "olive": "dark", "green": "dark", "purple": "dark",
    "red": "red", "pink": "red", "burgundy": "red", "maroon": "red", "orange": "red",
    "white": "white", "cream": "white", "ivory": "white", "silver": "white",
    "beige": "light", "tan": "light", "light blue": "light", "yellow": "light",
    "gold": "light", "blue": "colour", "multicolour": "colour",
}  # fmt: skip
_BIN_WORDS = {
    "dark": ("dark", "black"),
    "red": ("red",),
    "white": ("white", "light"),
    "light": ("light", "white"),
    "colour": ("color", "colour", "bright"),
    "delicate": ("delicate", "hand", "gentle", "wool", "lingerie"),
}
_DELICATE_MATERIALS = {"silk", "wool", "cashmere", "satin", "chiffon", "velvet", "lace"}
_HANG_WORDS = ("hang", "line", "air", "rack")
_FLAT_WORDS = ("flat",)
_TUMBLE_WORDS = ("tumble", "dryer", "machine")


def _words(text: Any) -> str:
    return " ".join(str(text or "").lower().split())


class CareAdvisor:
    """Suggest, confirm and learn wash bins and dry types."""

    def __init__(self, hub: LaundryHub) -> None:
        """Initialize."""
        self.hub = hub

    # --- facts ---------------------------------------------------------------------

    @staticmethod
    def facts(garment: Garment, extra: dict[str, Any] | None = None) -> dict[str, Any]:
        """What's known about the garment that matters for washing."""
        desc = garment.description or {}
        colors = [
            str(c.get("name")) for c in desc.get("colors") or [] if isinstance(c, dict)
        ]
        extra = extra or {}
        if not colors and extra.get("color"):
            colors = [_words(extra["color"])]
        material = list(desc.get("material") or [])
        return {
            "name": garment.name,
            "brand": garment.brand,
            "colors": colors,
            "material": material,
            "care": garment.care or extra.get("care"),
            "type": desc.get("type"),
            "kind": desc.get("subtype") or desc.get("type"),
        }

    # --- rules ---------------------------------------------------------------------

    @property
    def rules(self) -> list[dict[str, Any]]:
        """Learned care rules (household-wide)."""
        return self.hub.catalog.care_rules

    @staticmethod
    def rule_key(facts: dict[str, Any]) -> dict[str, str | None]:
        """The combination a rule is about: first colour, first material, kind."""
        return {
            "color": (facts.get("colors") or [None])[0],
            "material": (facts.get("material") or [None])[0],
            "kind": facts.get("kind"),
        }

    def _match_rule(self, facts: dict[str, Any]) -> dict[str, Any] | None:
        key = self.rule_key(facts)
        if not key["color"] and not key["kind"]:
            return None
        best: tuple[int, dict[str, Any]] | None = None
        for rule in self.rules:
            rk = rule.get("key") or {}
            score = 0
            ok = True
            for field, weight in (("color", 4), ("kind", 2), ("material", 1)):
                if rk.get(field) is None:
                    continue
                if rk.get(field) != key[field]:
                    ok = False
                    break
                score += weight
            if ok and score and (best is None or score > best[0]):
                best = (score, rule)
        return best[1] if best else None

    def rule_text(self, rule: dict[str, Any]) -> str:
        """Describe a rule, e.g. "red cotton t-shirt → Reds · Hang dry"."""
        key = rule.get("key") or {}
        left = " ".join(
            str(key[k]) for k in ("color", "material", "kind") if key.get(k)
        )
        label = self._label(rule.get("wash_bin"), rule.get("dry_type"))
        return f"{left or 'anything'} → {label}"

    def learn(
        self, garment: Garment, wash_bin: str | None, dry_type: str | None
    ) -> dict[str, Any]:
        """Remember a correction for this colour / material / kind.

        v0.3.8: a rule may cover only the wash bin or only the dry type
        (``None`` for the other); updating keeps what it already had.
        """
        key = self.rule_key(self.facts(garment))
        now = dt_util.utcnow().isoformat()
        for rule in self.rules:
            if rule.get("key") == key:
                if wash_bin:
                    rule["wash_bin"] = wash_bin
                if dry_type:
                    rule["dry_type"] = dry_type
                rule["updated"] = now
                rule["uses"] = int(rule.get("uses") or 0) + 1
                self.hub.catalog.schedule_save()
                return rule
        rule = {
            "id": ulid_now(),
            "key": key,
            "wash_bin": wash_bin,
            "dry_type": dry_type,
            "created": now,
            "updated": now,
            "uses": 1,
            "example": garment.name,
        }
        self.hub.catalog.care_rules = [*self.rules, rule][-MAX_RULES:]
        self.hub.catalog.schedule_save()
        return rule

    def delete_rule(self, rule_id: str) -> None:
        """Forget a care rule."""
        before = len(self.rules)
        self.hub.catalog.care_rules = [r for r in self.rules if r.get("id") != rule_id]
        if len(self.rules) == before:
            from .hub import validation_error  # noqa: PLC0415

            raise validation_error("unknown_rule", "That care rule no longer exists")
        self.hub.catalog.schedule_save()
        self.hub.notify_changed()

    def rules_view(self) -> list[dict[str, Any]]:
        """Rules for Settings → Care rules (zones that still exist only)."""
        out = []
        for rule in self.rules:
            if (
                self._zone(rule.get("wash_bin"), SUBENTRY_WASH_BIN) is None
                and self._zone(rule.get("dry_type"), SUBENTRY_DRY_TYPE) is None
            ):
                continue
            out.append({**rule, "text": self.rule_text(rule)})
        return out

    # --- suggesting ----------------------------------------------------------------

    def _zones(self, kind: str) -> list[Zone]:
        return list(self.hub.zones_of(kind))

    def remap_zone(self, old: str, new: str) -> None:
        """v0.3.19: a deleted wash bin / dry type: rules and suggestions follow."""
        for rule in self.hub.catalog.care_rules:
            for field in FIELDS:
                if rule.get(field) == old:
                    rule[field] = new
        for garment in self.hub.catalog.garments.values():
            suggestion = garment.care_suggestion
            if not suggestion:
                continue
            for key in (*FIELDS, "undo_bin"):
                if suggestion.get(key) == old:
                    suggestion[key] = new
        self.hub.catalog.schedule_save()

    def _zone(self, zone_id: Any, kind: str) -> Zone | None:
        return next((z for z in self._zones(kind) if z.id == zone_id), None)

    def _label(self, wash_bin: Any, dry_type: Any) -> str:
        b = self._zone(wash_bin, SUBENTRY_WASH_BIN)
        d = self._zone(dry_type, SUBENTRY_DRY_TYPE)
        return " · ".join(z.name for z in (b, d) if z is not None)

    def local(self, facts: dict[str, Any]) -> dict[str, Any]:
        """A guess from colour words, delicate materials and care text."""
        bins = self._zones(SUBENTRY_WASH_BIN)
        dries = self._zones(SUBENTRY_DRY_TYPE)
        care = _words(facts.get("care"))
        materials = {str(m) for m in facts.get("material") or []}
        families = [_FAMILY.get(c, "colour") for c in facts.get("colors") or []]
        reasons: list[str] = []
        wanted: list[str] = []
        if materials & _DELICATE_MATERIALS or "hand wash" in care or "delicate" in care:
            wanted.append("delicate")
            reasons.append("delicate fabric or care")
        if families:
            wanted.append(families[0])
            first = str(facts["colors"][0]).replace("grey", "gray")
            first = first.replace("multicolour", "multicolor")
            reasons.append(f"{first} color")

        def find(zones: list[Zone], words: tuple[str, ...]) -> Zone | None:
            return next(
                (z for z in zones if any(w in z.name.lower() for w in words)), None
            )

        wash = None
        for family in wanted:
            wash = find(bins, _BIN_WORDS[family])
            if wash is not None:
                break
        if care and any(
            w in care
            for w in ("line dry", "hang", "lay flat", "do not tumble", "air dry")
        ):
            dry = find(dries, _FLAT_WORDS) if "flat" in care else None
            dry = dry or find(dries, _HANG_WORDS)
            reasons.append("care label")
        elif materials & _DELICATE_MATERIALS:
            dry = find(
                dries, _FLAT_WORDS if materials & {"wool", "cashmere"} else _HANG_WORDS
            )
            dry = dry or find(dries, _HANG_WORDS)
        elif "tumble" in care:
            dry = find(dries, _TUMBLE_WORDS)
            reasons.append("care label")
        else:
            dry = None
        confidence = 0.3
        if wash is not None:
            confidence = 0.6 if dry is not None or care else 0.5
        return {
            "wash_bin": (wash or bins[0]).id if bins else None,
            "dry_type": (dry or dries[0]).id if dries else None,
            "confidence": confidence,
            "source": "local" if wash is not None or dry is not None else "default",
            "reasons": reasons,
        }

    def suggest(self, facts: dict[str, Any]) -> dict[str, Any]:
        """Rule first, then the local guess (no AI: instant)."""
        rule = self._match_rule(facts)
        wash = rule and self._zone(rule.get("wash_bin"), SUBENTRY_WASH_BIN)
        dry = rule and self._zone(rule.get("dry_type"), SUBENTRY_DRY_TYPE)
        if rule and (wash or dry):
            guess = self.local(facts) if not (wash and dry) else {}
            return {
                "wash_bin": wash.id if wash else guess.get("wash_bin"),
                "dry_type": dry.id if dry else guess.get("dry_type"),
                "confidence": 0.95,
                "source": "rule",
                "reasons": [self.rule_text(rule)],
                "rule_id": rule["id"],
            }
        return self.local(facts)

    @staticmethod
    def structure(bins: list[str], dries: list[str]) -> probatio.Schema:
        """Pick one of the household's bins and dry types."""
        return probatio.Schema(
            {
                probatio.Required("wash_bin", description="One of the wash bins"): (
                    selector.SelectSelector(selector.SelectSelectorConfig(options=bins))
                ),
                probatio.Required("dry_type", description="One of the dry types"): (
                    selector.SelectSelector(
                        selector.SelectSelectorConfig(options=dries)
                    )
                ),
                probatio.Required(
                    "confidence", description="0 to 1"
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0, max=1, step=0.05, mode=selector.NumberSelectorMode.BOX
                    )
                ),
            },
            extra=probatio.REMOVE_EXTRA,
        )

    async def async_suggest(self, facts: dict[str, Any]) -> dict[str, Any]:
        """Rule, then AI (facts and bin names only), then the local guess."""
        quick = self.suggest(facts)
        if quick["source"] == "rule" or not self.hub.wardrobe.ai_entity:
            return quick
        bins = self._zones(SUBENTRY_WASH_BIN)
        dries = self._zones(SUBENTRY_DRY_TYPE)
        if not bins or not dries:
            return quick
        lines = [
            "Choose the wash bin and the dry type for this garment from the "
            "household's own lists, using its colour, fabric and care instructions.",
            f"Wash bins: {', '.join(z.name for z in bins)}.",
            f"Dry types: {', '.join(z.name for z in dries)}.",
            f"Garment: {facts.get('name') or 'unknown'}"
            f"{' by ' + str(facts['brand']) if facts.get('brand') else ''}.",
            f"Type: {facts.get('kind') or 'unknown'}. Colours: "
            f"{', '.join(facts.get('colors') or []) or 'unknown'}. Material: "
            f"{', '.join(facts.get('material') or []) or 'unknown'}.",
            f"Care text: {facts.get('care') or 'none'}.",
            "Say how sure you are (0 to 1).",
        ]
        from .describe import _generate_data  # noqa: PLC0415

        try:
            result = await _generate_data(
                self.hub.hass,
                task_name="Laundry Hub care",
                entity_id=self.hub.wardrobe.ai_entity,
                instructions="\n".join(lines),
                structure=self.structure(
                    [z.name for z in bins], [z.name for z in dries]
                ),
            )
        except Exception as err:
            _LOGGER.debug("AI care suggestion unavailable: %s", err)
            return quick
        data = result.data if isinstance(result.data, dict) else {}
        wash = next((z for z in bins if z.name == data.get("wash_bin")), None)
        dry = next((z for z in dries if z.name == data.get("dry_type")), None)
        if wash is None or dry is None:
            return quick
        try:
            confidence = max(0.0, min(1.0, float(data.get("confidence") or 0.5)))
        except (TypeError, ValueError):
            confidence = 0.5
        return {
            "wash_bin": wash.id,
            "dry_type": dry.id,
            "confidence": round(confidence, 2),
            "source": "ai",
            "reasons": quick.get("reasons") or [],
        }

    # --- applying and confirming ---------------------------------------------------

    def apply(
        self, garment: Garment, suggestion: dict[str, Any], *, accept: bool
    ) -> None:
        """Put the suggestion on the garment; confirmed only if accepted and sure."""
        sure = float(suggestion.get("confidence") or 0) >= HIGH
        if suggestion.get("wash_bin"):
            garment.wash_bin = suggestion["wash_bin"]
        if suggestion.get("dry_type"):
            garment.dry_type = suggestion["dry_type"]
        garment.care_suggestion = {
            "wash_bin": suggestion.get("wash_bin"),
            "dry_type": suggestion.get("dry_type"),
            "confidence": suggestion.get("confidence"),
            "source": suggestion.get("source"),
            "reasons": list(suggestion.get("reasons") or []),
            "label": self._label(
                suggestion.get("wash_bin"), suggestion.get("dry_type")
            ),
            "confirmed": dict.fromkeys(FIELDS, accept and sure),
        }
        garment.care_status = CONFIRMED if accept and sure else TO_CONFIRM
        self.hub.catalog.schedule_save()

    def confirm(
        self,
        garment: Garment,
        *,
        wash_bin: str | None = None,
        dry_type: str | None = None,
        learn: bool = True,
        fields: tuple[str, ...] | list[str] | None = None,
    ) -> dict[str, Any] | None:
        """Confirm (as suggested, or with changes). Changes teach a rule.

        v0.3.8: ``fields`` confirms only the wash bin or only the dry type;
        the garment is ``confirmed`` once both are.
        """
        chosen = tuple(f for f in (fields or FIELDS) if f in FIELDS)
        before = {"wash_bin": garment.wash_bin, "dry_type": garment.dry_type}
        if wash_bin and "wash_bin" in chosen:
            garment.wash_bin = self.hub.resolve_zone(wash_bin, SUBENTRY_WASH_BIN).id
        if dry_type and "dry_type" in chosen:
            garment.dry_type = self.hub.resolve_zone(dry_type, SUBENTRY_DRY_TYPE).id
        rule = None
        suggested = garment.care_suggestion or {}
        changed = {
            f: getattr(garment, f) != (suggested.get(f) or before[f]) for f in chosen
        }
        if learn and any(changed.values()):
            rule = self.learn(
                garment,
                garment.wash_bin if changed.get("wash_bin") else None,
                garment.dry_type if changed.get("dry_type") else None,
            )
        done = self.confirmed_fields(garment)
        done.update(dict.fromkeys(chosen, True))
        if garment.care_suggestion is not None:
            garment.care_suggestion = {**garment.care_suggestion, "confirmed": done}
        garment.care_status = CONFIRMED if all(done.values()) else TO_CONFIRM
        self.hub.catalog.schedule_save()
        self.hub.notify_changed()
        return rule

    def bulk_confirm(
        self, garments: list[Garment], *, high_only: bool = False
    ) -> list[str]:
        """Accept the suggestions as they are (optionally only the sure ones)."""
        done = []
        for g in garments:
            if g.care_status != TO_CONFIRM:
                continue
            if (
                high_only
                and float((g.care_suggestion or {}).get("confidence") or 0) < HIGH
            ):
                continue
            self.confirm(g, learn=False)
            done.append(g.id)
        return done

    def to_confirm(self, owner: str | None = None) -> list[Garment]:
        """Garments whose care is still a suggestion."""
        return [
            g
            for g in self.hub.catalog.garments.values()
            if g.care_status == TO_CONFIRM
            and g.lifecycle == "active"
            and (owner is None or g.owner == owner)
        ]

    @staticmethod
    def confirmed_fields(garment: Garment) -> dict[str, bool]:
        """Which of wash bin / dry type are confirmed (v0.3.8)."""
        if garment.care_status != TO_CONFIRM:
            return dict.fromkeys(FIELDS, True)
        done = (garment.care_suggestion or {}).get("confirmed") or {}
        return {f: bool(done.get(f)) for f in FIELDS}

    def view(self, garment: Garment) -> dict[str, Any]:
        """Care fields for the garment view."""
        return {
            "care_status": garment.care_status,
            "care_suggestion": garment.care_suggestion,
            "care_confirmed": self.confirmed_fields(garment),  # v0.3.8
        }

    # --- the natural moment: the first laundry tap ---------------------------------

    async def async_on_laundry(
        self, garment: Garment, *, chosen_bin: str | None = None
    ) -> dict[str, Any] | None:
        """First time an unconfirmed garment reaches the laundry.

        A phone tap into a bin other than the suggestion is the answer for the
        wash bin (learned silently; the notification offers Undo). Otherwise
        ask "Darks · Hang dry — right?".
        """
        if garment.care_status != TO_CONFIRM:
            return None
        if (garment.care_suggestion or {}).get("asked"):
            return None
        suggestion = dict(garment.care_suggestion or {})
        target = self._notify_target(garment.owner)
        if chosen_bin and chosen_bin != garment.wash_bin:
            previous = garment.wash_bin
            key = self.rule_key(self.facts(garment))
            before = next((dict(r) for r in self.rules if r.get("key") == key), None)
            # v0.3.8: the bin answers the wash bin only; dry type stays open.
            rule = self.confirm(garment, wash_bin=chosen_bin, fields=("wash_bin",))
            event = {
                "event_id": ulid_now(),
                "previous_bin": previous,
                "wash_bin": garment.wash_bin,
                "rule_id": rule["id"] if rule else None,
                "rule_before": before,  # None: this tap created the rule
            }
            garment.care_suggestion = {
                **(garment.care_suggestion or suggestion),
                "asked": True,
                "undo_bin": previous,
                "learned": event,  # v0.3.11: care/undo_learned
            }
            self.hub.catalog.schedule_save()
            if target:
                await self.hub.async_notify(
                    target,
                    "Laundry Hub",
                    f"Got it: {garment.name} goes in "
                    f"{self._label(garment.wash_bin, None)} from now on.",
                    actions=[
                        {
                            "action": f"{ACTION_PREFIX}|{garment.id}|undo",
                            "title": "Undo",
                        }
                    ],
                )
            return {k: v for k, v in event.items() if k != "rule_before"}
        garment.care_suggestion = {**suggestion, "asked": True}
        self.hub.catalog.schedule_save()
        if target:
            await self.hub.async_notify(
                target,
                "Laundry Hub",
                f"{garment.name}: "
                f"{self._label(garment.wash_bin, garment.dry_type)} "
                "(suggested) — right?",
                actions=[
                    {"action": f"{ACTION_PREFIX}|{garment.id}|yes", "title": "Yes"},
                    {
                        "action": f"{ACTION_PREFIX}|{garment.id}|change",
                        "title": "Change",
                    },
                ],
                url=f"/{PANEL_URL}?garment={garment.id}",
            )
        return None

    def _notify_target(self, owner: str | None) -> str | None:
        if owner:
            target = self.hub.catalog.owner_settings(owner).get("notify")
            if target:
                return str(target)
        from .const import CONF_NOTIFY_TARGET  # noqa: PLC0415

        target = self.hub.options.get(CONF_NOTIFY_TARGET)
        return str(target) if target else None

    def handle_action(self, action: str) -> bool:
        """``LH_CARE|<garment>|yes|undo|change`` (change opens the panel)."""
        parts = action.split("|")
        if len(parts) != 3 or parts[0] != ACTION_PREFIX:
            return False
        garment = self.hub.catalog.garments.get(parts[1])
        if garment is None:
            return True
        if parts[2] == "yes":
            self.confirm(garment, learn=False)
        elif parts[2] == "undo":
            self.undo_learned(garment)
        return True

    def undo_learned(self, garment: Garment, event_id: str | None = None) -> bool:
        """v0.3.11: undo what a phone tap into another bin learned.

        Restores the previous wash bin and takes back the care rule that tap
        created (or put back the rule it changed). A rule another confirmation
        has used since stays, with this tap's use taken off. ``event_id`` must
        match the tap's when given. Returns False if there's nothing to undo.
        """
        from .hub import validation_error  # noqa: PLC0415

        event = (garment.care_suggestion or {}).get("learned")
        if not event:
            if event_id:
                raise validation_error(
                    "unknown_event", "There's nothing to undo for that tap"
                )
            return False
        if event_id and event_id != event.get("event_id"):
            raise validation_error("unknown_event", "That tap was already undone")
        if event.get("previous_bin"):
            garment.wash_bin = event["previous_bin"]
        rule = next(
            (r for r in self.rules if r.get("id") == event.get("rule_id")), None
        )
        before = event.get("rule_before")
        if rule is not None:
            if before is None:
                if int(rule.get("uses") or 0) <= 1:
                    self.hub.catalog.care_rules = [
                        r for r in self.rules if r is not rule
                    ]
                else:
                    rule["uses"] = int(rule["uses"]) - 1  # others still support it
            elif int(rule.get("uses") or 0) == int(before.get("uses") or 0) + 1:
                rule.update(before)  # exactly as it was before this tap
            else:
                rule["uses"] = max(1, int(rule.get("uses") or 1) - 1)
        suggestion = dict(garment.care_suggestion or {})
        suggestion.pop("learned", None)
        suggestion.pop("undo_bin", None)
        done = self.confirmed_fields(garment)
        done["wash_bin"] = False
        suggestion["confirmed"] = done
        garment.care_suggestion = suggestion
        garment.care_status = TO_CONFIRM
        self.hub.catalog.schedule_save()
        self.hub.notify_changed()
        return True

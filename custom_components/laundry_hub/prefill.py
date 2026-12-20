"""v0.3.16: review fields read from an order email, prefilled in the review.

At import (and once for older cards) each purchase card keeps the review
fields its email gave: name, brand, colour, size (normalized to the closet's
size format, the raw text kept), material, care text and quantity, each with
where it came from. Wash bin and dry type are suggested when the review is
shown, for the owner chosen in it: from care or material text first, then
from that person's past choices for the same brand and kind of garment.
Unknown fields stay empty; nothing is decided for the user.
"""

from __future__ import annotations

from collections import Counter
import re
from typing import TYPE_CHECKING, Any

from . import review, taxonomy as tx
from .const import SUBENTRY_DRY_TYPE, SUBENTRY_WASH_BIN
from .stores import house_brand

if TYPE_CHECKING:
    from .hub import LaundryHub

PREFILL_VERSION = 1
FROM_EMAIL = "email"
FROM_STORE = "store"  # v0.3.18: a single-brand store's own brand
SUGGESTED = "suggested"
TEXT_FIELDS = ("name", "brand", "color", "material", "care")

# --- sizes ------------------------------------------------------------------------

_LETTER = re.compile(
    r"^(XXXS|XXS|XS|S|M|L|XL|XXL|XXXL|[2-5]XL|[1-5]X|S/M|M/L|L/XL)$", re.IGNORECASE
)
_LETTER_WORDS = {
    "small": "S",
    "medium": "M",
    "large": "L",
    "x-small": "XS",
    "extra small": "XS",
    "x-large": "XL",
    "extra large": "XL",
}
_WAIST_INSEAM = re.compile(r"^(?:W\s*)?(\d{2})\s*(?:[x×/]|\s*L)\s*(\d{2})$", re.I)
_SHOE = re.compile(
    r"^(\d{1,2}(?:\.5)?)\s*(W|M|N|D|B|2E|4E|WIDE|NARROW|MEDIUM)$", re.IGNORECASE
)
_HALF = re.compile(r"^\d{1,2}\.5$")
_EU_SHOE = re.compile(r"^(?:EU\s*)?(3[4-9]|4[0-9])(?:\s*EU)?$", re.IGNORECASE)
_NUMERIC = re.compile(r"^\d{1,2}$")
_ONE = re.compile(r"^(one size|os|o/s|onesize|one-size)$", re.IGNORECASE)
_CUT_WORDS = {
    "tall": "tall",
    "long": "tall",
    "petite": "petite",
    "short": "petite",
    "plus": "plus",
    "maternity": "maternity",
    "regular": "regular",
    "reg": "regular",
}
_SHOE_HINTS = ("shoe", "sneaker", "boot", "sandal", "loafer", "heel", "flat", "slipper")


def normalize_size(
    raw: Any, *, cut: Any = None, name: Any = None
) -> dict[str, Any] | None:
    """A size as the closet stores it: ``{label, system, cut, raw}``.

    "M Tall" → M (letter, tall); "32x30" / "W32 L30" → 32x30 (waist-inseam);
    "8.5 W" → 8.5 (shoe-us, note W); "38" with a shoe name → shoe-eu;
    "8" → numeric; "One Size" → one-size; anything else → other, as written.
    """
    text = " ".join(str(raw or "").split())
    if not text:
        return None
    words = text.split()
    found_cut = None
    kept: list[str] = []
    for word in words:
        key = word.lower().strip("(),")
        if key in _CUT_WORDS and len(words) > 1:
            found_cut = _CUT_WORDS[key]
        else:
            kept.append(word)
    core = " ".join(kept) or text
    if found_cut is None and cut:
        found_cut = next(
            (v for k, v in _CUT_WORDS.items() if k in str(cut).lower().split()), None
        )
    shoe_name = any(h in str(name or "").lower() for h in _SHOE_HINTS)
    out: dict[str, Any] = {"label": core, "system": "other", "cut": found_cut}
    lower = core.lower()
    if lower in _LETTER_WORDS:
        out.update(label=_LETTER_WORDS[lower], system="letter")
    elif _LETTER.match(core):
        out.update(label=core.upper(), system="letter")
    elif m := _WAIST_INSEAM.match(core):
        out.update(label=f"{m.group(1)}x{m.group(2)}", system="waist-inseam")
    elif m := _SHOE.match(core):
        out.update(label=m.group(1), system="shoe-us", note=m.group(2).upper())
    elif shoe_name and (m := _EU_SHOE.match(core)):
        out.update(label=m.group(1), system="shoe-eu")
    elif _HALF.match(core) or (shoe_name and _NUMERIC.match(core)):
        out.update(label=core, system="shoe-us")
    elif _NUMERIC.match(core):
        out.update(label=core, system="numeric")
    elif _ONE.match(core):
        out.update(label="One size", system="one-size")
    out["raw"] = text
    return out


# --- what the email gave ----------------------------------------------------------


def _next_unit(card: dict[str, Any]) -> dict[str, Any]:
    """Size and colour of the next unit to review in a multi-unit card.

    Each purchase line keeps its own size and colour (two sizes of one product
    in a card); units are reviewed in the order bought.
    """
    units: list[dict[str, Any]] = []
    for line in card.get("history") or []:
        units += [line] * max(1, int(line.get("quantity") or 1))
    done = sum(int(m.get("units") or 0) for m in card.get("matches") or [])
    done += int(card.get("dismissed_units") or 0)
    line = units[done] if 0 <= done < len(units) else {}
    return {k: line.get(k) for k in ("size", "color") if line.get(k)}


def extracted(card: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The review fields this card's email gave, each with its source.

    Stored on the card (``card["review"]``) at import and by the backfill;
    worked out again from the card's fields whenever it's shown.
    """
    out: dict[str, dict[str, Any]] = {}
    card = {**card, **_next_unit(card)}  # a multi-unit card: this unit's own values
    for field in TEXT_FIELDS:
        value = " ".join(str(card.get(field) or "").split())
        if value:
            out[field] = {"value": value, "source": FROM_EMAIL}
    if "brand" not in out and (store_brand := house_brand(card.get("store_key"))):
        out["brand"] = {"value": store_brand, "source": FROM_STORE}  # v0.3.18
    if "material" not in out:
        # Most stores only name the fabric in the product name ("Cotton Rib
        # Turtleneck", "Wool Hiking Socks"): still from the email.
        name = str(card.get("name") or "").lower()
        found = [
            m
            for m in tx.MATERIALS
            if m != "unknown" and re.search(rf"\b{re.escape(m)}\b", name)
        ]
        if found:
            out["material"] = {
                "value": ", ".join(found[: tx.MAX_MATERIALS]),
                "source": FROM_EMAIL,
                "from": "name",
            }
    size = normalize_size(card.get("size"), cut=card.get("cut"), name=card.get("name"))
    if size:
        shown = " ".join(
            x
            for x in (
                size["label"],
                size["cut"].title()
                if size.get("cut") not in (None, "regular")
                else None,
                size.get("note"),
            )
            if x
        )
        out["size"] = {
            "value": shown,  # what the review shows: "L Tall", "32x30", "8.5 W"
            "label": size["label"],
            "system": size["system"],
            "cut": size.get("cut"),
            "note": size.get("note"),
            "raw": size["raw"],
            "source": FROM_EMAIL,
        }
    if card.get("quantity"):
        out["quantity"] = {"value": int(card["quantity"]), "source": FROM_EMAIL}
    return out


def store(card: dict[str, Any]) -> None:
    """Keep the extracted review fields on the card (import, merge, backfill)."""
    card["review"] = extracted(card)
    card["review_v"] = PREFILL_VERSION


def needs_backfill(card: dict[str, Any]) -> bool:
    """A card waiting for review that was imported before v0.3.16."""
    return card.get("status") == "new" and card.get("review_v") != PREFILL_VERSION


# --- saving what the review confirmed ----------------------------------------------


def apply(garment: Any, fields: dict[str, Any], hub: LaundryHub) -> None:
    """Save the review's values on a new garment, as set by the user."""
    prov = garment.description_provenance
    if fields.get("name"):
        garment.name = hub._validate_name(str(fields["name"]).strip())
    if "brand" in fields:
        garment.brand = (str(fields["brand"] or "").strip() or None) and str(
            fields["brand"]
        ).strip()[:60]
        prov["brand"] = "user"
    if "care" in fields:
        garment.care = (str(fields["care"] or "").strip() or None) and str(
            fields["care"]
        ).strip()[:200]
    desc = dict(garment.description or dict.fromkeys(tx.DESCRIPTION_FIELDS))
    if fields.get("color"):
        text = f" {str(fields['color']).lower()} "
        names: list[str] = []
        for c in sorted(tx.COLORS, key=len, reverse=True):  # "light blue" before "blue"
            if re.search(rf"\b{re.escape(c)}\b", text):
                names.append(c)
                text = re.sub(rf"\b{re.escape(c)}\b", " ", text)
        if names:
            desc["colors"] = [{"name": n} for n in names[: tx.MAX_COLORS]]
            prov["colors"] = "user"
    if fields.get("material"):
        text = str(fields["material"]).lower()
        found = [m for m in tx.MATERIALS if m in text][: tx.MAX_MATERIALS]
        if found:
            desc["material"] = found
            prov["material"] = "user"
    garment.description = desc


# --- kind of garment, for past choices -------------------------------------------

_KIND_WORDS: dict[str, str] = {}
for _type, _subs in tx.SUBTYPES.items():
    for _sub in _subs:
        _KIND_WORDS.setdefault(_sub, _type)
_KIND_WORDS.update(
    {
        "tee": "top", "shirt": "top", "top": "top", "blouse": "top", "sweater": "top",
        "pants": "bottom", "jean": "bottom", "trouser": "bottom", "skirt": "bottom",
        "dress": "dress", "coat": "outerwear", "jacket": "outerwear", "sock": "socks",
        "shoe": "shoes", "sneaker": "shoes", "boot": "shoes", "bra": "underwear",
    }
)  # fmt: skip


def kind_of(name: Any) -> str | None:
    """A garment type from a product name ("Wow Jeans" → bottom), or None."""
    text = str(name or "").lower()
    best = None
    for word, kind in _KIND_WORDS.items():
        if re.search(rf"\b{re.escape(word)}s?\b", text) and (
            best is None or len(word) > len(best[0])
        ):
            best = (word, kind)
    return best[1] if best else None


# --- suggestions for one owner ------------------------------------------------------


def _from_history(
    hub: LaundryHub, owner: str | None, brand: Any, kind: str | None
) -> dict[str, Any] | None:
    """The person's most common confirmed choice for this brand and kind."""
    if not owner or not brand or not kind:
        return None
    want = str(brand).strip().lower()
    past = [
        g
        for g in hub.catalog.garments.values()
        if g.owner == owner
        and g.lifecycle == "active"
        and (g.brand or "").strip().lower() == want
        and ((g.description or {}).get("type") or kind_of(g.name)) == kind
        and g.care_status != "to_confirm"
    ]
    if not past:
        return None
    wash = Counter(g.wash_bin for g in past).most_common(1)[0][0]
    dry = Counter(g.dry_type for g in past).most_common(1)[0][0]
    return {"wash_bin": wash, "dry_type": dry, "basis": "history", "count": len(past)}


def suggestion(
    hub: LaundryHub, card: dict[str, Any], owner: str | None
) -> dict[str, Any] | None:
    """Wash bin and dry type to preselect, or None ("Suggest for me")."""
    review = extracted(card)
    care = (review.get("care") or {}).get("value")
    material = (review.get("material") or {}).get("value")
    if care or material:
        materials = [m for m in tx.MATERIALS if m in str(material or "").lower()]
        guess = hub.care.local(
            {
                "name": card.get("name"),
                "brand": card.get("brand"),
                "colors": [],
                "material": materials,
                "care": care,
            }
        )
        if guess.get("source") == "local":
            return {
                "wash_bin": guess["wash_bin"],
                "dry_type": guess["dry_type"],
                "basis": "care" if care else "material",
            }
    brand = card.get("brand") or house_brand(card.get("store_key"))  # v0.3.18
    return _from_history(hub, owner, brand, kind_of(card.get("name")))


def view(
    hub: LaundryHub, card: dict[str, Any], owner: str | None
) -> dict[str, dict[str, Any]]:
    """Every review field to prefill, with its source; unknown ones left out."""
    out = extracted(card)  # from the card as it is now (merges and splits included)
    s = suggestion(hub, card, owner)
    if s:
        zones = {z.id for z in hub.zones_of(SUBENTRY_WASH_BIN)} | {
            z.id for z in hub.zones_of(SUBENTRY_DRY_TYPE)
        }
        for field in ("wash_bin", "dry_type"):
            if s.get(field) in zones:
                out[field] = {
                    "value": s[field],
                    "source": SUGGESTED,
                    "basis": s["basis"],
                }
    return out


def structured(
    hub: LaundryHub, card: dict[str, Any], owner: str | None
) -> dict[str, Any]:
    """v0.3.18: the structured review's starting values and suggestions."""
    return {
        "values": review.prefill(card, extracted(card)),
        "options": review.options(hub, card, owner),
    }

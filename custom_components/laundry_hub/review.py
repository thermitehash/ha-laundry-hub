"""v0.3.18: structured review fields (size, color, material, fit & shape, care).

The purchase review (panel and iPhone app) picks every field from fixed choices
instead of free text, so garments sort and filter the same way later:

- **Size** depends on the kind of item: letter or number (with its country) for
  tops and dresses, waist x inseam in inches for bottoms, women's / men's /
  kids' shoe sizes with a width. Length (petite, regular, tall) is its own row.
- **Color** is a core color with an optional shade, up to three, the first the
  main one. The store's own color name is kept beside it.
- **Material** is several fabrics with optional blend percentages.
- **Fit & shape** rows depend on the kind (rise for pants, sleeve length for
  tops, warmth for outerwear, heel height for shoes...). All optional.
- **Care** is the ISO 3758 care-label symbols, with the same "pick one" rules
  the label itself follows. They also feed the wash bin / drying suggestion.

Everything the clients render comes from :func:`vocabulary`, so the panel and
the app show the same choices and enforce the same rules. The server checks
every value again in :func:`clean`; a client never decides what's valid.

Stored values are keys (``grey``, ``multicolour``, ``spandex blend``); the
labels shown to people are US English (``Gray``, ``Multicolor``, ``Spandex``).
"""

from __future__ import annotations

from collections import Counter
import re
from typing import TYPE_CHECKING, Any

from . import taxonomy as tx
from .stores import house_brand

if TYPE_CHECKING:
    from .hub import LaundryHub

REVIEW_VERSION = 1


class ReviewValueError(ValueError):
    """A structured review value isn't valid (``field`` names which one)."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field


# --- kinds of item ---

KINDS: tuple[str, ...] = (
    "top",
    "bottom",
    "dress",
    "outerwear",
    "shoes",
    "socks",
    "activewear",
    "sleepwear",
    "loungewear",
    "swimwear",
    "underwear",
    "jumpsuit",
    "accessory",
    "other",
)
assert set(KINDS) == set(tx.TYPES)

_LETTERS: tuple[tuple[str, str], ...] = (
    ("XXS", "2X-Small"),
    ("XS", "X-Small"),
    ("S", "Small"),
    ("M", "Medium"),
    ("L", "Large"),
    ("XL", "X-Large"),
    ("2XL", "2X-Large"),
    ("3XL", "3X-Large"),
    ("4XL", "4X-Large"),
    ("5XL", "5X-Large"),
)
_LETTER_ALIASES = {
    "XXL": "2XL",
    "XXXL": "3XL",
    "1X": "XL",
    "2X": "2XL",
    "3X": "3XL",
    "4X": "4XL",
    "5X": "5XL",
}
NUMERIC_US: tuple[str, ...] = (
    "00",
    "0",
    "2",
    "4",
    "6",
    "8",
    "10",
    "12",
    "14",
    "16",
    "18",
    "20",
    "22",
    "24",
    "26",
    "28",
    "30",
    "32",
)
REGIONS: tuple[str, ...] = ("US", "UK", "EU")
LENGTH_CHOICES: tuple[str, ...] = ("petite", "regular", "tall")
GENDERS: tuple[str, ...] = ("womens", "mens", "kids")
WIDTHS: tuple[tuple[str, str, str], ...] = (
    ("narrow", "Narrow", "N"),
    ("medium", "Medium", "M"),
    ("wide", "Wide", "W"),
    ("x-wide", "X-Wide", "XW"),
)
WAIST_RANGE = (20, 60)
INSEAM_RANGE = (20, 40)


def _halves(low: float, high: float) -> list[str]:
    out: list[str] = []
    value = low
    while value <= high:
        out.append(f"{value:g}")
        value += 0.5
    return out


SHOE_SIZES: dict[str, list[str]] = {
    "womens": _halves(4, 15),  # Heather 2026-12-20: women's up to 15
    "mens": _halves(5, 16),
    "kids": [f"{n}C" for n in range(4, 14)] + [f"{n}Y" for n in range(1, 8)],
}
# Approximate conversions from US (charts differ by brand). Kids: US only.
CONVERSIONS: dict[str, dict[str, float]] = {
    "numeric": {"UK": 4, "EU": 32},
    "womens": {"UK": -2, "EU": 30.5},
    "mens": {"UK": -1, "EU": 33.5},
}

# Which size systems each kind offers, first = default.
_SYSTEMS_BY_KIND: dict[str, tuple[str, ...]] = {
    "bottom": ("waist-inseam", "numeric", "letter"),
    "shoes": ("shoe",),
    "socks": ("letter", "shoe", "one-size"),
    "accessory": ("one-size", "letter", "other"),
    "other": ("letter", "numeric", "one-size", "other"),
}
_DEFAULT_SYSTEMS = ("letter", "numeric")
# Kinds with a Length row (only for letter and number sizes).
_LENGTH_KINDS = frozenset(
    {
        "top",
        "bottom",
        "dress",
        "outerwear",
        "jumpsuit",
        "activewear",
        "sleepwear",
        "loungewear",
    }
)


def systems_for(kind: str | None) -> tuple[str, ...]:
    """The size systems a kind of item offers (first = the default)."""
    return _SYSTEMS_BY_KIND.get(kind or "", _DEFAULT_SYSTEMS)


def convert(value: str, system: str, gender: str | None, to: str) -> str | None:
    """A US size in another country's sizes (approximate), or None."""
    table = CONVERSIONS.get("numeric" if system == "numeric" else gender or "")
    if to == "US" or not table:
        return value if to == "US" else None
    try:
        number = float(value)
    except ValueError:
        return None
    out = number + table[to]
    if system != "numeric":
        out = round(out * 2) / 2
    return f"{out:g}" if out > 0 else None


# --- colors ---

# Core colors (stored keys in tx.COLORS) with US-English labels and shades.
# A shade that is itself a stored color (navy, olive...) is saved as that
# color; any other shade is saved as its core color with the shade's hex.
COLOR_FAMILIES: tuple[tuple[str, str], ...] = (
    ("black", "Black"),
    ("white", "White"),
    ("grey", "Gray"),
    ("brown", "Brown"),
    ("beige", "Beige"),
    ("red", "Red"),
    ("pink", "Pink"),
    ("orange", "Orange"),
    ("yellow", "Yellow"),
    ("green", "Green"),
    ("blue", "Blue"),
    ("purple", "Purple"),
    ("metallic", "Metallic"),
    ("multicolour", "Multicolor"),
)
SHADES: dict[str, tuple[tuple[str, str, str], ...]] = {
    "black": (("jet", "Jet", "#0A0A0A"), ("charcoal black", "Soft black", "#2B2B2B")),
    "white": (
        ("bright white", "Bright white", "#FFFFFF"),
        ("ivory", "Ivory", "#FFFFF0"),
        ("cream", "Cream", "#F3EBD7"),
    ),
    "grey": (
        ("light gray", "Light gray", "#C8C8C8"),
        ("heather gray", "Heather gray", "#A3A3A3"),
        ("charcoal", "Charcoal", "#4A4A4A"),
        ("slate", "Slate", "#6A7B8C"),
    ),
    "brown": (
        ("chocolate", "Chocolate", "#4B2E1F"),
        ("camel", "Camel", "#B5835A"),
        ("tan", "Tan", "#C9A27E"),
        ("rust", "Rust", "#A0472A"),
    ),
    "beige": (
        ("khaki", "Khaki", "#C3B091"),
        ("sand", "Sand", "#D8C7A6"),
        ("taupe", "Taupe", "#8B7D6B"),
        ("oatmeal", "Oatmeal", "#E0D6C3"),
    ),
    "red": (
        ("burgundy", "Burgundy", "#7B1E2E"),
        ("maroon", "Maroon", "#5E1A1A"),
        ("crimson", "Crimson", "#B0172C"),
        ("brick", "Brick", "#9C3A2E"),
    ),
    "pink": (
        ("blush", "Blush", "#F4C2C2"),
        ("rose", "Rose", "#D9738A"),
        ("hot pink", "Hot pink", "#E8338A"),
        ("coral", "Coral", "#F27F6B"),
    ),
    "orange": (
        ("peach", "Peach", "#F6B98A"),
        ("burnt orange", "Burnt orange", "#C2571A"),
        ("tangerine", "Tangerine", "#F28C28"),
    ),
    "yellow": (
        ("mustard", "Mustard", "#D4A017"),
        ("lemon", "Lemon", "#F7E36B"),
        ("gold", "Gold", "#C9A227"),
    ),
    "green": (
        ("forest", "Forest", "#22573A"),
        ("olive", "Olive", "#6B6B2F"),
        ("sage", "Sage", "#9CAF88"),
        ("mint", "Mint", "#A8E6CF"),
        ("teal", "Teal", "#1F7F7A"),
        ("kelly", "Kelly", "#2EA84F"),
        ("lime", "Lime", "#A4D23A"),
    ),
    "blue": (
        ("navy", "Navy", "#1E2A5A"),
        ("royal", "Royal", "#2747C4"),
        ("light blue", "Light blue", "#9CC7EA"),
        ("denim", "Denim", "#3B5B7E"),
        ("sky", "Sky", "#7FB8E6"),
        ("turquoise", "Turquoise", "#2EC4C4"),
    ),
    "purple": (
        ("lavender", "Lavender", "#B9A7E0"),
        ("plum", "Plum", "#5E2D59"),
        ("violet", "Violet", "#7F3FBF"),
    ),
    "metallic": (
        ("gold", "Gold", "#C9A227"),
        ("silver", "Silver", "#BFC5CC"),
        ("bronze", "Bronze", "#8C6239"),
        ("rose gold", "Rose gold", "#C9967F"),
    ),
    "multicolour": (),
}
MAX_COLORS = tx.MAX_COLORS
# Words in a store's color name that point at a core color ("Estate Green").
_COLOR_WORDS: dict[str, tuple[str, str | None]] = {}
for _family, _label in COLOR_FAMILIES:
    _COLOR_WORDS[_family] = (_family, None)
    _COLOR_WORDS[_label.lower()] = (_family, None)
    for _key, _slabel, _hex in SHADES[_family]:
        _COLOR_WORDS.setdefault(_key, (_family, _key))
_COLOR_WORDS.update(
    {
        "gray": ("grey", None),
        "multi": ("multicolour", None),
        "multicolor": ("multicolour", None),
        "heather": ("grey", "heather gray"),
        "wine": ("red", "burgundy"),
        "emerald": ("green", "forest"),
        "hunter": ("green", "forest"),
        "indigo": ("blue", "navy"),
        "ink": ("blue", "navy"),
        "ecru": ("white", "cream"),
        "stone": ("beige", "sand"),
        "oat": ("beige", "oatmeal"),
        "mocha": ("brown", "chocolate"),
        "espresso": ("brown", "chocolate"),
        "berry": ("purple", "plum"),
        "lilac": ("purple", "lavender"),
    }
)


def _shade(family: str, shade: str | None) -> tuple[str, str, str] | None:
    return next((s for s in SHADES.get(family, ()) if s[0] == shade), None)


def color_from_text(text: Any) -> dict[str, Any] | None:
    """A store's color name as {family, shade} ("Estate Green" → green)."""
    words = re.findall(r"[a-z]+", str(text or "").lower())
    found: tuple[str, str | None] | None = None
    for size in (2, 1):  # "light blue", "hot pink" before "blue", "pink"
        for i in range(len(words) - size + 1):
            hit = _COLOR_WORDS.get(" ".join(words[i : i + size]))
            if hit and (found is None or (hit[1] and not found[1])):
                found = hit
        if found and found[1]:
            break
    if found is None:
        return None
    return {"family": found[0], "shade": found[1]}


# --- materials ---

MATERIAL_GROUPS: tuple[tuple[str, str, tuple[tuple[str, str], ...]], ...] = (
    (
        "natural",
        "Natural",
        (
            ("cotton", "Cotton"),
            ("linen", "Linen"),
            ("wool", "Wool"),
            ("merino", "Merino"),
            ("cashmere", "Cashmere"),
            ("silk", "Silk"),
            ("down", "Down"),
            ("leather", "Leather"),
            ("suede", "Suede"),
        ),
    ),
    (
        "synthetic",
        "Synthetic",
        (
            ("polyester", "Polyester"),
            ("nylon", "Nylon"),
            ("spandex blend", "Spandex"),
            ("acrylic", "Acrylic"),
            ("fleece", "Fleece"),
            ("faux leather", "Faux leather"),
        ),
    ),
    (
        "semi",
        "Semi-synthetic",
        (
            ("rayon", "Rayon"),
            ("viscose", "Viscose"),
            ("modal", "Modal"),
            ("lyocell", "Lyocell"),
        ),
    ),
    (
        "fabric",
        "Fabric type",
        (
            ("denim", "Denim"),
            ("knit", "Knit"),
            ("corduroy", "Corduroy"),
            ("velvet", "Velvet"),
            ("satin", "Satin"),
            ("chiffon", "Chiffon"),
        ),
    ),
)
MAX_MATERIALS = tx.MAX_MATERIALS

# --- fit & shape ---

# Every optional row: (key, label, choices [(value, label)]). Rows stored in
# the description use its vocabulary; the rest go in garment.details["shape"].
_SHAPE_ROWS: dict[str, tuple[str, tuple[tuple[str, str], ...]]] = {
    "sleeve_length": (
        "Sleeve length",
        (
            ("sleeveless", "Sleeveless"),
            ("cap", "Cap"),
            ("short", "Short"),
            ("elbow", "Elbow"),
            ("three-quarter", "3/4"),
            ("long", "Long"),
        ),
    ),
    "neckline": (
        "Neckline",
        (
            ("crew", "Crew"),
            ("v-neck", "V-neck"),
            ("scoop", "Scoop"),
            ("collared", "Collared"),
            ("mock", "Mock"),
            ("turtleneck", "Turtleneck"),
            ("boat", "Boat"),
            ("square", "Square"),
            ("cowl", "Cowl"),
            ("hooded", "Hooded"),
            ("off-shoulder", "Off-shoulder"),
        ),
    ),
    "fit": (
        "Fit",
        (
            ("slim", "Slim"),
            ("fitted", "Fitted"),
            ("regular", "Regular"),
            ("relaxed", "Relaxed"),
            ("oversized", "Oversized"),
            ("curvy", "Curvy"),
        ),
    ),
    "length": (
        "Length",
        (
            ("cropped", "Cropped"),
            ("waist", "Waist"),
            ("hip", "Hip"),
            ("tunic", "Tunic"),
            ("thigh", "Thigh"),
            ("mini", "Mini"),
            ("knee", "Knee"),
            ("midi", "Midi"),
            ("maxi", "Maxi"),
            ("capri", "Capri"),
            ("ankle", "Ankle"),
            ("full", "Full"),
            ("long", "Long"),
        ),
    ),
    "rise": (
        "Rise, how high it sits",
        (
            ("low", "Low"),
            ("mid", "Mid"),
            ("high", "High"),
            ("ultra high", "Ultra high"),
        ),
    ),
    "leg_shape": (
        "Leg shape",
        (
            ("skinny", "Skinny"),
            ("slim", "Slim"),
            ("straight", "Straight"),
            ("bootcut", "Bootcut"),
            ("flare", "Flare"),
            ("wide-leg", "Wide-leg"),
            ("tapered", "Tapered"),
        ),
    ),
    "waistband": (
        "Waistband",
        (
            ("button-zip", "Button & zip"),
            ("elastic", "Elastic"),
            ("drawstring", "Drawstring"),
            ("pull-on", "Pull-on"),
        ),
    ),
    "warmth": ("Warmth", (("light", "Light"), ("mid", "Mid"), ("heavy", "Heavy"))),
    "hood": (
        "Hood",
        (("none", "None"), ("attached", "Attached"), ("removable", "Removable")),
    ),
    "water": (
        "Water",
        (
            ("none", "None"),
            ("water-resistant", "Water-resistant"),
            ("waterproof", "Waterproof"),
        ),
    ),
    "heel": (
        "Heel height",
        (
            ("flat", "Flat"),
            ("low", 'Low (under 1")'),
            ("mid", 'Mid (1–3")'),
            ("high", 'High (3"+)'),
        ),
    ),
    "shoe_style": (
        "Style",
        (
            ("sneaker", "Sneaker"),
            ("loafer", "Loafer"),
            ("boot", "Boot"),
            ("sandal", "Sandal"),
            ("heel", "Heel"),
            ("flat", "Flat"),
            ("slipper", "Slipper"),
            ("clog", "Clog"),
        ),
    ),
    "closure": (
        "Closure",
        (
            ("slip-on", "Slip-on"),
            ("laces", "Laces"),
            ("buckle", "Buckle"),
            ("zip", "Zip"),
            ("velcro", "Hook & loop"),
        ),
    ),
    "shaft": (
        "Boot shaft",
        (
            ("ankle", "Ankle"),
            ("mid-calf", "Mid-calf"),
            ("knee", "Knee"),
            ("over-knee", "Over the knee"),
        ),
    ),
}
# Rows per kind, with the choices that kind uses for shared rows.
_TOP = (
    ("sleeve_length", None),
    ("neckline", None),
    ("fit", ("slim", "fitted", "regular", "relaxed", "oversized")),
    ("length", ("cropped", "waist", "hip", "tunic")),
)
SHAPE_BY_KIND: dict[str, tuple[tuple[str, tuple[str, ...] | None], ...]] = {
    "top": _TOP,
    "activewear": _TOP,
    "sleepwear": _TOP,
    "loungewear": _TOP,
    "bottom": (
        ("rise", None),
        ("leg_shape", None),
        ("fit", ("slim", "regular", "relaxed", "curvy")),
        ("length", ("mini", "knee", "midi", "maxi", "capri", "ankle", "full")),
        ("waistband", None),
    ),
    "dress": (
        ("sleeve_length", None),
        ("neckline", None),
        ("fit", ("fitted", "regular", "relaxed")),
        ("length", ("mini", "knee", "midi", "maxi")),
    ),
    "jumpsuit": (
        ("sleeve_length", None),
        ("neckline", None),
        ("fit", ("fitted", "regular", "relaxed")),
        ("leg_shape", None),
    ),
    "outerwear": (
        ("sleeve_length", ("sleeveless", "short", "long")),
        ("length", ("cropped", "waist", "hip", "thigh", "knee", "long")),
        ("warmth", None),
        ("hood", None),
        ("water", None),
    ),
    "shoes": (("heel", None), ("shoe_style", None), ("closure", None), ("shaft", None)),
}
# Rows saved in the description (searchable with the existing filters).
_DESCRIPTION_ROWS = ("sleeve_length", "neckline", "fit", "length", "rise")
_WARMTH_SCALE = {"light": 2, "mid": 3, "heavy": 4}

# Words in a product name that preselect a row ("Mid Rise" → rise: mid).
_NAME_HINTS: tuple[tuple[str, str, str], ...] = (
    (r"\bultra[- ]high[- ]rise\b", "rise", "ultra high"),
    (r"\bhigh[- ]rise\b", "rise", "high"),
    (r"\bmid[- ]rise\b", "rise", "mid"),
    (r"\blow[- ]rise\b", "rise", "low"),
    (r"\bsleeveless\b|\bvest\b|\btank\b", "sleeve_length", "sleeveless"),
    (r"\blong[- ]sleeve", "sleeve_length", "long"),
    (r"\bshort[- ]sleeve", "sleeve_length", "short"),
    (r"\b3/4[- ]sleeve|\bthree[- ]quarter", "sleeve_length", "three-quarter"),
    (r"\bv[- ]neck\b", "neckline", "v-neck"),
    (r"\bcrew(neck)?\b", "neckline", "crew"),
    (r"\bturtleneck\b", "neckline", "turtleneck"),
    (r"\bmock[- ]neck\b", "neckline", "mock"),
    (r"\bscoop\b", "neckline", "scoop"),
    (r"\bhood(ed|ie)?\b", "neckline", "hooded"),
    (r"\bskinny\b", "leg_shape", "skinny"),
    (r"\bstraight\b", "leg_shape", "straight"),
    (r"\bboot ?cut\b", "leg_shape", "bootcut"),
    (r"\bflare\b", "leg_shape", "flare"),
    (r"\bwide[- ]leg\b", "leg_shape", "wide-leg"),
    (r"\btapered\b", "leg_shape", "tapered"),
    (r"\bpull[- ]on\b", "waistband", "pull-on"),
    (r"\bdrawstring\b", "waistband", "drawstring"),
    (r"\bmaxi\b", "length", "maxi"),
    (r"\bmidi\b", "length", "midi"),
    (r"\bmini\b", "length", "mini"),
    (r"\bcrop(ped)?\b", "length", "cropped"),
    (r"\bankle\b", "length", "ankle"),
    (r"\bcapri\b", "length", "capri"),
    (r"\bwaterproof\b", "water", "waterproof"),
    (r"\bwater[- ]resistant\b", "water", "water-resistant"),
    (r"\binsulated\b|\bdown\b|\bparka\b", "warmth", "mid"),
    (r"\bsneaker", "shoe_style", "sneaker"),
    (r"\bloafer", "shoe_style", "loafer"),
    (r"\bboot", "shoe_style", "boot"),
    (r"\bsandal", "shoe_style", "sandal"),
    (r"\bslipper", "shoe_style", "slipper"),
    (r"\bclog", "shoe_style", "clog"),
    (r"\bslip[- ]on\b", "closure", "slip-on"),
)

# --- care symbols (ISO 3758 / GINETEX) ---

# Each symbol: (code, group, row, label, kind). kind "pick": one per row;
# "add": an add-on that combines with the row's pick; "never": "do not ...",
# which turns off the rest of what it names (see _NEVER_TURNS_OFF).
CARE_SYMBOLS: tuple[tuple[str, str, str, str, str], ...] = (
    ("hand", "wash", "temperature", "Hand|≤40°", "pick"),
    ("w30", "wash", "temperature", "Cold|30°", "pick"),
    ("w40", "wash", "temperature", "Warm|40°", "pick"),
    ("w50", "wash", "temperature", "Hot|50°", "pick"),
    ("w60", "wash", "temperature", "Hot|60°", "pick"),
    ("w70", "wash", "temperature", "Very hot|70°", "pick"),
    ("w95", "wash", "temperature", "Boil|95°", "pick"),
    ("nowash", "wash", "temperature", "Do not", "never"),
    ("normal", "wash", "cycle", "Normal", "pick"),
    ("perm", "wash", "cycle", "Perm press", "pick"),
    ("gentle", "wash", "cycle", "Gentle / Delicate", "pick"),
    ("bleach", "bleach", "bleach", "Any", "pick"),
    ("nonchlor", "bleach", "bleach", "Non-chlorine", "pick"),
    ("nobleach", "bleach", "bleach", "Do not", "never"),
    ("tnoheat", "dry", "tumble", "No heat", "pick"),
    ("tlow", "dry", "tumble", "Low", "pick"),
    ("tmed", "dry", "tumble", "Medium", "pick"),
    ("thigh", "dry", "tumble", "High", "pick"),
    ("notumble", "dry", "tumble", "Do not", "never"),
    ("line", "dry", "natural", "Line", "pick"),
    ("drip", "dry", "natural", "Drip", "pick"),
    ("flat", "dry", "natural", "Flat", "pick"),
    ("shade", "dry", "natural", "In shade", "add"),
    ("ilow", "iron", "iron", "Low|110°", "pick"),
    ("imed", "iron", "iron", "Medium|150°", "pick"),
    ("ihigh", "iron", "iron", "High|200°", "pick"),
    ("nosteam", "iron", "iron", "No steam", "add"),
    ("noiron", "iron", "iron", "Do not", "never"),
    ("dryclean", "professional", "dry clean", "Any", "pick"),
    ("dcP", "professional", "dry clean", "P", "pick"),
    ("dcF", "professional", "dry clean", "F", "pick"),
    ("nodryclean", "professional", "dry clean", "Do not", "never"),
    ("wet", "professional", "wet clean", "Wet", "pick"),
    ("nowet", "professional", "wet clean", "Do not", "never"),
)
CARE_GROUPS: tuple[tuple[str, str, str], ...] = (
    ("wash", "Wash", "One temperature, one cycle"),
    ("bleach", "Bleach", "Pick one"),
    ("dry", "Dry", "Tumble heat, natural drying, or both"),
    ("iron", "Iron", "Do not iron turns the rest off"),
    ("professional", "Professional", "Dry clean and wet clean"),
)
# A "do not" symbol turns these rows off (the whole group's rows for wash).
_NEVER_TURNS_OFF: dict[str, tuple[str, ...]] = {
    "nowash": ("temperature", "cycle"),
    "nobleach": ("bleach",),
    "notumble": ("tumble",),
    "noiron": ("iron",),
    "nodryclean": ("dry clean",),
    "nowet": ("wet clean",),
}
# Other symbols that turn something off (hand wash has no machine cycle).
_TURNS_OFF: dict[str, tuple[str, ...]] = {"hand": ("normal", "perm", "gentle")}
_SYMBOL = {s[0]: s for s in CARE_SYMBOLS}
_TEMP_TEXT = {
    "w30": "cold (30°C)",
    "w40": "warm (40°C)",
    "w50": "hot (50°C)",
    "w60": "hot (60°C)",
    "w70": "very hot (70°C)",
    "w95": "boiling (95°C)",
}


def _row_codes(row: str) -> list[str]:
    return [s[0] for s in CARE_SYMBOLS if s[2] == row]


def turned_off(codes: list[str]) -> set[str]:
    """Symbols the picked ones turn off (shown dimmed, refused if sent)."""
    off: set[str] = set()
    for code in codes:
        for row in _NEVER_TURNS_OFF.get(code, ()):
            off.update(c for c in _row_codes(row) if c != code)
        off.update(_TURNS_OFF.get(code, ()))
    return off


def clean_care_symbols(value: Any) -> list[str]:
    """Validate care symbols: known, one pick per row, nothing turned off."""
    if value in (None, []):
        return []
    if not isinstance(value, list) or not all(isinstance(c, str) for c in value):
        raise ReviewValueError("care_symbols", "Care symbols must be a list of codes")
    codes: list[str] = []
    for code in value:
        if code not in _SYMBOL:
            raise ReviewValueError("care_symbols", f"Unknown care symbol: {code}")
        if code not in codes:
            codes.append(code)
    rows = Counter(_SYMBOL[c][2] for c in codes if _SYMBOL[c][4] != "add")
    if any(n > 1 for n in rows.values()):
        raise ReviewValueError("care_symbols", "Pick one symbol per row")
    clash = set(codes) & turned_off(codes)
    if clash:
        raise ReviewValueError(
            "care_symbols", f"These symbols contradict each other: {sorted(clash)}"
        )
    order = {s[0]: i for i, s in enumerate(CARE_SYMBOLS)}
    return sorted(codes, key=order.__getitem__)


def care_text(codes: list[str]) -> str | None:
    """The symbols in words ("Machine wash cold (30°C), gentle cycle; ...")."""
    picked = set(codes)
    parts: list[str] = []
    temp = next((c for c in codes if c in _TEMP_TEXT), None)
    cycle = {"perm": "permanent press", "gentle": "gentle cycle"}
    cyc = next((cycle[c] for c in codes if c in cycle), None)
    if "nowash" in picked:
        parts.append("Do not wash")
    elif "hand" in picked:
        parts.append("Hand wash")
    elif temp or cyc or "normal" in picked:
        wash = "Machine wash" + (f" {_TEMP_TEXT[temp]}" if temp else "")
        parts.append(wash + (f", {cyc}" if cyc else ""))
    if "nobleach" in picked:
        parts.append("do not bleach")
    elif "nonchlor" in picked:
        parts.append("non-chlorine bleach only")
    elif "bleach" in picked:
        parts.append("bleach when needed")
    tumble = {
        "tnoheat": "tumble dry no heat",
        "tlow": "tumble dry low",
        "tmed": "tumble dry medium",
        "thigh": "tumble dry high",
        "notumble": "do not tumble dry",
    }
    parts += [tumble[c] for c in codes if c in tumble]
    natural = {"line": "line dry", "drip": "drip dry", "flat": "lay flat to dry"}
    for code in codes:
        if code in natural:
            parts.append(natural[code] + (" in the shade" if "shade" in picked else ""))
    if "shade" in picked and not picked & set(natural):
        parts.append("dry in the shade")
    if "noiron" in picked:
        parts.append("do not iron")
    else:
        iron = {"ilow": "iron low", "imed": "iron medium", "ihigh": "iron high"}
        level = next((iron[c] for c in codes if c in iron), None)
        if level or "nosteam" in picked:
            steam = " without steam" if "nosteam" in picked else ""
            parts.append((level or "iron") + steam)
    pro = {
        "dryclean": "dry clean",
        "dcP": "dry clean (P)",
        "dcF": "dry clean (F)",
        "nodryclean": "do not dry clean",
        "wet": "professional wet clean",
        "nowet": "do not wet clean",
    }
    parts += [pro[c] for c in codes if c in pro]
    if not parts:
        return None
    text = "; ".join(parts)
    return text[0].upper() + text[1:]


# --- what the clients render ---


def vocabulary() -> dict[str, Any]:
    """Every choice the structured review shows, with its rules."""
    return {
        "version": REVIEW_VERSION,
        "kinds": [
            {
                "key": kind,
                "label": kind.title(),
                "size_systems": list(systems_for(kind)),
                "length": kind in _LENGTH_KINDS,
                "shape": [
                    {
                        "key": key,
                        "label": _SHAPE_ROWS[key][0],
                        "choices": [
                            {"value": v, "label": label}
                            for v, label in _SHAPE_ROWS[key][1]
                            if only is None or v in only
                        ],
                    }
                    for key, only in SHAPE_BY_KIND.get(kind, ())
                ],
            }
            for kind in KINDS
        ],
        "size": {
            "letters": [{"value": v, "label": label} for v, label in _LETTERS],
            "numeric_us": list(NUMERIC_US),
            "regions": list(REGIONS),
            "lengths": [{"value": v, "label": v.title()} for v in LENGTH_CHOICES],
            "waist": list(range(WAIST_RANGE[0], WAIST_RANGE[1] + 1)),
            "inseam": list(range(INSEAM_RANGE[0], INSEAM_RANGE[1] + 1)),
            "genders": [
                {"value": "womens", "label": "Women's"},
                {"value": "mens", "label": "Men's"},
                {"value": "kids", "label": "Kids"},
            ],
            "shoe_sizes": SHOE_SIZES,
            "widths": [
                {"value": v, "label": label, "short": s} for v, label, s in WIDTHS
            ],
            "conversions": CONVERSIONS,
        },
        "colors": {
            "max": MAX_COLORS,
            "families": [
                {
                    "key": key,
                    "label": label,
                    "hex": tx.COLORS[key],
                    "shades": [
                        {"key": s, "label": sl, "hex": h} for s, sl, h in SHADES[key]
                    ],
                }
                for key, label in COLOR_FAMILIES
            ],
            "patterns": [
                {"value": p, "label": p.title()} for p in tx.PATTERNS if p != "other"
            ],
        },
        "materials": {
            "max": MAX_MATERIALS,
            "groups": [
                {
                    "key": key,
                    "label": label,
                    "choices": [{"value": v, "label": vl} for v, vl in items],
                }
                for key, label, items in MATERIAL_GROUPS
            ],
        },
        "care": {
            "groups": [
                {"key": key, "label": label, "hint": hint}
                for key, label, hint in CARE_GROUPS
            ],
            "symbols": [
                {
                    "code": c,
                    "group": g,
                    "row": r,
                    "label": label.replace("|", " "),
                    "word": label.split("|")[0],
                    "detail": [*label.split("|"), ""][1],
                    "kind": k,
                }
                for c, g, r, label, k in CARE_SYMBOLS
            ],
            "turns_off": {
                **{
                    code: [c for r in rows for c in _row_codes(r) if c != code]
                    for code, rows in _NEVER_TURNS_OFF.items()
                },
                **{code: list(off) for code, off in _TURNS_OFF.items()},
            },
        },
    }


# --- validating what the review sends ---


def _choice(value: Any, choices: tuple[str, ...], field: str) -> str | None:
    if value in (None, ""):
        return None
    if value not in choices:
        raise ReviewValueError(field, f"Not a valid {field.replace('_', ' ')}: {value}")
    return str(value)


def clean_size(value: Any, kind: str | None) -> dict[str, Any] | None:
    """A structured size as the closet stores it (or None to leave it)."""
    if value in (None, {}):
        return None
    if not isinstance(value, dict):
        raise ReviewValueError("size", "Size must be an object")
    system = _choice(
        value.get("system"),
        ("letter", "numeric", "waist-inseam", "shoe", "one-size", "other"),
        "size system",
    )
    if system is None:
        raise ReviewValueError("size", "Pick how this item is sized")
    length = _choice(value.get("length"), LENGTH_CHOICES, "length")
    out: dict[str, Any] = {"kind": kind}
    if system == "letter":
        label = str(value.get("label") or "").upper().replace(" ", "")
        label = _LETTER_ALIASES.get(label, label)
        if label not in {v for v, _l in _LETTERS}:
            raise ReviewValueError("size", f"Not a letter size: {value.get('label')}")
        out.update(label=label, system="letter")
    elif system == "numeric":
        region = _choice(value.get("region") or "US", REGIONS, "country")
        label = str(value.get("label") or "").strip().upper()
        if not re.fullmatch(r"\d{1,2}W?", label):
            raise ReviewValueError("size", f"Not a number size: {value.get('label')}")
        out.update(label=label, system="numeric", region=region)
    elif system == "waist-inseam":
        waist, inseam = value.get("waist"), value.get("inseam")
        if not isinstance(waist, int) or not WAIST_RANGE[0] <= waist <= WAIST_RANGE[1]:
            raise ReviewValueError("size", "Pick a waist (inches)")
        if not isinstance(inseam, int) or not (
            INSEAM_RANGE[0] <= inseam <= INSEAM_RANGE[1]
        ):
            raise ReviewValueError("size", "Pick an inseam (inches)")
        out.update(
            label=f"{waist}x{inseam}", system="waist-inseam", waist=waist, inseam=inseam
        )
        length = None  # the inseam is the length
    elif system == "shoe":
        gender = _choice(value.get("gender") or "womens", GENDERS, "shoe sizing")
        assert gender is not None
        region = _choice(value.get("region") or "US", REGIONS, "country")
        if gender == "kids":
            region = "US"
        label = str(value.get("label") or "").strip().upper()
        if region == "US" and label not in {s.upper() for s in SHOE_SIZES[gender]}:
            raise ReviewValueError("size", f"Not a shoe size: {value.get('label')}")
        if region != "US" and not re.fullmatch(r"\d{1,2}(\.5)?", label):
            raise ReviewValueError("size", f"Not a shoe size: {value.get('label')}")
        width = _choice(value.get("width"), tuple(w[0] for w in WIDTHS), "width")
        system_key = {"US": "shoe-us", "UK": "shoe-uk", "EU": "shoe-eu"}[str(region)]
        out.update(
            label=label.lower() if label.endswith(("C", "Y")) else label,
            system=system_key,
            region=region,
            gender=gender,
            width=width,
            brand_size_note=next((s for v, _l, s in WIDTHS if v == width), None),
        )
        length = None
    elif system == "one-size":
        out.update(label="One size", system="one-size")
        length = None
    else:
        label = str(value.get("label") or "").strip()
        if not label or len(label) > 20:
            raise ReviewValueError(
                "size", "Type the size as printed (up to 20 letters)"
            )
        out.update(label=label, system="other")
    if length is not None and kind not in _LENGTH_KINDS:
        length = None
    out["length"] = length
    out["cut"] = length or "n/a"
    out.setdefault("brand_size_note", None)
    return {k: v for k, v in out.items() if v is not None or k in ("cut", "kind")}


def clean_colors(value: Any) -> list[dict[str, Any]]:
    """Up to three colors: [{family, shade?, name?}] (first = main)."""
    if value in (None, []):
        return []
    if not isinstance(value, list):
        raise ReviewValueError("colors", "Colors must be a list")
    families = {k for k, _l in COLOR_FAMILIES}
    out: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict) or item.get("family") not in families:
            raise ReviewValueError("colors", "Pick a color")
        family = str(item["family"])
        shade = item.get("shade") or None
        if shade is not None and _shade(family, shade) is None:
            raise ReviewValueError("colors", f"Not a shade of {family}: {shade}")
        name = " ".join(str(item.get("name") or "").split())[:40] or None
        entry = {"family": family, "shade": shade, "name": name}
        if all((e["family"], e["shade"]) != (family, shade) for e in out):
            out.append(entry)
    if len(out) > MAX_COLORS:
        raise ReviewValueError("colors", f"Pick up to {MAX_COLORS} colors")
    return out


def description_colors(colors: list[dict[str, Any]]) -> list[dict[str, str]]:
    """The description's colors for structured picks (shade hex kept)."""
    out: list[dict[str, str]] = []
    for c in colors:
        shade = _shade(c["family"], c.get("shade"))
        key = shade[0] if shade and shade[0] in tx.COLORS else c["family"]
        hex_ = shade[2] if shade else tx.COLORS[c["family"]]
        if all(o["name"] != key for o in out):
            out.append({"name": key, "hex": hex_})
    return out


def clean_materials(value: Any) -> list[dict[str, Any]]:
    """Several materials, with blend percentages for all or none of them."""
    if value in (None, []):
        return []
    if not isinstance(value, list):
        raise ReviewValueError("materials", "Materials must be a list")
    known = {v for _k, _l, items in MATERIAL_GROUPS for v, _vl in items}
    out: list[dict[str, Any]] = []
    for item in value:
        name = item.get("name") if isinstance(item, dict) else item
        if name not in known:
            raise ReviewValueError("materials", f"Not a material: {name}")
        pct = item.get("percent") if isinstance(item, dict) else None
        if pct is not None and (
            isinstance(pct, bool) or not isinstance(pct, int) or not 1 <= pct <= 100
        ):
            raise ReviewValueError("materials", "Percentages are whole numbers 1–100")
        if all(o["name"] != name for o in out):
            out.append({"name": name, "percent": pct})
    if len(out) > MAX_MATERIALS:
        raise ReviewValueError("materials", f"Pick up to {MAX_MATERIALS} materials")
    given = [o["percent"] for o in out if o["percent"] is not None]
    if given and (len(given) != len(out) or sum(given) != 100):
        raise ReviewValueError("materials", "Blend percentages must add up to 100%")
    return out


def clean_shape(value: Any, kind: str | None) -> dict[str, str]:
    """Fit & shape rows for this kind of item (every row optional)."""
    if value in (None, {}):
        return {}
    if not isinstance(value, dict):
        raise ReviewValueError("shape", "Fit & shape must be an object")
    rows = dict(SHAPE_BY_KIND.get(kind or "", ()))
    out: dict[str, str] = {}
    for key, picked in value.items():
        if picked in (None, ""):
            continue
        if key not in rows:
            raise ReviewValueError("shape", f"{key} doesn't apply to this kind of item")
        only = rows[key]
        choices = tuple(v for v, _l in _SHAPE_ROWS[key][1] if only is None or v in only)
        out[key] = str(_choice(picked, choices, key))
    return out


def clean(value: Any) -> dict[str, Any]:
    """The whole structured review (``review`` in purchases/new_garment)."""
    if not isinstance(value, dict):
        raise ReviewValueError("review", "Review values must be an object")
    kind = _choice(value.get("kind"), KINDS, "kind of item")
    pattern = _choice(
        value.get("pattern"), tuple(p for p in tx.PATTERNS if p != "other"), "pattern"
    )
    return {
        "kind": kind,
        "size": clean_size(value.get("size"), kind),
        "colors": clean_colors(value.get("colors")),
        "pattern": pattern,
        "materials": clean_materials(value.get("materials")),
        "shape": clean_shape(value.get("shape"), kind),
        "care_symbols": clean_care_symbols(value.get("care_symbols")),
    }


def apply(garment: Any, values: dict[str, Any]) -> None:
    """Save cleaned structured values on a garment, as set by the user."""
    prov = garment.description_provenance
    desc = dict(garment.description or dict.fromkeys(tx.DESCRIPTION_FIELDS))
    details = dict(garment.details or {})
    kind = values.get("kind")
    if kind:
        if desc.get("type") != kind:
            desc["subtype"] = None
        desc["type"] = kind
        prov["type"] = "user"
    if values.get("size"):
        garment.size = values["size"]
        prov["size"] = "user"
    if values.get("colors"):
        desc["colors"] = description_colors(values["colors"])
        details["colors"] = values["colors"]
        prov["colors"] = "user"
    if values.get("pattern"):
        desc["pattern"] = values["pattern"]
        prov["pattern"] = "user"
    if values.get("materials"):
        names = [m["name"] for m in values["materials"]]
        desc["material"] = [tx.coerce(n, tx.MATERIALS) or n for n in names]
        details["materials"] = values["materials"]
        prov["material"] = "user"
    shape = values.get("shape") or {}
    for key in _DESCRIPTION_ROWS:
        if key in shape:
            desc[key] = tx.coerce_field(key, shape[key], type_=kind)
            prov[key] = "user"
    if "warmth" in shape:
        desc["warmth"] = _WARMTH_SCALE[shape["warmth"]]
        prov["warmth"] = "user"
    rest = {k: v for k, v in shape.items() if k not in _DESCRIPTION_ROWS}
    if rest:
        details["shape"] = rest
    if values.get("care_symbols"):
        details["care_symbols"] = values["care_symbols"]
        garment.care = care_text(values["care_symbols"])
    garment.description = desc
    if details:
        details["v"] = REVIEW_VERSION
    garment.details = details or None


# --- prefill and suggestions for one card ---


def _kind_from(card: dict[str, Any]) -> str | None:
    from .prefill import kind_of  # noqa: PLC0415  (prefill imports this module)

    name = str(card.get("name") or "")
    kind = kind_of(name)
    if re.search(r"\bvest\b|\bparka\b|\bjacket\b|\bcoat\b", name, re.I):
        kind = "outerwear"
    elif re.search(
        r"\b(loafer|sneaker|boot|sandal|heel|flat|slipper|clog|shoe)s?\b", name, re.I
    ):
        kind = "shoes"
    return kind if kind in KINDS else None


def size_from(size: dict[str, Any] | None, kind: str | None) -> dict[str, Any] | None:
    """A normalized email size (prefill.normalize_size) as a picker value."""
    if not size:
        return None
    system = size.get("system")
    cut = size.get("cut")
    length = cut if cut in LENGTH_CHOICES else None
    label = str(size.get("label") or "")
    if system == "letter":
        letter = _LETTER_ALIASES.get(label.upper(), label.upper())
        return {"system": "letter", "label": letter, "length": length}
    if system == "numeric" and kind != "shoes":
        return {"system": "numeric", "label": label, "region": "US", "length": length}
    if system == "waist-inseam":
        try:
            waist, inseam = (int(x) for x in label.split("x"))
        except ValueError:
            return {"system": "other", "label": label} if label else None
        return {"system": "waist-inseam", "waist": waist, "inseam": inseam}
    if system in ("shoe-us", "shoe-eu") or kind == "shoes":
        width = {
            "N": "narrow",
            "M": "medium",
            "W": "wide",
            "WIDE": "wide",
            "NARROW": "narrow",
            "MEDIUM": "medium",
            "D": "medium",
            "B": "medium",
            "2E": "wide",
            "4E": "x-wide",
        }.get(str(size.get("note") or "").upper())
        return {
            "system": "shoe",
            "label": label,
            "gender": "womens",
            "region": "EU" if system == "shoe-eu" else "US",
            "width": width,
        }
    if system == "one-size":
        return {"system": "one-size"}
    return {"system": "other", "label": label} if label else None


def shape_from_name(name: Any, kind: str | None) -> dict[str, str]:
    """Fit & shape rows a product name already says ("Mid Rise" → rise: mid)."""
    text = str(name or "").lower()
    rows = dict(SHAPE_BY_KIND.get(kind or "", ()))
    out: dict[str, str] = {}
    for pattern, key, value in _NAME_HINTS:
        if key in rows and key not in out and re.search(pattern, text):
            only = rows[key]
            if only is None or value in only:
                out[key] = value
    if kind == "outerwear" and re.search(r"\bvest\b", text):
        out["sleeve_length"] = "sleeveless"
    return out


def _materials_from(text: Any) -> list[str]:
    found = tx.extract(text, "material") or []
    known = {v for _k, _l, items in MATERIAL_GROUPS for v, _vl in items}
    words = set(re.findall(r"[a-z]+", str(text or "").lower()))
    extra = [m for m in ("merino", "down", "acrylic", "modal", "lyocell") if m in words]
    out = [m for m in [*extra, *found] if m in known]
    return list(dict.fromkeys(out))[:MAX_MATERIALS]


def _blend_percents(text: Any, names: list[str]) -> dict[str, int]:
    """Blend percentages ("95% cotton, 5% spandex"), only when all are given."""
    found: dict[str, int] = {}
    for pct, words in re.findall(r"(\d{1,3})\s*%\s*([A-Za-z][A-Za-z -]*)", str(text)):
        match = _materials_from(words)
        if match and match[0] in names and match[0] not in found:
            found[match[0]] = int(pct)
    if set(found) != set(names) or sum(found.values()) != 100:
        return {}
    return found


def prefill(card: dict[str, Any], fields: dict[str, Any]) -> dict[str, Any]:
    """Structured starting values from the card (each with its source)."""
    out: dict[str, Any] = {}
    kind = _kind_from(card)
    if kind:
        out["kind"] = {"value": kind, "source": "name"}
    size = fields.get("size")
    picked = size_from(size, kind)
    if (
        picked
        and picked.get("system") in ("letter", "numeric")
        and not picked.get("length")
        and kind in _LENGTH_KINDS
    ):
        # "Women's Tall FeatherFree Vest": the length is in the name.
        words = set(re.findall(r"[a-z]+", str(card.get("name") or "").lower()))
        picked["length"] = next((x for x in ("tall", "petite") if x in words), None)
    if picked:
        out["size"] = {"value": picked, "source": "email"}
    color = fields.get("color")
    if color:
        found = color_from_text(color["value"])
        if found:
            out["colors"] = {
                "value": [{**found, "name": color["value"]}],
                "source": "email",
            }
    material = fields.get("material")
    if material:
        names = _materials_from(material["value"])
        if names:
            percents = _blend_percents(material["value"], names)
            out["materials"] = {
                "value": [{"name": n, "percent": percents.get(n)} for n in names],
                "source": "email",
            }
    shape = shape_from_name(card.get("name"), kind)
    if shape:
        out["shape"] = {"value": shape, "source": "name"}
    care = fields.get("care")
    if care:
        codes = care_symbols_from_text(care["value"])
        if codes:
            out["care_symbols"] = {"value": codes, "source": "email"}
    return out


# Care words as emails and tags print them, first match per row wins. The
# negatives come first so "do not tumble dry" isn't read as "tumble dry".
_CARE_WORDS: tuple[tuple[str, str], ...] = (
    (r"do not wash|don'?t wash|dry clean only", "nowash"),
    (r"hand wash", "hand"),
    (r"\b(?:wash|washable)\b[^;.]*?\b(?:cold|30\s*°?\s*c?)\b", "w30"),
    (r"\b(?:wash|washable)\b[^;.]*?\b(?:warm|40\s*°?\s*c?)\b", "w40"),
    (r"\b(?:wash|washable)\b[^;.]*?\b(?:hot|60\s*°?\s*c?)\b", "w60"),
    (r"gentle|delicate", "gentle"),
    (r"permanent press|perm press", "perm"),
    (r"do not bleach|don'?t bleach|no bleach", "nobleach"),
    (r"non[- ]?chlorine bleach", "nonchlor"),
    (r"do not tumble|don'?t tumble|no tumble", "notumble"),
    (r"tumble dry[^;.]*?\b(?:no heat|air)\b", "tnoheat"),
    (r"tumble dry[^;.]*?\blow\b", "tlow"),
    (r"tumble dry[^;.]*?\b(?:medium|normal)\b", "tmed"),
    (r"tumble dry[^;.]*?\bhigh\b", "thigh"),
    (r"line dry|hang (?:to )?dry", "line"),
    (r"drip dry", "drip"),
    (r"(?:lay|dry) flat", "flat"),
    (r"in (?:the )?shade", "shade"),
    (r"do not iron|don'?t iron|no iron", "noiron"),
    (r"iron[^;.]*?\blow\b|cool iron", "ilow"),
    (r"iron[^;.]*?\bmedium\b|warm iron", "imed"),
    (r"iron[^;.]*?\bhigh\b|hot iron", "ihigh"),
    (r"do not dry ?clean|don'?t dry ?clean", "nodryclean"),
    (r"dry ?clean", "dryclean"),
)


def care_symbols_from_text(text: Any) -> list[str]:
    """Care symbols read from care words (only ones that agree with each other)."""
    words = " ".join(str(text or "").lower().split())
    if not words:
        return []
    codes: list[str] = []
    rows: set[str] = set()
    for pattern, code in _CARE_WORDS:
        row = _SYMBOL[code][2]
        kind = _SYMBOL[code][4]
        if (kind != "add" and row in rows) or code in turned_off(codes):
            continue
        if re.search(pattern, words):
            codes.append(code)
            if kind != "add":
                rows.add(row)
    codes = [c for c in codes if c not in turned_off(codes)]
    try:
        return clean_care_symbols(codes)
    except ReviewValueError:  # pragma: no cover - the loop keeps them consistent
        return []


def _brand_of(card: dict[str, Any]) -> str | None:
    return house_brand(card.get("store_key"))


def options(hub: LaundryHub, card: dict[str, Any], owner: str | None) -> dict[str, Any]:
    """Tap-to-use suggestions from the closet, most likely first.

    Brand: the store's own brand, then the person's brands by use. Size,
    color and material: the person's garments of the same kind, same brand
    first. Only active garments count; nothing leaves the household.
    """
    kind = _kind_from(card)
    brand = (card.get("brand") or _brand_of(card) or "").strip()
    pool = [
        g
        for g in hub.catalog.garments.values()
        if g.lifecycle == "active" and (owner is None or g.owner == owner)
    ]

    def same_kind(g: Any) -> bool:
        return bool(kind) and (g.description or {}).get("type") == kind

    def rank(g: Any) -> int:
        return (2 if same_kind(g) else 0) + (
            1 if brand and (g.brand or "").strip().lower() == brand.lower() else 0
        )

    brands = Counter((g.brand or "").strip() for g in pool if (g.brand or "").strip())
    store_brand = _brand_of(card)
    brand_list = ([store_brand] if store_brand else []) + [
        b for b, _n in brands.most_common(8) if b != store_brand
    ]
    sizes: Counter[str] = Counter()
    size_values: dict[str, dict[str, Any]] = {}
    colors: Counter[str] = Counter()
    materials: Counter[str] = Counter()
    for g in sorted(pool, key=rank, reverse=True):
        weight = 1 + rank(g)
        if g.size and same_kind(g):
            value = _size_value_of(g.size)
            if value:
                key = _size_label(value)
                sizes[key] += weight
                size_values.setdefault(key, value)
        for c in (g.description or {}).get("colors") or []:
            colors[str(c.get("name"))] += weight if same_kind(g) else 1
        if same_kind(g):
            for m in (g.description or {}).get("material") or []:
                materials[str(m)] += weight
    family_of = {
        s: f for f, shades in SHADES.items() for s, _l, _h in shades if s in tx.COLORS
    }
    return {
        "brand": brand_list[:8],
        "size": [
            {"label": k, "value": size_values[k]} for k, _n in sizes.most_common(4)
        ],
        "colors": [
            {"family": family_of.get(n, n), "shade": n if n in family_of else None}
            for n, _c in colors.most_common(6)
            if n in tx.COLORS
        ],
        "materials": [m for m, _n in materials.most_common(5)],
        "basis": "brand and kind" if brand and kind else "kind" if kind else "closet",
    }


def _size_value_of(size: dict[str, Any]) -> dict[str, Any] | None:
    system = size.get("system")
    if system == "letter":
        return {
            "system": "letter",
            "label": size.get("label"),
            "length": size.get("length") or _cut_length(size),
        }
    if system == "numeric":
        return {
            "system": "numeric",
            "label": size.get("label"),
            "region": size.get("region") or "US",
            "length": size.get("length") or _cut_length(size),
        }
    if system == "waist-inseam" and "x" in str(size.get("label")):
        try:
            waist, inseam = (int(x) for x in str(size["label"]).split("x"))
        except ValueError:
            return None
        return {"system": "waist-inseam", "waist": waist, "inseam": inseam}
    if system in ("shoe-us", "shoe-uk", "shoe-eu"):
        return {
            "system": "shoe",
            "label": size.get("label"),
            "gender": size.get("gender") or "womens",
            "region": {"shoe-uk": "UK", "shoe-eu": "EU"}.get(system, "US"),
            "width": size.get("width"),
        }
    return None


def _cut_length(size: dict[str, Any]) -> str | None:
    cut = size.get("cut")
    return cut if cut in LENGTH_CHOICES else None


def _size_label(value: dict[str, Any]) -> str:
    system = value.get("system")
    if system == "waist-inseam":
        return f"{value['waist']} × {value['inseam']}"
    label = str(value.get("label") or "")
    if system == "shoe":
        width = next((s for v, _l, s in WIDTHS if v == value.get("width")), None)
        region = value.get("region") or "US"
        return " ".join(
            x for x in (label, region if region != "US" else None, width) if x
        )
    if system == "numeric" and value.get("region") not in (None, "US"):
        label = f"{label} {value['region']}"
    length = value.get("length")
    return f"{label} {length.title()}" if length and length != "regular" else label


# --- v0.3.29: the review's pickers on any garment (garment_structured) ---

SECTIONS: tuple[str, ...] = (
    "kind",
    "size",
    "colors",
    "pattern",
    "materials",
    "shape",
    "care_symbols",
)
_WARMTH_WORD = {v: k for k, v in _WARMTH_SCALE.items()}


def _clean_or(section: str, fn: Any, *args: Any) -> Any:
    try:
        return fn(*args)
    except ReviewValueError:
        return (
            None
            if section in ("size", "pattern")
            else ([] if section in ("colors", "materials", "care_symbols") else {})
        )


def _size_value(size: Any, kind: str | None) -> dict[str, Any] | None:
    """A stored size as the review's size picker value."""
    if not isinstance(size, dict) or not size.get("label"):
        return None
    system = str(size.get("system") or "other")
    label = str(size.get("label"))
    length = size.get("length") or (
        size.get("cut") if size.get("cut") in LENGTH_CHOICES else None
    )
    if system in ("shoe-us", "shoe-uk", "shoe-eu"):
        value: dict[str, Any] = {
            "system": "shoe",
            "label": label,
            "gender": size.get("gender") or "womens",
            "region": size.get("region")
            or {"shoe-uk": "UK", "shoe-eu": "EU"}.get(system, "US"),
            "width": size.get("width"),
        }
    elif system == "waist-inseam":
        waist, inseam = size.get("waist"), size.get("inseam")
        if not (isinstance(waist, int) and isinstance(inseam, int)):
            try:
                waist, inseam = (int(x) for x in label.lower().split("x"))
            except ValueError:
                waist = inseam = None
        value = {"system": "waist-inseam", "waist": waist, "inseam": inseam}
    elif system == "numeric":
        value = {
            "system": "numeric",
            "label": label,
            "region": size.get("region") or "US",
            "length": length,
        }
    elif system == "letter":
        value = {"system": "letter", "label": label, "length": length}
    elif system == "one-size":
        value = {"system": "one-size"}
    else:
        value = {"system": "other", "label": label, "length": length}
    try:
        clean_size(value, kind)
    except ReviewValueError:
        value = {"system": "other", "label": label[:20]}
    return {k: v for k, v in value.items() if v is not None}


def values_of(garment: Any) -> dict[str, Any]:
    """What a garment has now, as the review's pickers hold it.

    Every section passes ``clean`` (one that doesn't is left empty), so the
    pickers open with what is saved and saving them unchanged changes nothing.
    """
    desc = garment.description or {}
    details = garment.details or {}
    kind = desc.get("type") if desc.get("type") in KINDS else None
    colors: Any = details.get("colors")
    if not colors:
        colors = []
        for c in desc.get("colors") or []:
            name = c.get("name") if isinstance(c, dict) else c
            hit = color_from_text(name)
            if hit:
                colors.append(
                    {"family": hit["family"], "shade": hit["shade"], "name": None}
                )
    materials: Any = details.get("materials")
    if not materials:
        materials = [{"name": m, "percent": None} for m in desc.get("material") or []]
    rows = dict(SHAPE_BY_KIND.get(kind or "", ()))
    shape: dict[str, str] = {}
    for key in _DESCRIPTION_ROWS:
        if key in rows and desc.get(key) not in (None, "", "n/a"):
            shape[key] = desc[key]
    if "warmth" in rows and desc.get("warmth") in _WARMTH_WORD:
        shape["warmth"] = _WARMTH_WORD[desc["warmth"]]
    for key, picked in (details.get("shape") or {}).items():
        if key in rows:
            shape[key] = picked
    # Drop rows that aren't one of the row's choices (an AI word, say).
    shape = {
        k: v for k, v in shape.items() if _clean_or("shape", clean_shape, {k: v}, kind)
    }
    pattern = desc.get("pattern")
    try:
        _choice(pattern, tuple(p for p in tx.PATTERNS if p != "other"), "pattern")
    except ReviewValueError:
        pattern = None
    return {
        "kind": kind,
        "size": _size_value(garment.size, kind),
        "colors": _clean_or("colors", clean_colors, colors),
        "pattern": pattern if pattern != "other" else None,
        "materials": _clean_or("materials", clean_materials, materials),
        "shape": shape,
        "care_symbols": _clean_or(
            "care_symbols", clean_care_symbols, details.get("care_symbols")
        ),
    }


def changed_sections(garment: Any, cleaned: dict[str, Any]) -> list[str]:
    """The sections a save would change (compared as ``clean`` stores them)."""
    now = clean(values_of(garment))
    return [s for s in SECTIONS if cleaned.get(s) != now.get(s)]


def replace(garment: Any, cleaned: dict[str, Any], sections: list[str]) -> None:
    """Save the changed sections; an emptied section clears what it held."""
    prov = garment.description_provenance
    desc = dict(garment.description or dict.fromkeys(tx.DESCRIPTION_FIELDS))
    details = dict(garment.details or {})
    kind = cleaned.get("kind")
    if "kind" in sections and kind:
        if desc.get("type") != kind:
            desc["subtype"] = None
        desc["type"] = kind
        prov["type"] = "user"
    if "size" in sections:
        garment.size = cleaned["size"]
        prov["size"] = "user"
    if "colors" in sections:
        colors = cleaned["colors"]
        desc["colors"] = description_colors(colors) or None
        if colors:
            details["colors"] = colors
        else:
            details.pop("colors", None)
        prov["colors"] = "user"
    if "pattern" in sections:
        desc["pattern"] = cleaned["pattern"]
        prov["pattern"] = "user"
    if "materials" in sections:
        mats = cleaned["materials"]
        names = [m["name"] for m in mats]
        desc["material"] = [tx.coerce(n, tx.MATERIALS) or n for n in names] or None
        if mats:
            details["materials"] = mats
        else:
            details.pop("materials", None)
        prov["material"] = "user"
    if "shape" in sections or "kind" in sections:
        shape = cleaned.get("shape") or {}
        before = values_of(garment)["shape"]
        rows = dict(SHAPE_BY_KIND.get(kind or "", ()))
        for key in _DESCRIPTION_ROWS:
            if key in rows and shape.get(key) != before.get(key):
                desc[key] = (
                    tx.coerce_field(key, shape[key], type_=kind)
                    if key in shape
                    else None
                )
                prov[key] = "user"
        if "warmth" in rows and shape.get("warmth") != before.get("warmth"):
            desc["warmth"] = _WARMTH_SCALE.get(shape.get("warmth") or "")
            prov["warmth"] = "user"
        rest = {k: v for k, v in shape.items() if k not in _DESCRIPTION_ROWS}
        if rest:
            details["shape"] = rest
        else:
            details.pop("shape", None)
    if "care_symbols" in sections:
        old = details.get("care_symbols") or []
        codes = cleaned["care_symbols"]
        if codes:
            details["care_symbols"] = codes
            garment.care = care_text(codes)
        else:
            details.pop("care_symbols", None)
            if old and garment.care == care_text(old):
                garment.care = None
    garment.description = desc
    rest_keys = set(details) - {"v"}
    if rest_keys:
        details["v"] = REVIEW_VERSION
    garment.details = details if rest_keys else None

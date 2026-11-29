"""Washer / dryer adapters (v0.3.8): roles, profiles and option mapping.

Home Assistant has no standard washer or dryer entity type: each brand
integration exposes its own sensors, selects and switches. Laundry Hub maps
an appliance device's entities to **roles** (machine state, job phase, time
left, water temperature, spin, …). A built-in **profile** (Samsung
SmartThings, Home Connect, LG ThinQ, GE Home, Miele, Whirlpool) only adds
preferred entity keys; generic keyword rules cover everything else, and every
role can be re-mapped by hand. The role mapping is what's used.

Values are always mapped onto each entity's own ``options`` list (by name,
synonym, number or position on a scale), never hard-coded per brand.

No Home Assistant imports here: everything is plain data, so it can be
tested with a fixture of a real install.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

# --- roles ---

STATUS_ROLES = (
    "machine_state",
    "job_state",
    "completion_time",
    "time_remaining",
    "progress",
    "power",
    "remote_control",
)
SETTING_ROLES = (
    "water_temperature",
    "spin",
    "soil",
    "detergent",
    "softener",
    "bubble_soak",
    "extra_rinse",
    "wrinkle_prevent",
    "dry_heat",
    "dry_level",
    "dry_time",
)
CONTROL_ROLES = ("start",)
ROLES = STATUS_ROLES + SETTING_ROLES + CONTROL_ROLES
# v0.3.13: roles that may share one entity (some brands report the cycle
# phase in the machine-state sensor). Every other role gets its own entity.
SHARED_OK = (frozenset({"machine_state", "job_state"}),)
# Time remaining can be worked out from a completion timestamp.
DERIVED = {"time_remaining": "completion_time"}
WASHER_SIGNAL_ROLES = ("machine_state", "job_state")
DURATION_UNITS = ("min", "h", "s")  # v0.3.14: what Time remaining may measure in


def can_share(role_a: str, role_b: str) -> bool:
    """Whether two roles may point at the same entity."""
    return frozenset({role_a, role_b}) in SHARED_OK


def dedupe_roles(roles: dict[str, str | None]) -> dict[str, str | None]:
    """Keep each entity on its first role (in ROLES order) unless sharing is allowed."""
    out: dict[str, str | None] = dict.fromkeys(ROLES)
    owner: dict[str, str] = {}
    for role in ROLES:
        eid = roles.get(role)
        if not eid:
            continue
        first = owner.get(eid)
        if first is not None and not can_share(first, role):
            continue  # already someone else's
        owner.setdefault(eid, role)
        out[role] = eid
    return out


def fits_role(role: str, attrs: dict[str, Any] | None) -> bool:
    """v0.3.14: whether an entity's kind suits a time role.

    Time remaining takes a duration (device class duration, or min/s/h) and
    never a timestamp; Completion time takes only a timestamp. Other roles
    aren't checked here.
    """
    attrs = attrs or {}
    cls = attrs.get("device_class")
    if role == "time_remaining":
        return cls != "timestamp" and (
            cls == "duration" or attrs.get("unit_of_measurement") in DURATION_UNITS
        )
    if role == "completion_time":
        return cls == "timestamp"
    return True


TYPED_ROLES = ("time_remaining", "completion_time")


ROLE_LABELS = {
    "machine_state": "Machine state",
    "job_state": "Job / phase",
    "completion_time": "Completion time",
    "time_remaining": "Time remaining",
    "progress": "Progress",
    "power": "Power (W)",
    "remote_control": "Remote control allowed",
    "water_temperature": "Water temperature",
    "spin": "Spin",
    "soil": "Soil level",
    "detergent": "Detergent amount",
    "softener": "Softener / bleach compartment",
    "bubble_soak": "Bubble soak",
    "extra_rinse": "Extra rinse",
    "wrinkle_prevent": "Wrinkle prevent",
    "dry_heat": "Dryer heat",
    "dry_level": "Dryness level",
    "dry_time": "Dry time",
    "start": "Start (remote start)",
}


@dataclass(frozen=True, slots=True)
class Rule:
    """How to recognise a role's entity."""

    domains: tuple[str, ...]
    words: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    device_class: tuple[str, ...] = ()
    units: tuple[str, ...] = ()
    options_any: tuple[str, ...] = ()  # one of these among the entity's options
    # v0.3.14: a device class that stands in for the units (duration for
    # Time remaining), and classes that rule an entity out (a timestamp).
    accept_class: tuple[str, ...] = ()
    reject_class: tuple[str, ...] = ()


RULES: dict[str, Rule] = {
    "machine_state": Rule(
        ("sensor",),
        (
            "machine state",
            "operation state",
            "operating state",
            "run state",
            "machine status",
            "current status",
            "washer state",
            "dryer state",
            "appliance state",
            "status",
            "state",
        ),
        (
            "job",
            "phase",
            "remote",
            "door",
            "child",
            "lock",
            "energy",
            "power",
            "water",
            "wifi",
            "wrinkle",
            "progress",
            "completion",
            "time",
        ),
    ),
    "job_state": Rule(
        ("sensor",),
        (
            "job state",
            "program phase",
            "sub cycle",
            "cycle phase",
            "phase",
            "process state",
            "cycle state",
            "current course",
            "operation phase",
        ),
        ("remote", "progress", "time"),
    ),
    "completion_time": Rule(
        ("sensor",),
        ("completion", "finish", "end time", "remaining", "done", "ready at"),
        device_class=("timestamp",),
    ),
    # v0.3.14: a duration only (device class duration, or min/s/h); a
    # completion timestamp is never "time remaining".
    "time_remaining": Rule(
        ("sensor",),
        ("remaining", "time left", "remain"),
        units=DURATION_UNITS,
        accept_class=("duration",),
        reject_class=("timestamp",),
    ),
    "progress": Rule(("sensor",), ("progress",), units=("%",)),
    "power": Rule(("sensor",), (), ("energy", "consumption"), ("power",), ("W", "kW")),
    "remote_control": Rule(("binary_sensor", "sensor"), ("remote",)),
    "water_temperature": Rule(("select",), ("temperature", "temp"), ("dry", "heat")),
    "spin": Rule(("select",), ("spin",)),
    "soil": Rule(("select",), ("soil",)),
    "detergent": Rule(
        ("select",),
        ("detergent",),
        ("flexible", "softener", "bleach", "conditioner"),
    ),
    "softener": Rule(
        ("select",),
        ("softener", "flexible", "bleach", "conditioner", "compartment"),
    ),
    "bubble_soak": Rule(("switch",), ("bubble", "soak")),
    "extra_rinse": Rule(
        ("switch", "select"), ("extra rinse", "rinse plus", "rinse+"), ("hold",)
    ),
    "wrinkle_prevent": Rule(("switch",), ("wrinkle", "anti crease")),
    "dry_heat": Rule(
        ("select",), ("heat", "dry temp", "drying temperature", "dryer temperature")
    ),
    "dry_level": Rule(
        ("select",), ("dryness", "dry level", "drying target", "dry target")
    ),
    "dry_time": Rule(("select", "number"), ("dry time", "drying time")),
    "start": Rule(
        ("select", "button"), ("start", "operat", "run"), options_any=("run", "start")
    ),
}

# --- profiles ---

PROFILES: dict[str, dict[str, Any]] = {
    "smartthings": {
        "name": "Samsung SmartThings",
        "keys": {
            "machine_state": ("washer_machine_state", "dryer_machine_state"),
            "job_state": ("washer_job_state", "dryer_job_state"),
            "completion_time": ("completion_time",),
            "progress": ("washer_progress", "dryer_progress"),
            "start": ("operating_state",),
            "water_temperature": ("water_temperature",),
            "spin": ("spin_level",),
            "soil": ("soil_level",),
            "detergent": ("detergent_amount",),
            "softener": ("flexible_detergent_amount",),
            "bubble_soak": ("bubble_soak",),
            "wrinkle_prevent": ("wrinkle_prevent",),
            "remote_control": ("remote_control",),
        },
    },
    "home_connect": {
        "name": "Home Connect (Bosch / Siemens)",
        "keys": {
            "machine_state": ("operation_state",),
            "completion_time": ("program_finish_time", "finish_time"),
            "progress": ("program_progress",),
            "remote_control": ("remote_control", "remote_start"),
            "water_temperature": ("laundry_care_washer_option_temperature",),
            "spin": ("laundry_care_washer_option_spin_speed",),
            "dry_level": ("laundry_care_dryer_option_drying_target",),
            "start": ("start_program",),
        },
    },
    "lg_thinq": {
        "name": "LG ThinQ",
        "keys": {
            "machine_state": ("current_state", "run_state"),
            "time_remaining": ("remaining_time",),
            "remote_control": ("remote_control_enable", "remote_start"),
        },
    },
    "ge_home": {
        "name": "GE Home (SmartHQ)",
        "keys": {
            "machine_state": ("laundry_machine_state",),
            "job_state": ("laundry_sub_cycle",),
            "time_remaining": ("laundry_time_remaining",),
            "soil": ("laundry_washer_soil_level",),
            "remote_control": ("laundry_remote_status",),
        },
    },
    "miele": {
        "name": "Miele",
        "keys": {
            "machine_state": ("status",),
            "job_state": ("program_phase",),
            "time_remaining": ("remaining_time",),
            "water_temperature": ("target_temperature",),
        },
    },
    "whirlpool": {
        "name": "Whirlpool (status only)",
        "status_only": True,
        "keys": {
            "machine_state": ("washer_state", "dryer_state", "machine_state"),
            "completion_time": ("end_time",),
        },
    },
}


def profile_for(platform: str | None) -> str | None:
    """The built-in profile for an integration (None: generic rules only)."""
    if not platform:
        return None
    aliases = {
        "lg_thinq": "lg_thinq",
        "lgthinq": "lg_thinq",
        "smartthinq_sensors": "lg_thinq",
        "home_connect": "home_connect",
        "home_connect_alt": "home_connect",
        "ge_home": "ge_home",
        "miele": "miele",
        "whirlpool": "whirlpool",
        "smartthings": "smartthings",
    }
    return aliases.get(platform)


# --- detection ---


def _text(entity: dict[str, Any]) -> str:
    raw = " ".join(
        str(entity.get(k) or "")
        for k in ("entity_id", "translation_key", "original_name", "name")
    )
    return " ".join(re.sub(r"[^a-z0-9%+]+", " ", raw.lower()).split())


def _domain(entity: dict[str, Any]) -> str:
    return str(entity.get("entity_id", "")).partition(".")[0]


def _attrs(entity: dict[str, Any]) -> dict[str, Any]:
    attrs = entity.get("attributes")
    return attrs if isinstance(attrs, dict) else {}


def options_of(entity: dict[str, Any] | None) -> list[str]:
    """The entity's own options list (selects and enum sensors)."""
    if not entity:
        return []
    opts = _attrs(entity).get("options") or entity.get("options") or []
    return [str(o) for o in opts] if isinstance(opts, list) else []


def _score(role: str, entity: dict[str, Any], keys: tuple[str, ...]) -> int:
    rule = RULES[role]
    if _domain(entity) not in rule.domains:
        return 0
    tk = str(entity.get("translation_key") or "")
    if tk and tk in keys:
        return 100
    text = _text(entity)
    attrs = _attrs(entity)
    if any(word in text for word in rule.exclude):
        return 0
    score = 0
    if attrs.get("device_class") in rule.reject_class:
        return 0
    if rule.device_class:
        if attrs.get("device_class") not in rule.device_class:
            return 0
        score += 5
    if rule.units:
        if (
            attrs.get("unit_of_measurement") not in rule.units
            and attrs.get("device_class") not in rule.accept_class
        ):
            return 0
        score += 3
    if rule.options_any:
        opts = {_norm(o) for o in options_of(entity)}
        if _domain(entity) == "select" and not opts & set(rule.options_any):
            return 0
        if opts & set(rule.options_any):
            score += 4
    hits = [w for w in rule.words if w in text]
    if rule.words and not hits and not (rule.device_class or rule.units):
        return 0
    if rule.words and not hits and rule.units and not rule.device_class:
        return 0
    # A longer (more specific) keyword beats "state" or "status".
    score += max((len(w) for w in hits), default=0)
    if entity.get("state") in ("unavailable", "unknown"):
        score -= 2
    if attrs.get("device_class") == "enum":
        score += 1
    return max(score, 0)


def detect(
    entities: list[dict[str, Any]], platform: str | None = None
) -> dict[str, Any]:
    """Fill the roles from a device's entities.

    Returns ``{profile, profile_name, status_only, roles: {role: entity_id|None},
    candidates: {role: [entity_id, ...]}, combo}``. Each entity serves one
    role at most; the best score wins.
    """
    profile = profile_for(platform)
    spec = PROFILES.get(profile or "", {})
    keys: dict[str, tuple[str, ...]] = spec.get("keys", {})
    scored: list[tuple[int, str, str]] = []
    candidates: dict[str, list[str]] = {role: [] for role in ROLES}
    for role in ROLES:
        for entity in entities:
            score = _score(role, entity, keys.get(role, ()))
            if score > 0:
                scored.append((score, role, str(entity["entity_id"])))
        candidates[role] = [
            eid for s, r, eid in sorted(scored, reverse=True) if r == role
        ]
    roles: dict[str, str | None] = dict.fromkeys(ROLES)
    used: set[str] = set()
    for _s, role, eid in sorted(scored, key=lambda x: (-x[0], ROLES.index(x[1]))):
        if roles[role] is None and eid not in used:
            roles[role] = eid
            used.add(eid)
    by_id = {str(e["entity_id"]): e for e in entities}
    return {
        "profile": profile,
        "profile_name": spec.get("name", "Generic"),
        "status_only": bool(spec.get("status_only")),
        "roles": roles,
        "candidates": candidates,
        "combo": is_combo(roles, by_id),
    }


def is_combo(roles: dict[str, str | None], entities: dict[str, dict[str, Any]]) -> bool:
    """A washer-dryer: a drying phase in its job options, or dryer settings."""
    if roles.get("dry_heat") or roles.get("dry_level"):
        return True
    job = entities.get(roles.get("job_state") or "")
    return any(phase_of(o) == "drying" for o in options_of(job))


# --- reading the machine ---


def _norm(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(value or "").lower()).strip("_")


def phase_of(value: Any) -> str:
    """A job/phase value → idle, washing, spinning, drying, finished or paused."""
    v = _norm(value)
    if (
        not v
        or v
        in (
            "none",
            "idle",
            "ready",
            "off",
            "standby",
            "stop",
            "stopped",
            "inactive",
            "power_off",
            "unavailable",
            "unknown",
        )
        or "delay" in v
    ):
        return "idle"
    if any(k in v for k in ("finish", "complete", "done")) or v in ("end", "ended"):
        return "finished"
    if "wrinkle" in v or "anti_crease" in v:
        return "finished"  # clothes are dry; it only tumbles now and then
    if "pause" in v:
        return "paused"
    if "dry" in v or "cool" in v:
        return "drying"
    if "spin" in v:
        return "spinning"
    return "washing"


def machine_running(value: Any) -> bool | None:
    """A machine state → running (True), stopped (False) or unknown (None)."""
    v = _norm(value)
    if v in ("", "unavailable", "unknown"):
        return None
    if (
        v in ("run", "running", "on", "active", "program_running", "busy", "in_use")
        or "run" in v
    ):
        return True
    return "pause" in v  # a paused cycle hasn't finished


# --- writing settings ---

SCALES: dict[str, list[str]] = {
    "water_temperature": ["tap_cold", "cold", "warm", "hot", "extra_hot"],
    "spin": ["no_spin", "extra_low", "low", "medium", "high", "extra_high"],
    "soil": ["extra_light", "light", "normal", "heavy", "extra_heavy"],
    "amount": ["none", "less", "standard", "extra"],
    "dry_heat": ["none", "low", "medium", "high"],
    "dry_level": ["damp", "less", "normal", "more", "very"],
}
SYNONYMS: dict[str, dict[str, tuple[str, ...]]] = {
    "water_temperature": {
        "tap_cold": ("tap_cold", "tap", "eco", "cold_tap"),
        "cold": ("cold", "cool", "cold_wash"),
        "warm": ("warm",),
        "hot": ("hot",),
        "extra_hot": ("extra_hot", "very_hot", "sanitize", "sanitise", "allergen"),
    },
    "spin": {
        "no_spin": ("no_spin", "none", "off", "rinse_hold"),
        "extra_low": ("extra_low", "very_low", "minimum"),
        "low": ("low",),
        "medium": ("medium", "mid", "normal"),
        "high": ("high",),
        "extra_high": ("extra_high", "very_high", "max", "maximum"),
    },
    "soil": {
        "extra_light": ("extra_light", "very_light"),
        "light": ("light",),
        "normal": ("normal", "medium", "standard"),
        "heavy": ("heavy",),
        "extra_heavy": ("extra_heavy", "very_heavy", "max"),
    },
    "amount": {
        "none": ("none", "off", "no"),
        "less": ("less", "low", "light", "little"),
        "standard": ("standard", "normal", "medium", "auto", "regular"),
        "extra": ("extra", "more", "high", "max"),
    },
    "dry_heat": {
        "none": ("none", "air", "air_fluff", "no_heat", "off", "cool"),
        "low": ("low", "delicate", "extra_low", "gentle"),
        "medium": ("medium", "mid", "normal", "medium_low", "medium_high"),
        "high": ("high", "extra_high", "max", "hot"),
    },
    "dry_level": {
        "damp": ("damp", "iron", "iron_dry", "damp_dry"),
        "less": ("less", "less_dry", "low", "cupboard_dry_minus"),
        "normal": ("normal", "normal_dry", "cupboard", "cupboard_dry", "standard"),
        "more": ("more", "more_dry", "high", "cupboard_dry_plus"),
        "very": ("very", "very_dry", "extra_dry", "max"),
    },
}
TEMP_C = {"tap_cold": 15, "cold": 30, "warm": 40, "hot": 60, "extra_hot": 90}
SCALE_OF_ROLE = {
    "water_temperature": "water_temperature",
    "spin": "spin",
    "soil": "soil",
    "detergent": "amount",
    "softener": "amount",
    "dry_heat": "dry_heat",
    "dry_level": "dry_level",
}


def _scale_index(scale: str, option: str) -> int | None:
    o = _norm(option)
    for i, value in enumerate(SCALES[scale]):
        if o == value or o in SYNONYMS[scale][value]:
            return i
    for i, value in enumerate(SCALES[scale]):
        if any(
            o.endswith("_" + s) or o.startswith(s + "_")
            for s in SYNONYMS[scale][value]
            if len(s) > 3
        ):
            return i
    return None


def match_option(
    scale: str, value: Any, options: list[str], *, at_most: bool = False
) -> str | None:
    """Our value on a scale → one of the entity's own options.

    Exact name, then a synonym, then (temperatures) the nearest number, then
    the nearest position on the scale. ``at_most`` never goes above the value
    (dryer heat: never hotter than asked).
    """
    if value in (None, "") or not options or scale not in SCALES:
        return None
    want = _norm(value)
    if want not in SCALES[scale]:
        return None
    for opt in options:
        if _norm(opt) == want:
            return opt
    target = SCALES[scale].index(want)
    placed = [
        (i, opt) for opt in options if (i := _scale_index(scale, opt)) is not None
    ]
    for i, opt in placed:
        if i == target:
            return opt
    if scale == "water_temperature":
        numeric = [
            (int(m.group()), opt) for opt in options if (m := re.search(r"\d+", opt))
        ]
        if numeric:
            goal = TEMP_C[want]
            fits = [n for n in numeric if not at_most or n[0] <= goal] or numeric
            return min(fits, key=lambda n: abs(n[0] - goal))[1]
    if scale == "spin" and not placed:
        numeric = sorted(
            (int(m.group()), opt) for opt in options if (m := re.search(r"\d+", opt))
        )
        if numeric:
            pos = round(target / (len(SCALES[scale]) - 1) * (len(numeric) - 1))
            return numeric[pos][1]
    if not placed:
        return None
    fits = [p for p in placed if not at_most or p[0] <= target] or placed
    return min(fits, key=lambda p: (abs(p[0] - target), -p[0]))[1]


def setting_calls(
    roles: dict[str, str | None],
    entities: dict[str, dict[str, Any]],
    wash: dict[str, Any],
    dry: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Service calls that put the bin's settings on the machine.

    Only roles that are mapped, writable and present in the settings; values
    are matched to each entity's own options; nothing that's already set.
    ``[{domain, service, data, role, value}]``.
    """
    calls: list[dict[str, Any]] = []
    values: dict[str, Any] = {
        "water_temperature": wash.get("water_temperature"),
        "spin": wash.get("spin"),
        "soil": wash.get("soil"),
        "detergent": wash.get("detergent"),
        "softener": wash.get("softener"),
        "bubble_soak": wash.get("bubble_soak"),
        "extra_rinse": wash.get("extra_rinse"),
        "wrinkle_prevent": wash.get("wrinkle_prevent"),
    }
    if dry:
        values.update(dry_heat=dry.get("heat"), dry_level=dry.get("dryness"))
    for role, value in values.items():
        eid = roles.get(role)
        if not eid or value is None or eid not in entities:
            continue
        entity = entities[eid]
        domain = _domain(entity)
        current = entity.get("state")
        if current in ("unavailable",):
            continue
        if domain == "switch" and isinstance(value, bool):
            if (current == "on") != value:
                calls.append(
                    {
                        "domain": "switch",
                        "service": "turn_on" if value else "turn_off",
                        "data": {"entity_id": eid},
                        "role": role,
                        "value": value,
                    }
                )
        elif domain == "select" and role in SCALE_OF_ROLE:
            option = match_option(
                SCALE_OF_ROLE[role],
                value,
                options_of(entity),
                at_most=role == "dry_heat",
            )
            if option is not None and option != current:
                calls.append(
                    {
                        "domain": "select",
                        "service": "select_option",
                        "data": {"entity_id": eid, "option": option},
                        "role": role,
                        "value": option,
                    }
                )
        elif domain == "select" and role == "extra_rinse" and isinstance(value, bool):
            opts = options_of(entity)
            option = next(
                (o for o in opts if (_norm(o) not in ("none", "off", "0")) == value),
                None,
            )
            if option is not None and option != current:
                calls.append(
                    {
                        "domain": "select",
                        "service": "select_option",
                        "data": {"entity_id": eid, "option": option},
                        "role": role,
                        "value": option,
                    }
                )
    return calls


def start_call(
    roles: dict[str, str | None], entities: dict[str, dict[str, Any]]
) -> dict[str, Any] | None:
    """The call that starts the machine remotely (if it can and is allowed)."""
    remote = entities.get(roles.get("remote_control") or "")
    if remote is None or str(remote.get("state")).lower() not in (
        "on",
        "true",
        "enabled",
        "allowed",
    ):
        return None
    eid = roles.get("start")
    entity = entities.get(eid or "")
    if entity is None:
        return None
    if _domain(entity) == "button":
        return {"domain": "button", "service": "press", "data": {"entity_id": eid}}
    option = next((o for o in options_of(entity) if _norm(o) in ("run", "start")), None)
    if option is None:
        return None
    return {
        "domain": "select",
        "service": "select_option",
        "data": {"entity_id": eid, "option": option},
    }

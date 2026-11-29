"""Washer and dryer settings, load plans and loads (v0.3.8).

* Every **wash bin** carries washer settings (cycle, water temperature, spin,
  soil, detergent, softener / bleach compartment, bubble soak, extra rinse,
  wrinkle prevent, expected cycle length, handling notes). Every **dry type**
  carries dryer settings (machine: heat, dryness, time; or hang / lay flat /
  drip-dry instructions). Sensible defaults come from the zone's name.
* **Drying is per garment.** A bin defines only how it's washed; each
  garment's own dry type decides how it's dried. A load is split by dry type:
  "Dry in machine: 9 (Low, Normal dry)" and "Take out before drying: 3".
* On a **washer-dryer combo** the machine-dry group uses the gentlest heat and
  dryness among its garments' dry types, never hotter than any garment allows.
* A **load** runs washing → (take out) → drying → done, driven by the linked
  appliance's job/phase and machine state, a power sensor, or a timer from
  the bin's expected cycle length (manual mode: "Start load" / "Load done").
* After the job: machine-dried garments are clean (put away state, location
  ``laundry``: "Clean, not put away yet"); hang / lay-flat garments are
  "drying" with their dry type until tapped or marked dry.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
import re
from typing import TYPE_CHECKING, Any

import attr
from homeassistant.core import Event, EventStateChangedData, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.event import (
    async_track_point_in_utc_time,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util
from homeassistant.util.ulid import ulid_now

from . import appliance
from .appliance import ROLES, SCALES
from .const import (
    DOMAIN,
    PANEL_URL,
    STATE_DRYING,
    STATE_IN_WASH,
    STATE_PUT_AWAY,
    STATION_LAUNDRY,
    SUBENTRY_DRY_TYPE,
    SUBENTRY_WASH_BIN,
)

if TYPE_CHECKING:
    from .hub import LaundryHub
    from .models import Garment, Zone

_LOGGER = logging.getLogger(__name__)

MODES = ("manual", "device", "power", "off")
METHODS = ("machine", "hang", "flat", "drip")
METHOD_LABEL = {
    "machine": "dry in machine",
    "hang": "hang",
    "flat": "lay flat",
    "drip": "drip-dry",
}
HEAT_LABEL = {"none": "No heat", "low": "Low", "medium": "Medium", "high": "High"}
DRYNESS_LABEL = {
    "damp": "Damp dry",
    "less": "Less dry",
    "normal": "Normal dry",
    "more": "More dry",
    "very": "Very dry",
}
PHASES = ("washing", "drying", "done")
DEFAULT_DRY_MINUTES = 60
MIN_CANDIDATE_ROLES = 4  # v0.3.13: below this a device is "Other devices"
POWER_THRESHOLD = 15.0  # W (v0.3.11: 5 W false-triggered on an idling circuit)
IDLE_CEILING = 50.0  # W: readings below this outside the run count as idle
IDLE_FACTOR = 3  # running threshold proposal = max(3 x idle peak, 15 W)
IDLE_SAMPLES = 120
OFFLINE_AFTER = timedelta(minutes=10)  # v0.3.9: then fall back to manual
CONNECTION_CHECK = timedelta(minutes=1)
AUTOLINK_TRIES = 30  # v0.3.9: look for a washer for the first 30 minutes
ACTION_PREFIX = "LH_LOAD"
OFFLINE_TEXT = "Washer not connected — settings shown as instructions"
POWER_OFF_MINUTES = 5  # default quiet period (Settings → Washer)
POWER_DRY_WATTS = 700.0  # v0.3.10: sustained draw that means "drying" on a combo
DRY_SUSTAIN = timedelta(minutes=5)  # longer than a final spin's burst
SPIN_AFTER = timedelta(minutes=15)  # a drop only counts after this long running
POWER_BACKUP = timedelta(minutes=30)  # combo + power: the timer is only a backup
CURVE_MAX = 3000  # v0.3.11: power samples kept per load (for calibration)
CALIBRATE_SHARE = 0.8  # proposed drying level = 80% of the median drying draw
LIKELY_POWER = (
    "wash",
    "laundry",
    "dryer",
    "plug",
    "outlet",
    "clamp",
    "ct",
    "circuit",
    "span",
)

WASH_FIELDS: dict[str, Any] = {
    "cycle": str,
    "water_temperature": SCALES["water_temperature"],
    "spin": SCALES["spin"],
    "soil": SCALES["soil"],
    "detergent": SCALES["amount"],
    "softener": SCALES["amount"],
    "bubble_soak": bool,
    "extra_rinse": bool,
    "wrinkle_prevent": bool,
    "cycle_minutes": int,
    "notes": str,
}
DRY_FIELDS: dict[str, Any] = {
    "method": list(METHODS),
    "cycle": str,
    "heat": SCALES["dry_heat"],
    "dryness": SCALES["dry_level"],
    "minutes": int,
    "instructions": str,
}


def _base_wash(**kw: Any) -> dict[str, Any]:
    return {
        "cycle": "Normal",
        "water_temperature": "cold",
        "spin": "high",
        "soil": "normal",
        "detergent": "standard",
        "softener": "none",
        "bubble_soak": False,
        "extra_rinse": False,
        "wrinkle_prevent": False,
        "cycle_minutes": 60,
        "notes": "",
        **kw,
    }


def wash_defaults(name: str) -> dict[str, Any]:
    """Sensible washer settings from a bin's name."""
    n = name.lower()
    if any(w in n for w in ("delicate", "hand", "gentle", "wool", "lingerie")):
        return _base_wash(
            cycle="Delicates",
            spin="low",
            soil="light",
            detergent="less",
            cycle_minutes=45,
            notes="Mesh bag; inside out",
        )
    if any(w in n for w in ("towel", "bedding", "sheet", "linen")):
        return _base_wash(
            cycle="Bedding",
            water_temperature="hot",
            spin="extra_high",
            extra_rinse=True,
            cycle_minutes=75,
            notes="",
        )
    if "red" in n:
        return _base_wash(
            spin="medium",
            cycle_minutes=60,
            notes="Wash with like colours; new reds alone the first few times",
        )
    if any(w in n for w in ("white", "light")):
        return _base_wash(
            water_temperature="warm",
            softener="standard",
            cycle_minutes=65,
            notes="Bleach compartment only for whites",
        )
    if any(w in n for w in ("dark", "black")):
        return _base_wash(
            spin="medium", cycle_minutes=60, notes="Inside out; wash with like colours"
        )
    if any(w in n for w in ("color", "colour", "bright")):
        return _base_wash(
            spin="medium", cycle_minutes=60, notes="Wash with like colours"
        )
    if any(w in n for w in ("sport", "athletic", "gym")):
        return _base_wash(
            cycle="Active wear",
            spin="medium",
            extra_rinse=True,
            cycle_minutes=50,
            notes="Inside out; no softener",
        )
    return _base_wash()


def dry_defaults(name: str) -> dict[str, Any]:
    """Sensible dryer settings from a dry type's name."""
    n = name.lower()
    base = {
        "cycle": "",
        "heat": None,
        "dryness": None,
        "minutes": None,
        "instructions": "",
    }
    if "flat" in n:
        return {
            **base,
            "method": "flat",
            "instructions": "Lay flat on a towel or rack; reshape while damp",
        }
    if "drip" in n:
        return {
            **base,
            "method": "drip",
            "instructions": "Drip-dry on a hanger over the tub",
        }
    if any(w in n for w in ("hang", "line", "rod", "rack", "air")):
        return {
            **base,
            "method": "hang",
            "instructions": "Hang on a hanger; straighten seams and collar",
        }
    if any(w in n for w in ("delicate", "low")):
        return {
            **base,
            "method": "machine",
            "cycle": "Delicates",
            "heat": "low",
            "dryness": "less",
            "minutes": 40,
        }
    return {
        **base,
        "method": "machine",
        "cycle": "Normal",
        "heat": "medium",
        "dryness": "normal",
        "minutes": 60,
    }


def _validate(fields: dict[str, Any], raw: dict[str, Any]) -> dict[str, Any]:
    from .hub import validation_error  # noqa: PLC0415

    out: dict[str, Any] = {}
    for key, value in raw.items():
        kind = fields.get(key)
        if kind is None:
            raise validation_error(
                "invalid_setting", f"Unknown setting {key}", setting=key
            )
        if value is None:
            out[key] = None
        elif kind is bool:
            out[key] = bool(value)
        elif kind is int:
            try:
                out[key] = max(1, min(600, int(value)))
            except (TypeError, ValueError) as err:
                raise validation_error(
                    "invalid_setting", f"{key} must be minutes", setting=key
                ) from err
        elif kind is str:
            out[key] = str(value)[:200]
        elif str(value) in kind:
            out[key] = str(value)
        else:
            raise validation_error(
                "invalid_setting", f"{value} isn't a valid {key}", setting=key
            )
    return out


def device_entry_id(device: Any) -> str | None:
    """A device's config entry, without the deprecated ``config_entries``.

    ``config_entry_id`` on current cores; on older cores (before it existed)
    the ``primary_config_entry`` field. Never reads deprecated properties.
    """
    entry_id = getattr(device, "config_entry_id", None)
    if entry_id is None:
        try:
            fields = attr.fields_dict(type(device))
        except (TypeError, attr.exceptions.NotAnAttrsClassError):
            fields = {}
        if "primary_config_entry" in fields:
            entry_id = getattr(device, "primary_config_entry", None)
    return entry_id


def _devices(hass: Any, dev_reg: dr.DeviceRegistry, *, skip: str) -> list[Any]:
    """Every device, by config entry (not ``registry.devices`` as a mapping)."""
    seen: dict[str, Any] = {}
    for entry in hass.config_entries.async_entries():
        if entry.entry_id == skip:
            continue  # Laundry Hub's own device(s)
        for device in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
            if device_entry_id(device) == skip:
                continue
            seen.setdefault(device.id, device)
    return list(seen.values())


def _maker(device: Any) -> dict[str, Any]:
    """Manufacturer and model, without the child-device compatibility path."""
    if not isinstance(device, dr.DeviceEntry):
        return {"manufacturer": None, "model": None}
    return {"manufacturer": device.manufacturer, "model": device.model}


class Laundry:
    """Settings, the washer link and loads."""

    def __init__(self, hub: LaundryHub) -> None:
        """Initialize."""
        self.hub = hub
        self._unsubs: list[Any] = []
        self._timer: Any = None
        self._power_low_since: datetime | None = None
        self._power_timer: Any = None
        self._dry_since: datetime | None = None
        self._dry_timer: Any = None
        # v0.3.9: the washer's connection.
        self._offline_since: datetime | None = None
        self._autolink_tries = 0
        self._redetect: dict[str, Any] = {"devices": [], "power_sensors": []}
        self._check_unsub: Any = None

    # --- settings ----------------------------------------------------------------

    def settings(self, zone: Zone) -> dict[str, Any]:
        """A zone's settings: stored values over the defaults for its name."""
        stored = self.hub.catalog.zone_settings.get(zone.id) or {}
        base = (
            wash_defaults(zone.name)
            if zone.type == SUBENTRY_WASH_BIN
            else dry_defaults(zone.name)
        )
        return {
            **base,
            **{k: v for k, v in stored.items() if k in base or k == "method"},
        }

    def set_settings(self, zone: Zone, raw: dict[str, Any]) -> dict[str, Any]:
        """Change some of a zone's settings (``None`` clears back to the default)."""
        fields = WASH_FIELDS if zone.type == SUBENTRY_WASH_BIN else DRY_FIELDS
        clean = _validate(fields, raw)
        stored = dict(self.hub.catalog.zone_settings.get(zone.id) or {})
        for key, value in clean.items():
            if value is None:
                stored.pop(key, None)
            else:
                stored[key] = value
        self.hub.catalog.zone_settings[zone.id] = stored
        self.hub.catalog.schedule_save()
        self.hub.notify_changed()
        return self.settings(zone)

    def method(self, dry_type: str | None) -> str:
        """How a dry type dries: machine, hang, flat or drip."""
        zone = self._zone(dry_type, SUBENTRY_DRY_TYPE)
        return str(self.settings(zone)["method"]) if zone else "hang"

    def _zone(self, zone_id: Any, kind: str) -> Zone | None:
        return next((z for z in self.hub.zones_of(kind) if z.id == zone_id), None)

    @staticmethod
    def wash_summary(s: dict[str, Any]) -> str:
        """One line: cycle, temperature, spin, soil, detergent and extras."""
        parts = [s.get("cycle") or "Normal"]
        if s.get("water_temperature"):
            parts.append(str(s["water_temperature"]).replace("_", " ").capitalize())
        if s.get("spin"):
            parts.append(f"{str(s['spin']).replace('_', ' ')} spin".capitalize())
        if s.get("soil") and s["soil"] != "normal":
            parts.append(f"{str(s['soil']).replace('_', ' ')} soil".capitalize())
        if s.get("detergent"):
            parts.append(f"Detergent {s['detergent']}")
        if s.get("softener") and s["softener"] != "none":
            parts.append(f"Softener/bleach {s['softener']}")
        for key, label in (
            ("bubble_soak", "Bubble soak"),
            ("extra_rinse", "Extra rinse"),
            ("wrinkle_prevent", "Wrinkle prevent"),
        ):
            if s.get(key):
                parts.append(label)
        return " · ".join(parts)

    @staticmethod
    def dry_summary(s: dict[str, Any]) -> str:
        """One line: heat, dryness and minutes, or the air-dry instructions."""
        if s.get("method") != "machine":
            return (
                s.get("instructions")
                or METHOD_LABEL.get(str(s.get("method")), "").capitalize()
            )
        bits = [
            HEAT_LABEL.get(str(s.get("heat")), ""),
            DRYNESS_LABEL.get(str(s.get("dryness")), ""),
        ]
        if s.get("minutes"):
            bits.append(f"{s['minutes']} min")
        return " · ".join(b for b in bits if b)  # v0.3.12: like the bins

    # --- the plan ---------------------------------------------------------------------

    def bin_garments(self, wash_bin: str) -> list[Garment]:
        """Active garments in the wash in this bin."""
        return [
            g
            for g in self.hub.catalog.garments.values()
            if g.state == STATE_IN_WASH
            and g.wash_bin == wash_bin
            and g.lifecycle == "active"
        ]

    def plan(
        self, wash_bin: str, garments: list[Garment] | None = None
    ) -> dict[str, Any]:
        """Group a bin's load by dry type; the combo's gentlest common heat."""
        zone = self.hub.resolve_zone(wash_bin, SUBENTRY_WASH_BIN)
        items = garments if garments is not None else self.bin_garments(zone.id)
        wash = self.settings(zone)
        groups: dict[str, list[Garment]] = {}
        for g in items:
            groups.setdefault(g.dry_type, []).append(g)
        machine: list[Garment] = []
        machine_types: list[tuple[Zone, dict[str, Any], list[Garment]]] = []
        take_out: list[dict[str, Any]] = []
        for dry_id, members in sorted(groups.items(), key=lambda kv: -len(kv[1])):
            dz = self._zone(dry_id, SUBENTRY_DRY_TYPE)
            ds = self.settings(dz) if dz else dry_defaults("hang")
            refs = [self._ref(g) for g in members]
            if ds["method"] == "machine":
                machine += members
                machine_types.append((dz, ds, members))  # type: ignore[arg-type]
            else:
                take_out.append(
                    {
                        "dry_type": dry_id,
                        "name": dz.name if dz else "Hang",
                        "method": ds["method"],
                        "instructions": self.dry_summary(ds),
                        "count": len(members),
                        "garments": refs,
                    }
                )
        combo = self.combo_settings(machine_types)
        if machine and self.config().get("combo"):
            combo = {**combo, **self.dry_by_hand(combo)}
        counts: dict[str, int] = {}
        for grp in take_out:
            counts[grp["method"]] = counts.get(grp["method"], 0) + grp["count"]
        take_count = sum(counts.values())
        take_label = ", ".join(f"{METHOD_LABEL[m]} {n}" for m, n in counts.items())
        return {
            "wash_bin": zone.id,
            "name": zone.name,
            "count": len(items),
            "wash": wash,
            "wash_summary": self.wash_summary(wash),
            "notes": wash.get("notes") or "",
            "cycle_minutes": wash.get("cycle_minutes") or 60,
            "machine": {
                "count": len(machine),
                "garments": [self._ref(g) for g in machine],
                **combo,
                "text": f"Dry in machine: {len(machine)}"
                + (f" ({combo['label']})" if combo["label"] else ""),
            },
            "take_out": {
                "count": take_count,
                "groups": take_out,
                "label": take_label,
                "text": f"Take out before drying: {take_count}"
                + (f" — {take_label}" if take_label else ""),
            },
            "suggested": sum(1 for g in items if g.care_status == "to_confirm"),
            "combo": bool(self.config().get("combo")),
            # v0.3.9: the settings as written steps (manual / offline washer).
            "instructions": self.instructions(wash, combo if machine else None),
            "offline": bool(self.config().get("fallback")),
        }

    @staticmethod
    def instructions(wash: dict[str, Any], dry: dict[str, Any] | None) -> list[str]:
        """The bin's settings as steps to set on the machine by hand."""

        def word(value: Any) -> str:
            return str(value).replace("_", " ").capitalize() if value else "—"

        lines = [
            f"Cycle: {wash.get('cycle') or 'Normal'}",
            f"Water temperature: {word(wash.get('water_temperature'))}",
            f"Spin: {word(wash.get('spin'))}",
            f"Soil level: {word(wash.get('soil'))}",
            f"Detergent: {word(wash.get('detergent'))}",
            f"Softener / bleach compartment: {word(wash.get('softener'))}",
        ]
        extras = [
            label
            for key, label in (
                ("bubble_soak", "bubble soak"),
                ("extra_rinse", "extra rinse"),
                ("wrinkle_prevent", "wrinkle prevent"),
            )
            if wash.get(key)
        ]
        lines.append(f"Options: {', '.join(extras)}" if extras else "Options: none")
        if dry and dry.get("label"):
            lines.append(f"Dry (washer-dryer or dryer): {dry['label']}")
        if wash.get("notes"):
            lines.append(f"Before washing: {wash['notes']}")
        return lines

    def dry_by_hand(self, combo: dict[str, Any]) -> dict[str, Any]:
        """v0.3.13: drying the washer-dryer can't take, as steps to set by hand.

        True unless a linked washer exposes a dryer heat, dryness or dry-time
        role (e.g. Heather's SmartThings washer exposes none).
        """
        cfg = self.config()
        settable = (
            cfg["mode"] == "device"
            and not cfg.get("status_only")
            and not cfg.get("fallback")
            and any(cfg["roles"].get(r) for r in ("dry_heat", "dry_level", "dry_time"))
        )
        if settable:
            return {"by_hand": False, "hand_text": ""}
        bits = [HEAT_LABEL.get(str(combo.get("heat")), ""),
                DRYNESS_LABEL.get(str(combo.get("dryness")), "")]  # fmt: skip
        if combo.get("minutes"):
            bits.append(f"{combo['minutes']} min")
        return {
            "by_hand": True,
            "hand_text": "Set drying on the washer: "
            + " · ".join(b for b in bits if b),
        }

    def _ref(self, g: Garment) -> dict[str, Any]:
        confirmed = self.hub.care.confirmed_fields(g)
        return {
            "id": g.id,
            "name": g.name,
            "owner": g.owner,
            "dry_type": g.dry_type,
            "photo": g.photos[0] if g.photos else None,
            # v0.3.9: "(suggested)" while any of its care isn't confirmed.
            "suggested": not all(confirmed.values()),
        }

    def combo_settings(
        self, machine_types: list[tuple[Any, dict[str, Any], list[Garment]]]
    ) -> dict[str, Any]:
        """The gentlest heat and dryness among the machine-dry garments' dry types."""
        if not machine_types:
            return {
                "heat": None,
                "dryness": None,
                "minutes": None,
                "label": "",
                "reason": "",
            }
        heats = SCALES["dry_heat"]
        levels = SCALES["dry_level"]

        def idx(scale: list[str], value: Any, default: int) -> int:
            return scale.index(value) if value in scale else default

        heat_i = min(idx(heats, s.get("heat"), 2) for _z, s, _g in machine_types)
        level_i = min(idx(levels, s.get("dryness"), 2) for _z, s, _g in machine_types)
        minutes = max(
            (
                int(s.get("minutes") or DEFAULT_DRY_MINUTES)
                for _z, s, _g in machine_types
            )
        )
        heat, level = heats[heat_i], levels[level_i]
        reason = ""
        hottest = max(idx(heats, s.get("heat"), 2) for _z, s, _g in machine_types)
        if hottest > heat_i:
            limiting = [
                g
                for _z, s, gs in machine_types
                if idx(heats, s.get("heat"), 2) == heat_i
                for g in gs
            ]
            names = [g.name for g in limiting[:2]]
            more = len(limiting) - len(names)
            reason = f"{HEAT_LABEL[heat]} because of the {' and the '.join(names)}" + (
                f" (+{more} more)" if more > 0 else ""
            )
        elif len(machine_types) == 1:
            only = machine_types[0][0]
            reason = f"All {only.name if only else 'machine dry'}"
        return {
            "heat": heat,
            "dryness": level,
            "minutes": minutes,
            "label": f"{HEAT_LABEL[heat]}, {DRYNESS_LABEL[level]}",
            "reason": reason,
        }

    # --- the washer link -------------------------------------------------------------

    def config(self) -> dict[str, Any]:
        """The washer link (manual unless set up)."""
        stored = self.hub.catalog.washer or {}
        cfg = {
            "mode": "manual",
            "device_id": None,
            "device_name": None,
            "profile": None,
            "profile_name": None,
            "status_only": False,
            "roles": dict.fromkeys(ROLES),
            "combo": False,
            "apply_settings": True,
            "remote_start": False,
            "power_entity": None,
            "power_threshold": POWER_THRESHOLD,
            "power_quiet_minutes": POWER_OFF_MINUTES,  # v0.3.10
            "power_dry_watts": POWER_DRY_WATTS,  # v0.3.10
            "calibrate_next": False,  # v0.3.11: measure drying in the next load
            "calibration": None,  # v0.3.11: a proposal waiting for confirmation
            "fallback": None,  # v0.3.9: {since, previous_mode, device_name}
            **stored,
        }
        cfg["roles"] = appliance.dedupe_roles(cfg.get("roles") or {})  # v0.3.13
        # v0.3.14: a timestamp saved as Time remaining (or a non-timestamp as
        # Completion time) is dropped; Time remaining is then calculated.
        for role in appliance.TYPED_ROLES:
            eid = cfg["roles"].get(role)
            st = self.hub.hass.states.get(eid) if eid else None
            if st is not None and not appliance.fits_role(role, dict(st.attributes)):
                cfg["roles"][role] = None
        # v0.3.11: the old 5 W default (saved with every config) false-triggers
        # on an idling circuit; only a value someone set by hand is kept.
        if cfg.get("power_threshold") == 5.0 and not cfg.get("threshold_set"):
            cfg["power_threshold"] = POWER_THRESHOLD
        return cfg

    def set_config(self, changes: dict[str, Any]) -> dict[str, Any]:
        """Change the washer link (a new device fills its roles)."""
        from .hub import validation_error  # noqa: PLC0415

        cfg = self.config()
        if "mode" in changes and changes["mode"] not in MODES:
            raise validation_error(
                "invalid_mode", f"{changes['mode']} isn't a washer mode"
            )
        if "roles" in changes:
            roles = dict(cfg["roles"])
            for role, eid in (changes.pop("roles") or {}).items():
                if role not in ROLES:
                    raise validation_error(
                        "invalid_role", f"Unknown role {role}", role=role
                    )
                roles[role] = eid or None
            # v0.3.14: Time remaining takes a duration, Completion time a timestamp.
            for role in appliance.TYPED_ROLES:
                eid = roles.get(role)
                st = self.hub.hass.states.get(eid) if eid else None
                if st is not None and not appliance.fits_role(
                    role, dict(st.attributes)
                ):
                    raise validation_error(
                        "invalid_role_entity",
                        (
                            "Time remaining needs a duration sensor "
                            "(minutes, seconds or hours)"
                        )
                        if role == "time_remaining"
                        else "Completion time needs a timestamp sensor",
                        role=role,
                        entity=eid,
                    )
            # v0.3.13: one entity, one role (unless the pair may share).
            for role, eid in roles.items():
                for other, oeid in roles.items():
                    if (
                        eid
                        and other != role
                        and oeid == eid
                        and not appliance.can_share(role, other)
                    ):
                        raise validation_error(
                            "duplicate_role",
                            f"{eid} is already used for {appliance.ROLE_LABELS[other]}",
                            entity=eid,
                        )
            cfg["roles"] = roles
        if changes.get("device_id") and changes["device_id"] != cfg.get("device_id"):
            found = self.detect(changes["device_id"])
            cfg.update(
                profile=found["profile"],
                profile_name=found["profile_name"],
                status_only=found["status_only"],
                roles=found["roles"],
                combo=found["combo"],
                device_name=found["device"]["name"],
            )
        for key in (
            "mode",
            "device_id",
            "combo",
            "apply_settings",
            "remote_start",
            "power_entity",
            "power_threshold",
            "power_quiet_minutes",
            "power_dry_watts",
        ):
            if key in changes:
                cfg[key] = changes[key]
        # v0.3.12: only a real power sensor (device class power, W/kW).
        if changes.get("power_entity") and not self.is_power_sensor(
            self.hub.hass.states.get(changes["power_entity"])
        ):
            raise validation_error(
                "invalid_power_sensor",
                "Choose a power sensor (a sensor measuring W or kW)",
                entity=changes["power_entity"],
            )
        if "power_threshold" in changes:
            cfg["threshold_set"] = True  # chosen by hand: kept as is
        if {"mode", "device_id", "roles", "power_entity"} & set(changes):
            cfg["fallback"] = None  # set up again by hand
            self._offline_since = None
        self.hub.catalog.washer = cfg
        self.hub.catalog.schedule_save()
        self._listen()
        self.hub.notify_changed()
        return self.config_view()

    def config_view(self) -> dict[str, Any]:
        """The washer link with role labels and the machine status."""
        cfg = self.config()
        return {
            **cfg,
            "role_labels": appliance.ROLE_LABELS,
            **(self.roles_summary(cfg["roles"]) if cfg.get("device_id") else {}),
            "status": self.machine_status(),
            # v0.3.9: pause / resume buttons, the offline banner and re-detect.
            "can_pause": self.can_pause(),
            "can_resume": self.can_resume(),
            # v0.3.12: the picker's list (power mode only; members don't get it).
            "power_candidates": self.power_sensors() if cfg["mode"] == "power" else [],
            # v0.3.11: admins only (members' views say False).
            "remote_start_allowed": self.remote_start_allowed(cfg),
            "offline_text": OFFLINE_TEXT if cfg.get("fallback") else None,
            "redetect": self._redetect if cfg.get("fallback") else None,
        }

    def _device_entities(self, device_id: str) -> list[dict[str, Any]]:
        reg = er.async_get(self.hub.hass)
        out = []
        for entry in er.async_entries_for_device(reg, device_id):
            if entry.disabled_by is not None:
                continue
            state = self.hub.hass.states.get(entry.entity_id)
            out.append(
                {
                    "entity_id": entry.entity_id,
                    "translation_key": entry.translation_key,
                    "original_name": entry.original_name,
                    "name": entry.name,
                    "platform": entry.platform,
                    "state": state.state if state else None,
                    "attributes": dict(state.attributes) if state else {},
                }
            )
        return out

    def detect(self, device_id: str) -> dict[str, Any]:
        """Inspect an appliance device and fill the roles."""
        from .hub import validation_error  # noqa: PLC0415

        device = dr.async_get(self.hub.hass).async_get(device_id)
        if device is None:
            raise validation_error("unknown_device", "That device no longer exists")
        entities = self._device_entities(device_id)
        platform = next((e["platform"] for e in entities if e.get("platform")), None)
        found = appliance.detect(entities, platform)
        dev_name = device.name_by_user or device.name or "Washer"
        by_entity = {eid: role for role, eid in found["roles"].items() if eid}
        return {
            **found,
            **self.roles_summary(found["roles"]),
            "device": {"id": device_id, "name": dev_name, **_maker(device)},
            "entities": [
                {
                    "entity_id": e["entity_id"],
                    "name": self._entity_label(
                        e, dev_name, by_entity.get(e["entity_id"])
                    ),
                    "options": appliance.options_of(e),
                }
                for e in entities
            ],
        }

    @staticmethod
    def _entity_label(entity: dict[str, Any], device: str, role: str | None) -> str:
        """Its friendly name; with no name of its own, "Washer · Start"."""
        if entity.get("original_name") or entity.get("name"):
            friendly = (entity.get("attributes") or {}).get("friendly_name")
            return str(friendly or entity.get("name") or entity["original_name"])
        what = appliance.ROLE_LABELS.get(role or "", "").split(" (")[0] or (
            str(entity["entity_id"]).split(".")[0].replace("_", " ").title()
        )
        return f"{device} · {what}"

    @staticmethod
    def roles_summary(roles: dict[str, str | None]) -> dict[str, Any]:
        """v0.3.14: e.g. 14 of 19 roles filled · 1 calculated · 4 not available."""
        filled = [r for r in appliance.ROLES if roles.get(r)]
        derived = [
            {"role": r, "from": src, "label": appliance.ROLE_LABELS[r],
             "text": f"Calculated from {appliance.ROLE_LABELS[src]}"}
            for r, src in appliance.DERIVED.items()
            if not roles.get(r) and roles.get(src)
        ]  # fmt: skip
        derived_roles = {d["role"] for d in derived}
        missing = [
            appliance.ROLE_LABELS[r]
            for r in appliance.ROLES
            if not roles.get(r) and r not in derived_roles
        ]
        total = len(appliance.ROLES)
        return {
            "roles_filled": len(filled),
            "roles_total": total,
            "roles_derived": derived,
            "roles_missing": missing,
            "roles_text": " · ".join(
                [f"{len(filled)} of {total} roles filled"]
                + ([f"{len(derived)} calculated"] if derived else [])
                + ([f"{len(missing)} not available"] if missing else [])
            ),
        }

    def devices(self, *, everything: bool = False) -> list[dict[str, Any]]:
        """Devices that may be a washer or dryer (for the picker).

        v0.3.13: never Laundry Hub's own device(s) or media players; a device
        is a *candidate* when it has a washer signal (a machine-state or job
        role, or "washer"/"dryer" in its model or entity names) and fills at
        least 4 roles. Best first. ``everything`` keeps the non-candidates
        (shown under "Other devices").
        """
        dev_reg = dr.async_get(self.hub.hass)
        reg = er.async_get(self.hub.hass)
        words = ("wash", "dryer", "laundry", "washer")
        signal_words = ("washer", "dryer", "washing", "laundry_machine")
        out = []
        for device in _devices(self.hub.hass, dev_reg, skip=self.hub.entry.entry_id):
            entries = er.async_entries_for_device(reg, device.id)
            if not entries:
                continue
            if all(e.domain == "media_player" for e in entries):
                continue  # speakers named "Laundry"
            if any(
                e.platform == DOMAIN or "laundry_hub" in e.entity_id for e in entries
            ):
                continue  # Laundry Hub itself (incl. its HACS update entity)
            label = device.name_by_user or device.name or ""
            model = _maker(device)["model"] or ""
            name = f"{label} {model}".lower()
            ids = " ".join(e.entity_id for e in entries)
            platforms = {e.platform for e in entries}
            if not (
                any(w in name + ids for w in words)
                or platforms & set(appliance.PROFILES)
            ):
                continue
            profile = next(
                (
                    appliance.profile_for(p)
                    for p in platforms
                    if appliance.profile_for(p)
                ),
                None,
            )
            found = appliance.detect(
                self._device_entities(device.id), next(iter(platforms), None)
            )
            filled = sum(1 for v in found["roles"].values() if v)
            signal = any(
                found["roles"].get(r) for r in appliance.WASHER_SIGNAL_ROLES
            ) or any(w in f"{model} {ids}".lower() for w in signal_words)
            candidate = signal and filled >= MIN_CANDIDATE_ROLES
            if not candidate and not everything:
                continue
            out.append({
                "id": device.id,
                "name": device.name_by_user or device.name,
                **_maker(device),
                "profile": profile,
                "integration": (
                    appliance.PROFILES[profile]["name"].split(" (")[0]
                    if profile else self._integration_name(device)
                ),
                "roles_filled": filled,
                "roles_total": len(appliance.ROLES),
                "combo": found["combo"],
                "candidate": candidate,
            })  # fmt: skip
        out.sort(key=lambda d: (-d["roles_filled"], str(d["name"]).lower()))
        return out

    def _integration_name(self, device: Any) -> str:
        entry = self.hub.hass.config_entries.async_get_entry(
            device_entry_id(device) or ""
        )
        return entry.title if entry else "Unknown integration"

    def search(self) -> dict[str, Any]:
        """Find washer: candidates (best first), the other devices, or why none."""
        found = self.devices(everything=True)
        devices = [d for d in found if d["candidate"]]
        others = [d for d in found if not d["candidate"]]
        for i, d in enumerate(devices):
            d["best"] = i == 0
        _LOGGER.debug(
            "Washer search: %d candidate(s): %s",
            len(devices),
            ", ".join(
                f"{d['name']} ({d['integration']}, {d['roles_filled']} roles)"
                for d in devices
            )
            or "none",
        )
        reason = None
        if not devices:
            reason = (
                "No device in Home Assistant looks like a washer: none has a "
                "machine-state or cycle sensor, or washer/dryer in its name, with "
                "at least 4 washer features."
            )
        return {"devices": devices, "others": others, "reason": reason}

    def _entities(self) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for eid in {
            *filter(None, self.config()["roles"].values()),
            self.config().get("power_entity"),
        }:
            if not eid:
                continue
            state = self.hub.hass.states.get(eid)
            out[eid] = {
                "entity_id": eid,
                "state": state.state if state else None,
                "attributes": dict(state.attributes) if state else {},
            }
        return out

    def _role_state(self, role: str) -> str | None:
        eid = self.config()["roles"].get(role)
        state = self.hub.hass.states.get(eid) if eid else None
        return state.state if state else None

    def machine_status(self) -> dict[str, Any]:
        """What the machine says right now (device and power modes)."""
        cfg = self.config()
        if cfg["mode"] == "device":
            job = self._role_state("job_state")
            running = appliance.machine_running(self._role_state("machine_state"))
            phase = (
                appliance.phase_of(job) if job else ("washing" if running else "idle")
            )
            return {
                "running": running,
                "phase": phase,
                "job": job,
                "ends": self._ends(),
            }
        if cfg["mode"] == "power":
            return {
                "running": self._power_running(),
                "phase": None,
                "job": None,
                "ends": None,
            }
        return {"running": None, "phase": None, "job": None, "ends": None}

    def _ends(self) -> str | None:
        stamp = self._role_state("completion_time")
        when = dt_util.parse_datetime(stamp) if stamp else None
        if when is not None:
            return dt_util.as_utc(when).isoformat()
        left = self._role_state("time_remaining")
        try:
            minutes = (
                float(left) if left not in (None, "unknown", "unavailable") else None
            )
        except ValueError:
            minutes = None
        if minutes is not None:
            return (dt_util.utcnow() + timedelta(minutes=minutes)).isoformat()
        return None

    def _watts(self) -> float | None:
        """The power sensor's reading in W (kW converted), or None."""
        cfg = self.config()
        eid = cfg.get("power_entity") or cfg["roles"].get("power")
        state = self.hub.hass.states.get(eid) if eid else None
        try:
            watts = float(state.state) if state else None
        except ValueError:
            return None
        if (
            watts is not None
            and state is not None
            and state.attributes.get("unit_of_measurement") == "kW"
        ):
            watts *= 1000
        return watts

    def _power_running(self) -> bool | None:
        watts = self._watts()
        if watts is None:
            return None
        return watts >= float(self.config().get("power_threshold") or POWER_THRESHOLD)

    @staticmethod
    def is_power_sensor(state: Any) -> bool:
        """A sensor with device class power, in W or kW (v0.3.12)."""
        return bool(
            state is not None
            and state.domain == "sensor"
            and state.attributes.get("device_class") == "power"
            and state.attributes.get("unit_of_measurement") in ("W", "kW")
        )

    def power_sensors(self) -> list[dict[str, Any]]:
        """Live power sensors (device class power, W/kW) for the picker.

        SPAN circuit sensors first (v0.3.11), then likely washer meters (plug,
        clamp, circuit, washer…), then the rest; each with its live watts.
        """
        out = []
        reg = er.async_get(self.hub.hass)
        for st in self.hub.hass.states.async_all("sensor"):
            if st.state in ("unavailable", "unknown") or not self.is_power_sensor(st):
                continue
            text = f"{st.entity_id} {st.attributes.get('friendly_name', '')}".lower()
            words = set(re.split(r"[^a-z0-9]+", text))
            likely = any(w in words or (len(w) > 3 and w in text) for w in LIKELY_POWER)
            entry = reg.async_get(st.entity_id)
            span = "span" in words or bool(entry and "span" in str(entry.platform))
            try:
                watts: float | None = float(st.state)
            except ValueError:
                watts = None
            if watts is not None and st.attributes.get("unit_of_measurement") == "kW":
                watts *= 1000
            out.append({
                "entity_id": st.entity_id,
                "name": st.name,
                "watts": round(watts, 1) if watts is not None else None,
                "source": "span" if span else ("likely" if likely else "other"),
                "likely": likely or span,
                "span": span,
            })  # fmt: skip
        rank = {"span": 0, "likely": 1, "other": 2}
        out.sort(key=lambda p: (rank[str(p["source"])], str(p["name"]).lower()))
        return out[:60]

    @property
    def load(self) -> dict[str, Any] | None:
        """The stored load (None when there is none)."""
        return self.hub.catalog.load

    def _save(self) -> None:
        self.hub.catalog.schedule_save()
        self.hub.notify_changed()

    async def async_start(
        self, wash_bin: str, *, by: str | None = None, remote_start: bool = False
    ) -> dict[str, Any]:
        """Start a load of one bin (garments in the wash in that bin)."""
        from .hub import validation_error  # noqa: PLC0415

        if self.load and self.load.get("phase") != "done":
            raise validation_error(
                "load_running", "A load is already running; finish it first"
            )
        plan = self.plan(wash_bin)
        if not plan["count"]:
            raise validation_error(
                "empty_bin", f"Nothing is in {plan['name']}", name=plan["name"]
            )
        cfg = self.config()
        now = dt_util.utcnow()
        self.hub.catalog.load = {
            "id": ulid_now(),
            "wash_bin": plan["wash_bin"],
            "name": plan["name"],
            "mode": cfg["mode"] if cfg["mode"] != "off" else "manual",
            "combo": bool(cfg.get("combo")),
            "garment_ids": [g["id"] for g in plan["machine"]["garments"]]
            + [g["id"] for grp in plan["take_out"]["groups"] for g in grp["garments"]],
            "machine_ids": [g["id"] for g in plan["machine"]["garments"]],
            "take_out_ids": [
                g["id"] for grp in plan["take_out"]["groups"] for g in grp["garments"]
            ],
            "dry": {
                k: plan["machine"].get(k)
                for k in (
                    "heat",
                    "dryness",
                    "minutes",
                    "label",
                    "reason",
                    "by_hand",
                    "hand_text",
                )
            },
            "started": now.isoformat(),
            "by": by,
            "phase": "washing",
            "wash_ends": (now + timedelta(minutes=plan["cycle_minutes"])).isoformat(),
            "ends": None,
            "seen_running": False,
            "take_out_sent": False,
            "applied": [],
        }
        self.load["ends"] = self._estimate_end()  # type: ignore[index]
        if self.load["mode"] == "device" and not cfg.get("status_only"):  # type: ignore[index]
            await self._apply(plan, remote_start=remote_start)
        self._listen()
        self._save()
        return self.view() or {}

    def _estimate_end(self) -> str | None:
        load = self.load
        if not load:
            return None
        wash_ends = dt_util.parse_datetime(load["wash_ends"])
        if wash_ends is None:
            return None
        if load["machine_ids"] and load["combo"]:
            return (
                wash_ends
                + timedelta(
                    minutes=int(load["dry"].get("minutes") or DEFAULT_DRY_MINUTES)
                )
            ).isoformat()
        return str(load["wash_ends"])

    async def _apply(self, plan: dict[str, Any], *, remote_start: bool = False) -> None:
        """Put the bin's settings (and the combo's dry choice) on the machine."""
        cfg = self.config()
        if not cfg.get("apply_settings"):
            return
        if appliance.machine_running(self._role_state("machine_state")):
            return  # never change a running cycle
        entities = self._entities()
        dry = (
            {"heat": plan["machine"]["heat"], "dryness": plan["machine"]["dryness"]}
            if cfg.get("combo")
            else None
        )
        calls = appliance.setting_calls(cfg["roles"], entities, plan["wash"], dry)
        # v0.3.11: remote start only for an admin who confirmed it, never members.
        if cfg.get("remote_start") and remote_start:
            start = appliance.start_call(cfg["roles"], entities)
            if start:
                calls.append({**start, "role": "start", "value": "start"})
        for call in calls:
            try:
                await self.hub.hass.services.async_call(
                    call["domain"], call["service"], call["data"], blocking=True
                )
                (self.load or {}).setdefault("applied", []).append(
                    {"role": call["role"], "value": call["value"]}
                )
            except Exception as err:
                _LOGGER.warning("Couldn't set %s on the washer: %s", call["role"], err)

    async def async_advance(self, step: str = "all") -> dict[str, Any]:
        """End the wash phase ("Wash done") or the whole load ("Load done")."""
        from .hub import validation_error  # noqa: PLC0415

        if not self.load or self.load.get("phase") == "done":
            raise validation_error("no_load", "No load is running")
        if step == "wash" and self.load["phase"] == "washing":
            await self._wash_done()
        else:
            if self.load["phase"] == "washing":
                await self._wash_done(notify=False)
            await self._finish()
        self._save()
        return self.view() or {}

    def dry_set_by_hand(self) -> dict[str, Any]:
        """v0.3.14: "Done, I set it": hide the by-hand banner for this load."""
        from .hub import validation_error  # noqa: PLC0415

        load = self.load
        if not load or not (load.get("dry") or {}).get("by_hand"):
            raise validation_error(
                "nothing_to_set", "This load has no drying to set by hand"
            )
        load["dry"]["hand_done"] = True
        self._save()
        return self.view() or {}

    def cancel(self) -> None:
        """Forget the load; garment states stay as they are."""
        self.hub.catalog.load = None
        self.unload()
        self._save()

    async def _wash_done(self, *, notify: bool = True) -> None:
        """End of spin: hang / lay-flat garments come out (and start drying)."""
        load = self.load
        if not load or load["phase"] != "washing":
            return
        now = dt_util.utcnow()
        for gid in load["take_out_ids"]:
            g = self.hub.catalog.garments.get(gid)
            if g is not None:
                self._set_state(g, STATE_DRYING, now)
        if not load["machine_ids"]:
            load["phase"] = "done"
            if notify:
                await self._notify_take_out(final=True)
            self._finish_states(now)
            return
        load["phase"] = "drying"
        load["drying_since"] = now.isoformat()
        if not load["combo"]:
            for gid in load["machine_ids"]:  # into the dryer
                g = self.hub.catalog.garments.get(gid)
                if g is not None:
                    self._set_state(g, STATE_DRYING, now)
        if self._dryer_timed(load) or not load.get("ends"):
            load["ends"] = (
                now
                + timedelta(
                    minutes=int(load["dry"].get("minutes") or DEFAULT_DRY_MINUTES)
                )
            ).isoformat()
        if notify:
            await self._notify_take_out(final=False)
        self._listen()

    async def _finish(self) -> None:
        load = self.load
        if not load:
            return
        now = dt_util.utcnow()
        self._finish_states(now)
        load["phase"] = "done"
        load["finished"] = now.isoformat()
        self._calibrate_after(load)
        self._cancel_timer()
        target = self._target(load.get("by"))
        if target and load["machine_ids"]:
            await self.hub.async_notify(
                target,
                "Laundry Hub",
                f"{load['name']} is done: {len(load['machine_ids'])} clean and dry, "
                "ready to put away.",
                url=f"/{PANEL_URL}",
            )

    @staticmethod
    def _dryer_timed(load: dict[str, Any]) -> bool:
        """The drying phase ends on a timer (manual mode, or a separate dryer)."""
        return load["mode"] == "manual" or not load["combo"]

    def _finish_states(self, now: datetime) -> None:
        load = self.load
        if not load:
            return
        # A combo that never reported a drying phase didn't dry anything.
        dried = load.get("dried", True)
        for gid in load["machine_ids"]:
            g = self.hub.catalog.garments.get(gid)
            if g is None or g.state not in (STATE_IN_WASH, STATE_DRYING):
                continue
            if dried:
                self._set_state(g, STATE_PUT_AWAY, now, location=STATION_LAUNDRY)
            else:
                self._set_state(g, STATE_DRYING, now)
        for gid in load["take_out_ids"]:
            g = self.hub.catalog.garments.get(gid)
            if g is not None and g.state == STATE_IN_WASH:
                self._set_state(g, STATE_DRYING, now)

    def _set_state(
        self, g: Garment, state: str, now: datetime, *, location: str | None = None
    ) -> None:
        if g.state == state and (location is None or g.location == location):
            return
        g.state = state
        g.location = (location or STATION_LAUNDRY) if g.tagged else None
        g.state_source = "load"
        g.state_updated = now
        self.hub.wear.after_state_change(g, state, True)
        event = "clean" if state == STATE_PUT_AWAY else state
        self.hub.catalog.record_garment_tap(
            g,
            {
                "time": now.isoformat(),
                "station": "load",
                "event": event,
                "mode": "load",
                "repeat": False,
            },
        )

    def take_out_text(self, load: dict[str, Any]) -> str:
        """Each take-out garment with how it dries."""
        lines = []
        for gid in load["take_out_ids"]:
            g = self.hub.catalog.garments.get(gid)
            if g is None:
                continue
            dz = self._zone(g.dry_type, SUBENTRY_DRY_TYPE)
            ds = self.settings(dz) if dz else dry_defaults("hang")
            unconfirmed = g.care_status == "to_confirm"
            lines.append(
                f"{g.name}: {METHOD_LABEL[ds['method']]}"
                + (" (suggested)" if unconfirmed else "")
            )
        return "; ".join(lines)

    async def _notify_take_out(self, *, final: bool) -> None:
        load = self.load
        if not load or load.get("take_out_sent"):
            return
        load["take_out_sent"] = True
        target = self._target(load.get("by"))
        if not target:
            return
        listing = self.take_out_text(load)
        if final:
            message = f"{load['name']} is washed. Everything air-dries: {listing}."
        elif load["combo"]:
            if not load["take_out_ids"]:
                return
            message = (
                f"Take out before drying: {listing}. The rest dries in the machine "
                f"({load['dry'].get('label')})."
                + (
                    " This washer can't take drying settings: set them by hand."
                    if load["dry"].get("by_hand")
                    else ""
                )
            )
        else:
            count = len(load["machine_ids"])
            message = (
                f"Washer done. Into the dryer: {count} ({load['dry'].get('label')})"
            )
            message += f". Take out: {listing}." if listing else "."
        unsure = sum(
            1
            for gid in load["machine_ids"]
            if (g := self.hub.catalog.garments.get(gid))
            and g.care_status == "to_confirm"
        )
        if unsure:
            message += f" {unsure} in the machine with care still suggested."
        actions = None
        if not final and load["combo"] and self.can_pause():
            actions = [{"action": f"{ACTION_PREFIX}|pause", "title": "Pause washer"}]
        await self.hub.async_notify(
            target, "Laundry Hub", message, actions=actions, url=f"/{PANEL_URL}"
        )

    def _target(self, owner: str | None) -> str | None:
        return self.hub.care._notify_target(owner)

    def view(self) -> dict[str, Any] | None:
        """The load in progress (or just finished) for the panel and the app."""
        load = self.load
        if not load:
            return None

        def refs(ids: list[str]) -> list[dict[str, Any]]:
            return [
                self._ref(g) for gid in ids if (g := self.hub.catalog.garments.get(gid))
            ]

        status = self.machine_status() if load["mode"] in ("device", "power") else None
        return {
            **{
                k: load.get(k)
                for k in (
                    "id",
                    "wash_bin",
                    "name",
                    "mode",
                    "combo",
                    "phase",
                    "started",
                    "wash_ends",
                    "ends",
                    "finished",
                    "dry",
                    "applied",
                    "by",
                )
            },
            "machine": refs(load["machine_ids"]),
            "take_out": refs(load["take_out_ids"]),
            "take_out_text": self.take_out_text(load),
            "status": status,
            "can_pause": self.can_pause(),
            "can_resume": self.can_resume(),
            "paused": bool(load.get("paused")),
            # v0.3.11: offer "calibrate from this load" when drying was missed.
            "drying_missed": bool(load.get("drying_missed")),
            "curve_points": len(load.get("curve") or []),
        }

    # --- following the machine ---

    def setup(self) -> None:
        """Follow a load that was running before a restart; watch the washer."""
        self._listen()
        self._check_unsub = async_track_time_interval(
            self.hub.hass, self._on_check, CONNECTION_CHECK
        )

    def unload(self) -> None:
        """Stop following the machine and cancel timers."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self._cancel_timer()
        self._cancel_power_timer()
        self._reset_dry()
        if self._check_unsub is not None:
            self._check_unsub()
            self._check_unsub = None

    def _cancel_timer(self) -> None:
        if self._timer is not None:
            self._timer()
            self._timer = None

    def _listen(self) -> None:
        """Follow the machine (device / power) or set the timer (manual)."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self._cancel_timer()
        load = self.load
        if not load or load.get("phase") == "done":
            return
        cfg = self.config()
        if load["mode"] == "device":
            ids = [
                cfg["roles"].get(r)
                for r in (
                    "machine_state",
                    "job_state",
                    "completion_time",
                    "time_remaining",
                )
            ]
            ids = [i for i in ids if i]
            if ids:
                self._unsubs.append(
                    async_track_state_change_event(self.hub.hass, ids, self._on_machine)
                )
        elif load["mode"] == "power":
            eid = cfg.get("power_entity") or cfg["roles"].get("power")
            if eid:
                self._unsubs.append(
                    async_track_state_change_event(self.hub.hass, [eid], self._on_power)
                )
        # Timers: the wash-phase estimate (manual and power), and the end (manual).
        due = None
        if load["phase"] == "washing" and load["mode"] in ("manual", "power"):
            due = dt_util.parse_datetime(load["wash_ends"])
            if due is not None and load["mode"] == "power" and load["combo"]:
                due += POWER_BACKUP  # power finds the drying phase; this is a backup
        elif load["phase"] == "drying" and self._dryer_timed(load) and load.get("ends"):
            due = dt_util.parse_datetime(load["ends"])
        if due is not None:
            self._timer = async_track_point_in_utc_time(
                self.hub.hass, self._on_timer, max(due, dt_util.utcnow())
            )

    @callback
    def _on_timer(self, _now: datetime) -> None:
        self._timer = None
        self.hub.entry.async_create_background_task(
            self.hub.hass, self.async_tick(), "laundry_hub load timer"
        )

    async def async_tick(self) -> None:
        """The timer fired: end the wash phase, or the load."""
        load = self.load
        if not load or load["phase"] == "done":
            return
        if load["phase"] == "washing":
            await self._wash_done()
        elif load["phase"] == "drying" and self._dryer_timed(load):
            await self._finish()
        self._listen()
        self._save()

    @callback
    def _on_machine(self, event: Event[EventStateChangedData]) -> None:
        self.hub.entry.async_create_background_task(
            self.hub.hass, self.async_machine_changed(), "laundry_hub washer"
        )

    async def async_machine_changed(self) -> None:
        """Job phase / machine state changed: drive the load."""
        load = self.load
        if not load or load["phase"] == "done":
            return
        status = self.machine_status()
        if status.get("ends"):
            load["ends"] = status["ends"]
        phase = status["phase"]
        if status["running"] or phase in ("washing", "spinning", "drying"):
            load["seen_running"] = True
        prev = load.get("machine_phase")
        load["machine_phase"] = phase
        if phase == "drying":
            load["dried"] = True
        elif load["combo"] and "dried" not in load:
            load["dried"] = False
        ended = load["seen_running"] and (
            phase == "finished"
            or (status["running"] is False and phase in ("idle", "finished"))
        )
        if load["phase"] == "washing" and (
            (prev == "spinning" and phase != "spinning") or phase == "drying" or ended
        ):
            await self._wash_done()  # end of spin (or the washer finished)
        if ended and load["phase"] == "drying" and load["combo"]:
            await self._finish()
        self._listen()
        self._save()

    @callback
    def _on_power(self, event: Event[EventStateChangedData]) -> None:
        self.hub.entry.async_create_background_task(
            self.hub.hass, self.async_power_changed(), "laundry_hub power"
        )

    async def async_power_changed(self, now: datetime | None = None) -> None:
        """Power above the threshold = running; low for the quiet period = done.

        v0.3.10, washer-dryer: after a spin drop (power under the threshold
        after 15 minutes running), a sustained higher draw (the drying level
        for 5 minutes) is the drying phase: "take out before drying" fires.
        """
        load = self.load
        if not load or load["phase"] == "done":
            return
        now = now or dt_util.utcnow()
        running = self._power_running()
        self._record(load, now)
        if load["combo"] and load["phase"] == "washing":
            await self._detect_drying(load, now)
        if running:
            if not load.get("seen_running"):
                load["power_started"] = now.isoformat()
            load["seen_running"] = True
            self._power_low_since = None
            self._cancel_power_timer()
        elif running is False and load["seen_running"]:
            if self._power_low_since is None:
                self._power_low_since = now
                self._power_timer = async_track_point_in_utc_time(
                    self.hub.hass,
                    self._on_power_quiet,
                    now + self._quiet(),
                )
            elif now - self._power_low_since >= self._quiet():
                self._power_low_since = None
                self._cancel_power_timer()
                if load["phase"] == "washing":
                    await self._wash_done()
                if load["phase"] == "drying" and load["combo"]:
                    await self._finish()
                self._listen()
        self._save()

    def _quiet(self) -> timedelta:
        return timedelta(
            minutes=int(self.config().get("power_quiet_minutes") or POWER_OFF_MINUTES)
        )

    async def _detect_drying(self, load: dict[str, Any], now: datetime) -> None:
        """A combo's drying phase from power alone (spin drop, then sustained draw)."""
        watts = self._watts()
        if watts is None:
            return
        cfg = self.config()
        started = dt_util.parse_datetime(str(load.get("power_started") or ""))
        threshold = float(cfg.get("power_threshold") or POWER_THRESHOLD)
        dry_watts = float(cfg.get("power_dry_watts") or POWER_DRY_WATTS)
        if watts < threshold:
            if started is not None and now - started >= SPIN_AFTER:
                load["spin_drop"] = now.isoformat()
            self._reset_dry()
            return
        # v0.3.11: a spin that goes straight into drying (no dip) counts once
        # the wash portion of the cycle has passed.
        if (
            not (load.get("spin_drop") or self._past_wash(load, now))
            or watts < dry_watts
        ):
            self._reset_dry()
            return
        if self._dry_since is None:
            self._dry_since = now
            self._dry_timer = async_track_point_in_utc_time(
                self.hub.hass, self._on_dry_check, now + DRY_SUSTAIN
            )
        elif now - self._dry_since >= DRY_SUSTAIN:
            self._reset_dry()
            load["dried"] = True
            load["power_drying"] = True
            await self._wash_done()

    @staticmethod
    def _past_wash(load: dict[str, Any], now: datetime) -> bool:
        started = dt_util.parse_datetime(str(load.get("started") or ""))
        wash_ends = dt_util.parse_datetime(str(load.get("wash_ends") or ""))
        return started is not None and wash_ends is not None and now >= wash_ends

    def _record(self, load: dict[str, Any], now: datetime) -> None:
        """Keep the load's power curve: [minutes since start, watts]."""
        watts = self._watts()
        started = dt_util.parse_datetime(str(load.get("started") or ""))
        if watts is None or started is None:
            return
        curve = load.setdefault("curve", [])
        minute = round((now - started).total_seconds() / 60, 2)
        if curve and curve[-1][1] == round(watts, 1):
            return
        curve.append([minute, round(watts, 1)])
        if len(curve) > CURVE_MAX:
            del curve[: len(curve) - CURVE_MAX]

    # --- v0.3.11: calibrate drying ------------------------------------------------

    def calibration_from(self, load: dict[str, Any]) -> dict[str, Any]:
        """The time-weighted median draw of a load's dry phase → a proposal."""
        from .hub import validation_error  # noqa: PLC0415

        curve = load.get("curve") or []
        started = dt_util.parse_datetime(str(load.get("started") or ""))
        threshold = float(self.config().get("power_threshold") or POWER_THRESHOLD)
        begin = None
        drop = dt_util.parse_datetime(str(load.get("spin_drop") or ""))
        if drop is not None and started is not None:
            begin = (drop - started).total_seconds() / 60
        else:
            wash_ends = dt_util.parse_datetime(str(load.get("wash_ends") or ""))
            if wash_ends is not None and started is not None:
                begin = (wash_ends - started).total_seconds() / 60
        weighted: list[tuple[float, float]] = []
        for i, (minute, watts) in enumerate(curve):
            if begin is None or minute < begin or watts < threshold:
                continue
            nxt = curve[i + 1][0] if i + 1 < len(curve) else minute + 1
            weighted.append((watts, max(0.01, nxt - minute)))
        if not weighted:
            raise validation_error(
                "no_drying_seen", "No drying was seen in that load's power readings"
            )
        weighted.sort()
        half = sum(w for _v, w in weighted) / 2
        acc = 0.0
        median = weighted[-1][0]
        for value, w in weighted:
            acc += w
            if acc >= half:
                median = value
                break
        suggested = max(10, round(median * CALIBRATE_SHARE / 10) * 10)
        idle_peak = self._idle_peak(curve)
        return {
            "load_id": load.get("id"),
            "median": round(median),
            "suggested": suggested,
            # v0.3.11: the idle baseline → "Running above" = max(3 x peak, 15 W).
            "idle_peak": idle_peak,
            "suggested_threshold": (
                max(POWER_THRESHOLD, float(round(IDLE_FACTOR * idle_peak)))
                if idle_peak is not None
                else None
            ),
            "minutes": round(sum(w for _v, w in weighted)),
            "from_spin_drop": drop is not None,
            "at": dt_util.utcnow().isoformat(),
        }

    def _idle_peak(self, curve: list[list[float]]) -> float | None:
        """Highest idle reading: armed samples, and the curve outside the run."""
        values = [float(v) for v in self.config().get("idle_samples") or []]
        high = [i for i, (_m, w) in enumerate(curve) if w >= IDLE_CEILING]
        if high:
            outside = curve[: high[0]] + curve[high[-1] + 1 :]
            values += [w for _m, w in outside if w < IDLE_CEILING]
        return round(max(values), 1) if values else None

    def sample_idle(self) -> None:
        """While calibration is armed and nothing runs: note the idle draw."""
        cfg = self.config()
        if not cfg.get("calibrate_next") or cfg["mode"] != "power":
            return
        if self.load and self.load.get("phase") != "done":
            return
        watts = self._watts()
        if watts is None or watts >= IDLE_CEILING:
            return
        samples = [*(cfg.get("idle_samples") or []), round(watts, 1)][-IDLE_SAMPLES:]
        self.hub.catalog.washer = {**cfg, "idle_samples": samples}
        self.hub.catalog.schedule_save()

    def calibrate(self, action: str, watts: float | None = None) -> dict[str, Any]:
        """Start | cancel | from_load | apply | discard (see Settings → Washer)."""
        from .hub import validation_error  # noqa: PLC0415

        cfg = self.config()
        if action == "start":
            cfg["calibrate_next"] = True
            cfg["idle_samples"] = []
            self.hub.catalog.washer = cfg
            self.sample_idle()
            cfg = self.config()
        elif action == "cancel":
            cfg["calibrate_next"] = False
        elif action == "from_load":
            if not self.load:
                raise validation_error("no_load", "There's no recent load to use")
            cfg["calibration"] = self.calibration_from(self.load)
        elif action == "apply":
            proposal = cfg.get("calibration")
            level = watts if watts is not None else (proposal or {}).get("suggested")
            if not level:
                raise validation_error("no_calibration", "Nothing to save yet")
            cfg["power_dry_watts"] = float(level)
            running = (proposal or {}).get("suggested_threshold")
            if running:
                cfg["power_threshold"] = float(running)
                cfg["threshold_set"] = True
            cfg["calibration"] = None
            cfg["idle_samples"] = []
        elif action == "discard":
            cfg["calibration"] = None
        else:
            raise validation_error(
                "invalid_action", f"{action} isn't a calibration step"
            )
        self.hub.catalog.washer = cfg
        self._save()
        return self.config_view()

    def _calibrate_after(self, load: dict[str, Any]) -> None:
        """After a power-mode washer-dryer load: measure if asked, or if missed."""
        cfg = self.config()
        if load.get("mode") != "power" or not load.get("combo"):
            return
        load["drying_missed"] = not load.get("power_drying")
        if not cfg.get("calibrate_next"):
            return
        try:
            cfg["calibration"] = self.calibration_from(load)
        except Exception:
            return  # nothing seen: stay armed for the next load
        cfg["calibrate_next"] = False
        self.hub.catalog.washer = cfg

    def _reset_dry(self) -> None:
        self._dry_since = None
        if self._dry_timer is not None:
            self._dry_timer()
            self._dry_timer = None

    @callback
    def _on_dry_check(self, now: datetime) -> None:
        self._dry_timer = None
        since = self._dry_since
        self.hub.entry.async_create_background_task(
            self.hub.hass, self._dry_check(since, now), "laundry_hub drying check"
        )

    async def _dry_check(self, since: datetime | None, now: datetime) -> None:
        self._dry_since = since
        await self.async_power_changed(now)

    def _cancel_power_timer(self) -> None:
        if self._power_timer is not None:
            self._power_timer()
            self._power_timer = None

    @callback
    def _on_power_quiet(self, now: datetime) -> None:
        self._power_timer = None
        self.hub.entry.async_create_background_task(
            self.hub.hass, self.async_power_changed(now), "laundry_hub power quiet"
        )

    # --- v0.3.9: pause / resume -------------------------------------------------

    def _control(self) -> tuple[str, dict[str, Any]] | None:
        """The start entity, if the washer is linked and remote control is on."""
        cfg = self.config()
        if cfg["mode"] != "device" or cfg.get("status_only") or cfg.get("fallback"):
            return None
        remote = self._role_state("remote_control")
        if str(remote).lower() not in ("on", "true", "enabled", "allowed"):
            return None
        eid = cfg["roles"].get("start")
        state = self.hub.hass.states.get(eid) if eid else None
        if state is None or state.state in ("unavailable", "unknown"):
            return None
        return str(eid), {"entity_id": eid, "state": state.state,
                          "attributes": dict(state.attributes)}  # fmt: skip

    def _option(self, entity: dict[str, Any], words: tuple[str, ...]) -> str | None:
        return next(
            (o for o in appliance.options_of(entity) if appliance._norm(o) in words),
            None,
        )

    def can_pause(self) -> bool:
        """Pause is offered: linked, remote control on, running, has a pause option."""
        control = self._control()
        if control is None or not self._option(control[1], ("pause",)):
            return False
        running = appliance.machine_running(self._role_state("machine_state"))
        paused = "pause" in str(self._role_state("machine_state") or "").lower()
        return bool(running) and not paused

    def remote_start_allowed(self, cfg: dict[str, Any] | None = None) -> bool:
        """Remote start is on for a linked washer that takes commands (admins only)."""
        cfg = cfg or self.config()
        return bool(
            cfg.get("remote_start")
            and cfg["mode"] == "device"
            and not cfg.get("status_only")
            and not cfg.get("fallback")
        )

    async def _is_admin(self, owner: str | None) -> bool:
        """Whether the person's Home Assistant user is an admin."""
        st = self.hub.hass.states.get(owner) if owner else None
        user_id = st.attributes.get("user_id") if st else None
        user = await self.hub.hass.auth.async_get_user(user_id) if user_id else None
        return bool(user and user.is_admin)

    def can_resume(self) -> bool:
        """Resume is offered while the washer is paused.

        v0.3.14: resuming starts the machine remotely, so it follows the
        remote-start rule (remote start on; admins only, see the websocket
        views). Pause stays open to everyone: stopping is safe.
        """
        if not self.remote_start_allowed():
            return False
        control = self._control()
        if control is None or not self._option(control[1], ("run", "start", "resume")):
            return False
        return "pause" in str(self._role_state("machine_state") or "").lower()

    async def async_pause(
        self, *, resume: bool = False, notify: bool = False, admin: bool = True
    ) -> None:
        """Pause (or resume) the washer. Never automatic: a person asked."""
        from .hub import validation_error  # noqa: PLC0415

        if resume and not admin:
            raise validation_error(
                "remote_start_admin",
                "Only an admin can resume the washer (it starts the machine remotely)",
            )
        allowed = self.can_resume() if resume else self.can_pause()
        control = self._control()
        if not allowed or control is None:
            raise validation_error(
                "cant_pause",
                "The washer isn't linked with remote control on"
                if control is None
                else (
                    "The washer isn't paused" if resume else "The washer isn't running"
                ),
            )
        eid, entity = control
        option = self._option(
            entity, ("run", "start", "resume") if resume else ("pause",)
        )
        await self.hub.hass.services.async_call(
            "select",
            "select_option",
            {"entity_id": eid, "option": option},
            blocking=True,
        )
        if self.load:
            self.load["paused"] = not resume
        self._save()
        target = self._target(self.load.get("by") if self.load else None)
        if notify and target and not resume:
            # v0.3.14: the Resume button only where resuming is allowed.
            by = self.load.get("by") if self.load else None
            can = self.remote_start_allowed() and await self._is_admin(by)
            await self.hub.async_notify(
                target,
                "Laundry Hub",
                "Washer paused. Take out the air-dry garments, then resume."
                if can
                else (
                    "Washer paused. Take out the air-dry garments, "
                    "then resume it on the washer."
                ),
                actions=[{"action": f"{ACTION_PREFIX}|resume", "title": "Resume"}]
                if can
                else None,
                url=f"/{PANEL_URL}",
            )

    def handle_action(self, action: str) -> bool:
        """``LH_LOAD|pause`` / ``LH_LOAD|resume`` from a notification."""
        parts = action.split("|")
        if (
            len(parts) != 2
            or parts[0] != ACTION_PREFIX
            or parts[1] not in ("pause", "resume")
        ):
            return False
        self.hub.entry.async_create_background_task(
            self.hub.hass, self._async_action(parts[1]), "laundry_hub washer pause"
        )
        return True

    async def _async_action(self, which: str) -> None:
        from homeassistant.exceptions import HomeAssistantError  # noqa: PLC0415

        try:
            admin = True
            if which == "resume":  # v0.3.14: the load's starter must be an admin
                admin = await self._is_admin(self.load.get("by") if self.load else None)
            await self.async_pause(resume=which == "resume", notify=True, admin=admin)
        except HomeAssistantError as err:
            _LOGGER.debug("Washer %s ignored: %s", which, err)

    # --- v0.3.9: the washer's connection, auto-link, fallback, re-detect -------

    @callback
    def _on_check(self, now: datetime) -> None:
        self.check_connection(now)

    def _mapped(self) -> list[str]:
        cfg = self.config()
        return [e for e in cfg["roles"].values() if e]

    def check_connection(self, now: datetime | None = None) -> None:
        """Every minute: auto-link once, fall back to manual if the washer is gone."""
        now = now or dt_util.utcnow()
        cfg = self.config()
        if not self.hub.catalog.washer and self._autolink_tries < AUTOLINK_TRIES:
            self._autolink_tries += 1
            self.autolink()
            return
        if cfg.get("fallback"):
            self._redetect = self._candidates(cfg)
            return
        self.sample_idle()  # v0.3.11: idle baseline for "Calibrate drying"
        if cfg["mode"] != "device":
            self._offline_since = None
            return
        mapped = self._mapped()
        gone = bool(mapped) and all(
            (st := self.hub.hass.states.get(e)) is None or st.state == "unavailable"
            for e in mapped
        )
        if not gone:
            self._offline_since = None
            return
        if self._offline_since is None:
            self._offline_since = now
        elif now - self._offline_since >= OFFLINE_AFTER:
            self._fall_back(now)

    def autolink(self) -> bool:
        """First run: link the one washer found, as set up for Heather's combo.

        Device mode, washer-dryer from detection, settings applied at the start
        of a load, remote start off. Only when exactly one appliance with a
        profile is found and nothing was ever set up by hand.
        """
        found = [d for d in self.devices() if d.get("profile")]
        if len(found) != 1:
            return False
        try:
            self.set_config(
                {
                    "mode": "device",
                    "device_id": found[0]["id"],
                    "apply_settings": True,
                    "remote_start": False,
                }
            )
        except Exception:
            return False
        self.hub.catalog.washer["auto_linked"] = True
        self.hub.catalog.schedule_save()
        _LOGGER.info("Linked the washer %s automatically", found[0].get("name"))
        return True

    def _fall_back(self, now: datetime) -> None:
        """The washer has been unavailable for 10 minutes: manual mode, quietly."""
        cfg = self.config()
        cfg["fallback"] = {
            "since": now.isoformat(),
            "previous_mode": cfg["mode"],
            "device_name": cfg.get("device_name"),
            "device_id": cfg.get("device_id"),
        }
        cfg["mode"] = "manual"
        self.hub.catalog.washer = cfg
        self._offline_since = None
        load = self.load
        if load and load.get("phase") != "done" and load["mode"] == "device":
            load["mode"] = "manual"  # the timer takes over
            load.pop("dried", None)  # its dry phase counts from here
            if load["phase"] == "drying" and not load.get("ends"):
                minutes = int(load["dry"].get("minutes") or DEFAULT_DRY_MINUTES)
                load["ends"] = (now + timedelta(minutes=minutes)).isoformat()
        self._redetect = self._candidates(cfg)
        self._listen()
        self._save()
        _LOGGER.info(
            "Washer %s unavailable for 10 minutes; using manual mode",
            cfg["fallback"]["device_name"] or "",
        )

    def _candidates(self, cfg: dict[str, Any]) -> dict[str, Any]:
        """New washers or power sensors worth re-detecting (available ones only)."""
        old = (cfg.get("fallback") or {}).get("device_id")
        devices = []
        reg = er.async_get(self.hub.hass)
        for d in self.devices():
            if d["id"] == old:
                continue
            entries = er.async_entries_for_device(reg, d["id"])
            if any(
                (st := self.hub.hass.states.get(e.entity_id)) is not None
                and st.state != "unavailable"
                for e in entries
            ):
                devices.append(d)
        power = []
        for p in self.power_sensors():
            entry = reg.async_get(p["entity_id"])
            if entry is not None and old and entry.device_id == old:
                continue
            power.append({"entity_id": p["entity_id"], "name": p["name"]})
        return {"devices": devices, "power_sensors": power}

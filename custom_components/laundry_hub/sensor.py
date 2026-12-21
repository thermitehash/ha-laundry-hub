"""Laundry Hub sensors."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_state_removed_domain
from homeassistant.util import slugify

from .const import (
    SIGNAL_UPDATE,
    STATE_DRYING,
    STATE_IN_WASH,
    STATE_PUT_AWAY,
    SUBENTRY_DRY_TYPE,
    SUBENTRY_WASH_BIN,
)
from .entity import LaundryHubEntity

if TYPE_CHECKING:
    from . import LaundryHubConfigEntry
    from .hub import LaundryHub

PARALLEL_UPDATES = 0
UNIT = "garments"
MAX_LIST = 50  # keep attributes small


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LaundryHubConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up sensors (main + one per wash bin subentry)."""
    hub = entry.runtime_data
    entities: list[SensorEntity] = [
        InWashSensor(hub),
        DryingSensor(hub),
        MissingSensor(hub),
        CleanSensor(hub),
        UnknownTagsSensor(hub),
        UnmatchedPurchasesSensor(hub),
    ]
    bins = [
        BinSensor(hub, zone.id, zone.name) for zone in hub.zones_of(SUBENTRY_WASH_BIN)
    ]
    _prune_bin_sensors(hass, entry, {b.unique_id for b in bins})
    async_add_entities([*entities, *bins])

    # v0.3.19: one count per closet, added and removed with the closets.
    closets: dict[str, ClosetCountSensor] = {}
    _prune_closet_sensors(hass, entry, set(hub.closets.ids()))

    @callback
    def sync_closets() -> None:
        ids = set(hub.closets.ids())
        registry = er.async_get(hass)
        for gone in [c for c in closets if c not in ids]:
            sensor = closets.pop(gone)
            if sensor.entity_id and registry.async_get(sensor.entity_id):
                registry.async_remove(sensor.entity_id)
            elif sensor.hass is not None:
                hass.async_create_task(sensor.async_remove())
        new = [ClosetCountSensor(hub, c) for c in hub.closets.ids() if c not in closets]
        for sensor in new:
            closets[sensor.closet] = sensor
        if new:
            async_add_entities(new)

    sync_closets()
    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_UPDATE, sync_closets))

    # Per-person wear stats (v0.3.1; v0.3.9: for every person who owns a
    # garment, nothing else needed), added and removed without a restart.
    added: dict[str, list[SensorEntity]] = {}
    _prune_stat_sensors(hass, entry, hub.stat_owners())

    @callback
    def add_people() -> None:
        owners = set(hub.stat_owners())
        new = [o for o in sorted(owners) if o not in added]
        for gone in [o for o in added if o not in owners]:
            registry = er.async_get(hass)
            for sensor in added.pop(gone):
                if sensor.entity_id and registry.async_get(sensor.entity_id):
                    registry.async_remove(sensor.entity_id)
                elif sensor.hass is not None:
                    hass.async_create_task(sensor.async_remove())
        if not new:
            return
        entities: list[SensorEntity] = []
        for owner in new:
            added[owner] = [WornPctSensor(hub, owner), UnwornSensor(hub, owner)]
            entities += added[owner]
        async_add_entities(entities)

    add_people()
    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_UPDATE, add_people))

    @callback
    def person_removed(_event: Any) -> None:
        add_people()

    entry.async_on_unload(
        async_track_state_removed_domain(hass, "person", person_removed)
    )


def _prune_stat_sensors(
    hass: HomeAssistant, entry: LaundryHubConfigEntry, owners: list[str]
) -> None:
    """Remove stats sensors of people who no longer own a garment (or exist)."""
    keep = {
        f"{entry.entry_id}_{slugify(o.split('.', 1)[-1])}_{suffix}"
        for o in owners
        for suffix in ("worn_90d_pct", "unworn_90d")
    }
    registry = er.async_get(hass)
    for reg_entry in er.async_entries_for_config_entry(registry, entry.entry_id):
        uid = reg_entry.unique_id
        if uid.endswith(("_worn_90d_pct", "_unworn_90d")) and uid not in keep:
            registry.async_remove(reg_entry.entity_id)


def _prune_bin_sensors(
    hass: HomeAssistant, entry: LaundryHubConfigEntry, keep: set[str | None]
) -> None:
    """Remove registry entries of bin sensors whose wash bin no longer exists.

    Bin sensors are deliberately not linked to their subentry: Home Assistant's
    subentry removal would delete the registry entry asynchronously, racing the
    restore of an in-use bin. Lifecycle is managed here instead.
    """
    registry = er.async_get(hass)
    prefix = f"{entry.entry_id}_bin_"
    for reg_entry in er.async_entries_for_config_entry(registry, entry.entry_id):
        if reg_entry.unique_id.startswith(prefix) and reg_entry.unique_id not in keep:
            registry.async_remove(reg_entry.entity_id)


class _CountSensor(LaundryHubEntity, SensorEntity):
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UNIT


class ClosetCountSensor(_CountSensor):
    """Garments put away in a closet (named after it since v0.3.19)."""

    _attr_icon = "mdi:wardrobe"

    def __init__(self, hub: LaundryHub, closet: str) -> None:
        """Initialize."""
        super().__init__(hub, f"{closet}_count")
        self.closet = closet

    @property
    def name(self) -> str:
        """The closet's current name (follows renames)."""
        return f"{self.hub.closets.name(self.closet) or self.closet} count"

    @property
    def native_value(self) -> int:
        """Count."""
        return self.hub.count(STATE_PUT_AWAY, self.closet)


def _prune_closet_sensors(
    hass: HomeAssistant, entry: LaundryHubConfigEntry, keep: set[str]
) -> None:
    """Remove registry entries of closet counts whose closet was deleted."""
    registry = er.async_get(hass)
    keep_ids = {f"{entry.entry_id}_{c}_count" for c in keep}
    prefix = f"{entry.entry_id}_closet_"
    for reg_entry in er.async_entries_for_config_entry(registry, entry.entry_id):
        uid = reg_entry.unique_id
        if uid.startswith(prefix) and uid.endswith("_count") and uid not in keep_ids:
            registry.async_remove(reg_entry.entity_id)


class InWashSensor(_CountSensor):
    """Garments in the wash, with per-bin counts."""

    _attr_translation_key = "in_wash"
    _attr_icon = "mdi:washing-machine"

    def __init__(self, hub: LaundryHub) -> None:
        """Initialize."""
        super().__init__(hub, "in_wash")

    @property
    def native_value(self) -> int:
        """Count."""
        return self.hub.count(STATE_IN_WASH)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Per-bin counts and names."""
        zones = {z.id: z.name for z in self.hub.zones_of(SUBENTRY_WASH_BIN)}
        counts = self.hub.per_zone(STATE_IN_WASH, SUBENTRY_WASH_BIN)
        return {
            "bins": {zones[zid]: n for zid, n in counts.items()},
            "bin_ids": counts,
        }


class DryingSensor(_CountSensor):
    """Garments drying, with per-dry-type counts."""

    _attr_translation_key = "drying"
    _attr_icon = "mdi:tumble-dryer"

    def __init__(self, hub: LaundryHub) -> None:
        """Initialize."""
        super().__init__(hub, "drying")

    @property
    def native_value(self) -> int:
        """Count."""
        return self.hub.count(STATE_DRYING)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Per-dry-type counts."""
        zones = {z.id: z.name for z in self.hub.zones_of(SUBENTRY_DRY_TYPE)}
        counts = self.hub.per_zone(STATE_DRYING, SUBENTRY_DRY_TYPE)
        return {"dry_types": {zones[zid]: n for zid, n in counts.items()}}


class MissingSensor(_CountSensor):
    """Garments not seen for the configured number of days."""

    _attr_translation_key = "missing"
    _attr_icon = "mdi:tshirt-crew-outline"

    def __init__(self, hub: LaundryHub) -> None:
        """Initialize."""
        super().__init__(hub, "missing")

    @property
    def native_value(self) -> int:
        """Count."""
        return len(self.hub.missing())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Missing garments (capped)."""
        missing = sorted(self.hub.missing(), key=lambda g: g.name.lower())
        return {
            "garments": [
                {
                    "id": g.id,
                    "name": g.name,
                    "owner": g.owner,
                    "last_seen": g.last_seen.isoformat() if g.last_seen else None,
                }
                for g in missing[:MAX_LIST]
            ],
            "truncated": len(missing) > MAX_LIST,
        }


class CleanSensor(_CountSensor):
    """v0.3.9: machine-dried after a load, waiting to be put away."""

    _attr_translation_key = "clean_to_put_away"
    _attr_icon = "mdi:tshirt-crew"

    def __init__(self, hub: LaundryHub) -> None:
        """Initialize."""
        super().__init__(hub, "clean_to_put_away")
        self.entity_id = "sensor.laundry_hub_clean_to_put_away"

    @property
    def native_value(self) -> int:
        """Count."""
        return len(self.hub.clean_to_put_away())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Names (capped), and counts per person."""
        clean = sorted(self.hub.clean_to_put_away(), key=lambda g: g.name.lower())
        return {
            "garments": [g.name for g in clean[:MAX_LIST]],
            "by_person": self.hub.clean_counts()["by_person"],
            "truncated": len(clean) > MAX_LIST,
        }


class UnknownTagsSensor(_CountSensor):
    """Unknown tags seen and not yet enrolled."""

    _attr_translation_key = "unknown_tags"
    _attr_icon = "mdi:tag-search"
    _attr_native_unit_of_measurement = "tags"

    def __init__(self, hub: LaundryHub) -> None:
        """Initialize."""
        super().__init__(hub, "unknown_tags")

    @property
    def native_value(self) -> int:
        """Count."""
        return len(self.hub.catalog.unknown_tags)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Last unknown tag."""
        return {"last_unknown": self.hub.catalog.last_unknown}


class UnmatchedPurchasesSensor(_CountSensor):
    """Purchase cards from order emails not yet matched to a garment."""

    _attr_translation_key = "unmatched_purchases"
    _attr_icon = "mdi:email-receive-outline"
    _attr_native_unit_of_measurement = "purchases"

    def __init__(self, hub: LaundryHub) -> None:
        """Initialize."""
        super().__init__(hub, "unmatched_purchases")

    @property
    def native_value(self) -> int:
        """Count."""
        return len(self.hub.purchases.unmatched())


class _PersonStatSensor(LaundryHubEntity, SensorEntity):
    """A wear stat for one person (uniforms left out)."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _suffix = ""

    def __init__(self, hub: LaundryHub, owner: str) -> None:
        """Initialize."""
        slug = slugify(owner.split(".", 1)[-1])
        super().__init__(hub, f"{slug}_{self._suffix}")
        self._owner = owner
        self.entity_id = f"sensor.laundry_hub_{slug}_{self._suffix}"
        state = hub.hass.states.get(owner)
        self._attr_translation_placeholders = {
            "person": state.name
            if state is not None
            else slug.replace("_", " ").title()
        }

    def _stats(self) -> dict[str, Any]:
        return self.hub.stats(self._owner)


class WornPctSensor(_PersonStatSensor):
    """Share of a person's clothes worn in the last 90 days."""

    _attr_translation_key = "worn_90d_pct"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_icon = "mdi:hanger"
    _suffix = "worn_90d_pct"

    @property
    def native_value(self) -> int | None:
        """Percent (None with no garments)."""
        value = self._stats()["worn_90d_pct"]
        return int(value) if value is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Counts behind the percentage."""
        stats = self._stats()
        return {"garments": stats["garments"], "worn_90d": stats["worn_90d"]}


class UnwornSensor(_PersonStatSensor):
    """A person's clothes not worn in the last 90 days."""

    _attr_translation_key = "unworn_90d"
    _attr_native_unit_of_measurement = UNIT
    _attr_icon = "mdi:hanger"
    _suffix = "unworn_90d"

    @property
    def native_value(self) -> int:
        """Count."""
        return int(self._stats()["unworn_90d"])

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Names of the first few (small)."""
        ids = self._stats()["unworn_ids"][:MAX_LIST]
        garments = self.hub.catalog.garments
        return {"garments": [garments[i].name for i in ids if i in garments]}


class BinSensor(_CountSensor):
    """Garments currently in one wash bin (created/removed with the subentry)."""

    _attr_has_entity_name = False
    _attr_icon = "mdi:basket"

    def __init__(self, hub: LaundryHub, zone_id: str, name: str) -> None:
        """Initialize."""
        super().__init__(hub, f"bin_{zone_id}")
        self._zone_id = zone_id
        self._attr_name = f"Laundry Hub bin {name}"
        self._attr_device_info = None
        self.entity_id = f"sensor.laundry_hub_bin_{slugify(name)}"

    @property
    def native_value(self) -> int:
        """Count."""
        return self.hub.per_zone(STATE_IN_WASH, SUBENTRY_WASH_BIN).get(self._zone_id, 0)

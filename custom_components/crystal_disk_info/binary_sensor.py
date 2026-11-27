"""Binary sensor platform for CrystalDiskInfo."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import CrystalDiskCoordinator
from .sensor import build_disk_device_info

PROBLEM_DESC = BinarySensorEntityDescription(
    key="problem",
    translation_key="problem",
    device_class=BinarySensorDeviceClass.PROBLEM,
    entity_category=EntityCategory.DIAGNOSTIC,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up CrystalDiskInfo binary sensor entities."""
    coordinator: CrystalDiskCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(CrystalDiskProblemBinarySensor(coordinator, disk_id) for disk_id in coordinator.data)


class CrystalDiskProblemBinarySensor(CoordinatorEntity[CrystalDiskCoordinator], BinarySensorEntity):
    """Binary sensor indicating a SMART warning or failure on the storage device."""

    _attr_has_entity_name = True
    entity_description = PROBLEM_DESC

    def __init__(self, coordinator: CrystalDiskCoordinator, disk_id: str) -> None:
        super().__init__(coordinator)
        self.disk_id = disk_id
        disk = coordinator.data.get(disk_id, {})
        self._attr_unique_id = f"{disk_id}_problem"
        self._attr_device_info = build_disk_device_info(disk_id, disk)

    @property
    def is_on(self) -> bool | None:
        disk = self.coordinator.data.get(self.disk_id)
        if not disk:
            return None
        health_code = disk.get("health_code")
        crit_warn = int(disk.get("critical_warning") or 0)
        media_errors = int(disk.get("media_errors") or 0)
        avail_spare = int(disk.get("available_spare") if disk.get("available_spare") is not None else 100)
        spare_thresh = int(disk.get("spare_threshold") or 0)
        return (
            health_code in ("bad", "caution")
            or crit_warn != 0
            or media_errors > 0
            or (spare_thresh > 0 and avail_spare <= spare_thresh)
        )

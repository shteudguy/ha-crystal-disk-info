"""Button platform for CrystalDiskInfo."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import CrystalDiskCoordinator
from .sensor import build_disk_device_info

REFRESH_DESC = ButtonEntityDescription(
    key="refresh_smart",
    translation_key="refresh_smart",
    entity_category=EntityCategory.DIAGNOSTIC,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up CrystalDiskInfo button entities."""
    coordinator: CrystalDiskCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(CrystalDiskRefreshButton(coordinator, disk_id) for disk_id in coordinator.data)


class CrystalDiskRefreshButton(CoordinatorEntity[CrystalDiskCoordinator], ButtonEntity):
    """Button triggering an immediate hardware SMART refresh."""

    _attr_has_entity_name = True
    entity_description = REFRESH_DESC

    def __init__(self, coordinator: CrystalDiskCoordinator, disk_id: str) -> None:
        super().__init__(coordinator)
        self.disk_id = disk_id
        disk = coordinator.data.get(disk_id, {})
        self._attr_unique_id = f"{disk_id}_refresh_smart"
        self._attr_device_info = build_disk_device_info(disk_id, disk)

    async def async_press(self) -> None:
        """Force immediate SMART refresh on the add-on."""
        await self.coordinator.async_refresh_now()

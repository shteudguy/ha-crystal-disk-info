"""Sensor platform for CrystalDiskInfo."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, PERCENTAGE, UnitOfInformation, UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import CrystalDiskCoordinator


@dataclass(frozen=True, kw_only=True)
class DiskSensorDesc(SensorEntityDescription):
    """Describe a CrystalDiskInfo sensor."""

    value_fn: Callable[[dict[str, Any]], Any]
    attrs_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None


def _health_attrs(d: dict[str, Any]) -> dict[str, Any]:
    return {
        "device": d.get("device"),
        "controller": d.get("controller"),
        "bus_type": d.get("bus_type"),
        "model": d.get("model"),
        "serial": d.get("serial"),
        "firmware": d.get("firmware"),
        "interface": d.get("interface"),
        "capacity_gb": d.get("capacity_gb"),
        "health_code": d.get("health_code"),
        "health_percent": d.get("health_percent"),
        "percentage_used": d.get("percentage_used"),
        "available_spare": d.get("available_spare"),
        "spare_threshold": d.get("spare_threshold"),
        "temperature_c": d.get("temperature_c"),
        "host_reads_gb": d.get("host_reads_gb"),
        "host_writes_gb": d.get("host_writes_gb"),
        "host_reads_formatted": d.get("host_reads_formatted"),
        "host_writes_formatted": d.get("host_writes_formatted"),
        "power_cycles": d.get("power_cycles"),
        "power_on_hours": d.get("power_on_hours"),
        "power_on_formatted": d.get("power_on_formatted"),
        "unsafe_shutdowns": d.get("unsafe_shutdowns"),
        "media_errors": d.get("media_errors"),
        "error_log_entries": d.get("error_log_entries"),
        "critical_warning": d.get("critical_warning"),
        "smart_attributes": d.get("attributes") or [],
    }


SENSORS: tuple[DiskSensorDesc, ...] = (
    DiskSensorDesc(
        key="health",
        translation_key="health",
        value_fn=lambda d: d.get("health_status"),
        attrs_fn=_health_attrs,
    ),
    DiskSensorDesc(
        key="health_percent",
        translation_key="health_percent",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.get("health_percent"),
    ),
    DiskSensorDesc(
        key="temperature",
        translation_key="temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.get("temperature_c"),
    ),
    DiskSensorDesc(
        key="host_writes",
        translation_key="host_writes",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.GIGABYTES,
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.get("host_writes_gb"),
    ),
    DiskSensorDesc(
        key="host_reads",
        translation_key="host_reads",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.GIGABYTES,
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.get("host_reads_gb"),
    ),
    DiskSensorDesc(
        key="power_on_hours",
        translation_key="power_on_hours",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.get("power_on_hours"),
    ),
    DiskSensorDesc(
        key="power_cycles",
        translation_key="power_cycles",
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.get("power_cycles"),
    ),
    DiskSensorDesc(
        key="unsafe_shutdowns",
        translation_key="unsafe_shutdowns",
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.get("unsafe_shutdowns"),
    ),
    DiskSensorDesc(
        key="media_errors",
        translation_key="media_errors",
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.get("media_errors"),
    ),
    DiskSensorDesc(
        key="available_spare",
        translation_key="available_spare",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.get("available_spare"),
    ),
    DiskSensorDesc(
        key="error_log_entries",
        translation_key="error_log_entries",
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.get("error_log_entries"),
    ),
)


def build_disk_device_info(disk_id: str, disk: dict[str, Any]) -> DeviceInfo:
    """Create shared Home Assistant DeviceInfo for a storage device."""
    model = disk.get("model") or disk_id
    return DeviceInfo(
        identifiers={(DOMAIN, disk_id)},
        name=f"{model} ({disk.get('capacity_gb', '')} GB)".strip(),
        manufacturer=model.split()[0] if model else "Storage",
        model=model,
        sw_version=disk.get("firmware") or None,
        serial_number=disk.get("serial") or None,
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up CrystalDiskInfo sensor entities."""
    coordinator: CrystalDiskCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[CrystalDiskSensor] = [
        CrystalDiskSensor(coordinator, disk_id, desc)
        for disk_id in coordinator.data
        for desc in SENSORS
    ]
    async_add_entities(entities)


class CrystalDiskSensor(CoordinatorEntity[CrystalDiskCoordinator], SensorEntity):
    """Represents one SMART metric of a storage device."""

    _attr_has_entity_name = True
    entity_description: DiskSensorDesc

    def __init__(self, coordinator: CrystalDiskCoordinator, disk_id: str, desc: DiskSensorDesc) -> None:
        super().__init__(coordinator)
        self.disk_id = disk_id
        self.entity_description = desc
        disk = coordinator.data.get(disk_id, {})
        self._attr_unique_id = f"{disk_id}_{desc.key}"
        self._attr_device_info = build_disk_device_info(disk_id, disk)

    @property
    def native_value(self) -> Any:
        disk = self.coordinator.data.get(self.disk_id)
        if not disk:
            return None
        return self.entity_description.value_fn(disk)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if not self.entity_description.attrs_fn:
            return None
        disk = self.coordinator.data.get(self.disk_id)
        if not disk:
            return None
        return self.entity_description.attrs_fn(disk)

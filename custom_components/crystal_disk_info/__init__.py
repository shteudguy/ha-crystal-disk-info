"""CrystalDiskInfo integration for Home Assistant."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import CARD_RESOURCE_URL, CARD_URL, DOMAIN, SERVICE_REFRESH
from .coordinator import CrystalDiskCoordinator

_LOGGER = logging.getLogger(__name__)
PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.BUTTON]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def _async_ensure_lovelace_resource(hass: HomeAssistant) -> None:
    """Register the bundled Lovelace card automatically when storage mode is active."""
    lovelace_data = hass.data.get("lovelace")
    if not lovelace_data:
        return
    resources = getattr(lovelace_data, "resources", None)
    if resources is None and isinstance(lovelace_data, dict):
        resources = lovelace_data.get("resources")
    if resources is None or not hasattr(resources, "async_items"):
        return

    try:
        if hasattr(resources, "loaded") and not resources.loaded and hasattr(resources, "async_load"):
            await resources.async_load()
        items = list(resources.async_items())
        for item in items:
            url = str(item.get("url") or "")
            if url == CARD_URL or url.startswith(f"{CARD_URL}?"):
                if url != CARD_RESOURCE_URL and hasattr(resources, "async_update_item") and item.get("id"):
                    await resources.async_update_item(
                        item["id"], {"res_type": "module", "url": CARD_RESOURCE_URL}
                    )
                return
        if hasattr(resources, "async_create_item"):
            await resources.async_create_item({"res_type": "module", "url": CARD_RESOURCE_URL})
    except Exception as exc:
        _LOGGER.debug("Skipping automatic Lovelace resource registration: %s", exc)


async def _async_handle_refresh(hass: HomeAssistant, call: ServiceCall) -> None:
    """Handle crystal_disk_info.refresh service calls."""
    coordinators = list(hass.data.get(DOMAIN, {}).values())
    for coordinator in coordinators:
        await coordinator.async_refresh_now()


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register static path for the CrystalDiskInfo Lovelace card and service."""
    card_path = Path(__file__).parent / "www" / "crystal-disk-card.js"
    if card_path.exists():
        await hass.http.async_register_static_paths(
            [StaticPathConfig(CARD_URL, str(card_path), cache_headers=False)]
        )

    if not hass.services.has_service(DOMAIN, SERVICE_REFRESH):

        async def _svc(call: ServiceCall) -> None:
            await _async_handle_refresh(hass, call)

        hass.services.async_register(DOMAIN, SERVICE_REFRESH, _svc)

    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload config entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up CrystalDiskInfo from a config entry."""
    coordinator = CrystalDiskCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    await _async_ensure_lovelace_resource(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return unload_ok

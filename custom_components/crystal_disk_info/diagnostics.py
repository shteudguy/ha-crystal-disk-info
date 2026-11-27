"""Diagnostics support for CrystalDiskInfo."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse, urlunparse

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import CONF_ADDON_URL, DOMAIN
from .coordinator import CrystalDiskCoordinator

TO_REDACT = {"serial", "serial_number", "hostname", "id"}


def _redact_url_credentials(raw_url: Any) -> Any:
    """Strip any embedded user/password/query/fragment from a URL."""
    if not isinstance(raw_url, str) or not raw_url:
        return raw_url
    try:
        parsed = urlparse(raw_url)
    except ValueError:
        return raw_url
    host = parsed.hostname or ""
    netloc = f"{host}:{parsed.port}" if parsed.port else host
    return urlunparse((parsed.scheme, netloc, parsed.path, "", "", ""))


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator: CrystalDiskCoordinator = hass.data[DOMAIN][entry.entry_id]
    safe_data = dict(entry.data)
    if CONF_ADDON_URL in safe_data:
        safe_data[CONF_ADDON_URL] = _redact_url_credentials(safe_data[CONF_ADDON_URL])
    safe_options = dict(entry.options)
    if CONF_ADDON_URL in safe_options:
        safe_options[CONF_ADDON_URL] = _redact_url_credentials(safe_options[CONF_ADDON_URL])

    anonymized_disks = {
        f"disk_{idx}": disk for idx, disk in enumerate(coordinator.data.values(), start=1)
    }
    return {
        "entry": {
            "title": entry.title,
            "data": safe_data,
            "options": safe_options,
        },
        "disks": async_redact_data(anonymized_disks, TO_REDACT),
    }

"""DataUpdateCoordinator and Supervisor add-on discovery for CrystalDiskInfo."""

from __future__ import annotations

from datetime import timedelta
import logging
import os
from typing import Any
from urllib.parse import urlparse, urlunparse

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CONF_ADDON_URL,
    CONF_SCAN_INTERVAL,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_URL,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)
MAX_RESPONSE_BYTES = 2 * 1024 * 1024


def _sanitize_url(raw_url: str) -> str:
    """Return URL stripped of credentials and query tokens for safe logging."""
    try:
        parsed = urlparse(raw_url)
    except ValueError:
        return "<invalid-url>"
    host = parsed.hostname or ""
    netloc = f"{host}:{parsed.port}" if parsed.port else host
    return urlunparse((parsed.scheme, netloc, parsed.path, "", "", ""))


async def _read_json_bounded(resp: Any) -> dict[str, Any]:
    """Read HTTP response body up to MAX_RESPONSE_BYTES and parse JSON dict."""
    if hasattr(resp, "content") and hasattr(resp.content, "read"):
        raw = await resp.content.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError("Response payload exceeds 2 MiB limit")
        import json as _json

        data = _json.loads(raw.decode("utf-8"))
    else:
        data = await resp.json()
    if not isinstance(data, dict):
        raise ValueError("Expected JSON object payload")
    return data


async def async_discover_addon_urls(hass: HomeAssistant) -> list[str]:
    """Return candidate CrystalDiskInfo add-on base URLs, preferring live Supervisor discovery."""
    candidates: list[str] = []
    session = async_get_clientsession(hass)
    token = os.environ.get("SUPERVISOR_TOKEN")

    if token:
        headers = {"Authorization": f"Bearer {token}"}
        try:
            async with session.get(
                "http://supervisor/addons",
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=4),
            ) as resp:
                if resp.status == 200:
                    payload = await resp.json()
                    addons = (payload.get("data") or {}).get("addons") or []
                    for addon in addons:
                        slug = str(addon.get("slug") or "")
                        if slug.endswith("_crystal_disk_info") or slug == "crystal_disk_info":
                            try:
                                async with session.get(
                                    f"http://supervisor/addons/{slug}/info",
                                    headers=headers,
                                    timeout=aiohttp.ClientTimeout(total=4),
                                ) as info_resp:
                                    if info_resp.status == 200:
                                        info = (await info_resp.json()).get("data") or {}
                                        host = info.get("hostname") or slug.replace("_", "-")
                                        candidates.append(f"http://{host}:{DEFAULT_PORT}")
                                        if ip_addr := info.get("ip_address"):
                                            candidates.append(f"http://{ip_addr}:{DEFAULT_PORT}")
                            except Exception as exc:
                                _LOGGER.debug("Supervisor info lookup failed for %s: %s", slug, exc)
                            candidates.append(f"http://{slug.replace('_', '-')}:{DEFAULT_PORT}")
        except Exception as exc:
            _LOGGER.debug("Supervisor addons discovery unavailable: %s", exc)

    for fallback in (DEFAULT_URL, f"http://127.0.0.1:{DEFAULT_PORT}"):
        if fallback not in candidates:
            candidates.append(fallback)
    return candidates


async def async_probe_addon_url(hass: HomeAssistant, base_url: str) -> dict[str, Any]:
    """Validate that a CrystalDiskInfo add-on endpoint responds with valid JSON."""
    session = async_get_clientsession(hass)
    url = f"{base_url.rstrip('/')}/api/disks"
    safe_url = _sanitize_url(url)
    async with session.get(
        url,
        timeout=aiohttp.ClientTimeout(total=8),
        allow_redirects=False,
    ) as resp:
        if resp.status != 200:
            raise aiohttp.ClientError(f"HTTP {resp.status} from {safe_url}")
        data = await _read_json_bounded(resp)
        if not isinstance(data.get("disks"), list):
            raise ValueError(f"Unexpected payload from {safe_url}")
        return data


class CrystalDiskCoordinator(DataUpdateCoordinator[dict[str, dict[str, Any]]]):
    """Polls the CrystalDiskInfo SMART Monitor HTTP API."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.entry = entry
        raw_url = entry.options.get(CONF_ADDON_URL) or entry.data.get(CONF_ADDON_URL) or DEFAULT_URL
        self.addon_url = str(raw_url).rstrip("/")
        interval = int(
            entry.options.get(CONF_SCAN_INTERVAL)
            or entry.data.get(CONF_SCAN_INTERVAL)
            or DEFAULT_SCAN_INTERVAL
        )
        self._force_refresh = False
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=interval),
        )

    async def async_refresh_now(self) -> None:
        """Force the add-on to re-read hardware SMART counters and update entities."""
        self._force_refresh = True
        try:
            await self.async_request_refresh()
        finally:
            self._force_refresh = False

    async def _async_update_data(self) -> dict[str, dict[str, Any]]:
        session = async_get_clientsession(self.hass)
        suffix = "/api/disks?refresh=1" if self._force_refresh else "/api/disks"
        url = f"{self.addon_url}{suffix}"
        safe_url = _sanitize_url(url)
        try:
            async with session.get(
                url,
                timeout=aiohttp.ClientTimeout(total=15),
                allow_redirects=False,
            ) as resp:
                if resp.status != 200:
                    raise UpdateFailed(f"HTTP {resp.status} from {safe_url}")
                payload = await _read_json_bounded(resp)
        except UpdateFailed:
            raise
        except Exception as err:
            raise UpdateFailed(f"Error fetching SMART data from {safe_url}: {type(err).__name__}") from err

        disks = payload.get("disks")
        if not isinstance(disks, list):
            raise UpdateFailed(f"Invalid disks list from {safe_url}")
        return {
            d["id"]: d
            for d in disks
            if isinstance(d, dict) and isinstance(d.get("id"), str) and d["id"]
        }

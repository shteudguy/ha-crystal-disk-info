"""Config flow and options flow for CrystalDiskInfo."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback

from .const import CONF_ADDON_URL, CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL, DEFAULT_URL, DOMAIN
from .coordinator import async_discover_addon_urls, async_probe_addon_url


def _is_valid_http_url(url: str) -> bool:
    """Allow only explicit HTTP(S) URLs with a valid network host."""
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


async def _validate_connection(hass: Any, url: str) -> dict[str, str]:
    """Validate URL format and live reachability, returning form errors dict."""
    if not _is_valid_http_url(url):
        return {"base": "cannot_connect"}
    try:
        await async_probe_addon_url(hass, url)
    except Exception:
        return {"base": "cannot_connect"}
    return {}


def _build_schema(default_url: str, default_interval: int) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_ADDON_URL, default=default_url): str,
            vol.Required(CONF_SCAN_INTERVAL, default=default_interval): vol.All(
                vol.Coerce(int), vol.Range(min=10, max=3600)
            ),
        }
    )


class CrystalDiskConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle config flow and reconfigure for CrystalDiskInfo."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> CrystalDiskOptionsFlow:
        """Return the options flow handler."""
        return CrystalDiskOptionsFlow()

    async def _async_find_working_url(self) -> str:
        for candidate in await async_discover_addon_urls(self.hass):
            try:
                await async_probe_addon_url(self.hass, candidate)
                return candidate
            except Exception:
                continue
        return DEFAULT_URL

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Handle the initial configuration step."""
        errors: dict[str, str] = {}
        if user_input is not None:
            url = str(user_input[CONF_ADDON_URL]).strip().rstrip("/")
            errors = await _validate_connection(self.hass, url)

            if not errors:
                await self.async_set_unique_id(DOMAIN)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title="CrystalDiskInfo",
                    data={
                        CONF_ADDON_URL: url,
                        CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL]),
                    },
                )
            default_url = url
            default_interval = int(user_input[CONF_SCAN_INTERVAL])
        else:
            default_url = await self._async_find_working_url()
            default_interval = DEFAULT_SCAN_INTERVAL

        return self.async_show_form(
            step_id="user",
            data_schema=_build_schema(default_url, default_interval),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle reconfiguration of an existing entry."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        current_url = str(entry.options.get(CONF_ADDON_URL) or entry.data.get(CONF_ADDON_URL) or DEFAULT_URL)
        current_interval = int(
            entry.options.get(CONF_SCAN_INTERVAL)
            or entry.data.get(CONF_SCAN_INTERVAL)
            or DEFAULT_SCAN_INTERVAL
        )

        if user_input is not None:
            url = str(user_input[CONF_ADDON_URL]).strip().rstrip("/")
            interval = int(user_input[CONF_SCAN_INTERVAL])
            errors = await _validate_connection(self.hass, url)

            if not errors:
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={
                        CONF_ADDON_URL: url,
                        CONF_SCAN_INTERVAL: interval,
                    },
                )
            current_url = url
            current_interval = interval

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_build_schema(current_url, current_interval),
            errors=errors,
        )


class CrystalDiskOptionsFlow(OptionsFlow):
    """Handle CrystalDiskInfo options updates."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Manage the options."""
        errors: dict[str, str] = {}
        current_url = str(
            self.config_entry.options.get(CONF_ADDON_URL)
            or self.config_entry.data.get(CONF_ADDON_URL)
            or DEFAULT_URL
        )
        current_interval = int(
            self.config_entry.options.get(CONF_SCAN_INTERVAL)
            or self.config_entry.data.get(CONF_SCAN_INTERVAL)
            or DEFAULT_SCAN_INTERVAL
        )

        if user_input is not None:
            url = str(user_input[CONF_ADDON_URL]).strip().rstrip("/")
            interval = int(user_input[CONF_SCAN_INTERVAL])
            errors = await _validate_connection(self.hass, url)

            if not errors:
                return self.async_create_entry(
                    title="",
                    data={
                        CONF_ADDON_URL: url,
                        CONF_SCAN_INTERVAL: interval,
                    },
                )
            current_url = url
            current_interval = interval

        return self.async_show_form(
            step_id="init",
            data_schema=_build_schema(current_url, current_interval),
            errors=errors,
        )

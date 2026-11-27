"""Metadata, schema, and behavioral tests for the CrystalDiskInfo HA integration."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
import json
import os
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
COMP_DIR = REPO_ROOT / "custom_components" / "crystal_disk_info"
ADDON_DIR = REPO_ROOT / "crystal_disk_info"


def _install_ha_stubs() -> None:
    """Install lightweight Home Assistant stubs when running outside HA Core env."""
    if "homeassistant" in sys.modules:
        return

    class _AttrObj:
        def __init__(self, **kwargs):
            for k, v in kwargs.items():
                setattr(self, k, v)

    # aiohttp stub
    aiohttp_mod = types.ModuleType("aiohttp")

    class ClientError(Exception):
        pass

    class ClientTimeout:
        def __init__(self, total=10):
            self.total = total

    aiohttp_mod.ClientError = ClientError
    aiohttp_mod.ClientTimeout = ClientTimeout
    sys.modules["aiohttp"] = aiohttp_mod

    # voluptuous stub
    vol_mod = types.ModuleType("voluptuous")

    class Schema:
        def __init__(self, schema, **kwargs):
            self.schema = schema

        def __call__(self, value):
            return value

    vol_mod.Schema = Schema
    vol_mod.Required = lambda k, default=None: k
    vol_mod.Optional = lambda k, default=None: k
    vol_mod.All = lambda *args: args[0] if args else None
    vol_mod.Coerce = lambda t: t
    vol_mod.Range = lambda **kwargs: (lambda v: v)
    sys.modules["voluptuous"] = vol_mod

    # homeassistant namespace
    ha_mod = types.ModuleType("homeassistant")
    sys.modules["homeassistant"] = ha_mod

    const_mod = types.ModuleType("homeassistant.const")
    const_mod.Platform = types.SimpleNamespace(SENSOR="sensor", BINARY_SENSOR="binary_sensor", BUTTON="button")
    const_mod.EntityCategory = types.SimpleNamespace(DIAGNOSTIC="diagnostic")
    const_mod.PERCENTAGE = "%"
    const_mod.UnitOfInformation = types.SimpleNamespace(GIGABYTES="GB")
    const_mod.UnitOfTemperature = types.SimpleNamespace(CELSIUS="°C")
    const_mod.UnitOfTime = types.SimpleNamespace(HOURS="h")
    sys.modules["homeassistant.const"] = const_mod

    core_mod = types.ModuleType("homeassistant.core")
    core_mod.HomeAssistant = object
    core_mod.ServiceCall = object
    core_mod.callback = lambda fn: fn
    sys.modules["homeassistant.core"] = core_mod

    ce_mod = types.ModuleType("homeassistant.config_entries")

    class ConfigEntry:
        def __init__(self, entry_id="e1", title="CrystalDiskInfo", data=None, options=None):
            self.entry_id = entry_id
            self.title = title
            self.data = data or {}
            self.options = options or {}
            self._unloads = []
            self._listeners = []

        def add_update_listener(self, listener):
            self._listeners.append(listener)
            return lambda: None

        def async_on_unload(self, cb):
            self._unloads.append(cb)

    class ConfigFlow:
        def __init_subclass__(cls, **kwargs):
            return None

        def __init__(self):
            self.hass = None
            self._unique_id = None

        async def async_set_unique_id(self, uid):
            self._unique_id = uid

        def _abort_if_unique_id_configured(self):
            return None

        def _get_reconfigure_entry(self):
            return self._reconfigure_entry

        def async_create_entry(self, title="", data=None):
            return {"type": "create_entry", "title": title, "data": data}

        def async_show_form(self, step_id, data_schema=None, errors=None):
            return {"type": "form", "step_id": step_id, "errors": errors or {}}

        def async_update_reload_and_abort(self, entry, data_updates=None):
            entry.data = {**entry.data, **(data_updates or {})}
            return {"type": "abort", "reason": "reconfigure_successful", "data": entry.data}

    class OptionsFlow:
        def async_create_entry(self, title="", data=None):
            return {"type": "create_entry", "title": title, "data": data}

        def async_show_form(self, step_id, data_schema=None, errors=None):
            return {"type": "form", "step_id": step_id, "errors": errors or {}}

    ce_mod.ConfigEntry = ConfigEntry
    ce_mod.ConfigFlow = ConfigFlow
    ce_mod.ConfigFlowResult = dict
    ce_mod.OptionsFlow = OptionsFlow
    sys.modules["homeassistant.config_entries"] = ce_mod

    http_mod = types.ModuleType("homeassistant.components.http")

    @dataclass
    class StaticPathConfig:
        url_path: str
        path: str
        cache_headers: bool = True

    http_mod.StaticPathConfig = StaticPathConfig
    sys.modules["homeassistant.components.http"] = http_mod

    comp_mod = types.ModuleType("homeassistant.components")
    sys.modules["homeassistant.components"] = comp_mod

    sensor_mod = types.ModuleType("homeassistant.components.sensor")
    sensor_mod.SensorDeviceClass = types.SimpleNamespace(TEMPERATURE="temperature", DATA_SIZE="data_size", DURATION="duration")
    sensor_mod.SensorStateClass = types.SimpleNamespace(MEASUREMENT="measurement", TOTAL_INCREASING="total_increasing")

    @dataclass(frozen=True, kw_only=True)
    class SensorEntityDescription:
        key: str
        translation_key: str | None = None
        native_unit_of_measurement: str | None = None
        device_class: str | None = None
        state_class: str | None = None
        entity_category: str | None = None

    class SensorEntity:
        pass

    sensor_mod.SensorEntityDescription = SensorEntityDescription
    sensor_mod.SensorEntity = SensorEntity
    sys.modules["homeassistant.components.sensor"] = sensor_mod

    bs_mod = types.ModuleType("homeassistant.components.binary_sensor")
    bs_mod.BinarySensorDeviceClass = types.SimpleNamespace(PROBLEM="problem")

    @dataclass(frozen=True, kw_only=True)
    class BinarySensorEntityDescription:
        key: str
        translation_key: str | None = None
        device_class: str | None = None
        entity_category: str | None = None

    class BinarySensorEntity:
        pass

    bs_mod.BinarySensorEntityDescription = BinarySensorEntityDescription
    bs_mod.BinarySensorEntity = BinarySensorEntity
    sys.modules["homeassistant.components.binary_sensor"] = bs_mod

    btn_mod = types.ModuleType("homeassistant.components.button")

    @dataclass(frozen=True, kw_only=True)
    class ButtonEntityDescription:
        key: str
        translation_key: str | None = None
        entity_category: str | None = None

    class ButtonEntity:
        pass

    btn_mod.ButtonEntityDescription = ButtonEntityDescription
    btn_mod.ButtonEntity = ButtonEntity
    sys.modules["homeassistant.components.button"] = btn_mod

    diag_mod = types.ModuleType("homeassistant.components.diagnostics")
    diag_mod.async_redact_data = lambda data, to_redact: {
        k: {
            sk: ("**REDACTED**" if sk in to_redact else sv)
            for sk, sv in v.items()
        }
        if isinstance(v, dict)
        else v
        for k, v in data.items()
    }
    sys.modules["homeassistant.components.diagnostics"] = diag_mod

    helpers_mod = types.ModuleType("homeassistant.helpers")
    sys.modules["homeassistant.helpers"] = helpers_mod

    aio_helper = types.ModuleType("homeassistant.helpers.aiohttp_client")
    aio_helper.async_get_clientsession = lambda hass: getattr(hass, "_session", None)
    sys.modules["homeassistant.helpers.aiohttp_client"] = aio_helper

    typing_helper = types.ModuleType("homeassistant.helpers.typing")
    typing_helper.ConfigType = dict
    sys.modules["homeassistant.helpers.typing"] = typing_helper

    cv_helper = types.ModuleType("homeassistant.helpers.config_validation")
    cv_helper.config_entry_only_config_schema = lambda d: (lambda cfg: cfg)
    sys.modules["homeassistant.helpers.config_validation"] = cv_helper

    dev_reg = types.ModuleType("homeassistant.helpers.device_registry")
    dev_reg.DeviceInfo = dict
    sys.modules["homeassistant.helpers.device_registry"] = dev_reg

    ent_plat = types.ModuleType("homeassistant.helpers.entity_platform")
    ent_plat.AddEntitiesCallback = object
    sys.modules["homeassistant.helpers.entity_platform"] = ent_plat

    upd_coord = types.ModuleType("homeassistant.helpers.update_coordinator")

    class UpdateFailed(Exception):
        pass

    class DataUpdateCoordinator:
        def __init__(self, hass, logger, *, name="", update_interval=None):
            self.hass = hass
            self.logger = logger
            self.name = name
            self.update_interval = update_interval
            self.data = {}

        def __class_getitem__(cls, item):
            return cls

        async def async_config_entry_first_refresh(self):
            self.data = await self._async_update_data()

        async def async_request_refresh(self):
            self.data = await self._async_update_data()

    class CoordinatorEntity:
        def __init__(self, coordinator):
            self.coordinator = coordinator

        def __class_getitem__(cls, item):
            return cls

    upd_coord.UpdateFailed = UpdateFailed
    upd_coord.DataUpdateCoordinator = DataUpdateCoordinator
    upd_coord.CoordinatorEntity = CoordinatorEntity
    sys.modules["homeassistant.helpers.update_coordinator"] = upd_coord


class FakeContent:
    def __init__(self, raw: bytes):
        self._raw = raw

    async def read(self, n: int = -1) -> bytes:
        return self._raw[:n] if n >= 0 else self._raw


class FakeResponse:
    def __init__(self, status: int, payload: dict | bytes):
        self.status = status
        self._payload = payload
        raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
        self.content = FakeContent(raw)

    async def json(self):
        return self._payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


class FakeSession:
    def __init__(self, routes: dict[str, tuple[int, dict | bytes]]):
        self.routes = routes
        self.calls: list[str] = []

    def get(self, url: str, headers=None, timeout=None, allow_redirects=True):
        self.calls.append(url)
        if url not in self.routes:
            raise OSError(f"Connection refused: {url}")
        status, payload = self.routes[url]
        return FakeResponse(status, payload)


class MarketplaceMetadataTests(unittest.TestCase):
    """Validate Marketplace (HACS), hassfest, and Add-on store metadata files."""

    def test_hacs_json(self) -> None:
        hacs_path = REPO_ROOT / "hacs.json"
        self.assertTrue(hacs_path.exists())
        data = json.loads(hacs_path.read_text(encoding="utf-8"))
        self.assertEqual(data["name"], "CrystalDiskInfo")
        self.assertEqual(data["homeassistant"], "2026.11.0")
        self.assertTrue(data["render_readme"])

    def test_manifest_json_hassfest_order(self) -> None:
        manifest = json.loads((COMP_DIR / "manifest.json").read_text(encoding="utf-8"))
        keys = list(manifest.keys())
        self.assertEqual(keys[:2], ["domain", "name"])
        self.assertEqual(keys[2:], sorted(keys[2:]))
        self.assertEqual(manifest["domain"], "crystal_disk_info")
        self.assertTrue(manifest["config_flow"])
        self.assertTrue(manifest["issue_tracker"].startswith("https://github.com/"))

        addon_cfg = (ADDON_DIR / "config.yaml").read_text(encoding="utf-8")
        self.assertIn(f'version: "{manifest["version"]}"', addon_cfg)
        self.assertTrue((REPO_ROOT / "repository.yaml").exists())

    def test_translations_and_icons_consistency(self) -> None:
        strings = json.loads((COMP_DIR / "strings.json").read_text(encoding="utf-8"))
        en = json.loads((COMP_DIR / "translations" / "en.json").read_text(encoding="utf-8"))
        ru = json.loads((COMP_DIR / "translations" / "ru.json").read_text(encoding="utf-8"))
        icons = json.loads((COMP_DIR / "icons.json").read_text(encoding="utf-8"))

        self.assertEqual(strings, en)

        def keys_tree(obj):
            if isinstance(obj, dict):
                return {k: keys_tree(v) for k, v in obj.items()}
            return type(obj).__name__

        self.assertEqual(keys_tree(strings), keys_tree(ru))
        self.assertEqual(set(strings["entity"]["sensor"].keys()), set(icons["entity"]["sensor"].keys()))
        self.assertEqual(set(strings["entity"]["binary_sensor"].keys()), set(icons["entity"]["binary_sensor"].keys()))
        self.assertEqual(set(strings["entity"]["button"].keys()), set(icons["entity"]["button"].keys()))


class IntegrationBehaviorTests(unittest.IsolatedAsyncioTestCase):
    """Test config flow, coordinator, platforms, diagnostics, and Lovelace registration."""

    @classmethod
    def setUpClass(cls) -> None:
        _install_ha_stubs()
        if str(REPO_ROOT) not in sys.path:
            sys.path.insert(0, str(REPO_ROOT))

    async def asyncSetUp(self) -> None:
        self.disk_payload = {
            "updated_at": 1700000000,
            "hostname": "test-rpi5-host",
            "disks": [
                {
                    "id": "testvendor_nvme_ssd_256gb_testserial00001",
                    "device": "/dev/nvme0n1",
                    "controller": "/dev/nvme0",
                    "bus_type": "NVMe",
                    "model": "TestVendor NVMe SSD 256GB",
                    "serial": "TESTSERIAL00001",
                    "firmware": "TESTFW01",
                    "interface": "PCIe 2.0 x1 | NVMe (NVM Express 1.3)",
                    "capacity_gb": 256.1,
                    "health_status": "Хорошо",
                    "health_code": "good",
                    "health_percent": 76,
                    "percentage_used": 24,
                    "available_spare": 100,
                    "spare_threshold": 5,
                    "temperature_c": 16.9,
                    "host_reads_gb": 10240.0,
                    "host_writes_gb": 7680.0,
                    "host_reads_formatted": "10.24 ТБ (10240 ГБ)",
                    "host_writes_formatted": "7.68 ТБ (7680 ГБ)",
                    "power_cycles": 100,
                    "power_on_hours": 1500,
                    "power_on_formatted": "1500 ч (62 дн. 12 ч)",
                    "unsafe_shutdowns": 10,
                    "media_errors": 0,
                    "error_log_entries": 42,
                    "critical_warning": 0,
                    "attributes": [{"id": "01", "name": "Crit", "raw": 0, "value": "0x00", "status": "ok"}],
                }
            ],
        }

    def _make_hass(self, routes: dict[str, tuple[int, dict]]):
        services_registered = {}
        static_paths = []
        created_resources = []
        reloaded = []

        class _Resources:
            loaded = True

            def async_items(self):
                return []

            async def async_create_item(self, data):
                created_resources.append(data)

        hass = types.SimpleNamespace(
            _session=FakeSession(routes),
            data={"lovelace": types.SimpleNamespace(resources=_Resources())},
            http=types.SimpleNamespace(
                async_register_static_paths=lambda paths: self._async_append(static_paths, paths)
            ),
            services=types.SimpleNamespace(
                has_service=lambda d, s: (d, s) in services_registered,
                async_register=lambda d, s, fn: services_registered.__setitem__((d, s), fn),
            ),
            config_entries=types.SimpleNamespace(
                async_reload=lambda eid: self._async_append(reloaded, eid),
                async_forward_entry_setups=lambda entry, platforms: self._async_noop(),
                async_unload_platforms=lambda entry, platforms: self._async_true(),
            ),
        )
        return hass, services_registered, static_paths, created_resources, reloaded

    @staticmethod
    async def _async_append(lst, val):
        lst.append(val)

    @staticmethod
    async def _async_noop():
        return None

    @staticmethod
    async def _async_true():
        return True

    async def test_coordinator_discovery_and_refresh(self) -> None:
        from custom_components.crystal_disk_info.coordinator import (
            CrystalDiskCoordinator,
            async_discover_addon_urls,
        )
        from homeassistant.config_entries import ConfigEntry
        from homeassistant.helpers.update_coordinator import UpdateFailed

        routes = {
            "http://supervisor/addons": (
                200,
                {"data": {"addons": [{"slug": "abc12345_crystal_disk_info"}]}},
            ),
            "http://supervisor/addons/abc12345_crystal_disk_info/info": (
                200,
                {"data": {"hostname": "abc12345-crystal-disk-info", "ip_address": "198.51.100.10"}},
            ),
            "http://abc12345-crystal-disk-info:8099/api/disks": (200, self.disk_payload),
            "http://abc12345-crystal-disk-info:8099/api/disks?refresh=1": (200, self.disk_payload),
        }
        hass, *_ = self._make_hass(routes)
        with patch.dict(os.environ, {"SUPERVISOR_TOKEN": "tok"}):
            urls = await async_discover_addon_urls(hass)
        self.assertEqual(urls[0], "http://abc12345-crystal-disk-info:8099")

        entry = ConfigEntry(data={"addon_url": "http://abc12345-crystal-disk-info:8099", "scan_interval": 30})
        coord = CrystalDiskCoordinator(hass, entry)
        self.assertEqual(coord.update_interval, timedelta(seconds=30))
        await coord.async_config_entry_first_refresh()
        self.assertIn("testvendor_nvme_ssd_256gb_testserial00001", coord.data)

        await coord.async_refresh_now()
        self.assertIn("http://abc12345-crystal-disk-info:8099/api/disks?refresh=1", hass._session.calls)

        hass._session.routes["http://abc12345-crystal-disk-info:8099/api/disks"] = (500, {})
        with self.assertRaises(UpdateFailed):
            await coord._async_update_data()

        # Verify malformed disks type and oversized response are rejected, and credentials scrubbed from errors
        hass._session.routes["http://abc12345-crystal-disk-info:8099/api/disks"] = (200, {"disks": "not-a-list"})
        with self.assertRaises(UpdateFailed):
            await coord._async_update_data()

        oversized = b"{" + b" " * (2 * 1024 * 1024 + 32) + b"}"
        hass._session.routes["http://abc12345-crystal-disk-info:8099/api/disks"] = (200, oversized)
        with self.assertRaises(UpdateFailed):
            await coord._async_update_data()

        secret_entry = ConfigEntry(data={"addon_url": "http://u:secretpass@abc12345-crystal-disk-info:8099?tok=leak", "scan_interval": 30})
        secret_coord = CrystalDiskCoordinator(hass, secret_entry)
        with self.assertRaises(UpdateFailed) as err_ctx:
            await secret_coord._async_update_data()
        self.assertNotIn("secretpass", str(err_ctx.exception))
        self.assertNotIn("tok=leak", str(err_ctx.exception))

    async def test_config_flow_and_options_flow(self) -> None:
        from custom_components.crystal_disk_info.config_flow import CrystalDiskConfigFlow
        from homeassistant.config_entries import ConfigEntry

        hass, *_ = self._make_hass(
            {"http://local-crystal-disk-info:8099/api/disks": (200, self.disk_payload)}
        )
        flow = CrystalDiskConfigFlow()
        flow.hass = hass

        form = await flow.async_step_user(None)
        self.assertEqual(form["type"], "form")

        bad = await flow.async_step_user({"addon_url": "http://bad:8099", "scan_interval": 60})
        self.assertEqual(bad["errors"]["base"], "cannot_connect")

        bad_scheme = await flow.async_step_user({"addon_url": "file:///etc/passwd", "scan_interval": 60})
        self.assertEqual(bad_scheme["errors"]["base"], "cannot_connect")

        bad_empty = await flow.async_step_user({"addon_url": "not-a-url", "scan_interval": 60})
        self.assertEqual(bad_empty["errors"]["base"], "cannot_connect")

        created = await flow.async_step_user(
            {"addon_url": "http://local-crystal-disk-info:8099/", "scan_interval": 45}
        )
        self.assertEqual(created["type"], "create_entry")
        self.assertEqual(created["data"]["addon_url"], "http://local-crystal-disk-info:8099")

        entry = ConfigEntry(data={"addon_url": "http://local-crystal-disk-info:8099", "scan_interval": 60})
        flow._reconfigure_entry = entry
        reconf = await flow.async_step_reconfigure(
            {"addon_url": "http://local-crystal-disk-info:8099", "scan_interval": 120}
        )
        self.assertEqual(reconf["reason"], "reconfigure_successful")
        self.assertEqual(entry.data["scan_interval"], 120)

        opt_flow = CrystalDiskConfigFlow.async_get_options_flow(entry)
        opt_flow.hass = hass
        opt_flow.config_entry = entry
        opt_res = await opt_flow.async_step_init(
            {"addon_url": "http://local-crystal-disk-info:8099", "scan_interval": 90}
        )
        self.assertEqual(opt_res["data"]["scan_interval"], 90)

    async def test_platforms_diagnostics_and_init(self) -> None:
        import custom_components.crystal_disk_info as cdi_init
        from custom_components.crystal_disk_info.binary_sensor import async_setup_entry as bs_setup
        from custom_components.crystal_disk_info.button import async_setup_entry as btn_setup
        from custom_components.crystal_disk_info.diagnostics import async_get_config_entry_diagnostics
        from custom_components.crystal_disk_info.sensor import SENSORS, async_setup_entry as sensor_setup
        from homeassistant.config_entries import ConfigEntry

        routes = {
            "http://local-crystal-disk-info:8099/api/disks": (200, self.disk_payload),
            "http://local-crystal-disk-info:8099/api/disks?refresh=1": (200, self.disk_payload),
        }
        hass, svcs, static_paths, created_resources, _ = self._make_hass(routes)
        entry = ConfigEntry(data={"addon_url": "http://local-crystal-disk-info:8099", "scan_interval": 60})

        self.assertTrue(await cdi_init.async_setup(hass, {}))
        self.assertEqual(len(static_paths), 1)
        self.assertIn(("crystal_disk_info", "refresh"), svcs)

        self.assertTrue(await cdi_init.async_setup_entry(hass, entry))
        self.assertEqual(len(created_resources), 1)
        self.assertIn("/crystal_disk_info/crystal-disk-card.js?v=", created_resources[0]["url"])

        sensors = []
        await sensor_setup(hass, entry, sensors.extend)
        self.assertEqual(len(sensors), len(SENSORS))
        health_s = next(s for s in sensors if s.entity_description.key == "health")
        self.assertEqual(health_s.native_value, "Хорошо")
        self.assertEqual(len(health_s.extra_state_attributes["smart_attributes"]), 1)

        bins = []
        await bs_setup(hass, entry, bins.extend)
        self.assertEqual(len(bins), 1)
        self.assertFalse(bins[0].is_on)

        # Simulate SMART failure on coordinator data -> binary sensor flips True
        disk_id = "testvendor_nvme_ssd_256gb_testserial00001"
        hass.data["crystal_disk_info"][entry.entry_id].data[disk_id]["media_errors"] = 1
        self.assertTrue(bins[0].is_on)

        btns = []
        await btn_setup(hass, entry, btns.extend)
        self.assertEqual(len(btns), 1)
        await btns[0].async_press()
        self.assertIn("http://local-crystal-disk-info:8099/api/disks?refresh=1", hass._session.calls)

        entry.data["addon_url"] = "http://admin:supersecret@local-crystal-disk-info:8099/base?token=abc#frag"
        diag = await async_get_config_entry_diagnostics(hass, entry)
        self.assertEqual(diag["entry"]["data"]["addon_url"], "http://local-crystal-disk-info:8099/base")
        self.assertEqual(diag["disks"]["disk_1"]["serial"], "**REDACTED**")
        self.assertEqual(diag["disks"]["disk_1"]["id"], "**REDACTED**")


if __name__ == "__main__":
    unittest.main()

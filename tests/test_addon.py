"""Unit and HTTP endpoint tests for the CrystalDiskInfo SMART Monitor add-on."""

from __future__ import annotations

from http.server import ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

REPO_ROOT = Path(__file__).resolve().parent.parent
APP_PATH = REPO_ROOT / "crystal_disk_info" / "app.py"

SPEC = importlib.util.spec_from_file_location("cdi_addon_app", APP_PATH)
assert SPEC and SPEC.loader
app = importlib.util.module_from_spec(SPEC)
sys.modules["cdi_addon_app"] = app
SPEC.loader.exec_module(app)


class AddonUnitTests(unittest.TestCase):
    """Test SMART parsing, formatting, health evaluation, and HTTP endpoints."""

    def test_norm_temp(self) -> None:
        self.assertEqual(app.norm_temp(290), 16.9)
        self.assertEqual(app.norm_temp(310.15), 37.0)
        self.assertEqual(app.norm_temp(42.5), 42.5)
        self.assertIsNone(app.norm_temp(None))
        self.assertIsNone(app.norm_temp(True))
        self.assertIsNone(app.norm_temp("not-a-number"))

    def test_formatters(self) -> None:
        self.assertEqual(app.format_bytes_ru(None), "—")
        self.assertEqual(app.format_bytes_ru(500_000_000_000), "500.0 ГБ")
        self.assertEqual(app.format_bytes_ru(12_340_000_000_000), "12.34 ТБ (12340 ГБ)")
        self.assertEqual(app.format_hours_ru(None), "—")
        self.assertEqual(app.format_hours_ru(12), "12 ч")
        self.assertEqual(app.format_hours_ru(1500), "1500 ч (62 дн. 12 ч)")

    def test_dev_path_validation(self) -> None:
        self.assertTrue(app.is_safe_dev_path("/dev/nvme0"))
        self.assertTrue(app.is_safe_dev_path("/dev/sda"))
        self.assertFalse(app.is_safe_dev_path("/etc/passwd"))
        self.assertFalse(app.is_safe_dev_path("/dev/../etc/passwd"))
        self.assertFalse(app.is_safe_dev_path("--version"))
        self.assertIsNone(app.inspect_nvme("--version", "/dev/nvme0n1", None))
        self.assertIsNone(app.inspect_smartctl_sata_or_usb("/dev/../etc/passwd", {}))

    def test_read_pcie_link_info(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dev = Path(tmp) / "nvme0" / "device"
            dev.mkdir(parents=True)
            (dev / "current_link_speed").write_text("5.0 GT/s PCIe\n", encoding="utf-8")
            (dev / "current_link_width").write_text("1\n", encoding="utf-8")
            self.assertEqual(app.read_pcie_link_info("nvme0", Path(tmp)), "PCIe 2.0 x1 | NVMe")
            self.assertEqual(app.read_pcie_link_info("nvme9", Path(tmp)), "PCIe | NVMe")

    def test_inspect_nvme_healthy_and_critical(self) -> None:
        smart = {
            "critical_warning": 0,
            "temperature": 290,
            "temperature_sensor_1": 290,
            "avail_spare": 100,
            "spare_thresh": 5,
            "percent_used": 24,
            "data_units_read": 20000000,
            "data_units_written": 15000000,
            "host_read_commands": 100000000,
            "host_write_commands": 120000000,
            "controller_busy_time": 500,
            "power_cycles": 100,
            "power_on_hours": 1500,
            "unsafe_shutdowns": 10,
            "media_errors": 0,
            "num_err_log_entries": 42,
            "warning_temp_time": 5,
            "critical_comp_time": 0,
        }
        id_ctrl = {
            "mn": "TestVendor NVMe SSD 256GB ",
            "sn": "TESTSERIAL00001",
            "fr": "TESTFW01",
            "ver": 0x00010300,
        }
        lsblk_dev = {"path": "/dev/nvme0n1", "size": 256060514304}

        def fake_run(cmd, timeout=10):
            if cmd[:2] == ["nvme", "smart-log"]:
                return 0, json.dumps(smart), ""
            if cmd[:2] == ["nvme", "id-ctrl"]:
                return 0, json.dumps(id_ctrl), ""
            return 1, "", "unsupported"

        with patch.object(app, "run_cmd", side_effect=fake_run):
            disk = app.inspect_nvme("/dev/nvme0", "/dev/nvme0n1", lsblk_dev)
            assert disk is not None
            self.assertEqual(disk["id"], "testvendor_nvme_ssd_256gb_testserial00001")
            self.assertEqual(disk["health_status"], "Хорошо")
            self.assertEqual(disk["health_code"], "good")
            self.assertEqual(disk["health_percent"], 76)
            self.assertEqual(disk["temperature_c"], 16.9)
            self.assertEqual(disk["capacity_gb"], 256.1)
            row_0f = next(r for r in disk["attributes"] if r["id"] == "0F")
            self.assertEqual(row_0f["status"], "ok")

            # Now test media errors -> bad status
            smart_bad = {**smart, "media_errors": 2, "temperature": 350}
            with patch.object(
                app,
                "run_cmd",
                side_effect=lambda cmd, timeout=10: (0, json.dumps(smart_bad if cmd[1] == "smart-log" else id_ctrl), ""),
            ):
                bad_disk = app.inspect_nvme("/dev/nvme0", "/dev/nvme0n1", lsblk_dev)
                assert bad_disk is not None
                self.assertEqual(bad_disk["health_status"], "Плохо")
                self.assertEqual(bad_disk["health_code"], "bad")

    def test_inspect_smartctl_and_mmc_fallback_and_dedup(self) -> None:
        sata_payload = {
            "model_name": "Crucial MX500",
            "serial_number": "ABC123",
            "firmware_version": "M3CR045",
            "user_capacity": {"bytes": 500107862016},
            "smart_status": {"passed": True},
            "temperature": {"current": 34},
            "power_on_time": {"hours": 1200},
            "power_cycle_count": 40,
            "ata_smart_attributes": {
                "table": [
                    {"id": 231, "name": "SSD_Life_Left", "value": 92, "worst": 92, "thresh": 10, "raw": {"value": 8, "string": "8"}}
                ]
            },
        }
        lsblk_out = {
            "blockdevices": [
                {"path": "/dev/zram0", "type": "disk", "size": 1000},
                {"path": "/dev/nvme0n1", "type": "disk", "size": 256060514304},
                {"path": "/dev/sda", "type": "disk", "size": 500107862016, "tran": "usb"},
                {"path": "/dev/mmcblk0", "type": "disk", "size": 32000000000, "model": "SD32G"},
            ]
        }

        def fake_run(cmd, timeout=10):
            if cmd[0] == "lsblk":
                return 0, json.dumps(lsblk_out), ""
            if cmd[:2] == ["nvme", "smart-log"]:
                return 0, json.dumps({"temperature": 300, "percent_used": 5, "avail_spare": 100, "spare_thresh": 5}), ""
            if cmd[:2] == ["nvme", "id-ctrl"]:
                return 0, json.dumps({"mn": "NVMe Test", "sn": "NV1"}), ""
            if cmd[0] == "smartctl" and "/dev/sda" in cmd and "-d" in cmd and "sat" in cmd:
                return 0, json.dumps(sata_payload), ""
            return 1, "", ""

        with tempfile.TemporaryDirectory() as tmp:
            dev_dir = Path(tmp) / "dev"
            dev_dir.mkdir()
            (dev_dir / "nvme0").write_text("", encoding="utf-8")
            (dev_dir / "nvme0n1").write_text("", encoding="utf-8")
            sys_block = Path(tmp) / "sys_block"
            (sys_block / "mmcblk0" / "device").mkdir(parents=True)
            (sys_block / "mmcblk0" / "device" / "name").write_text("SC32G\n", encoding="utf-8")
            (sys_block / "mmcblk0" / "device" / "serial").write_text("0x123456\n", encoding="utf-8")

            with patch.object(app, "run_cmd", side_effect=fake_run):
                result = app.collect_all_disks(dev_root=dev_dir, sys_block_root=sys_block)

            ids = [d["id"] for d in result["disks"]]
            self.assertEqual(len(ids), 3)
            self.assertIn("nvme_test_nv1", ids)
            self.assertIn("crucial_mx500_abc123", ids)
            self.assertIn("sc32g_0x123456", ids)
            sda = next(d for d in result["disks"] if d["id"] == "crucial_mx500_abc123")
            self.assertEqual(sda["health_percent"], 92)
            self.assertEqual(sda["bus_type"], "USB")

    def test_http_server_endpoints(self) -> None:
        sample = {"updated_at": 1700000000, "hostname": "test-host", "disks": [{"id": "d1", "model": "Test"}]}
        with patch.object(app, "collect_all_disks", return_value=sample) as mock_collect:
            with app.CACHE_LOCK:
                app.CACHE_DATA.clear()
                app.CACHE_DATA.update(sample)
            server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
            port = server.server_address[1]
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as r:
                    self.assertEqual(r.status, 200)
                    h = json.loads(r.read().decode("utf-8"))
                    self.assertEqual(h["status"], "ok")
                    self.assertEqual(h["disks"], 1)

                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/disks", timeout=5) as r:
                    self.assertEqual(r.status, 200)
                    d = json.loads(r.read().decode("utf-8"))
                    self.assertEqual(d["disks"][0]["id"], "d1")
                self.assertEqual(mock_collect.call_count, 0)

                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/disks?refresh=1", timeout=5) as r:
                    self.assertEqual(r.status, 200)
                self.assertEqual(mock_collect.call_count, 1)

                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(f"http://127.0.0.1:{port}/unknown", timeout=5)
                self.assertEqual(ctx.exception.code, 404)
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()

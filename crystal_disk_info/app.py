"""HTTP SMART telemetry service for Home Assistant CrystalDiskInfo."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import socket
import subprocess
import threading
import time
from typing import Any

ADDON_VERSION = "1.1.1"
OPTIONS_PATH = Path("/data/options.json")
DEFAULT_SCAN_INTERVAL = 60
DEFAULT_WARN_TEMP_C = 65
DEFAULT_CRIT_TEMP_C = 75

CACHE_LOCK = threading.Lock()
REFRESH_LOCK = threading.Lock()
LAST_FORCE_REFRESH = 0.0
FORCE_REFRESH_COOLDOWN_SEC = 2.0
DEV_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$")
CACHE_DATA: dict[str, Any] = {"updated_at": 0, "hostname": socket.gethostname(), "disks": []}


def read_options() -> dict[str, int]:
    """Read add-on runtime options with safe bounds."""
    scan_interval = DEFAULT_SCAN_INTERVAL
    warn_temp = DEFAULT_WARN_TEMP_C
    crit_temp = DEFAULT_CRIT_TEMP_C
    try:
        if OPTIONS_PATH.exists():
            opts = json.loads(OPTIONS_PATH.read_text(encoding="utf-8"))
            scan_interval = max(10, min(3600, int(opts.get("scan_interval", DEFAULT_SCAN_INTERVAL))))
            warn_temp = max(40, min(95, int(opts.get("warn_temp_c", DEFAULT_WARN_TEMP_C))))
            crit_temp = max(warn_temp + 5, min(105, int(opts.get("crit_temp_c", DEFAULT_CRIT_TEMP_C))))
    except Exception:
        pass
    return {"scan_interval": scan_interval, "warn_temp_c": warn_temp, "crit_temp_c": crit_temp}


def is_safe_dev_path(dev_path: str, allowed_root: Path = Path("/dev")) -> bool:
    """Validate that a block/character device path sits directly under allowed_root."""
    if not dev_path or ".." in dev_path:
        return False
    p = Path(dev_path)
    return p.parent == allowed_root and bool(DEV_NAME_RE.fullmatch(p.name))


def run_cmd(cmd: list[str], timeout: int = 10) -> tuple[int, str, str]:
    """Execute a subprocess command and return (returncode, stdout, stderr)."""
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        return proc.returncode, proc.stdout, proc.stderr
    except Exception as exc:
        return -1, "", str(exc)


def norm_temp(raw_val: Any) -> float | None:
    """Normalize NVMe Kelvin or Celsius values into rounded Celsius."""
    if raw_val is None or isinstance(raw_val, bool):
        return None
    try:
        temp = float(raw_val)
    except (TypeError, ValueError):
        return None
    if temp > 180:
        temp -= 273.15
    return round(temp, 1)


def read_pcie_link_info(ctrl_name: str, sys_nvme_root: Path = Path("/sys/class/nvme")) -> str:
    """Read active PCIe generation and lane width from sysfs."""
    base = sys_nvme_root / ctrl_name / "device"
    try:
        speed = (base / "current_link_speed").read_text(encoding="utf-8").strip()
        width = (base / "current_link_width").read_text(encoding="utf-8").strip()
        gen_map = {
            "2.5 GT/s": "PCIe 1.0",
            "5.0 GT/s": "PCIe 2.0",
            "8.0 GT/s": "PCIe 3.0",
            "16.0 GT/s": "PCIe 4.0",
            "32.0 GT/s": "PCIe 5.0",
        }
        gen = next((label for token, label in gen_map.items() if token in speed), speed)
        return f"{gen} x{width} | NVMe"
    except Exception:
        return "PCIe | NVMe"


def format_bytes_ru(num_bytes: int | float | None) -> str:
    """Format byte count as human-readable Russian TB/GB string."""
    if num_bytes is None:
        return "—"
    gb = num_bytes / 1_000_000_000
    if gb >= 1000:
        return f"{gb / 1000:.2f} ТБ ({int(round(gb))} ГБ)"
    return f"{gb:.1f} ГБ"


def format_hours_ru(hours: int | None) -> str:
    """Format power-on hours with day/hour breakdown."""
    if hours is None:
        return "—"
    days, rem = divmod(hours, 24)
    if days > 0:
        return f"{hours} ч ({days} дн. {rem} ч)"
    return f"{hours} ч"


def make_disk_id(model: str, serial: str, fallback: str) -> str:
    """Generate deterministic lowercase disk ID."""
    seed = f"{model}_{serial}" if serial else fallback
    return re.sub(r"[^a-zA-Z0-9_]+", "_", seed).strip("_").lower()


def attr_row(aid: str, name: str, raw_val: Any, formatted: str, status: str = "ok") -> dict[str, Any]:
    """Create one CrystalDiskInfo attribute table row."""
    return {"id": aid, "name": name, "raw": raw_val, "value": formatted, "status": status}


def _evaluate_health(
    *,
    crit_warn: int,
    media_errors: int,
    avail_spare: int,
    spare_thresh: int,
    health_pct: int,
    temp_c: float | None,
    warn_temp_c: int,
    crit_temp_c: int,
) -> tuple[str, str]:
    if (
        crit_warn != 0
        or media_errors > 0
        or avail_spare <= spare_thresh
        or health_pct <= 10
        or (temp_c is not None and temp_c >= crit_temp_c)
    ):
        return "Плохо", "bad"
    if health_pct <= 25 or (temp_c is not None and temp_c >= warn_temp_c):
        return "Тревога", "caution"
    return "Хорошо", "good"


def inspect_nvme(
    ctrl_path: str,
    ns_path: str,
    lsblk_dev: dict[str, Any] | None,
    opts: dict[str, int] | None = None,
    sys_nvme_root: Path = Path("/sys/class/nvme"),
    dev_root: Path = Path("/dev"),
) -> dict[str, Any] | None:
    """Collect SMART and controller metadata for an NVMe device via nvme-cli."""
    if not is_safe_dev_path(ctrl_path, allowed_root=dev_root):
        return None
    opts = opts or {"warn_temp_c": DEFAULT_WARN_TEMP_C, "crit_temp_c": DEFAULT_CRIT_TEMP_C}
    ctrl_name = Path(ctrl_path).name
    rc_s, out_s, err_s = run_cmd(["nvme", "smart-log", ctrl_path, "-o", "json"])
    if rc_s != 0 or not out_s.strip():
        print(f"nvme smart-log failed for {ctrl_path}: rc={rc_s} err={err_s!r}", flush=True)
        return None
    smart = json.loads(out_s)

    id_ctrl: dict[str, Any] = {}
    rc_c, out_c, _ = run_cmd(["nvme", "id-ctrl", ctrl_path, "-o", "json"])
    if rc_c == 0 and out_c.strip():
        try:
            id_ctrl = json.loads(out_c)
        except Exception:
            id_ctrl = {}

    model = (id_ctrl.get("mn") or (lsblk_dev or {}).get("model") or ctrl_name).strip()
    serial = (id_ctrl.get("sn") or (lsblk_dev or {}).get("serial") or "").strip()
    firmware = (id_ctrl.get("fr") or (lsblk_dev or {}).get("rev") or "").strip()
    nvme_ver_raw = id_ctrl.get("ver")
    nvme_spec = ""
    if isinstance(nvme_ver_raw, int) and nvme_ver_raw > 0:
        maj = (nvme_ver_raw >> 16) & 0xFFFF
        min_v = (nvme_ver_raw >> 8) & 0xFF
        nvme_spec = f"NVM Express {maj}.{min_v}"

    size_bytes = int((lsblk_dev or {}).get("size") or 0)
    if not size_bytes and isinstance(id_ctrl.get("tnvmcap"), int):
        size_bytes = int(id_ctrl["tnvmcap"])

    crit_warn = int(smart.get("critical_warning", 0) or 0)
    temp_c = norm_temp(smart.get("temperature"))
    temp_s1 = norm_temp(smart.get("temperature_sensor_1"))
    temp_s2 = norm_temp(smart.get("temperature_sensor_2"))
    avail_spare = int(smart.get("avail_spare", 100) or 0)
    spare_thresh = int(smart.get("spare_thresh", 10) or 0)
    pct_used = int(smart.get("percent_used", 0) or 0)
    health_pct = max(0, min(100, 100 - pct_used))

    du_read = int(smart.get("data_units_read", 0) or 0)
    du_written = int(smart.get("data_units_written", 0) or 0)
    host_reads_bytes = du_read * 512000
    host_writes_bytes = du_written * 512000
    host_reads_gb = round(host_reads_bytes / 1_000_000_000, 2)
    host_writes_gb = round(host_writes_bytes / 1_000_000_000, 2)

    host_read_cmds = int(smart.get("host_read_commands", 0) or 0)
    host_write_cmds = int(smart.get("host_write_commands", 0) or 0)
    ctrl_busy_time = int(smart.get("controller_busy_time", 0) or 0)
    power_cycles = int(smart.get("power_cycles", 0) or 0)
    power_on_hours = int(smart.get("power_on_hours", 0) or 0)
    unsafe_shutdowns = int(smart.get("unsafe_shutdowns", 0) or 0)
    media_errors = int(smart.get("media_errors", 0) or 0)
    err_log_entries = int(smart.get("num_err_log_entries", 0) or 0)
    warn_temp_time = int(smart.get("warning_temp_time", 0) or 0)
    crit_temp_time = int(smart.get("critical_comp_time", 0) or 0)

    warn_t = opts["warn_temp_c"]
    crit_t = opts["crit_temp_c"]
    health_status, health_code = _evaluate_health(
        crit_warn=crit_warn,
        media_errors=media_errors,
        avail_spare=avail_spare,
        spare_thresh=spare_thresh,
        health_pct=health_pct,
        temp_c=temp_c,
        warn_temp_c=warn_t,
        crit_temp_c=crit_t,
    )

    link_info = read_pcie_link_info(ctrl_name, sys_nvme_root=sys_nvme_root)
    iface_str = link_info + (f" ({nvme_spec})" if nvme_spec else "")

    temp_status = (
        "crit" if (temp_c is not None and temp_c >= crit_t)
        else ("warn" if (temp_c is not None and temp_c >= warn_t) else "ok")
    )

    attributes = [
        attr_row("01", "Критическое предупреждение", crit_warn, f"0x{crit_warn:02X}", "crit" if crit_warn else "ok"),
        attr_row("02", "Композитная температура", temp_c, f"{temp_c} °C" if temp_c is not None else "—", temp_status),
        attr_row("03", "Доступный резерв", avail_spare, f"{avail_spare} %", "crit" if avail_spare <= spare_thresh else "ok"),
        attr_row("04", "Порог доступного резерва", spare_thresh, f"{spare_thresh} %", "ok"),
        attr_row("05", "Использовано ресурса", pct_used, f"{pct_used} % (остаток {health_pct} %)", "warn" if pct_used >= 80 else "ok"),
        attr_row("06", "Всего хост-чтений (Data Units Read)", du_read, format_bytes_ru(host_reads_bytes), "ok"),
        attr_row("07", "Всего хост-записей (Data Units Written)", du_written, format_bytes_ru(host_writes_bytes), "ok"),
        attr_row("08", "Команд чтения хоста", host_read_cmds, f"{host_read_cmds:,}".replace(",", " "), "ok"),
        attr_row("09", "Команд записи хоста", host_write_cmds, f"{host_write_cmds:,}".replace(",", " "), "ok"),
        attr_row("0A", "Время занятости контроллера", ctrl_busy_time, f"{ctrl_busy_time} мин", "ok"),
        attr_row("0B", "Число включений (Power Cycles)", power_cycles, str(power_cycles), "ok"),
        attr_row("0C", "Общее время работы (Power On Hours)", power_on_hours, format_hours_ru(power_on_hours), "ok"),
        attr_row("0D", "Небезопасных отключений (Unsafe Shutdowns)", unsafe_shutdowns, str(unsafe_shutdowns), "warn" if unsafe_shutdowns > 50 else "ok"),
        attr_row("0E", "Ошибки целостности носителя (Media Errors)", media_errors, str(media_errors), "crit" if media_errors else "ok"),
        attr_row("0F", "Записей в журнале ошибок", err_log_entries, str(err_log_entries), "ok"),
    ]
    if temp_s1 is not None:
        attributes.append(attr_row("10", "Датчик температуры 1", temp_s1, f"{temp_s1} °C", "ok"))
    if temp_s2 is not None:
        attributes.append(attr_row("11", "Датчик температуры 2", temp_s2, f"{temp_s2} °C", "ok"))
    attributes.append(attr_row("12", "Время превышения порога температуры", warn_temp_time, f"{warn_temp_time} мин", "warn" if warn_temp_time else "ok"))
    attributes.append(attr_row("13", "Время критической температуры", crit_temp_time, f"{crit_temp_time} мин", "crit" if crit_temp_time else "ok"))

    return {
        "id": make_disk_id(model, serial, ctrl_name),
        "device": ns_path,
        "controller": ctrl_path,
        "bus_type": "NVMe",
        "model": model,
        "serial": serial,
        "firmware": firmware,
        "interface": iface_str,
        "capacity_bytes": size_bytes,
        "capacity_gb": round(size_bytes / 1_000_000_000, 1) if size_bytes else 0,
        "health_status": health_status,
        "health_code": health_code,
        "health_percent": health_pct,
        "percentage_used": pct_used,
        "available_spare": avail_spare,
        "spare_threshold": spare_thresh,
        "temperature_c": temp_c,
        "host_reads_gb": host_reads_gb,
        "host_writes_gb": host_writes_gb,
        "host_reads_formatted": format_bytes_ru(host_reads_bytes),
        "host_writes_formatted": format_bytes_ru(host_writes_bytes),
        "power_cycles": power_cycles,
        "power_on_hours": power_on_hours,
        "power_on_formatted": format_hours_ru(power_on_hours),
        "unsafe_shutdowns": unsafe_shutdowns,
        "media_errors": media_errors,
        "error_log_entries": err_log_entries,
        "critical_warning": crit_warn,
        "attributes": attributes,
    }


def inspect_smartctl_sata_or_usb(
    dev_path: str,
    lsblk_dev: dict[str, Any],
    opts: dict[str, int] | None = None,
) -> dict[str, Any] | None:
    """Collect SMART telemetry via smartctl for SATA/USB disks and USB NVMe enclosures."""
    if not is_safe_dev_path(dev_path):
        return None
    opts = opts or {"warn_temp_c": DEFAULT_WARN_TEMP_C, "crit_temp_c": DEFAULT_CRIT_TEMP_C}
    raw_json = None
    for extra in ([], ["-d", "sat"], ["-d", "sntrealtek"], ["-d", "sntjmicron"]):
        rc, out, _ = run_cmd(["smartctl", "-a", "-j", *extra, dev_path])
        if rc >= 0 and out.strip():
            try:
                parsed = json.loads(out)
                if (
                    parsed.get("smart_status") is not None
                    or parsed.get("ata_smart_attributes") is not None
                    or parsed.get("nvme_smart_health_information_log") is not None
                ):
                    raw_json = parsed
                    break
            except Exception:
                pass
    if not raw_json:
        return None

    model = (raw_json.get("model_name") or lsblk_dev.get("model") or Path(dev_path).name).strip()
    serial = (raw_json.get("serial_number") or lsblk_dev.get("serial") or "").strip()
    firmware = (raw_json.get("firmware_version") or lsblk_dev.get("rev") or "").strip()
    size_bytes = int(raw_json.get("user_capacity", {}).get("bytes") or lsblk_dev.get("size") or 0)
    passed = raw_json.get("smart_status", {}).get("passed")
    temp_c = norm_temp(raw_json.get("temperature", {}).get("current"))
    power_on_hours = raw_json.get("power_on_time", {}).get("hours")
    power_cycles = raw_json.get("power_cycle_count")

    attrs = []
    pct_used = None
    for row in raw_json.get("ata_smart_attributes", {}).get("table", []):
        aid = f"{int(row.get('id', 0)):02X}"
        name = row.get("name", "")
        val = row.get("value")
        worst = row.get("worst")
        thresh = row.get("thresh")
        raw_str = row.get("raw", {}).get("string") or str(row.get("raw", {}).get("value", ""))
        st = "crit" if (thresh and val is not None and val <= thresh) else "ok"
        attrs.append(attr_row(aid, name, row.get("raw", {}).get("value"), f"{raw_str} (норм. {val}/{worst})", st))
        if int(row.get("id", 0)) in (177, 231, 233) and isinstance(val, int) and 0 <= val <= 100:
            pct_used = 100 - val

    health_pct = max(0, min(100, 100 - pct_used)) if pct_used is not None else (100 if passed is not False else 0)
    health_status, health_code = _evaluate_health(
        crit_warn=0 if passed is not False else 1,
        media_errors=0,
        avail_spare=100,
        spare_thresh=0,
        health_pct=health_pct,
        temp_c=temp_c,
        warn_temp_c=opts["warn_temp_c"],
        crit_temp_c=opts["crit_temp_c"],
    )

    bus = (lsblk_dev.get("tran") or "SATA/USB").upper()
    return {
        "id": make_disk_id(model, serial, Path(dev_path).name),
        "device": dev_path,
        "controller": dev_path,
        "bus_type": bus,
        "model": model,
        "serial": serial,
        "firmware": firmware,
        "interface": bus,
        "capacity_bytes": size_bytes,
        "capacity_gb": round(size_bytes / 1_000_000_000, 1) if size_bytes else 0,
        "health_status": health_status,
        "health_code": health_code,
        "health_percent": health_pct,
        "percentage_used": pct_used if pct_used is not None else 0,
        "available_spare": 100,
        "spare_threshold": 0,
        "temperature_c": temp_c,
        "host_reads_gb": None,
        "host_writes_gb": None,
        "host_reads_formatted": "—",
        "host_writes_formatted": "—",
        "power_cycles": power_cycles,
        "power_on_hours": power_on_hours,
        "power_on_formatted": format_hours_ru(power_on_hours),
        "unsafe_shutdowns": None,
        "media_errors": 0,
        "error_log_entries": 0,
        "critical_warning": 0 if passed is not False else 1,
        "attributes": attrs,
    }


def inspect_mmc_device(
    dev_path: str,
    lsblk_dev: dict[str, Any],
    sys_block_root: Path = Path("/sys/block"),
) -> dict[str, Any] | None:
    """Fallback inventory entry for SD/eMMC boot media that do not expose ATA/NVMe SMART."""
    dev_name = Path(dev_path).name
    if not dev_name.startswith("mmcblk"):
        return None
    dev_dir = sys_block_root / dev_name / "device"
    model = (lsblk_dev.get("model") or "").strip()
    serial = (lsblk_dev.get("serial") or "").strip()
    date_str = ""
    try:
        if (dev_dir / "name").exists():
            model = (dev_dir / "name").read_text(encoding="utf-8").strip() or model
        if (dev_dir / "serial").exists():
            serial = (dev_dir / "serial").read_text(encoding="utf-8").strip() or serial
        if (dev_dir / "date").exists():
            date_str = (dev_dir / "date").read_text(encoding="utf-8").strip()
    except Exception:
        pass
    model = model or f"SD/eMMC ({dev_name})"
    size_bytes = int(lsblk_dev.get("size") or 0)
    return {
        "id": make_disk_id(model, serial, dev_name),
        "device": dev_path,
        "controller": dev_path,
        "bus_type": "MMC/SD",
        "model": model,
        "serial": serial,
        "firmware": date_str,
        "interface": "SD/eMMC",
        "capacity_bytes": size_bytes,
        "capacity_gb": round(size_bytes / 1_000_000_000, 1) if size_bytes else 0,
        "health_status": "Хорошо",
        "health_code": "good",
        "health_percent": 100,
        "percentage_used": 0,
        "available_spare": 100,
        "spare_threshold": 0,
        "temperature_c": None,
        "host_reads_gb": None,
        "host_writes_gb": None,
        "host_reads_formatted": "—",
        "host_writes_formatted": "—",
        "power_cycles": None,
        "power_on_hours": None,
        "power_on_formatted": "—",
        "unsafe_shutdowns": None,
        "media_errors": 0,
        "error_log_entries": 0,
        "critical_warning": 0,
        "attributes": [
            attr_row("00", "Режим SMART", 0, "SD/eMMC (расширенный SMART недоступен)", "ok"),
        ],
    }


def _find_nvme_controllers(dev_root: Path = Path("/dev")) -> list[Path]:
    ctrls = [p for p in dev_root.glob("nvme*") if re.fullmatch(r"nvme\d+", p.name)]
    return sorted(ctrls, key=lambda p: int(p.name[4:]))


def collect_all_disks(
    dev_root: Path = Path("/dev"),
    sys_nvme_root: Path = Path("/sys/class/nvme"),
    sys_block_root: Path = Path("/sys/block"),
) -> dict[str, Any]:
    """Scan all NVMe, SATA/USB, and SD/eMMC block devices."""
    opts = read_options()
    rc_l, out_l, err_l = run_cmd(["lsblk", "-J", "-b", "-d", "-o", "NAME,PATH,MODEL,SERIAL,REV,SIZE,TRAN,ROTA,TYPE"])
    lsblk_map: dict[str, dict[str, Any]] = {}
    if rc_l == 0 and out_l.strip():
        try:
            for dev in json.loads(out_l).get("blockdevices", []):
                if dev.get("type") == "disk":
                    lsblk_map[dev["path"]] = dev
        except Exception as exc:
            print(f"lsblk parse err: {exc}", flush=True)
    else:
        print(f"lsblk failed: rc={rc_l} err={err_l!r}", flush=True)

    nvme_ctrls = _find_nvme_controllers(dev_root)
    print(f"Scan devs: nvme={nvme_ctrls}, lsblk={list(lsblk_map.keys())}", flush=True)

    disks: list[dict[str, Any]] = []
    seen_devs: set[str] = set()

    for ctrl in nvme_ctrls:
        ns = dev_root / f"{ctrl.name}n1"
        ns_path = str(ns if ns.exists() else ctrl)
        info = inspect_nvme(
            str(ctrl),
            ns_path,
            lsblk_map.get(ns_path),
            opts=opts,
            sys_nvme_root=sys_nvme_root,
            dev_root=dev_root,
        )
        if info:
            disks.append(info)
            seen_devs.add(ns_path)
            seen_devs.add(str(ctrl))

    for dev_path, ldev in sorted(lsblk_map.items()):
        if dev_path in seen_devs or dev_path.startswith(("/dev/loop", "/dev/zram", "/dev/ram")):
            continue
        info = inspect_smartctl_sata_or_usb(dev_path, ldev, opts=opts)
        if not info:
            info = inspect_mmc_device(dev_path, ldev, sys_block_root=sys_block_root)
        if info:
            disks.append(info)
            seen_devs.add(dev_path)

    return {"updated_at": int(time.time()), "hostname": socket.gethostname(), "disks": disks}


def poller_loop() -> None:
    """Continuously refresh cached SMART data."""
    while True:
        try:
            with REFRESH_LOCK:
                res = collect_all_disks()
                with CACHE_LOCK:
                    CACHE_DATA.update(res)
        except Exception as exc:
            print(f"Poll error: {exc}", flush=True)
        time.sleep(read_options()["scan_interval"])


class BoundedHTTPServer(ThreadingHTTPServer):
    """HTTP server bounding connection backlog, socket timeout, and active workers."""

    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 16
    _conn_sem = threading.BoundedSemaphore(16)

    def process_request(self, request: Any, client_address: Any) -> None:
        if not self._conn_sem.acquire(blocking=False):
            self.close_request(request)
            return
        super().process_request(request, client_address)

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._conn_sem.release()


class Handler(BaseHTTPRequestHandler):
    """HTTP API handler exposing /api/disks and /health."""

    timeout = 10

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, status: int, body_obj: dict[str, Any]) -> None:
        payload = json.dumps(body_obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:
        global LAST_FORCE_REFRESH
        if self.path.startswith("/api/disks"):
            if "refresh=1" in self.path:
                if REFRESH_LOCK.acquire(blocking=False):
                    try:
                        now = time.monotonic()
                        if now - LAST_FORCE_REFRESH >= FORCE_REFRESH_COOLDOWN_SEC:
                            res = collect_all_disks()
                            with CACHE_LOCK:
                                CACHE_DATA.update(res)
                            LAST_FORCE_REFRESH = time.monotonic()
                    finally:
                        REFRESH_LOCK.release()
            with CACHE_LOCK:
                snapshot = dict(CACHE_DATA)
            self._send_json(200, snapshot)
            return
        if self.path == "/health":
            with CACHE_LOCK:
                disk_count = len(CACHE_DATA.get("disks", []))
            self._send_json(200, {"status": "ok", "version": ADDON_VERSION, "disks": disk_count})
            return
        self._send_json(404, {"error": "not_found"})


if __name__ == "__main__":
    with CACHE_LOCK:
        CACHE_DATA.update(collect_all_disks())
    print(f"Initial scan complete: {len(CACHE_DATA['disks'])} disk(s)", flush=True)
    thread = threading.Thread(target=poller_loop, daemon=True)
    thread.start()
    server = BoundedHTTPServer(("0.0.0.0", 8099), Handler)
    print(f"CrystalDiskInfo SMART Monitor v{ADDON_VERSION} listening on 0.0.0.0:8099", flush=True)
    server.serve_forever()

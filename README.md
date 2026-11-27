# CrystalDiskInfo for Home Assistant

English | [Русский](README.ru.md)

[![Validate CrystalDiskInfo](https://github.com/shteudguy/ha-crystal-disk-info/actions/workflows/validate.yml/badge.svg)](https://github.com/shteudguy/ha-crystal-disk-info/actions/workflows/validate.yml)
[![GitHub Release](https://img.shields.io/github/v/release/shteudguy/ha-crystal-disk-info)](https://github.com/shteudguy/ha-crystal-disk-info/releases/latest)
[![Add Integration to Marketplace](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=shteudguy&repository=ha-crystal-disk-info&category=integration)
[![Add App Repository](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fshteudguy%2Fha-crystal-disk-info)

A **CrystalDiskInfo-style** storage S.M.A.R.T. monitor for **Home Assistant (2026.11+ / Marketplace)** — including a Supervisor App (add-on), custom integration, diagnostics, and a native Lovelace dashboard card for Raspberry Pi and Home Assistant servers.

## Features

- **Hardware S.M.A.R.T. Collector (`crystal_disk_info/` App)**
  - Supports **NVMe** (`nvme-cli`), **SATA / USB** bridges (`smartmontools`: `sat`, `sntrealtek`, `sntjmicron`), active **PCIe Gen × Lanes** detection from `/sys/class/nvme`, and fallback identification for **SD / eMMC** media.
  - Exposes `/api/disks`, `/api/disks?refresh=1`, and `/health` strictly inside the Supervisor Docker network (`ports: 8099/tcp: null`, no host port exposed by default, no `full_access`).
- **Home Assistant Integration (`custom_components/crystal_disk_info/`)**
  - **Zero-config Supervisor discovery**: automatically finds the installed `CrystalDiskInfo SMART Monitor` App URL (`local-crystal-disk-info` or repository `<hash>-crystal-disk-info`).
  - **11 Sensors per disk**: Health status, Remaining life (`%`), Temperature (`°C`), Total host writes (`GB`), Total host reads (`GB`), Power-on hours (`h`), Power cycles, Unsafe shutdowns, Media errors, Available spare (`%`), Error log entries.
  - **Binary sensor & Controls**: `SMART problem` (`binary_sensor`, `problem` device class), `Refresh SMART` (`button`), and `crystal_disk_info.refresh` service.
  - **Config Flow, Options Flow, Reconfigure & Diagnostics**: adjust polling URL/interval without re-adding; diagnostic downloads automatically redact drive serial numbers, hostnames, IDs, and URL credentials.
- **Lovelace Card (`custom:crystal-disk-card`)**
  - Automatically registered in Lovelace storage resources (`/crystal_disk_info/crystal-disk-card.js`).
  - Displays CrystalDiskInfo health & temperature badges, life progress bar, two-column drive summary, full S.M.A.R.T. attribute table, live refresh button, multi-disk tabs, and a visual card editor.

## Installation

### 1. Install the `CrystalDiskInfo SMART Monitor` App (Add-on)
Click **Add App Repository** above, or add it manually in Home Assistant:
1. Go to **Settings → Apps → App Store → ⋮ → Repositories**.
2. Add `https://github.com/shteudguy/ha-crystal-disk-info`.
3. Install and start **CrystalDiskInfo SMART Monitor**.

### 2. Install the Integration via Marketplace
Click **Add Integration to Marketplace** above, or add it manually:
1. Go to **Settings → Marketplace → ⋮ → Custom repositories**.
2. Enter URL `https://github.com/shteudguy/ha-crystal-disk-info` and select category **Integration**.
3. Click **Download**, then restart **Home Assistant Core**.

### 3. Configure & Add the Card
1. Go to **Settings → Devices & services → Add integration → CrystalDiskInfo** (the App URL is auto-filled).
2. Add **CrystalDiskInfo Card** from the dashboard card picker (or via YAML):

```yaml
type: custom:crystal-disk-card
entity: sensor.my_disk_health
```

## Security Notes

- The App binds `:8099` only inside the internal Supervisor network (`ports: 8099/tcp: null`) and runs without `full_access`, using only explicit device mappings and `SYS_RAWIO` / `SYS_ADMIN` for NVMe/ATA admin commands.
- The integration validates `http://` / `https://` URLs, disables HTTP redirects (`allow_redirects=False`), caps responses at `2 MiB`, and strips credentials and query tokens from logs and diagnostics.

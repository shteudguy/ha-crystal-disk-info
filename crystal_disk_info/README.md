# CrystalDiskInfo SMART Monitor

Local S.M.A.R.T. telemetry collector for NVMe, SATA, USB storage bridges, and SD/eMMC media, built for the **CrystalDiskInfo** Home Assistant integration.

## Features

- Automatic detection of NVMe drives (`nvme-cli`), SATA/USB bridges (`smartmontools`: `sat`, `sntrealtek`, `sntjmicron`), and SD/eMMC fallback (`/sys/block/mmcblk*`).
- Active PCIe generation and lane width inspection (`PCIe Gen xWidth`) from `/sys/class/nvme`.
- CrystalDiskInfo-compatible health, remaining life, temperature, host read/write totals, power-on hours, power cycles, unsafe shutdowns, media errors, and full S.M.A.R.T. attribute rows.
- Internal Supervisor network HTTP API on port `8099` (`/api/disks`, `/api/disks?refresh=1`, `/health`) with bounded concurrency and no host port exposure by default.

## Options

- `scan_interval` (default `60`): background polling interval in seconds (`10..3600`).
- `warn_temp_c` (default `65`): warning temperature threshold (`°C`).
- `crit_temp_c` (default `75`): critical temperature threshold (`°C`).

# CrystalDiskInfo SMART Monitor (Add-on / App)

Локальный сервис сбора SMART-телеметрии NVMe / SATA / USB накопителей (а также базовой информации SD/eMMC) для интеграции **CrystalDiskInfo** в Home Assistant.

## Возможности

- Автоматическое определение NVMe (`nvme-cli`), SATA и USB-бриджей (`smartmontools`: `sat`, `sntrealtek`, `sntjmicron`).
- Определение скорости и ширины линии PCIe (`PCIe Gen xWidth`) из `/sys/class/nvme`.
- Форматирование счётчиков в стиле CrystalDiskInfo (здоровье, температура, ресурс, хост-чтения/записи, время работы, включения, небезопасные отключения, ошибки носителя).
- HTTP API на порту `8099` во внутренней сети Supervisor (`/api/disks`, `/api/disks?refresh=1`, `/health`).

## Опции

- `scan_interval` (по умолчанию `60`): период фонового опроса SMART в секундах (`10..3600`).
- `warn_temp_c` (по умолчанию `65`): порог температуры для статуса «Тревога».
- `crit_temp_c` (по умолчанию `75`): критический порог температуры для статуса «Плохо».

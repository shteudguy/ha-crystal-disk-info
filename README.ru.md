# CrystalDiskInfo для Home Assistant

[English](README.md) | Русский

[![Validate CrystalDiskInfo](https://github.com/shteudguy/ha-crystal-disk-info/actions/workflows/validate.yml/badge.svg)](https://github.com/shteudguy/ha-crystal-disk-info/actions/workflows/validate.yml)
[![GitHub Release](https://img.shields.io/github/v/release/shteudguy/ha-crystal-disk-info)](https://github.com/shteudguy/ha-crystal-disk-info/releases/latest)
[![Add Integration to Marketplace](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=shteudguy&repository=ha-crystal-disk-info&category=integration)
[![Add App Repository](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fshteudguy%2Fha-crystal-disk-info)

Интеграция, Lovelace-карточка и App (add-on) для **Home Assistant (2026.11+ / Marketplace)**, отображающие S.M.A.R.T.-состояние накопителей Raspberry Pi / сервера (NVMe, SATA, USB и SD/eMMC) в стиле **CrystalDiskInfo**.

## Что входит в репозиторий

1. **`crystal_disk_info/` (App / Add-on для Home Assistant OS)**
   - Собирает сырые S.M.A.R.T.-счётчики через `nvme-cli`, `smartmontools` (включая USB-бриджи `sat`, `sntrealtek`, `sntjmicron`), скорость и ширину линий PCIe из `/sys/class/nvme`, а также базовую информацию SD/eMMC.
   - Отдаёт JSON по внутреннему HTTP API (`:8099/api/disks`, `?refresh=1`, `/health`) только во внутренней сети Supervisor (`ports: 8099/tcp: null`, без `full_access`).
2. **`custom_components/crystal_disk_info/` (Интеграция + Lovelace-карточка)**
   - **Автообнаружение App URL** через Supervisor API (`local-crystal-disk-info` и репозиторные `<hash>-crystal-disk-info`).
   - **11 сенсоров + бинарный сенсор `Проблема S.M.A.R.T.` + кнопка `Обновить S.M.A.R.T.` + сервис `crystal_disk_info.refresh` + `diagnostics` + `OptionsFlow` / `Reconfigure`**.
   - **Карточка `custom:crystal-disk-card`** с таблицей S.M.A.R.T., индикатором ресурса и температуры, кнопкой обновления, переключением нескольких дисков и визуальным редактором (ресурс Lovelace регистрируется автоматически).

## Установка через Home Assistant Marketplace (2026.11+)

### Шаг 1. Установите App `CrystalDiskInfo SMART Monitor`
Нажмите **Add App Repository** выше или добавьте репозиторий вручную:
- **Настройки → Приложения (Apps) → Магазин приложений → ⋮ → Репозитории** → вставьте:
  `https://github.com/shteudguy/ha-crystal-disk-info`
- Установите и запустите **CrystalDiskInfo SMART Monitor**.

### Шаг 2. Установите интеграцию через Marketplace
Нажмите **Add Integration to Marketplace** выше или добавьте репозиторий вручную:
- **Настройки → Marketplace → ⋮ → Пользовательские репозитории**
- URL: `https://github.com/shteudguy/ha-crystal-disk-info`
- Категория: **Integration**
- Нажмите **Download**, затем перезапустите **Home Assistant Core**.

### Шаг 3. Настройте интеграцию и добавьте карточку
- **Настройки → Устройства и службы → Добавить интеграцию → CrystalDiskInfo** (адрес аддона подставится автоматически).
- На дашборде выберите **CrystalDiskInfo Card** в визуальном редакторе или вставьте YAML:

```yaml
type: custom:crystal-disk-card
entity: sensor.my_disk_health
```

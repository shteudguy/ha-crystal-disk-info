"""Constants for the CrystalDiskInfo integration."""

DOMAIN = "crystal_disk_info"
VERSION = "1.1.1"

DEFAULT_URL = "http://local-crystal-disk-info:8099"
DEFAULT_PORT = 8099
CONF_ADDON_URL = "addon_url"
CONF_SCAN_INTERVAL = "scan_interval"
DEFAULT_SCAN_INTERVAL = 60

CARD_URL = "/crystal_disk_info/crystal-disk-card.js"
CARD_RESOURCE_URL = f"{CARD_URL}?v={VERSION}"
SERVICE_REFRESH = "refresh"

"""Constants for SESAME Local."""

from typing import Final

DOMAIN: Final = "sesame_local"
CONF_QR_CODE: Final = "qr_code"
CONF_DEVICE_ID: Final = "device_id"
CONF_SECRET: Final = "secret"
CONF_MODEL: Final = "model"
CONF_ADDRESS: Final = "address"
CONF_STATE_ENTITY_ID: Final = "state_entity_id"

SESAME_MANUFACTURER_ID: Final = 0x055A
SESAME_SERVICE_UUID: Final = "0000fd81-0000-1000-8000-00805f9b34fb"
SESAME_WRITE_UUID: Final = "16860002-a5ae-9856-b6d3-dbb4c676993e"
SESAME_NOTIFY_UUID: Final = "16860003-a5ae-9856-b6d3-dbb4c676993e"
POSITION_TOLERANCE_RAW: Final = 5
PLATFORMS: Final = ["lock", "sensor"]

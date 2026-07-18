"""Redacted diagnostics for SESAME Local."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.redact import async_redact_data

from .const import CONF_SECRET
from .runtime import SesameRuntime


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry[SesameRuntime]
) -> dict[str, Any]:
    """Return useful state without QR, secret, session key, token, or nonce."""
    runtime = entry.runtime_data
    snapshot = runtime.snapshot
    return {
        "entry": async_redact_data(dict(entry.data), {CONF_SECRET}),
        "runtime": {
            "device_id_suffix": runtime.device_id[-4:],
            "address_suffix": runtime.address[-5:],
            "listener_count": runtime.listener_count,
            "available": snapshot.available,
            "lock_state": snapshot.lock_state,
            "battery_raw": snapshot.battery_raw,
            "position": snapshot.position,
            "critical": snapshot.critical,
            "rssi": snapshot.rssi,
        },
    }

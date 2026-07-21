"""Redacted diagnostics for SESAME Local."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.redact import async_redact_data

from .const import CONF_ADDRESS, CONF_DEVICE_ID, CONF_SECRET
from .runtime import SesameRuntime


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry[SesameRuntime]
) -> dict[str, Any]:
    """Return useful state without QR, secret, session key, token, or nonce."""
    runtime = entry.runtime_data
    snapshot = runtime.snapshot
    return {
        "entry": async_redact_data(dict(entry.data), {CONF_ADDRESS, CONF_DEVICE_ID, CONF_SECRET}),
        "runtime": {
            "listener_count": runtime.listener_count,
            "connection_mode": runtime.connection_mode,
            "sync_interval": runtime.sync_interval,
            "available": snapshot.available,
            "lock_state": snapshot.lock_state,
            "battery_raw": snapshot.battery_raw,
            "battery_smoothed_raw": snapshot.battery_smoothed_raw,
            "position": snapshot.position,
            "critical": snapshot.critical,
            "rssi": snapshot.rssi,
        },
        "connection": runtime.connection_diagnostics,
    }

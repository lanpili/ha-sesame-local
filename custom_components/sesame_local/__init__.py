"""SESAME Local config-entry lifecycle.

Imports are deliberately lazy so the internal clean-room protocol package remains
testable without importing Home Assistant.
"""

from __future__ import annotations

from typing import Any


async def async_setup_entry(hass: Any, entry: Any) -> bool:
    from homeassistant.exceptions import ConfigEntryNotReady

    from .const import PLATFORMS
    from .runtime import SesameRuntime, SesameUnavailable

    runtime = SesameRuntime(hass, entry)
    try:
        await runtime.async_start()
    except SesameUnavailable as err:
        await runtime.async_stop()
        raise ConfigEntryNotReady(str(err)) from err
    entry.runtime_data = runtime
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: Any, entry: Any) -> bool:
    from .const import PLATFORMS

    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.async_stop()
    return bool(unload_ok)

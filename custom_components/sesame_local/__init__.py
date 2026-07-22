"""SESAME Local config-entry lifecycle.

Imports are deliberately lazy so the internal clean-room protocol package remains
testable without importing Home Assistant.
"""

from __future__ import annotations

from typing import Any


async def async_setup_entry(hass: Any, entry: Any) -> bool:
    from homeassistant.core import HassJob
    from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady

    from .const import PLATFORMS
    from .runtime import SesameAuthenticationFailed, SesameRuntime, SesameUnavailable

    try:
        runtime = SesameRuntime(hass, entry)
    except ValueError as err:
        raise ConfigEntryAuthFailed(str(err)) from err

    try:
        await runtime.async_start()
        entry.runtime_data = runtime
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
        entry.async_on_unload(
            hass.async_add_shutdown_job(
                HassJob(runtime.async_stop, "SESAME Local shutdown cleanup")
            )
        )
    except SesameAuthenticationFailed as err:
        await runtime.async_stop()
        raise ConfigEntryAuthFailed(str(err)) from err
    except SesameUnavailable as err:
        await runtime.async_stop()
        raise ConfigEntryNotReady(str(err)) from err
    except BaseException:
        await runtime.async_stop()
        raise
    return True


async def async_unload_entry(hass: Any, entry: Any) -> bool:
    from .const import PLATFORMS

    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.async_stop()
    return bool(unload_ok)

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sesame_local.const import DOMAIN
from custom_components.sesame_local.runtime import (
    SesameAuthenticationFailed,
    SesameRuntime,
    SesameUnavailable,
)

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


ENTRY_DATA = {
    "device_id": "00112233-4455-6677-8899-aabbccddeeff",
    "address": "AA:BB:CC:DD:EE:FF",
    "secret": bytes(range(16)).hex(),
    "model": 5,
}


async def test_setup_and_unload_owns_runtime(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=ENTRY_DATA["device_id"], data=ENTRY_DATA)
    entry.add_to_hass(hass)
    with (
        patch.object(SesameRuntime, "async_start", AsyncMock()) as start,
        patch.object(SesameRuntime, "async_stop", AsyncMock()) as stop,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        start.assert_awaited_once()
        assert entry.state is ConfigEntryState.LOADED
        assert await hass.config_entries.async_unload(entry.entry_id)
        stop.assert_awaited_once()


async def test_temporary_start_failure_retries(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=ENTRY_DATA["device_id"], data=ENTRY_DATA)
    entry.add_to_hass(hass)
    with (
        patch.object(
            SesameRuntime,
            "async_start",
            AsyncMock(side_effect=SesameUnavailable("not found")),
        ),
        patch.object(SesameRuntime, "async_stop", AsyncMock()) as stop,
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        stop.assert_awaited_once()
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_authentication_failure_is_not_retried_and_cleans_up(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=ENTRY_DATA["device_id"], data=ENTRY_DATA)
    with (
        patch.object(
            SesameRuntime,
            "async_start",
            AsyncMock(side_effect=SesameAuthenticationFailed("bad key")),
        ),
        patch.object(SesameRuntime, "async_stop", AsyncMock()) as stop,
    ):
        with pytest.raises(ConfigEntryAuthFailed, match="bad key"):
            await __import__(
                "custom_components.sesame_local", fromlist=["async_setup_entry"]
            ).async_setup_entry(hass, entry)
    stop.assert_awaited_once()


async def test_forward_setup_failure_cleans_runtime_before_propagating(
    hass: HomeAssistant,
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=ENTRY_DATA["device_id"], data=ENTRY_DATA)
    with (
        patch.object(SesameRuntime, "async_start", AsyncMock()),
        patch.object(SesameRuntime, "async_stop", AsyncMock()) as stop,
        patch.object(
            hass.config_entries,
            "async_forward_entry_setups",
            AsyncMock(side_effect=RuntimeError("platform failed")),
        ),
    ):
        with pytest.raises(RuntimeError, match="platform failed"):
            await __import__(
                "custom_components.sesame_local", fromlist=["async_setup_entry"]
            ).async_setup_entry(hass, entry)
    stop.assert_awaited_once()


async def test_forward_setup_value_error_is_not_authentication_failure(
    hass: HomeAssistant,
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=ENTRY_DATA["device_id"], data=ENTRY_DATA)
    with (
        patch.object(SesameRuntime, "async_start", AsyncMock()),
        patch.object(SesameRuntime, "async_stop", AsyncMock()) as stop,
        patch.object(
            hass.config_entries,
            "async_forward_entry_setups",
            AsyncMock(side_effect=ValueError("platform value error")),
        ),
    ):
        with pytest.raises(ValueError, match="platform value error"):
            await __import__(
                "custom_components.sesame_local", fromlist=["async_setup_entry"]
            ).async_setup_entry(hass, entry)
    stop.assert_awaited_once()

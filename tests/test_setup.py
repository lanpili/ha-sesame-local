from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sesame_local.const import DOMAIN
from custom_components.sesame_local.runtime import SesameRuntime, SesameUnavailable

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

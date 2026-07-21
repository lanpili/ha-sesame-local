from __future__ import annotations

import json

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sesame_local.const import DOMAIN
from custom_components.sesame_local.diagnostics import async_get_config_entry_diagnostics
from custom_components.sesame_local.runtime import SesameRuntime

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


async def test_diagnostics_redacts_secret(hass: HomeAssistant) -> None:
    secret = "00112233445566778899aabbccddeeff"
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="00112233-4455-6677-8899-aabbccddeeff",
        data={
            "device_id": "00112233-4455-6677-8899-aabbccddeeff",
            "address": "AA:BB:CC:DD:EE:FF",
            "secret": secret,
            "model": 5,
        },
    )
    runtime = SesameRuntime(hass, entry)
    entry.runtime_data = runtime
    result = await async_get_config_entry_diagnostics(hass, entry)
    serialized = json.dumps(result)
    assert secret not in serialized
    assert "00112233-4455-6677-8899-aabbccddeeff" not in serialized
    assert "AA:BB:CC:DD:EE:FF" not in serialized
    assert "REDACTED" in serialized
    assert result["runtime"]["listener_count"] == 0
    assert result["connection"]["connection_state"] == "disconnected"
    assert result["connection"]["total_reconnect_attempts"] == 0

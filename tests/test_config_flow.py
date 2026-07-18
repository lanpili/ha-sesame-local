from __future__ import annotations

import base64
import uuid
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sesame_local.const import CONF_QR_CODE, DOMAIN

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


def make_uri() -> str:
    device_id = uuid.UUID("00112233-4455-6677-8899-aabbccddeeff")
    raw = bytes([5]) + bytes(range(16)) + bytes(4) + b"\x01\x00" + device_id.bytes
    return "ssm://UI?t=sk&sk=" + base64.b64encode(raw).decode()


async def test_user_flow_creates_redacted_entry(hass: HomeAssistant) -> None:
    with patch(
        "custom_components.sesame_local.config_flow.async_validate_device",
        AsyncMock(return_value="AA:BB:CC:DD:EE:FF"),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_USER},
            data={CONF_QR_CODE: make_uri()},
        )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == "00112233-4455-6677-8899-aabbccddeeff"
    assert CONF_QR_CODE not in result["data"]
    assert result["data"]["secret"] == bytes(range(16)).hex()


async def test_invalid_qr_returns_form_error(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
        data={CONF_QR_CODE: "invalid"},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_qr"}


async def test_duplicate_uuid_aborts(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="00112233-4455-6677-8899-aabbccddeeff",
        data={"device_id": "00112233-4455-6677-8899-aabbccddeeff"},
    )
    entry.add_to_hass(hass)
    with patch(
        "custom_components.sesame_local.config_flow.async_validate_device",
        AsyncMock(return_value="AA:BB:CC:DD:EE:FF"),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_USER},
            data={CONF_QR_CODE: make_uri()},
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"

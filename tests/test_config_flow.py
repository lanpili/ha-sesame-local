from __future__ import annotations

import base64
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sesame_local.config_flow import async_validate_device
from custom_components.sesame_local.connection import (
    SesameAuthenticationError,
    SesameConnectionError,
)
from custom_components.sesame_local.const import (
    CONF_CONNECTION_MODE,
    CONF_QR_CODE,
    CONF_SYNC_INTERVAL,
    CONNECTION_MODE_EVENT,
    CONNECTION_MODE_PERSISTENT,
    DOMAIN,
    SESAME_MANUFACTURER_ID,
    SESAME_SERVICE_UUID,
)
from custom_components.sesame_local.protocol.qr import parse_share_uri

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


def make_uri() -> str:
    device_id = uuid.UUID("00112233-4455-6677-8899-aabbccddeeff")
    raw = bytes([5]) + bytes(range(16)) + bytes(4) + b"\x01\x00" + device_id.bytes
    return "ssm://UI?t=sk&sk=" + base64.b64encode(raw).decode()


async def test_user_flow_creates_redacted_entry(hass: HomeAssistant) -> None:
    with patch(
        "custom_components.sesame_local.config_flow.async_validate_key",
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


@pytest.mark.parametrize(
    ("error", "form_error"),
    [
        (SesameAuthenticationError("rejected"), "invalid_auth"),
        (SesameConnectionError("offline"), "cannot_find_device"),
    ],
)
async def test_user_flow_validates_credentials_before_saving(
    hass: HomeAssistant, error: SesameConnectionError, form_error: str
) -> None:
    with patch(
        "custom_components.sesame_local.config_flow.async_validate_key",
        AsyncMock(side_effect=error),
    ) as validate:
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_USER},
            data={CONF_QR_CODE: make_uri()},
        )

    validate.assert_awaited_once_with(hass, parse_share_uri(make_uri()))
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": form_error}
    assert not hass.config_entries.async_entries(DOMAIN)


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
        "custom_components.sesame_local.config_flow.async_validate_key",
        AsyncMock(),
    ) as validate:
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_USER},
            data={CONF_QR_CODE: make_uri()},
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    validate.assert_not_awaited()


async def test_real_fd81_advertisement_matches_qr_identity_only_on_sesame_service(
    hass: HomeAssistant,
) -> None:
    # Official SDK CHadv layout: model, reserved, flags, UUID bytes (19 bytes total).
    manufacturer_payload = bytes.fromhex("05000300112233445566778899aabbccddeeff")
    wrong_service = SimpleNamespace(
        address="11:22:33:44:55:66",
        manufacturer_data={SESAME_MANUFACTURER_ID: manufacturer_payload},
        service_uuids=["0000180f-0000-1000-8000-00805f9b34fb"],
    )
    real_fd81 = SimpleNamespace(
        address="AA:BB:CC:DD:EE:FF",
        manufacturer_data={SESAME_MANUFACTURER_ID: manufacturer_payload},
        service_uuids=[SESAME_SERVICE_UUID.upper()],
    )
    with patch(
        "custom_components.sesame_local.config_flow.bluetooth.async_discovered_service_info",
        return_value=[wrong_service, real_fd81],
    ):
        assert await async_validate_device(hass, parse_share_uri(make_uri())) == "AA:BB:CC:DD:EE:FF"


async def test_validate_waits_for_fresh_fd81_advertisement_when_cache_misses(
    hass: HomeAssistant,
) -> None:
    manufacturer_payload = bytes.fromhex("05000300112233445566778899aabbccddeeff")
    fresh_fd81 = SimpleNamespace(
        address="AA:BB:CC:DD:EE:FF",
        manufacturer_data={SESAME_MANUFACTURER_ID: manufacturer_payload},
        service_uuids=[SESAME_SERVICE_UUID],
    )
    with (
        patch(
            "custom_components.sesame_local.config_flow.bluetooth.async_discovered_service_info",
            return_value=[],
        ),
        patch(
            "custom_components.sesame_local.config_flow.bluetooth.async_process_advertisements",
            AsyncMock(return_value=fresh_fd81),
        ) as process,
    ):
        assert await async_validate_device(hass, parse_share_uri(make_uri())) == fresh_fd81.address

    process.assert_awaited_once()
    await_args = process.await_args
    assert await_args is not None
    args = await_args.args
    assert args[0] is hass
    assert args[2] == {
        "connectable": True,
        "manufacturer_id": SESAME_MANUFACTURER_ID,
        "service_uuid": SESAME_SERVICE_UUID,
    }
    assert args[3] is bluetooth.BluetoothScanningMode.ACTIVE
    assert await_args.kwargs == {"timeout": 20}


async def test_validate_returns_none_when_active_scan_times_out(hass: HomeAssistant) -> None:
    with (
        patch(
            "custom_components.sesame_local.config_flow.bluetooth.async_discovered_service_info",
            return_value=[],
        ),
        patch(
            "custom_components.sesame_local.config_flow.bluetooth.async_process_advertisements",
            AsyncMock(side_effect=TimeoutError),
        ),
    ):
        assert await async_validate_device(hass, parse_share_uri(make_uri())) is None


async def test_options_flow_defaults_to_persistent_and_saves_event_mode(
    hass: HomeAssistant,
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="00112233-4455-6677-8899-aabbccddeeff",
        data={
            "device_id": "00112233-4455-6677-8899-aabbccddeeff",
            "address": "AA:BB:CC:DD:EE:FF",
            "secret": bytes(range(16)).hex(),
            "model": 5,
        },
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"
    assert result["data_schema"]({}) == {
        CONF_CONNECTION_MODE: CONNECTION_MODE_PERSISTENT,
        CONF_SYNC_INTERVAL: 300,
    }

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_CONNECTION_MODE: CONNECTION_MODE_EVENT,
            CONF_SYNC_INTERVAL: 600,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {
        CONF_CONNECTION_MODE: CONNECTION_MODE_EVENT,
        CONF_SYNC_INTERVAL: 600,
    }


async def test_reauth_updates_only_same_device_and_discards_qr(
    hass: HomeAssistant,
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="00112233-4455-6677-8899-aabbccddeeff",
        data={
            "device_id": "00112233-4455-6677-8899-aabbccddeeff",
            "address": "AA:BB:CC:DD:EE:FF",
            "secret": "ffffffffffffffffffffffffffffffff",
            "model": 5,
        },
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={
            "source": config_entries.SOURCE_REAUTH,
            "entry_id": entry.entry_id,
        },
        data=dict(entry.data),
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"

    with patch(
        "custom_components.sesame_local.config_flow.async_validate_key",
        AsyncMock(return_value="11:22:33:44:55:66"),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_QR_CODE: make_uri()}
        )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data["secret"] == bytes(range(16)).hex()
    assert entry.data["address"] == "11:22:33:44:55:66"
    assert CONF_QR_CODE not in entry.data


async def test_reconfigure_authenticates_before_replacing_key(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="00112233-4455-6677-8899-aabbccddeeff",
        data={
            "device_id": "00112233-4455-6677-8899-aabbccddeeff",
            "address": "AA:BB:CC:DD:EE:FF",
            "secret": "ffffffffffffffffffffffffffffffff",
            "model": 5,
        },
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={
            "source": config_entries.SOURCE_RECONFIGURE,
            "entry_id": entry.entry_id,
        },
        data=dict(entry.data),
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"

    with patch(
        "custom_components.sesame_local.config_flow.async_validate_key",
        AsyncMock(return_value="11:22:33:44:55:66"),
    ) as validate:
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_QR_CODE: make_uri()}
        )

    validate.assert_awaited_once()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data["secret"] == bytes(range(16)).hex()
    assert CONF_QR_CODE not in entry.data

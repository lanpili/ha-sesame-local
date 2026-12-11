from __future__ import annotations

import struct
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sesame_local.connection import SesameConnectionError
from custom_components.sesame_local.const import (
    CONF_CONNECTION_MODE,
    CONF_SYNC_INTERVAL,
    CONNECTION_MODE_EVENT,
    CONNECTION_MODE_PERIODIC,
    DOMAIN,
    SESAME_MANUFACTURER_ID,
    SESAME_SERVICE_UUID,
)
from custom_components.sesame_local.protocol.models import MechSettings, MechStatus
from custom_components.sesame_local.protocol.state import LockState
from custom_components.sesame_local.runtime import SesameRuntime, SesameUnavailable

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


def make_status(*, position: int, flags: int) -> MechStatus:
    return MechStatus.from_bytes(struct.pack("<HhhB", 5500, -32768, position, flags))


async def test_runtime_sync_and_commands_update_snapshot(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            "device_id": "00112233-4455-6677-8899-aabbccddeeff",
            "address": "AA:BB:CC:DD:EE:FF",
            "secret": "00112233445566778899aabbccddeeff",
            "model": 5,
        },
    )
    settings = MechSettings(lock_position=100, unlock_position=-100, auto_lock_seconds=0)
    locked = make_status(position=100, flags=0x12)
    unlocked = make_status(position=-102, flags=0x10)

    with (
        patch("custom_components.sesame_local.runtime.SesameConnectionManager") as cls,
        patch("custom_components.sesame_local.runtime.async_track_time_interval") as track,
        patch(
            "custom_components.sesame_local.runtime.bluetooth.async_register_callback"
        ) as register,
        patch(
            "custom_components.sesame_local.runtime.bluetooth.async_discovered_service_info",
            return_value=[make_service_info(has_history=False)],
        ),
    ):
        manager = cls.return_value
        manager.async_sync = AsyncMock(return_value=(locked, settings))
        manager.async_unlock = AsyncMock(return_value=(unlocked, settings))
        manager.async_lock = AsyncMock(return_value=(locked, settings))
        manager.async_close = AsyncMock()
        manager.ensure_reconnect = MagicMock()
        cancel_watchdog = MagicMock()
        cancel_bluetooth = MagicMock()
        track.return_value = cancel_watchdog
        register.return_value = cancel_bluetooth
        runtime = SesameRuntime(hass, entry)
        await runtime.async_start()
        assert runtime.snapshot.available is True
        assert runtime.snapshot.lock_state is LockState.LOCKED
        manager_options = cls.call_args.kwargs
        assert manager_options["idle_disconnect_timeout"] is None
        manager.update_address.assert_called_once_with("11:22:33:44:55:66")
        manager_options["disconnect_callback"]()
        assert runtime.snapshot.available is False
        manager_options["status_callback"](unlocked, settings)
        assert runtime.snapshot.available is True
        assert runtime.snapshot.lock_state is LockState.UNLOCKED
        watchdog_callback = track.call_args.args[1]
        watchdog_callback(datetime.now(UTC))
        manager.ensure_reconnect.assert_called_once_with()

        await runtime.async_unlock()
        assert runtime.snapshot.lock_state is LockState.UNLOCKED
        await runtime.async_lock()
        assert runtime.snapshot.lock_state is LockState.LOCKED
        with patch.object(type(entry), "async_start_reauth") as reauth:
            manager_options["authentication_failure_callback"]()
            manager_options["authentication_failure_callback"]()
            reauth.assert_called_once_with(hass)
        assert not runtime.snapshot.available
        await runtime.async_stop()
        manager.async_close.assert_awaited_once()
        cancel_watchdog.assert_called_once_with()
        cancel_bluetooth.assert_called_once_with()


def make_service_info(*, has_history: bool, address: str = "11:22:33:44:55:66") -> SimpleNamespace:
    device_id = uuid.UUID("00112233-4455-6677-8899-aabbccddeeff")
    flags = 0x01 | (0x02 if has_history else 0)
    return SimpleNamespace(
        address=address,
        manufacturer_data={SESAME_MANUFACTURER_ID: bytes([5, 0, flags]) + device_id.bytes},
        service_uuids=[SESAME_SERVICE_UUID],
        rssi=-42,
    )


async def test_event_mode_refreshes_once_per_history_rising_edge(
    hass: HomeAssistant,
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            "device_id": "00112233-4455-6677-8899-aabbccddeeff",
            "address": "AA:BB:CC:DD:EE:FF",
            "secret": "00112233445566778899aabbccddeeff",
            "model": 5,
        },
        options={
            CONF_CONNECTION_MODE: CONNECTION_MODE_EVENT,
            CONF_SYNC_INTERVAL: 300,
        },
    )
    settings = MechSettings(lock_position=100, unlock_position=-100, auto_lock_seconds=0)
    locked = make_status(position=100, flags=0x12)

    with (
        patch("custom_components.sesame_local.runtime.SesameConnectionManager") as cls,
        patch("custom_components.sesame_local.runtime.async_track_time_interval") as track,
        patch(
            "custom_components.sesame_local.runtime.bluetooth.async_register_callback"
        ) as register,
        patch(
            "custom_components.sesame_local.runtime.bluetooth.async_discovered_service_info",
            return_value=[],
        ),
    ):
        manager = cls.return_value
        manager.async_sync = AsyncMock(return_value=(locked, settings))
        manager.async_close = AsyncMock()
        manager.update_address = MagicMock()
        cancel_bluetooth = MagicMock()
        cancel_timer = MagicMock()
        register.return_value = cancel_bluetooth
        track.return_value = cancel_timer

        runtime = SesameRuntime(hass, entry)
        await runtime.async_start()
        assert cls.call_args.kwargs["idle_disconnect_timeout"] == 3.0
        callback = register.call_args.args[1]

        callback(make_service_info(has_history=True), MagicMock())
        await hass.async_block_till_done()
        assert manager.async_sync.await_count == 2
        manager.update_address.assert_called_with("11:22:33:44:55:66")

        callback(make_service_info(has_history=True), MagicMock())
        await hass.async_block_till_done()
        assert manager.async_sync.await_count == 2

        fallback = track.call_args.args[1]
        fallback(datetime.now(UTC))
        await hass.async_block_till_done()
        assert manager.async_sync.await_count == 3
        fallback(datetime.now(UTC))
        await hass.async_block_till_done()
        assert manager.async_sync.await_count == 4

        callback(make_service_info(has_history=False), MagicMock())
        callback(make_service_info(has_history=True), MagicMock())
        await hass.async_block_till_done()
        assert manager.async_sync.await_count == 5

        await runtime.async_stop()
        cancel_bluetooth.assert_called_once_with()
        cancel_timer.assert_called_once_with()


async def test_start_failure_unregisters_bluetooth_callback_on_stop(
    hass: HomeAssistant,
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            "device_id": "00112233-4455-6677-8899-aabbccddeeff",
            "address": "AA:BB:CC:DD:EE:FF",
            "secret": "00112233445566778899aabbccddeeff",
            "model": 5,
        },
    )
    with (
        patch("custom_components.sesame_local.runtime.SesameConnectionManager") as cls,
        patch(
            "custom_components.sesame_local.runtime.bluetooth.async_register_callback"
        ) as register,
        patch(
            "custom_components.sesame_local.runtime.bluetooth.async_discovered_service_info",
            return_value=[],
        ),
    ):
        manager = cls.return_value
        manager.async_sync = AsyncMock(side_effect=SesameConnectionError("offline"))
        manager.async_close = AsyncMock()
        cancel_bluetooth = MagicMock()
        register.return_value = cancel_bluetooth
        runtime = SesameRuntime(hass, entry)

        with pytest.raises(SesameUnavailable):
            await runtime.async_start()
        await runtime.async_stop()

        cancel_bluetooth.assert_called_once_with()
        manager.async_close.assert_awaited_once_with()


async def test_periodic_mode_refreshes_on_configured_interval(
    hass: HomeAssistant,
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            "device_id": "00112233-4455-6677-8899-aabbccddeeff",
            "address": "AA:BB:CC:DD:EE:FF",
            "secret": "00112233445566778899aabbccddeeff",
            "model": 5,
        },
        options={
            CONF_CONNECTION_MODE: CONNECTION_MODE_PERIODIC,
            CONF_SYNC_INTERVAL: 600,
        },
    )
    settings = MechSettings(lock_position=100, unlock_position=-100, auto_lock_seconds=0)
    locked = make_status(position=100, flags=0x12)

    with (
        patch("custom_components.sesame_local.runtime.SesameConnectionManager") as cls,
        patch("custom_components.sesame_local.runtime.async_track_time_interval") as track,
        patch(
            "custom_components.sesame_local.runtime.bluetooth.async_register_callback"
        ) as register,
        patch(
            "custom_components.sesame_local.runtime.bluetooth.async_discovered_service_info",
            return_value=[],
        ),
    ):
        manager = cls.return_value
        manager.async_sync = AsyncMock(return_value=(locked, settings))
        manager.async_close = AsyncMock()
        manager.update_address = MagicMock()
        track.return_value = MagicMock()
        register.return_value = MagicMock()

        runtime = SesameRuntime(hass, entry)
        await runtime.async_start()
        assert track.call_args.args[2].total_seconds() == 600
        timer_callback = track.call_args.args[1]
        timer_callback(datetime.now(UTC))
        await hass.async_block_till_done()
        assert manager.async_sync.await_count == 2
        await runtime.async_stop()

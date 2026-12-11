from __future__ import annotations

import asyncio
import struct
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.sesame_local.connection import (
    GattFrameTransport,
    SesameAuthenticationError,
    SesameConnectionError,
    SesameConnectionManager,
)
from custom_components.sesame_local.const import SESAME_WRITE_UUID
from custom_components.sesame_local.protocol.crypto import SesameCipher, derive_session_key
from custom_components.sesame_local.protocol.framing import MessageType, segment_message
from custom_components.sesame_local.protocol.models import MechSettings, MechStatus
from custom_components.sesame_local.protocol.packets import ResultCode
from custom_components.sesame_local.protocol.session import SessionState
from custom_components.sesame_local.protocol.transaction import (
    CommandRejectedError,
    SessionInvalidError,
)


async def test_gatt_transport_writes_without_response() -> None:
    client = AsyncMock()
    transport = GattFrameTransport(client)
    await transport.write(b"\x05payload")
    client.write_gatt_char.assert_awaited_once_with(
        SESAME_WRITE_UUID,
        b"\x05payload",
        response=False,
    )


SECRET = bytes(range(16))
TOKEN = bytes.fromhex("a1a2a3a4")


def make_manager() -> SesameConnectionManager:
    return SesameConnectionManager(
        MagicMock(),
        "AA:BB:CC:DD:EE:FF",
        SECRET,
        name="SESAME test",
        status_callback=MagicMock(),
        auth_timeout=0.2,
        command_timeout=0.2,
        motion_timeout=0.05,
    )


async def drive_login_and_publishes(client: MagicMock) -> None:
    await asyncio.sleep(0)
    notify = client.start_notify.await_args.args[1]
    notify(None, bytearray(segment_message(bytes([8, 14]) + TOKEN, MessageType.PLAIN)[0]))
    await asyncio.sleep(0)
    cipher = SesameCipher(derive_session_key(SECRET, TOKEN), TOKEN)
    for body in (
        bytes([7, 2, 0]) + bytes(4),
        bytes([8, 80]) + struct.pack("<hhh", 100, -100, 0),
        bytes([8, 81]) + struct.pack("<HhhB", 5500, -32768, 100, 0x12),
    ):
        notify(
            None,
            bytearray(segment_message(cipher.encrypt(body), MessageType.CIPHER)[0]),
        )


async def test_sync_uses_login_publishes_without_empty_item_reads() -> None:
    manager = make_manager()
    manager._idle_disconnect_timeout = None
    client = MagicMock()
    client.start_notify = AsyncMock()
    client.write_gatt_char = AsyncMock()
    client.stop_notify = AsyncMock()
    client.disconnect = AsyncMock()
    device = MagicMock()
    with (
        patch(
            "custom_components.sesame_local.connection.bluetooth.async_ble_device_from_address",
            return_value=device,
        ),
        patch(
            "custom_components.sesame_local.connection.establish_connection",
            AsyncMock(return_value=client),
        ),
    ):
        task = asyncio.create_task(manager.async_sync())
        await drive_login_and_publishes(client)
        status, settings = await task

    assert status.position == 100
    assert settings.lock_position == 100
    assert len(client.write_gatt_char.await_args_list) == 1
    assert client.write_gatt_char.await_args_list[0].args[1] == bytes.fromhex("03020b90fbfb")


async def test_each_establish_attempt_resolves_a_fresh_ble_device_without_callback() -> None:
    manager = make_manager()
    first_device, second_device = MagicMock(), MagicMock()
    client = MagicMock()
    client.start_notify = AsyncMock()
    client.stop_notify = AsyncMock()
    client.disconnect = AsyncMock()
    with (
        patch(
            "custom_components.sesame_local.connection.bluetooth.async_ble_device_from_address",
            side_effect=[first_device, second_device],
        ) as resolve,
        patch(
            "custom_components.sesame_local.connection.establish_connection",
            AsyncMock(side_effect=[OSError("retry"), client]),
        ) as establish,
        patch(
            "custom_components.sesame_local.connection.SesameSession.authenticate",
            AsyncMock(),
        ),
        patch(
            "custom_components.sesame_local.connection.SesameSession.wait_for_initial_state",
            AsyncMock(
                return_value=(
                    MechStatus.from_bytes(struct.pack("<HhhB", 5500, -32768, 100, 0x12)),
                    MechSettings(100, -100, 0),
                )
            ),
        ),
    ):
        await manager._async_connect()

    assert resolve.call_count == 2
    assert [args.args[1] for args in establish.await_args_list] == [first_device, second_device]
    assert all(args.kwargs["max_attempts"] == 1 for args in establish.await_args_list)
    assert all("ble_device_callback" not in args.kwargs for args in establish.await_args_list)


async def test_stale_notification_and_disconnect_callbacks_cannot_touch_new_session() -> None:
    manager = make_manager()
    clients = []
    disconnect_callbacks = []

    async def establish(*args: object, **kwargs: object) -> MagicMock:
        client = MagicMock()
        client.start_notify = AsyncMock()
        client.stop_notify = AsyncMock()
        client.disconnect = AsyncMock()
        clients.append(client)
        disconnect_callbacks.append(kwargs["disconnected_callback"])
        return client

    with (
        patch(
            "custom_components.sesame_local.connection.bluetooth.async_ble_device_from_address",
            side_effect=[MagicMock(), MagicMock()],
        ),
        patch(
            "custom_components.sesame_local.connection.establish_connection",
            side_effect=establish,
        ),
        patch(
            "custom_components.sesame_local.connection.SesameSession.authenticate",
            AsyncMock(),
        ),
        patch(
            "custom_components.sesame_local.connection.SesameSession.wait_for_initial_state",
            AsyncMock(
                return_value=(
                    MechStatus.from_bytes(struct.pack("<HhhB", 5500, -32768, 100, 0x12)),
                    MechSettings(100, -100, 0),
                )
            ),
        ),
    ):
        await manager._async_connect()
        old_notify = clients[0].start_notify.await_args.args[1]
        await manager._async_disconnect()
        await manager._async_connect()
        new_session = manager._session
        old_notify(None, bytearray(b"\x00orphan"))
        disconnect_callbacks[0](clients[0])

    assert manager._session is new_session
    assert manager._transport_error is None


async def test_target_wait_does_not_lose_status_arriving_during_clear() -> None:
    manager = make_manager()
    manager._settings = MechSettings(100, -100, 0)
    manager._status = MechStatus.from_bytes(struct.pack("<HhhB", 5500, 100, 0, 0))

    class RacingEvent(asyncio.Event):
        def clear(self) -> None:
            manager._status = MechStatus.from_bytes(struct.pack("<HhhB", 5500, -32768, 100, 0x12))
            super().clear()

    manager._status_event = RacingEvent()
    await manager._async_wait_for_target(lock=True)


async def test_unlock_target_accepts_small_final_position_offset() -> None:
    manager = make_manager()
    manager._settings = MechSettings(100, -170, 0)
    manager._status = MechStatus.from_bytes(struct.pack("<HhhB", 5500, -32768, -172, 0x10))

    await manager._async_wait_for_target(lock=False)


async def test_consecutive_operations_reuse_session_and_disconnect_after_idle() -> None:
    manager = make_manager()
    manager._idle_disconnect_timeout = 0.01
    manager._hass.async_create_task.side_effect = lambda coro, **_kwargs: asyncio.create_task(coro)
    client = MagicMock(is_connected=True)
    session = MagicMock()
    session.state = SessionState.READY
    session.lock = AsyncMock()
    session.unlock = AsyncMock()
    status = MechStatus.from_bytes(struct.pack("<HhhB", 5500, -32768, 100, 0x12))
    settings = MechSettings(100, -100, 0)

    async def connect() -> None:
        manager._client = client
        manager._session = session
        manager._transport_error = None
        manager._status = status
        manager._settings = settings

    with (
        patch.object(manager, "_async_connect", AsyncMock(side_effect=connect)) as connect_mock,
        patch.object(manager, "_async_wait_for_target", AsyncMock()),
        patch.object(manager, "_async_disconnect", AsyncMock()) as disconnect_mock,
    ):
        await manager.async_lock()
        await manager.async_unlock()

        assert connect_mock.await_count == 1
        assert disconnect_mock.await_count == 0
        await asyncio.sleep(0.02)
        assert disconnect_mock.await_count == 1


async def test_persistent_sync_keeps_session_for_followup_operation() -> None:
    manager = make_manager()
    manager.__dict__["_idle_disconnect_timeout"] = None
    client = MagicMock(is_connected=True)
    session = MagicMock()
    session.state = SessionState.READY
    session.lock = AsyncMock()
    status = MechStatus.from_bytes(struct.pack("<HhhB", 5500, -32768, 100, 0x12))
    settings = MechSettings(100, -100, 0)

    async def connect() -> None:
        manager._client = client
        manager._session = session
        manager._transport_error = None
        manager._status = status
        manager._settings = settings

    with (
        patch.object(manager, "_async_connect", AsyncMock(side_effect=connect)) as connect_mock,
        patch.object(manager, "_async_wait_for_target", AsyncMock()),
        patch.object(manager, "_async_disconnect", AsyncMock()) as disconnect_mock,
    ):
        await manager.async_sync()
        await manager.async_lock()

    assert connect_mock.await_count == 1
    assert disconnect_mock.await_count == 0
    assert manager._idle_disconnect_task is None


async def test_persistent_session_reconnects_after_unexpected_disconnect() -> None:
    hass = MagicMock()
    hass.async_create_task.side_effect = lambda coro, **_kwargs: asyncio.create_task(coro)
    disconnected = MagicMock()
    manager = SesameConnectionManager(
        hass,
        "AA:BB:CC:DD:EE:FF",
        SECRET,
        name="SESAME persistent test",
        status_callback=MagicMock(),
        disconnect_callback=disconnected,
        idle_disconnect_timeout=None,
        reconnect_delays=(0.0,),
    )
    old_client = MagicMock(is_connected=True)
    old_client.stop_notify = AsyncMock()
    old_client.disconnect = AsyncMock()
    old_session = MagicMock()
    old_session.state = SessionState.READY
    manager._client = old_client
    manager._session = old_session
    manager._generation = 1

    new_client = MagicMock(is_connected=True)
    new_client.stop_notify = AsyncMock()
    new_client.disconnect = AsyncMock()
    new_session = MagicMock()
    new_session.state = SessionState.READY

    async def reconnect() -> None:
        manager._client = new_client
        manager._session = new_session
        manager._transport_error = None
        manager._status = MechStatus.from_bytes(struct.pack("<HhhB", 5500, -32768, 100, 0x12))
        manager._settings = MechSettings(100, -100, 0)

    with patch.object(manager, "_async_connect", AsyncMock(side_effect=reconnect)) as connect:
        manager._on_disconnected(old_client, 1)
        await asyncio.sleep(0)
        await asyncio.sleep(0)

    disconnected.assert_called_once_with()
    connect.assert_awaited_once()
    assert manager._client is new_client
    await manager.async_close()


@pytest.mark.parametrize("operation", ["async_sync", "async_lock", "async_unlock"])
async def test_closed_manager_cannot_be_reopened(operation: str) -> None:
    manager = make_manager()
    await manager.async_close()

    with patch.object(manager, "_async_connect", AsyncMock()) as connect:
        with pytest.raises(SesameConnectionError, match="closed"):
            await getattr(manager, operation)()

    connect.assert_not_awaited()


async def test_status_is_not_published_before_initial_handshake_is_complete() -> None:
    callback = MagicMock()
    manager = SesameConnectionManager(
        MagicMock(),
        "AA:BB:CC:DD:EE:FF",
        SECRET,
        name="SESAME handshake test",
        status_callback=callback,
    )
    session = MagicMock()
    manager._session = session
    manager._generation = 1
    status = MechStatus.from_bytes(struct.pack("<HhhB", 5500, -32768, 100, 0x12))

    manager._on_status(status, session, 1)

    callback.assert_not_called()


async def test_reconnect_requests_reauth_after_valid_initial_setup() -> None:
    hass = MagicMock()
    auth_failure = MagicMock()
    manager = SesameConnectionManager(
        hass,
        "AA:BB:CC:DD:EE:FF",
        SECRET,
        name="SESAME reconnect auth test",
        status_callback=MagicMock(),
        authentication_failure_callback=auth_failure,
        idle_disconnect_timeout=None,
        reconnect_delays=(0.0,),
    )
    manager._ever_ready = True

    with (
        patch.object(
            manager,
            "_async_connect",
            AsyncMock(side_effect=SesameAuthenticationError("rejected")),
        ) as connect,
    ):
        await manager._async_reconnect()
        manager.ensure_reconnect()
        manager.on_matching_advertisement()
        with pytest.raises(SesameAuthenticationError):
            await manager.async_sync()

    connect.assert_awaited_once()
    auth_failure.assert_called_once()
    hass.async_create_task.assert_not_called()
    assert manager.diagnostics["connection_state"] == "reauth_required"


async def test_reconnect_exposes_attempts_and_last_error_for_diagnostics() -> None:
    manager = SesameConnectionManager(
        MagicMock(),
        "AA:BB:CC:DD:EE:FF",
        SECRET,
        name="SESAME reconnect diagnostics test",
        status_callback=MagicMock(),
        idle_disconnect_timeout=None,
        reconnect_delays=(0.0,),
    )
    status = MechStatus.from_bytes(struct.pack("<HhhB", 5500, -32768, 100, 0x12))
    settings = MechSettings(100, -100, 0)

    with (
        patch.object(
            manager,
            "_async_ensure_connected",
            AsyncMock(side_effect=[SesameConnectionError("temporary"), None]),
        ),
        patch.object(manager, "_async_read_state", AsyncMock(return_value=(status, settings))),
        patch.object(manager, "_async_disconnect", AsyncMock()),
    ):
        await manager._async_reconnect()

    diagnostics = manager.diagnostics
    assert diagnostics["total_reconnect_attempts"] == 2
    assert diagnostics["consecutive_reconnect_failures"] == 0
    assert diagnostics["last_error_type"] == "SesameConnectionError"


def test_watchdog_recovers_when_disconnect_callback_was_missed() -> None:
    disconnected = MagicMock()
    manager = SesameConnectionManager(
        MagicMock(),
        "AA:BB:CC:DD:EE:FF",
        SECRET,
        name="SESAME watchdog test",
        status_callback=MagicMock(),
        disconnect_callback=disconnected,
        idle_disconnect_timeout=None,
    )
    manager._ready = True
    manager._client = MagicMock(is_connected=False)

    with patch.object(manager, "_schedule_reconnect") as schedule:
        manager.ensure_reconnect()

    disconnected.assert_called_once_with()
    schedule.assert_called_once_with()
    assert manager.diagnostics["connection_state"] == "disconnected"


async def test_close_waits_for_reconnect_task_cancellation() -> None:
    manager = make_manager()
    started = asyncio.Event()

    async def wait_forever() -> None:
        started.set()
        await asyncio.Event().wait()

    reconnect_task = asyncio.create_task(wait_forever())
    manager._reconnect_task = reconnect_task
    await started.wait()

    await manager.async_close()

    assert reconnect_task.done()
    assert reconnect_task.cancelled()


async def test_operation_failure_disconnects_immediately_without_idle_reuse() -> None:
    manager = make_manager()
    client = MagicMock(is_connected=True)
    session = MagicMock()
    session.state = SessionState.READY
    session.lock = AsyncMock(side_effect=SesameConnectionError("command failed"))
    manager._client = client
    manager._session = session
    manager._status = MechStatus.from_bytes(struct.pack("<HhhB", 5500, -32768, -100, 0x10))
    manager._settings = MechSettings(100, -100, 0)

    with patch.object(manager, "_async_disconnect", AsyncMock()) as disconnect_mock:
        with pytest.raises(SesameConnectionError, match="command failed"):
            await manager.async_lock()

    disconnect_mock.assert_awaited_once()
    manager._hass.async_create_task.assert_not_called()


async def _connect_with_auth_failure(error: Exception) -> None:
    manager = make_manager()
    client = MagicMock()
    client.start_notify = AsyncMock()
    client.stop_notify = AsyncMock()
    client.disconnect = AsyncMock()
    with (
        patch(
            "custom_components.sesame_local.connection.bluetooth.async_ble_device_from_address",
            return_value=MagicMock(),
        ),
        patch(
            "custom_components.sesame_local.connection.establish_connection",
            AsyncMock(return_value=client),
        ),
        patch(
            "custom_components.sesame_local.connection.SesameSession.authenticate",
            AsyncMock(side_effect=error),
        ),
    ):
        await manager._async_connect()


async def test_login_busy_is_retryable_connection_failure() -> None:
    with pytest.raises(SesameConnectionError) as raised:
        await _connect_with_auth_failure(CommandRejectedError(2, ResultCode.BUSY))
    assert not isinstance(raised.value, SesameAuthenticationError)


async def test_authentication_disconnect_is_retryable_connection_failure() -> None:
    with pytest.raises(SesameConnectionError) as raised:
        await _connect_with_auth_failure(SessionInvalidError("connection lost"))
    assert not isinstance(raised.value, SesameAuthenticationError)


async def test_invalid_signature_is_authentication_failure() -> None:
    with pytest.raises(SesameAuthenticationError):
        await _connect_with_auth_failure(CommandRejectedError(2, ResultCode.INVALID_SIGNATURE))


async def test_matching_advertisement_wakes_reconnect_backoff() -> None:
    hass = MagicMock()
    hass.async_create_task.side_effect = lambda coro, **_kwargs: asyncio.create_task(coro)
    manager = SesameConnectionManager(
        hass,
        "AA:BB:CC:DD:EE:FF",
        SECRET,
        name="advertisement wake test",
        status_callback=MagicMock(),
        idle_disconnect_timeout=None,
        reconnect_delays=(60.0,),
    )
    manager._ever_ready = True

    with (
        patch.object(manager, "_async_ensure_connected", AsyncMock()) as connect,
        patch.object(manager, "_async_read_state", AsyncMock()),
    ):
        manager._schedule_reconnect()
        await asyncio.sleep(0)
        connect.assert_not_awaited()
        manager.on_matching_advertisement()
        task = manager._reconnect_task
        assert task is not None
        await asyncio.wait_for(task, timeout=1)

    connect.assert_awaited_once_with()

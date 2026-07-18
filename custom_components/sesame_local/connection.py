"""Home Assistant owned BLE connection lifecycle for SESAME Local."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import suppress
from typing import Any

from bleak.backends.device import BLEDevice
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant

from .const import SESAME_NOTIFY_UUID, SESAME_WRITE_UUID
from .protocol.models import MechSettings, MechStatus
from .protocol.session import (
    ITEM_MECH_SETTINGS,
    ITEM_MECH_STATUS,
    SesameSession,
    SessionState,
)


class SesameConnectionError(Exception):
    """Base error for a connection-scoped operation."""


class TargetNotReachedError(SesameConnectionError):
    """The command was accepted but no verified final mechanical state arrived."""


class GattFrameTransport:
    """Write Sesame ATT frames without response on an established client."""

    def __init__(self, client: Any) -> None:
        self._client = client

    async def write(self, frame: bytes) -> None:
        await self._client.write_gatt_char(SESAME_WRITE_UUID, frame, response=False)


class SesameConnectionManager:
    """Use a fresh authenticated BLE session for each serialized operation."""

    def __init__(
        self,
        hass: HomeAssistant,
        address: str,
        device_secret: bytes,
        *,
        name: str,
        status_callback: Callable[[MechStatus, MechSettings | None], None],
        auth_timeout: float = 10.0,
        command_timeout: float = 3.0,
        motion_timeout: float = 15.0,
    ) -> None:
        self._hass = hass
        self._address = address
        self._secret = device_secret
        self._name = name
        self._status_callback = status_callback
        self._auth_timeout = auth_timeout
        self._command_timeout = command_timeout
        self._motion_timeout = motion_timeout
        self._operation_lock = asyncio.Lock()
        self._client: Any | None = None
        self._session: SesameSession | None = None
        self._remove_status_listener: Callable[[], None] | None = None
        self._generation = 0
        self._status_event = asyncio.Event()
        self._transport_error: Exception | None = None
        self._settings: MechSettings | None = None
        self._status: MechStatus | None = None

    async def async_sync(self) -> tuple[MechStatus, MechSettings]:
        """Authenticate, read settings/status, then disconnect."""
        async with self._operation_lock:
            try:
                await self._async_connect()
                return await self._async_read_state()
            finally:
                await self._async_disconnect()

    async def async_lock(self) -> tuple[MechStatus, MechSettings]:
        return await self._async_operate(lock=True)

    async def async_unlock(self) -> tuple[MechStatus, MechSettings]:
        return await self._async_operate(lock=False)

    async def _async_operate(self, *, lock: bool) -> tuple[MechStatus, MechSettings]:
        async with self._operation_lock:
            try:
                await self._async_connect()
                await self._async_read_state()
                session = self._require_session()
                self._status_event.clear()
                if lock:
                    await session.lock(timeout=self._command_timeout)
                else:
                    await session.unlock(timeout=self._command_timeout)
                await self._async_wait_for_target(lock=lock)
                if self._status is None or self._settings is None:
                    raise TargetNotReachedError("Final mechanical state is unavailable")
                return self._status, self._settings
            finally:
                await self._async_disconnect()

    async def _async_connect(self) -> None:
        # Never retain BLEDevice handles between sessions: proxies and adapters may move.
        ble_device = bluetooth.async_ble_device_from_address(
            self._hass, self._address, connectable=True
        )
        if ble_device is None:
            raise SesameConnectionError("No connectable Bluetooth path is available")

        def fresh_ble_device() -> BLEDevice:
            device = bluetooth.async_ble_device_from_address(
                self._hass, self._address, connectable=True
            )
            if device is None:
                raise SesameConnectionError("Bluetooth path disappeared during retry")
            return device

        self._generation += 1
        self._transport_error = None
        client = await establish_connection(
            BleakClientWithServiceCache,
            ble_device,
            self._name,
            disconnected_callback=self._on_disconnected,
            max_attempts=4,
            ble_device_callback=fresh_ble_device,
        )
        self._client = client
        session = SesameSession(
            self._secret,
            GattFrameTransport(client),
            generation=self._generation,
        )
        self._session = session
        self._remove_status_listener = session.add_status_listener(self._on_status)
        try:
            await client.start_notify(SESAME_NOTIFY_UUID, self._on_notification)
            await session.authenticate(timeout=self._auth_timeout)
        except BaseException:
            await self._async_disconnect()
            raise

    async def _async_read_state(self) -> tuple[MechStatus, MechSettings]:
        session = self._require_session()
        settings_payload = await session.execute(ITEM_MECH_SETTINGS, timeout=self._command_timeout)
        status_payload = await session.execute(ITEM_MECH_STATUS, timeout=self._command_timeout)
        self._settings = MechSettings.from_bytes(settings_payload)
        self._status = MechStatus.from_bytes(status_payload)
        session.mech_settings = self._settings
        session.mech_status = self._status
        self._status_callback(self._status, self._settings)
        return self._status, self._settings

    async def _async_wait_for_target(self, *, lock: bool) -> None:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._motion_timeout
        while True:
            if self._transport_error is not None:
                raise SesameConnectionError(str(self._transport_error)) from self._transport_error
            status = self._status
            settings = self._settings
            if status is not None and status.stopped:
                if lock and status.in_lock_range:
                    return
                # Until real hardware establishes a safe tolerance, only exact equality
                # may confirm unlock. This intentionally prefers UNKNOWN over a false unlock.
                if (
                    not lock
                    and settings is not None
                    and status.position == settings.unlock_position
                ):
                    return
            remaining = deadline - loop.time()
            if remaining <= 0:
                raise TargetNotReachedError("Verified final mechanical state was not reached")
            self._status_event.clear()
            try:
                await asyncio.wait_for(self._status_event.wait(), remaining)
            except TimeoutError as err:
                raise TargetNotReachedError(
                    "Verified final mechanical state was not reached"
                ) from err

    def _on_notification(self, _characteristic: Any, data: bytearray) -> None:
        session = self._session
        if session is None:
            return
        try:
            session.feed_frame(bytes(data))
        except Exception as err:  # callback boundary: preserve error for awaiting operation
            self._transport_error = err
            self._status_event.set()

    def _on_status(self, status: MechStatus) -> None:
        self._status = status
        self._status_callback(status, self._settings)
        self._status_event.set()

    def _on_disconnected(self, _client: Any) -> None:
        self._transport_error = SesameConnectionError("Bluetooth connection was lost")
        if self._session is not None and self._session.state is not SessionState.CLOSED:
            self._session.invalidate()
        self._status_event.set()

    def _require_session(self) -> SesameSession:
        if self._session is None or self._session.state is not SessionState.READY:
            raise SesameConnectionError("Authenticated session is unavailable")
        return self._session

    async def _async_disconnect(self) -> None:
        remove = self._remove_status_listener
        self._remove_status_listener = None
        if remove is not None:
            remove()
        session = self._session
        self._session = None
        if session is not None:
            session.close()
        client = self._client
        self._client = None
        if client is not None:
            with suppress(Exception):
                await client.stop_notify(SESAME_NOTIFY_UUID)
            with suppress(Exception):
                await client.disconnect()

    async def async_close(self) -> None:
        """Best-effort shutdown for config-entry unload."""
        async with self._operation_lock:
            await self._async_disconnect()

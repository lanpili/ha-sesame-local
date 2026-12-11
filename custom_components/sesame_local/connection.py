"""Home Assistant owned BLE connection lifecycle for SESAME Local."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from contextlib import suppress
from typing import Any

from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant

from .const import POSITION_TOLERANCE_RAW, SESAME_NOTIFY_UUID, SESAME_WRITE_UUID
from .protocol.crypto import CryptoError
from .protocol.models import MechSettings, MechStatus
from .protocol.packets import ResultCode
from .protocol.session import SesameSession, SessionState
from .protocol.transaction import CommandRejectedError, SessionInvalidError

_LOGGER = logging.getLogger(__name__)


class SesameConnectionError(Exception):
    """Base error for a connection-scoped operation."""


class SesameAuthenticationError(SesameConnectionError):
    """The configured owner secret could not establish an authenticated session."""


class TargetNotReachedError(SesameConnectionError):
    """The command was accepted but no verified final mechanical state arrived."""


class GattFrameTransport:
    """Write Sesame ATT frames without response on an established client."""

    def __init__(self, client: Any) -> None:
        self._client = client

    async def write(self, frame: bytes) -> None:
        await self._client.write_gatt_char(SESAME_WRITE_UUID, frame, response=False)


class SesameConnectionManager:
    """Serialize operations and briefly reuse a healthy authenticated BLE session."""

    def __init__(
        self,
        hass: HomeAssistant,
        address: str,
        device_secret: bytes,
        *,
        name: str,
        status_callback: Callable[[MechStatus, MechSettings | None], None],
        disconnect_callback: Callable[[], None] | None = None,
        authentication_failure_callback: Callable[[], None] | None = None,
        auth_timeout: float = 10.0,
        command_timeout: float = 3.0,
        motion_timeout: float = 15.0,
        idle_disconnect_timeout: float | None = 8.0,
        reconnect_delays: tuple[float, ...] = (1.0, 2.0, 5.0, 10.0, 30.0),
    ) -> None:
        self._hass = hass
        self._address = address
        self._secret = device_secret
        self._name = name
        self._status_callback = status_callback
        self._disconnect_callback = disconnect_callback
        self._authentication_failure_callback = authentication_failure_callback
        self._auth_timeout = auth_timeout
        self._command_timeout = command_timeout
        self._motion_timeout = motion_timeout
        self._idle_disconnect_timeout = idle_disconnect_timeout
        self._reconnect_delays = reconnect_delays or (1.0,)

        self._operation_lock = asyncio.Lock()
        self._advertisement_event = asyncio.Event()
        self._client: Any | None = None
        self._session: SesameSession | None = None
        self._remove_status_listener: Callable[[], None] | None = None
        self._remove_settings_listener: Callable[[], None] | None = None
        self._generation = 0
        self._status_event = asyncio.Event()
        self._transport_error: Exception | None = None
        self._settings: MechSettings | None = None
        self._status: MechStatus | None = None
        self._idle_disconnect_task: asyncio.Task[None] | None = None
        self._reconnect_task: asyncio.Task[None] | None = None
        self._closed = False
        self._ready = False
        self._ever_ready = False
        self._authentication_failed = False
        self._connection_state = "disconnected"
        self._total_reconnect_attempts = 0
        self._consecutive_reconnect_failures = 0
        self._last_error_type: str | None = None

    @property
    def diagnostics(self) -> dict[str, str | int | bool | None]:
        return {
            "connection_state": self._connection_state,
            "ready": self._ready,
            "total_reconnect_attempts": self._total_reconnect_attempts,
            "consecutive_reconnect_failures": self._consecutive_reconnect_failures,
            "last_error_type": self._last_error_type,
        }

    def update_address(self, address: str) -> None:
        """Use the latest HA Bluetooth address for the next connection attempt."""
        self._address = address

    def on_matching_advertisement(self) -> None:
        """Wake the single reconnect loop when the target is seen again."""
        if self._closed:
            return
        self._advertisement_event.set()
        if self._ever_ready:
            self.ensure_reconnect()

    def ensure_reconnect(self) -> None:
        """Repair a missed disconnect callback or a stopped reconnect task."""
        if self._closed or self._authentication_failed or self._idle_disconnect_timeout is not None:
            return
        client = self._client
        if self._ready and client is not None and bool(client.is_connected):
            return
        if self._ready:
            self._ready = False
            self._connection_state = "disconnected"
            if self._disconnect_callback is not None:
                self._disconnect_callback()
        self._schedule_reconnect()

    def _raise_if_closed(self) -> None:
        if self._closed:
            raise SesameConnectionError("Connection manager is closed")

    async def async_sync(self) -> tuple[MechStatus, MechSettings]:
        """Authenticate and read state, retaining a persistent session when configured."""
        self._raise_if_closed()
        async with self._operation_lock:
            self._raise_if_closed()
            try:
                await self._async_ensure_connected()
                result = await self._async_read_state()
            except BaseException:
                await self._async_disconnect()
                raise
            self._ever_ready = True
            self._schedule_idle_disconnect()
            return result

    async def async_lock(self) -> tuple[MechStatus, MechSettings]:
        return await self._async_operate(lock=True)

    async def async_unlock(self) -> tuple[MechStatus, MechSettings]:
        return await self._async_operate(lock=False)

    async def _async_operate(self, *, lock: bool) -> tuple[MechStatus, MechSettings]:
        self._raise_if_closed()
        async with self._operation_lock:
            self._raise_if_closed()
            self._cancel_idle_disconnect()
            try:
                await self._async_ensure_connected()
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
                result = (self._status, self._settings)
            except BaseException:
                await self._async_disconnect()
                self._schedule_reconnect()
                raise
            self._schedule_idle_disconnect()
            return result

    async def _async_ensure_connected(self) -> None:
        self._raise_if_closed()
        if self._authentication_failed:
            raise SesameAuthenticationError("Local credentials need to be replaced")
        client = self._client
        session = self._session
        if (
            client is not None
            and bool(client.is_connected)
            and session is not None
            and session.state is SessionState.READY
            and self._transport_error is None
        ):
            return
        if client is not None or session is not None:
            await self._async_disconnect()
        try:
            await self._async_connect()
        except SesameAuthenticationError:
            if self._ever_ready and not self._closed:
                self._authentication_failed = True
                self._last_error_type = SesameAuthenticationError.__name__
                if self._authentication_failure_callback is not None:
                    self._authentication_failure_callback()
            raise

    async def _async_connect(self) -> None:
        self._raise_if_closed()
        self._connection_state = "connecting"
        self._generation += 1
        generation = self._generation
        self._transport_error = None
        self._settings = None
        self._status = None
        self._ready = False
        self._status_event.clear()
        client: Any | None = None
        last_error: Exception | None = None

        def disconnected_callback(
            disconnected_client: Any, bound_generation: int = generation
        ) -> None:
            self._on_disconnected(disconnected_client, bound_generation)

        for _attempt in range(4):
            # Resolve immediately before every physical attempt. BLE proxies/adapters move.
            ble_device = bluetooth.async_ble_device_from_address(
                self._hass, self._address, connectable=True
            )
            if ble_device is None:
                raise SesameConnectionError("No connectable Bluetooth path is available")
            try:
                client = await establish_connection(
                    BleakClientWithServiceCache,
                    ble_device,
                    self._name,
                    disconnected_callback=disconnected_callback,
                    max_attempts=1,
                )
                break
            except Exception as err:
                last_error = err
        if client is None:
            raise SesameConnectionError("Unable to establish Bluetooth connection") from last_error
        self._client = client
        self._connection_state = "authenticating"
        session = SesameSession(
            self._secret,
            GattFrameTransport(client),
            generation=self._generation,
        )
        self._session = session

        def status_callback(status: MechStatus) -> None:
            self._on_status(status, session, generation)

        def settings_callback(settings: MechSettings) -> None:
            self._on_settings(settings, session, generation)

        def notification_callback(characteristic: Any, data: bytearray) -> None:
            self._on_notification(characteristic, data, client, session, generation)

        self._remove_status_listener = session.add_status_listener(status_callback)
        self._remove_settings_listener = session.add_settings_listener(settings_callback)
        try:
            await client.start_notify(SESAME_NOTIFY_UUID, notification_callback)
            async with asyncio.timeout(self._auth_timeout):
                await session.authenticate(timeout=self._auth_timeout)
                status, settings = await session.wait_for_initial_state(timeout=self._auth_timeout)
            self._status = status
            self._settings = settings
            self._ready = True
            self._connection_state = "ready"
            self._status_callback(status, settings)
        except CommandRejectedError as err:
            await self._async_disconnect()
            if err.result is ResultCode.INVALID_SIGNATURE:
                raise SesameAuthenticationError(str(err)) from err
            raise SesameConnectionError(str(err)) from err
        except (CryptoError, SessionInvalidError) as err:
            await self._async_disconnect()
            raise SesameConnectionError(str(err)) from err
        except Exception as err:
            await self._async_disconnect()
            raise SesameConnectionError(str(err)) from err
        except BaseException:
            await self._async_disconnect()
            raise

    async def _async_read_state(self) -> tuple[MechStatus, MechSettings]:
        self._require_session()
        if self._status is None or self._settings is None:
            raise SesameConnectionError("Initial mechanical state is unavailable")
        return self._status, self._settings

    async def _async_wait_for_target(self, *, lock: bool) -> None:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._motion_timeout
        while True:
            self._status_event.clear()
            if self._transport_error is not None:
                raise SesameConnectionError(str(self._transport_error)) from self._transport_error
            status = self._status
            settings = self._settings
            if status is not None and status.stopped:
                if lock and status.in_lock_range:
                    return
                if (
                    not lock
                    and settings is not None
                    and abs(status.position - settings.unlock_position) <= POSITION_TOLERANCE_RAW
                ):
                    return
            remaining = deadline - loop.time()
            if remaining <= 0:
                raise TargetNotReachedError("Verified final mechanical state was not reached")
            try:
                await asyncio.wait_for(self._status_event.wait(), remaining)
            except TimeoutError as err:
                raise TargetNotReachedError(
                    "Verified final mechanical state was not reached"
                ) from err

    def _on_notification(
        self,
        _characteristic: Any,
        data: bytearray,
        client: Any,
        session: SesameSession,
        generation: int,
    ) -> None:
        if (
            generation != self._generation
            or client is not self._client
            or session is not self._session
        ):
            return
        try:
            session.feed_frame(bytes(data))
        except Exception as err:  # callback boundary: preserve error for awaiting operation
            self._transport_error = err
            self._status_event.set()

    def _on_status(self, status: MechStatus, session: SesameSession, generation: int) -> None:
        if generation != self._generation or session is not self._session:
            return
        self._status = status
        if self._ready:
            self._status_callback(status, self._settings)
        self._status_event.set()

    def _on_settings(self, settings: MechSettings, session: SesameSession, generation: int) -> None:
        if generation != self._generation or session is not self._session:
            return
        self._settings = settings
        if self._ready and self._status is not None:
            self._status_callback(self._status, settings)
        self._status_event.set()

    def _on_disconnected(self, client: Any, generation: int) -> None:
        if generation != self._generation or client is not self._client:
            return
        self._transport_error = SesameConnectionError("Bluetooth connection was lost")
        self._ready = False
        self._connection_state = "disconnected"
        if self._session is not None and self._session.state is not SessionState.CLOSED:
            self._session.invalidate()
        self._status_event.set()
        if self._disconnect_callback is not None:
            self._disconnect_callback()
        self._schedule_reconnect()

    def _require_session(self) -> SesameSession:
        if self._session is None or self._session.state is not SessionState.READY:
            raise SesameConnectionError("Authenticated session is unavailable")
        return self._session

    async def _async_disconnect(self) -> None:
        self._ready = False
        if self._closed:
            self._connection_state = "closed"
        elif self._authentication_failed:
            self._connection_state = "reauth_required"
        else:
            self._connection_state = "disconnected"
        remove = self._remove_status_listener
        self._remove_status_listener = None
        if remove is not None:
            remove()
        remove_settings = self._remove_settings_listener
        self._remove_settings_listener = None
        if remove_settings is not None:
            remove_settings()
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

    def _cancel_idle_disconnect(self) -> None:
        task = self._idle_disconnect_task
        self._idle_disconnect_task = None
        if task is not None and task is not asyncio.current_task():
            task.cancel()

    def _schedule_idle_disconnect(self) -> None:
        self._cancel_idle_disconnect()
        if self._idle_disconnect_timeout is None:
            return
        self._idle_disconnect_task = self._hass.async_create_task(
            self._async_idle_disconnect(),
            name=f"SESAME Local idle disconnect: {self._name}",
        )

    async def _async_idle_disconnect(self) -> None:
        task = asyncio.current_task()
        try:
            timeout = self._idle_disconnect_timeout
            if timeout is None:
                return
            await asyncio.sleep(timeout)
            async with self._operation_lock:
                await self._async_disconnect()
        finally:
            if self._idle_disconnect_task is task:
                self._idle_disconnect_task = None

    def _cancel_reconnect(self) -> None:
        task = self._reconnect_task
        self._reconnect_task = None
        if task is not None and task is not asyncio.current_task():
            task.cancel()

    def _schedule_reconnect(self) -> None:
        if self._closed or self._authentication_failed or self._idle_disconnect_timeout is not None:
            return
        task = self._reconnect_task
        if task is not None and not task.done():
            return
        self._connection_state = "reconnecting"
        self._reconnect_task = self._hass.async_create_task(
            self._async_reconnect(),
            name=f"SESAME Local reconnect: {self._name}",
        )

    async def _async_reconnect(self) -> None:
        task = asyncio.current_task()
        attempt = 0
        try:
            while not self._closed:
                delay = self._reconnect_delays[min(attempt, len(self._reconnect_delays) - 1)]
                if delay <= 0:
                    await asyncio.sleep(0)
                else:
                    try:
                        await asyncio.wait_for(self._advertisement_event.wait(), delay)
                    except TimeoutError:
                        pass
                    finally:
                        self._advertisement_event.clear()
                async with self._operation_lock:
                    if self._closed or self._authentication_failed:
                        return
                    try:
                        self._total_reconnect_attempts += 1
                        await self._async_ensure_connected()
                        await self._async_read_state()
                    except Exception as err:
                        self._consecutive_reconnect_failures += 1
                        self._last_error_type = type(err).__name__
                        if isinstance(err, SesameAuthenticationError):
                            await self._async_disconnect()
                            return
                        if (
                            self._consecutive_reconnect_failures
                            & (self._consecutive_reconnect_failures - 1)
                            == 0
                        ):
                            _LOGGER.warning(
                                "SESAME local reconnect attempt %s failed (%s)",
                                self._consecutive_reconnect_failures,
                                self._last_error_type,
                            )
                        await self._async_disconnect()
                        attempt += 1
                        continue
                    self._consecutive_reconnect_failures = 0
                    self._ever_ready = True
                    self._connection_state = "ready"
                    return
        finally:
            if self._reconnect_task is task:
                self._reconnect_task = None

    async def async_close(self) -> None:
        """Best-effort shutdown for config-entry unload."""
        self._closed = True
        self._advertisement_event.set()
        reconnect_task = self._reconnect_task
        idle_disconnect_task = self._idle_disconnect_task
        self._cancel_reconnect()
        self._cancel_idle_disconnect()
        pending_tasks = [
            task
            for task in (reconnect_task, idle_disconnect_task)
            if task is not None and task is not asyncio.current_task()
        ]
        if pending_tasks:
            await asyncio.gather(*pending_tasks, return_exceptions=True)
        async with self._operation_lock:
            await self._async_disconnect()

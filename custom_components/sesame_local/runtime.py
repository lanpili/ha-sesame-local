"""Runtime owner for one SESAME config entry."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval

from .battery import smooth_battery_raw
from .connection import (
    SesameAuthenticationError,
    SesameConnectionError,
    SesameConnectionManager,
)
from .const import (
    CONF_ADDRESS,
    CONF_CONNECTION_MODE,
    CONF_DEVICE_ID,
    CONF_SECRET,
    CONF_SYNC_INTERVAL,
    CONNECTION_MODE_EVENT,
    CONNECTION_MODE_PERIODIC,
    CONNECTION_MODE_PERSISTENT,
    DEFAULT_CONNECTION_MODE,
    DEFAULT_SYNC_INTERVAL,
    POSITION_TOLERANCE_RAW,
    SESAME_MANUFACTURER_ID,
    SESAME_SERVICE_UUID,
)
from .protocol.advertisement import AdvertisementError, parse_manufacturer_data
from .protocol.models import MechSettings, MechStatus
from .protocol.state import LockState, map_lock_state


class SesameError(RuntimeError):
    """Base Home Assistant-facing SESAME operation error."""


class SesameUnavailable(SesameError):
    """Raised when no connectable path is currently available."""


class SesameAuthenticationFailed(SesameError):
    """Raised when stored owner credentials are rejected or malformed."""


class SesameActionError(SesameError):
    """Raised when a lock action fails after setup."""


@dataclass(frozen=True, slots=True)
class SesameSnapshot:
    available: bool = False
    lock_state: LockState = LockState.UNKNOWN
    battery_raw: int | None = None
    battery_smoothed_raw: float | None = None
    position: int | None = None
    critical: bool | None = None
    rssi: int | None = None


class SesameRuntime:
    """Own Bluetooth/session lifecycle and publish immutable snapshots."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.device_id = str(entry.data[CONF_DEVICE_ID])
        self.address = str(entry.data[CONF_ADDRESS])
        self.connection_mode = str(entry.options.get(CONF_CONNECTION_MODE, DEFAULT_CONNECTION_MODE))
        if self.connection_mode not in {
            CONNECTION_MODE_PERSISTENT,
            CONNECTION_MODE_EVENT,
            CONNECTION_MODE_PERIODIC,
        }:
            self.connection_mode = DEFAULT_CONNECTION_MODE
        self.sync_interval = int(entry.options.get(CONF_SYNC_INTERVAL, DEFAULT_SYNC_INTERVAL))
        self.sync_interval = max(60, min(3600, self.sync_interval))
        self.snapshot = SesameSnapshot()
        self._listeners: set[Callable[[], None]] = set()
        self._stopped = True
        self._stop_lock = asyncio.Lock()
        self._stop_complete = False
        self._cancel_watchdog: Callable[[], None] | None = None
        self._cancel_bluetooth: Callable[[], None] | None = None
        self._cancel_sync_timer: Callable[[], None] | None = None
        self._refresh_task: asyncio.Task[None] | None = None
        self._has_history = False
        self._authentication_failed = False
        self._refresh_retry_at = 0.0
        self._refresh_retry_delay = 1.0
        self._manager = SesameConnectionManager(
            hass,
            self.address,
            bytes.fromhex(str(entry.data[CONF_SECRET])),
            name=f"SESAME {self.device_id[-4:]}",
            status_callback=self._on_status,
            disconnect_callback=self._on_disconnected,
            authentication_failure_callback=self._on_authentication_failed,
            idle_disconnect_timeout=(
                None if self.connection_mode == CONNECTION_MODE_PERSISTENT else 3.0
            ),
        )

    async def async_start(self) -> None:
        """Authenticate once and obtain the initial authoritative state."""
        self._cancel_bluetooth = bluetooth.async_register_callback(
            self.hass,
            self._on_bluetooth,
            {
                "connectable": True,
                "manufacturer_id": SESAME_MANUFACTURER_ID,
                "service_uuid": SESAME_SERVICE_UUID,
            },
            bluetooth.BluetoothScanningMode.PASSIVE,
        )
        for service_info in bluetooth.async_discovered_service_info(self.hass, connectable=True):
            self._on_bluetooth(service_info, bluetooth.BluetoothChange.ADVERTISEMENT)
        try:
            status, settings = await self._manager.async_sync()
        except SesameAuthenticationError as err:
            raise SesameAuthenticationFailed(str(err)) from err
        except SesameConnectionError as err:
            raise SesameUnavailable(str(err)) from err
        self._stopped = False
        self._apply_state(status, settings)
        if self.connection_mode == CONNECTION_MODE_PERSISTENT:
            self._cancel_watchdog = async_track_time_interval(
                self.hass,
                self._watch_connection,
                timedelta(seconds=30),
                name="SESAME Local connection watchdog",
                cancel_on_shutdown=True,
            )
        else:
            self._cancel_sync_timer = async_track_time_interval(
                self.hass,
                (
                    self._event_fallback
                    if self.connection_mode == CONNECTION_MODE_EVENT
                    else self._periodic_refresh
                ),
                timedelta(seconds=self.sync_interval),
                name="SESAME Local state synchronization",
                cancel_on_shutdown=True,
            )

    async def async_stop(self) -> None:
        """Idempotently stop tasks, transactions, notifications, and connection."""
        async with self._stop_lock:
            if self._stop_complete:
                return
            self._stopped = True
            cancel_watchdog = self._cancel_watchdog
            self._cancel_watchdog = None
            if cancel_watchdog is not None:
                cancel_watchdog()
            cancel_bluetooth = self._cancel_bluetooth
            self._cancel_bluetooth = None
            if cancel_bluetooth is not None:
                cancel_bluetooth()
            cancel_sync_timer = self._cancel_sync_timer
            self._cancel_sync_timer = None
            if cancel_sync_timer is not None:
                cancel_sync_timer()
            refresh_task = self._refresh_task
            self._refresh_task = None
            if refresh_task is not None and not refresh_task.done():
                refresh_task.cancel()
                await asyncio.gather(refresh_task, return_exceptions=True)
            await self._manager.async_close()
            self._set_snapshot(replace(self.snapshot, available=False))
            self._listeners.clear()
            self._stop_complete = True

    async def async_lock(self) -> None:
        try:
            status, settings = await self._manager.async_lock()
        except Exception as err:
            self._set_snapshot(replace(self.snapshot, available=False))
            raise SesameActionError(str(err)) from err
        self._apply_state(status, settings)

    async def async_unlock(self) -> None:
        try:
            status, settings = await self._manager.async_unlock()
        except Exception as err:
            self._set_snapshot(replace(self.snapshot, available=False))
            raise SesameActionError(str(err)) from err
        self._apply_state(status, settings)

    @callback
    def _on_status(self, status: MechStatus, settings: MechSettings | None) -> None:
        self._apply_state(status, settings)

    @callback
    def _on_disconnected(self) -> None:
        if not self._stopped:
            self._set_snapshot(replace(self.snapshot, available=False))

    @callback
    def _on_authentication_failed(self) -> None:
        if self._stopped or self._authentication_failed:
            return
        self._authentication_failed = True
        self._set_snapshot(replace(self.snapshot, available=False))
        self.entry.async_start_reauth(self.hass)

    @callback
    def _watch_connection(self, _now: datetime) -> None:
        if not self._stopped:
            self._manager.ensure_reconnect()

    @callback
    def _on_bluetooth(
        self,
        service_info: bluetooth.BluetoothServiceInfoBleak,
        _change: bluetooth.BluetoothChange,
    ) -> None:
        """Track the stable UUID and use has_history only as a refresh hint."""
        data = service_info.manufacturer_data.get(SESAME_MANUFACTURER_ID)
        if data is None:
            return
        try:
            advertisement = parse_manufacturer_data(data)
        except AdvertisementError:
            return
        if str(advertisement.device_id) != self.device_id:
            return

        self.address = service_info.address
        self._manager.update_address(service_info.address)
        self._manager.on_matching_advertisement()
        self._set_snapshot(replace(self.snapshot, rssi=service_info.rssi))
        previous_has_history = self._has_history
        self._has_history = advertisement.has_history
        if self.connection_mode == CONNECTION_MODE_EVENT and (
            not self.snapshot.available or (advertisement.has_history and not previous_has_history)
        ):
            self._schedule_refresh()

    @callback
    def _event_fallback(self, _now: datetime) -> None:
        if self._has_history or not self.snapshot.available:
            self._schedule_refresh()

    @callback
    def _periodic_refresh(self, _now: datetime) -> None:
        self._schedule_refresh()

    @callback
    def _schedule_refresh(self) -> None:
        if (
            self._stopped
            or self._authentication_failed
            or (self._refresh_task is not None and not self._refresh_task.done())
            or self.hass.loop.time() < self._refresh_retry_at
        ):
            return
        task = self.hass.async_create_task(self._async_refresh(), name="SESAME Local state refresh")
        self._refresh_task = task
        task.add_done_callback(self._clear_refresh_task)

    @callback
    def _clear_refresh_task(self, task: asyncio.Task[None]) -> None:
        if self._refresh_task is task:
            self._refresh_task = None

    async def _async_refresh(self) -> None:
        try:
            status, settings = await self._manager.async_sync()
        except Exception:
            self._refresh_retry_at = self.hass.loop.time() + self._refresh_retry_delay
            self._refresh_retry_delay = min(self._refresh_retry_delay * 2, 30.0)
            self._set_snapshot(replace(self.snapshot, available=False))
            return
        self._apply_state(status, settings)

    @property
    def connection_diagnostics(self) -> dict[str, str | int | bool | None]:
        return self._manager.diagnostics

    @callback
    def _apply_state(self, status: MechStatus, settings: MechSettings | None) -> None:
        self._refresh_retry_at = 0.0
        self._refresh_retry_delay = 1.0
        self._set_snapshot(
            SesameSnapshot(
                available=not self._stopped,
                lock_state=map_lock_state(status, settings, tolerance=POSITION_TOLERANCE_RAW),
                battery_raw=status.battery_raw,
                battery_smoothed_raw=smooth_battery_raw(
                    self.snapshot.battery_smoothed_raw, status.battery_raw
                ),
                position=status.position,
                critical=status.critical,
                rssi=self.snapshot.rssi,
            )
        )

    @property
    def listener_count(self) -> int:
        """Return active entity listeners for diagnostics and leak tests."""
        return len(self._listeners)

    @callback
    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.add(listener)

        @callback
        def remove_listener() -> None:
            self._listeners.discard(listener)

        return remove_listener

    @callback
    def _set_snapshot(self, snapshot: SesameSnapshot) -> None:
        if self.snapshot == snapshot:
            return
        self.snapshot = snapshot
        for listener in tuple(self._listeners):
            listener()

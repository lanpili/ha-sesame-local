"""Runtime owner for one SESAME config entry."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval

from .connection import (
    SesameAuthenticationError,
    SesameConnectionError,
    SesameConnectionManager,
)
from .const import CONF_ADDRESS, CONF_DEVICE_ID, CONF_SECRET, POSITION_TOLERANCE_RAW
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
        self.snapshot = SesameSnapshot()
        self._listeners: set[Callable[[], None]] = set()
        self._stopped = True
        self._cancel_watchdog: Callable[[], None] | None = None
        self._manager = SesameConnectionManager(
            hass,
            self.address,
            bytes.fromhex(str(entry.data[CONF_SECRET])),
            name=f"SESAME {self.device_id[-4:]}",
            status_callback=self._on_status,
            disconnect_callback=self._on_disconnected,
            idle_disconnect_timeout=None,
        )

    async def async_start(self) -> None:
        """Authenticate once and obtain the initial authoritative state."""
        try:
            status, settings = await self._manager.async_sync()
        except SesameAuthenticationError as err:
            raise SesameAuthenticationFailed(str(err)) from err
        except SesameConnectionError as err:
            raise SesameUnavailable(str(err)) from err
        self._stopped = False
        self._apply_state(status, settings)
        self._cancel_watchdog = async_track_time_interval(
            self.hass,
            self._watch_connection,
            timedelta(seconds=30),
            name="SESAME Local connection watchdog",
            cancel_on_shutdown=True,
        )

    async def async_stop(self) -> None:
        """Idempotently stop tasks, transactions, notifications, and connection."""
        self._stopped = True
        cancel_watchdog = self._cancel_watchdog
        self._cancel_watchdog = None
        if cancel_watchdog is not None:
            cancel_watchdog()
        await self._manager.async_close()
        self._set_snapshot(replace(self.snapshot, available=False))
        self._listeners.clear()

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
    def _watch_connection(self, _now: datetime) -> None:
        if not self._stopped:
            self._manager.ensure_reconnect()

    @property
    def connection_diagnostics(self) -> dict[str, str | int | bool | None]:
        return self._manager.diagnostics

    @callback
    def _apply_state(self, status: MechStatus, settings: MechSettings | None) -> None:
        self._set_snapshot(
            SesameSnapshot(
                available=not self._stopped,
                lock_state=map_lock_state(status, settings, tolerance=POSITION_TOLERANCE_RAW),
                battery_raw=status.battery_raw,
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
        self.snapshot = snapshot
        for listener in tuple(self._listeners):
            listener()

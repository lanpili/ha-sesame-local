"""Runtime owner for one SESAME config entry."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event

from .connection import (
    SesameAuthenticationError,
    SesameConnectionError,
    SesameConnectionManager,
)
from .const import (
    CONF_ADDRESS,
    CONF_DEVICE_ID,
    CONF_SECRET,
    CONF_STATE_ENTITY_ID,
    POSITION_TOLERANCE_RAW,
)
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
        self.state_entity_id = str(entry.options.get(CONF_STATE_ENTITY_ID, "")).strip() or None
        self.snapshot = SesameSnapshot()
        self._listeners: set[Callable[[], None]] = set()
        self._remove_state_listener: Callable[[], None] | None = None
        self._stopped = True
        self._manager = SesameConnectionManager(
            hass,
            self.address,
            bytes.fromhex(str(entry.data[CONF_SECRET])),
            name=f"SESAME {self.device_id[-4:]}",
            status_callback=self._on_status,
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
        self._start_state_listener()

    async def async_stop(self) -> None:
        """Idempotently stop tasks, transactions, notifications, and connection."""
        self._stopped = True
        remove_state_listener = self._remove_state_listener
        self._remove_state_listener = None
        if remove_state_listener is not None:
            remove_state_listener()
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
    def _start_state_listener(self) -> None:
        if self.state_entity_id is None:
            return
        self._remove_state_listener = async_track_state_change_event(
            self.hass,
            [self.state_entity_id],
            self._on_external_state_event,
        )
        self._apply_external_state(self.hass.states.get(self.state_entity_id))

    @callback
    def _on_external_state_event(self, event: Event) -> None:
        self._apply_external_state(event.data.get("new_state"))

    @callback
    def _apply_external_state(self, state: object | None) -> None:
        if self._stopped or state is None:
            return
        state_value = getattr(state, "state", None)
        mapped = {
            "locked": LockState.LOCKED,
            "unlocked": LockState.UNLOCKED,
        }.get(state_value)
        if mapped is not None and mapped is not self.snapshot.lock_state:
            self._set_snapshot(replace(self.snapshot, lock_state=mapped))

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

"""Lock entity for SESAME Local."""

from __future__ import annotations

from typing import Any, override

from homeassistant.components.lock import LockEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .protocol.state import LockState
from .runtime import SesameRuntime, SesameUnavailable


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[SesameRuntime],
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([SesameLocalLock(entry.runtime_data)])


class SesameLocalLock(LockEntity):
    _attr_has_entity_name = True
    _attr_name = None

    def __init__(self, runtime: SesameRuntime) -> None:
        self._runtime = runtime
        self._attr_unique_id = runtime.device_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, runtime.device_id)},
            manufacturer="CANDY HOUSE",
            model="SESAME 5",
            name="SESAME 5 Local",
        )
        self._apply_snapshot()

    @property
    @override
    def available(self) -> bool:
        return self._runtime.snapshot.available

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._runtime.add_listener(self._handle_update))

    @callback
    def _handle_update(self) -> None:
        self._apply_snapshot()
        self.async_write_ha_state()

    @callback
    def _apply_snapshot(self) -> None:
        state = self._runtime.snapshot.lock_state
        self._attr_is_locked = (
            True if state is LockState.LOCKED else False if state is LockState.UNLOCKED else None
        )
        self._attr_is_locking = state is LockState.LOCKING
        self._attr_is_unlocking = state is LockState.UNLOCKING
        self._attr_is_jammed = state is LockState.JAMMED

    @override
    async def async_lock(self, **kwargs: Any) -> None:
        try:
            await self._runtime.async_lock()
        except SesameUnavailable as err:
            raise HomeAssistantError(str(err)) from err

    @override
    async def async_unlock(self, **kwargs: Any) -> None:
        try:
            await self._runtime.async_unlock()
        except SesameUnavailable as err:
            raise HomeAssistantError(str(err)) from err

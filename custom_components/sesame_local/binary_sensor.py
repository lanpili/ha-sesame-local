"""Low-battery diagnostic for SESAME Local."""

from __future__ import annotations

from typing import override

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .battery import estimate_battery_percentage
from .const import DOMAIN
from .runtime import SesameRuntime


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[SesameRuntime],
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([SesameLowBatteryBinarySensor(entry.runtime_data)])


class SesameLowBatteryBinarySensor(BinarySensorEntity):
    """Use the device critical bit or a conservative estimated threshold."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "low_battery"
    _attr_device_class = BinarySensorDeviceClass.BATTERY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, runtime: SesameRuntime) -> None:
        self._runtime = runtime
        self._attr_unique_id = f"{runtime.device_id}_low_battery"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, runtime.device_id)},
            manufacturer="CANDY HOUSE",
            model="SESAME 5",
            name="SESAME 5 Local",
        )

    @property
    @override
    def available(self) -> bool:
        snapshot = self._runtime.snapshot
        return snapshot.available and snapshot.battery_raw is not None

    @property
    @override
    def is_on(self) -> bool | None:
        snapshot = self._runtime.snapshot
        battery_raw = snapshot.battery_smoothed_raw
        if battery_raw is None:
            battery_raw = snapshot.battery_raw
        if battery_raw is None:
            return None
        return bool(snapshot.critical) or estimate_battery_percentage(battery_raw) <= 20

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._runtime.add_listener(self._handle_update))

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()

"""Estimated battery sensor for SESAME Local."""

from __future__ import annotations

from typing import override

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .runtime import SesameRuntime


def battery_voltage(battery_raw: int) -> float:
    """Convert the SESAME ADC value to pack voltage in volts."""
    return round(battery_raw * 2 / 1000, 3)


def estimate_battery_percentage(battery_raw: int) -> int:
    """Estimate percentage linearly between 5.0 V empty and 6.0 V full."""
    percentage = round((battery_voltage(battery_raw) - 5.0) * 100)
    return max(0, min(100, percentage))


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[SesameRuntime],
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([SesameEstimatedBatterySensor(entry.runtime_data)])


class SesameEstimatedBatterySensor(SensorEntity):
    """Expose a clearly labelled local estimate, not the vendor cloud percentage."""

    _attr_has_entity_name = True
    _attr_name = "估算电量"
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, runtime: SesameRuntime) -> None:
        self._runtime = runtime
        self._attr_unique_id = f"{runtime.device_id}_estimated_battery"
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
    def native_value(self) -> int | None:
        battery_raw = self._runtime.snapshot.battery_raw
        return None if battery_raw is None else estimate_battery_percentage(battery_raw)

    @property
    @override
    def extra_state_attributes(self) -> dict[str, float] | None:
        battery_raw = self._runtime.snapshot.battery_raw
        if battery_raw is None:
            return None
        return {"battery_voltage": battery_voltage(battery_raw)}

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._runtime.add_listener(self._handle_update))

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()

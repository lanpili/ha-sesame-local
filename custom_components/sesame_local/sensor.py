"""Battery diagnostics for SESAME Local."""

from __future__ import annotations

from typing import override

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfElectricPotential,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .battery import (
    battery_voltage as battery_voltage,
)
from .battery import (
    estimate_battery_percentage as estimate_battery_percentage,
)
from .battery import (
    smooth_battery_raw as smooth_battery_raw,
)
from .const import DOMAIN
from .runtime import SesameRuntime


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[SesameRuntime],
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(
        [
            SesameEstimatedBatterySensor(entry.runtime_data),
            SesameBatteryVoltageSensor(entry.runtime_data),
            SesameBatteryRawSensor(entry.runtime_data),
            SesameBluetoothSignalStrengthSensor(entry.runtime_data),
        ]
    )


class _SesameBatterySensorBase(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, runtime: SesameRuntime, unique_suffix: str) -> None:
        self._runtime = runtime
        self._attr_unique_id = f"{runtime.device_id}_{unique_suffix}"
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

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._runtime.add_listener(self._handle_update))

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()


class SesameEstimatedBatterySensor(_SesameBatterySensorBase):
    """Expose a clearly labelled smoothed local estimate."""

    _attr_translation_key = "estimated_battery"
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_native_unit_of_measurement = PERCENTAGE

    def __init__(self, runtime: SesameRuntime) -> None:
        super().__init__(runtime, "estimated_battery")

    @property
    @override
    def native_value(self) -> int | None:
        snapshot = self._runtime.snapshot
        battery_raw = snapshot.battery_smoothed_raw
        if battery_raw is None:
            battery_raw = snapshot.battery_raw
        return None if battery_raw is None else estimate_battery_percentage(battery_raw)

    @property
    @override
    def extra_state_attributes(self) -> dict[str, float] | None:
        battery_raw = self._runtime.snapshot.battery_raw
        if battery_raw is None:
            return None
        return {"battery_voltage": battery_voltage(battery_raw)}


class SesameBatteryVoltageSensor(_SesameBatterySensorBase):
    """Expose the current raw pack voltage conversion."""

    _attr_translation_key = "battery_voltage"
    _attr_device_class = SensorDeviceClass.VOLTAGE
    _attr_native_unit_of_measurement = UnitOfElectricPotential.VOLT

    def __init__(self, runtime: SesameRuntime) -> None:
        super().__init__(runtime, "battery_voltage")

    @property
    @override
    def native_value(self) -> float | None:
        battery_raw = self._runtime.snapshot.battery_raw
        return None if battery_raw is None else battery_voltage(battery_raw)


class SesameBatteryRawSensor(_SesameBatterySensorBase):
    """Expose the untouched ADC value for protocol diagnostics."""

    _attr_translation_key = "battery_raw"
    _attr_entity_registry_enabled_default = False

    def __init__(self, runtime: SesameRuntime) -> None:
        super().__init__(runtime, "battery_raw")

    @property
    @override
    def native_value(self) -> int | None:
        return self._runtime.snapshot.battery_raw


class SesameBluetoothSignalStrengthSensor(SensorEntity):
    """Expose the RSSI from the latest matching SESAME advertisement."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "bluetooth_signal_strength"
    _attr_device_class = SensorDeviceClass.SIGNAL_STRENGTH
    _attr_native_unit_of_measurement = SIGNAL_STRENGTH_DECIBELS_MILLIWATT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_suggested_display_precision = 0

    def __init__(self, runtime: SesameRuntime) -> None:
        self._runtime = runtime
        self._attr_unique_id = f"{runtime.device_id}_bluetooth_signal_strength"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, runtime.device_id)},
            manufacturer="CANDY HOUSE",
            model="SESAME 5",
            name="SESAME 5 Local",
        )

    @property
    @override
    def available(self) -> bool:
        return self._runtime.snapshot.rssi is not None

    @property
    @override
    def native_value(self) -> int | None:
        return self._runtime.snapshot.rssi

    @property
    @override
    def icon(self) -> str:
        rssi = self._runtime.snapshot.rssi
        if rssi is None or rssi < -90:
            return "mdi:network-strength-off"
        if rssi < -80:
            return "mdi:network-strength-1"
        if rssi < -70:
            return "mdi:network-strength-2"
        if rssi < -60:
            return "mdi:network-strength-3"
        return "mdi:network-strength-4"

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._runtime.add_listener(self._handle_update))

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()

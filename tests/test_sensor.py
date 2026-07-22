from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    UnitOfElectricPotential,
)

from custom_components.sesame_local.protocol.state import LockState
from custom_components.sesame_local.runtime import SesameSnapshot
from custom_components.sesame_local.sensor import (
    SesameBatteryRawSensor,
    SesameBatteryVoltageSensor,
    SesameBluetoothSignalStrengthSensor,
    SesameEstimatedBatterySensor,
    battery_voltage,
    estimate_battery_percentage,
    smooth_battery_raw,
)

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


@pytest.mark.parametrize(
    ("battery_raw", "expected"),
    [(3100, 100), (3000, 100), (2750, 50), (2500, 0), (2400, 0)],
)
def test_estimated_battery_percentage_is_bounded(battery_raw: int, expected: int) -> None:
    assert estimate_battery_percentage(battery_raw) == expected


def test_battery_voltage_uses_sesame_voltage_divider() -> None:
    assert battery_voltage(3037) == 6.074


def test_battery_smoothing_dampens_single_adc_spike() -> None:
    assert smooth_battery_raw(None, 3000) == 3000
    assert smooth_battery_raw(3000, 2600) == 2900


def test_estimated_battery_sensor_exposes_percentage_and_voltage() -> None:
    runtime = MagicMock()
    runtime.device_id = "00112233-4455-6677-8899-aabbccddeeff"
    runtime.snapshot = SesameSnapshot(
        available=True,
        lock_state=LockState.LOCKED,
        battery_raw=3037,
        battery_smoothed_raw=2750,
    )

    entity = SesameEstimatedBatterySensor(runtime)

    assert entity.native_value == 50
    assert entity.native_unit_of_measurement == PERCENTAGE
    assert entity.device_class is SensorDeviceClass.BATTERY
    assert entity.state_class is SensorStateClass.MEASUREMENT
    assert entity.extra_state_attributes == {"battery_voltage": 6.074}

    voltage = SesameBatteryVoltageSensor(runtime)
    assert voltage.native_value == 6.074
    assert voltage.native_unit_of_measurement == UnitOfElectricPotential.VOLT

    raw = SesameBatteryRawSensor(runtime)
    assert raw.native_value == 3037
    assert raw.entity_registry_enabled_default is False


def test_bluetooth_signal_sensor_exposes_last_advertisement_rssi() -> None:
    runtime = MagicMock()
    runtime.device_id = "00112233-4455-6677-8899-aabbccddeeff"
    runtime.snapshot = SesameSnapshot(rssi=-80)

    entity = SesameBluetoothSignalStrengthSensor(runtime)

    assert entity.native_value == -80
    assert entity.native_unit_of_measurement == SIGNAL_STRENGTH_DECIBELS_MILLIWATT
    assert entity.device_class is SensorDeviceClass.SIGNAL_STRENGTH
    assert entity.state_class is SensorStateClass.MEASUREMENT
    assert entity.available is True

    runtime.snapshot = SesameSnapshot(rssi=None)
    assert entity.native_value is None
    assert entity.available is False


@pytest.mark.parametrize(
    ("rssi", "expected_icon"),
    [
        (None, "mdi:network-strength-off"),
        (-91, "mdi:network-strength-off"),
        (-90, "mdi:network-strength-1"),
        (-81, "mdi:network-strength-1"),
        (-80, "mdi:network-strength-2"),
        (-71, "mdi:network-strength-2"),
        (-70, "mdi:network-strength-3"),
        (-61, "mdi:network-strength-3"),
        (-60, "mdi:network-strength-4"),
        (-40, "mdi:network-strength-4"),
    ],
)
def test_bluetooth_signal_sensor_uses_mobile_signal_bars(
    rssi: int | None, expected_icon: str
) -> None:
    runtime = MagicMock()
    runtime.device_id = "00112233-4455-6677-8899-aabbccddeeff"
    runtime.snapshot = SesameSnapshot(rssi=rssi)

    entity = SesameBluetoothSignalStrengthSensor(runtime)

    assert entity.icon == expected_icon

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import PERCENTAGE

from custom_components.sesame_local.protocol.state import LockState
from custom_components.sesame_local.runtime import SesameSnapshot
from custom_components.sesame_local.sensor import (
    SesameEstimatedBatterySensor,
    battery_voltage,
    estimate_battery_percentage,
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


def test_estimated_battery_sensor_exposes_percentage_and_voltage() -> None:
    runtime = MagicMock()
    runtime.device_id = "00112233-4455-6677-8899-aabbccddeeff"
    runtime.snapshot = SesameSnapshot(
        available=True,
        lock_state=LockState.LOCKED,
        battery_raw=3037,
    )

    entity = SesameEstimatedBatterySensor(runtime)

    assert entity.native_value == 100
    assert entity.native_unit_of_measurement == PERCENTAGE
    assert entity.device_class is SensorDeviceClass.BATTERY
    assert entity.state_class is SensorStateClass.MEASUREMENT
    assert entity.extra_state_attributes == {"battery_voltage": 6.074}

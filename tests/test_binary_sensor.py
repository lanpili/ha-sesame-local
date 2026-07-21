from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from homeassistant.components.binary_sensor import BinarySensorDeviceClass

from custom_components.sesame_local.binary_sensor import SesameLowBatteryBinarySensor
from custom_components.sesame_local.protocol.state import LockState
from custom_components.sesame_local.runtime import SesameSnapshot

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


@pytest.mark.parametrize(
    ("critical", "smoothed_raw", "expected"),
    [(True, 3000, True), (False, 2550, True), (False, 2800, False)],
)
def test_low_battery_uses_device_critical_or_twenty_percent_threshold(
    critical: bool, smoothed_raw: float, expected: bool
) -> None:
    runtime = MagicMock()
    runtime.device_id = "00112233-4455-6677-8899-aabbccddeeff"
    runtime.snapshot = SesameSnapshot(
        available=True,
        lock_state=LockState.LOCKED,
        battery_raw=round(smoothed_raw),
        battery_smoothed_raw=smoothed_raw,
        critical=critical,
    )

    entity = SesameLowBatteryBinarySensor(runtime)

    assert entity.is_on is expected
    assert entity.device_class is BinarySensorDeviceClass.BATTERY

"""Local, explicitly estimated SESAME battery helpers."""

from __future__ import annotations


def battery_voltage(battery_raw: int | float) -> float:
    """Convert the SESAME ADC value to pack voltage in volts."""
    return round(battery_raw * 2 / 1000, 3)


def estimate_battery_percentage(battery_raw: int | float) -> int:
    """Estimate percentage linearly between 5.0 V empty and 6.0 V full."""
    percentage = round((battery_voltage(battery_raw) - 5.0) * 100)
    return max(0, min(100, percentage))


def smooth_battery_raw(previous: float | None, current: int, *, alpha: float = 0.25) -> float:
    """Apply a small EMA so one loaded-voltage sample does not cause a large jump."""
    if previous is None:
        return float(current)
    return previous * (1 - alpha) + current * alpha

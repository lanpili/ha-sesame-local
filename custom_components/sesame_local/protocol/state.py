"""Conservative SESAME 5 lock-state mapping."""

from __future__ import annotations

from enum import StrEnum

from .models import MechSettings, MechStatus


class LockState(StrEnum):
    LOCKED = "locked"
    UNLOCKED = "unlocked"
    LOCKING = "locking"
    UNLOCKING = "unlocking"
    JAMMED = "jammed"
    UNKNOWN = "unknown"


def _near(value: int, target: int, tolerance: int) -> bool:
    return abs(value - target) <= tolerance


def map_lock_state(status: MechStatus, settings: MechSettings | None, tolerance: int) -> LockState:
    """Map only states supported by official SS5 fields and validated settings."""
    if tolerance < 0:
        raise ValueError("Position tolerance cannot be negative")
    if status.critical:
        return LockState.JAMMED
    if not status.stopped and status.target is not None:
        if settings is None:
            return LockState.UNKNOWN
        if _near(status.target, settings.lock_position, tolerance):
            return LockState.LOCKING
        if _near(status.target, settings.unlock_position, tolerance):
            return LockState.UNLOCKING
        return LockState.UNKNOWN
    if status.in_lock_range:
        return LockState.LOCKED
    if settings is None:
        return LockState.UNKNOWN
    if status.stopped and _near(status.position, settings.unlock_position, tolerance):
        return LockState.UNLOCKED
    return LockState.UNKNOWN

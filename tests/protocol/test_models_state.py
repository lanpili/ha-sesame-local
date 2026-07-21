from __future__ import annotations

import struct

import pytest

from custom_components.sesame_local.protocol.models import MechSettings, MechStatus, ModelError
from custom_components.sesame_local.protocol.state import LockState, map_lock_state


def status(*, target: int = -32768, position: int = 0, flags: int = 0) -> MechStatus:
    return MechStatus.from_bytes(struct.pack("<HhhB", 5500, target, position, flags))


def test_mech_status_layout_and_sentinel() -> None:
    parsed = status(position=-123, flags=0x02 | 0x10 | 0x20)
    assert parsed.battery_raw == 5500
    assert parsed.target is None
    assert parsed.position == -123
    assert parsed.in_lock_range is True
    assert parsed.stopped is True
    assert parsed.battery_critical is True


def test_mech_settings_layout() -> None:
    parsed = MechSettings.from_bytes(struct.pack("<hhh", 100, -100, 15))
    assert (
        parsed.lock_position,
        parsed.unlock_position,
        parsed.auto_lock_seconds,
    ) == (100, -100, 15)


def test_strict_model_lengths() -> None:
    with pytest.raises(ModelError):
        MechStatus.from_bytes(b"\x00" * 6)
    with pytest.raises(ModelError):
        MechSettings.from_bytes(b"\x00" * 5)


def test_lock_state_is_conservative() -> None:
    settings = MechSettings(lock_position=100, unlock_position=-100, auto_lock_seconds=0)
    assert map_lock_state(status(position=100, flags=0x02 | 0x10), settings, 5) is LockState.LOCKED
    assert map_lock_state(status(position=-102, flags=0x10), settings, 5) is LockState.UNLOCKED
    assert map_lock_state(status(position=0, flags=0x10), settings, 5) is LockState.UNLOCKED
    # Real manual turn: motor endpoint is -170, but the thumb-turn stopped at 4.
    manual_settings = MechSettings(lock_position=100, unlock_position=-170, auto_lock_seconds=0)
    assert map_lock_state(status(position=4, flags=0x10), manual_settings, 5) is LockState.UNLOCKED


def test_moving_state_takes_priority_over_lock_range_flag() -> None:
    settings = MechSettings(lock_position=100, unlock_position=-100, auto_lock_seconds=0)
    moving = status(target=-100, position=100, flags=0x02)
    assert map_lock_state(moving, settings, 0) is LockState.UNLOCKING
    assert map_lock_state(status(target=100, position=0, flags=0), settings, 5) is LockState.LOCKING
    assert (
        map_lock_state(status(target=-100, position=0, flags=0), settings, 5) is LockState.UNLOCKING
    )
    assert map_lock_state(status(position=-100, flags=0x08 | 0x10), settings, 5) is LockState.JAMMED

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.sesame_local.lock import SesameLocalLock
from custom_components.sesame_local.protocol.state import LockState
from custom_components.sesame_local.runtime import SesameSnapshot, SesameUnavailable

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


def make_entity(state: LockState) -> tuple[SesameLocalLock, MagicMock]:
    runtime = MagicMock()
    runtime.device_id = "00112233-4455-6677-8899-aabbccddeeff"
    runtime.snapshot = SesameSnapshot(available=True, lock_state=state)
    runtime.async_lock = AsyncMock()
    runtime.async_unlock = AsyncMock()
    return SesameLocalLock(runtime), runtime


@pytest.mark.parametrize(
    ("state", "is_locked", "is_locking", "is_unlocking", "is_jammed"),
    [
        (LockState.LOCKED, True, False, False, False),
        (LockState.UNLOCKED, False, False, False, False),
        (LockState.UNKNOWN, None, False, False, False),
        (LockState.LOCKING, None, True, False, False),
        (LockState.UNLOCKING, None, False, True, False),
        (LockState.JAMMED, None, False, False, True),
    ],
)
def test_lock_state_mapping(
    state: LockState,
    is_locked: bool | None,
    is_locking: bool,
    is_unlocking: bool,
    is_jammed: bool,
) -> None:
    entity, _ = make_entity(state)
    assert entity.is_locked is is_locked
    assert entity.is_locking is is_locking
    assert entity.is_unlocking is is_unlocking
    assert entity.is_jammed is is_jammed


async def test_action_failure_is_exposed_to_home_assistant() -> None:
    entity, runtime = make_entity(LockState.UNKNOWN)
    runtime.async_unlock.side_effect = SesameUnavailable("not ready")
    with pytest.raises(HomeAssistantError, match="not ready"):
        await entity.async_unlock()


async def test_unexpected_action_failure_is_mapped_to_home_assistant_error() -> None:
    entity, runtime = make_entity(LockState.UNKNOWN)
    runtime.async_lock.side_effect = RuntimeError("gatt write failed")
    with pytest.raises(HomeAssistantError, match="gatt write failed"):
        await entity.async_lock()

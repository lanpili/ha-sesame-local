from __future__ import annotations

import struct
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sesame_local.const import DOMAIN
from custom_components.sesame_local.protocol.models import MechSettings, MechStatus
from custom_components.sesame_local.protocol.state import LockState
from custom_components.sesame_local.runtime import SesameRuntime

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


def make_status(*, position: int, flags: int) -> MechStatus:
    return MechStatus.from_bytes(struct.pack("<HhhB", 5500, -32768, position, flags))


async def test_runtime_sync_and_commands_update_snapshot(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            "device_id": "00112233-4455-6677-8899-aabbccddeeff",
            "address": "AA:BB:CC:DD:EE:FF",
            "secret": "00112233445566778899aabbccddeeff",
            "model": 5,
        },
    )
    settings = MechSettings(lock_position=100, unlock_position=-100, auto_lock_seconds=0)
    locked = make_status(position=100, flags=0x12)
    unlocked = make_status(position=-102, flags=0x10)

    with patch("custom_components.sesame_local.runtime.SesameConnectionManager") as cls:
        manager = cls.return_value
        manager.async_sync = AsyncMock(return_value=(locked, settings))
        manager.async_unlock = AsyncMock(return_value=(unlocked, settings))
        manager.async_lock = AsyncMock(return_value=(locked, settings))
        manager.async_close = AsyncMock()
        runtime = SesameRuntime(hass, entry)
        await runtime.async_start()
        assert runtime.snapshot.available is True
        assert runtime.snapshot.lock_state is LockState.LOCKED

        await runtime.async_unlock()
        assert runtime.snapshot.lock_state is LockState.UNLOCKED
        await runtime.async_lock()
        assert runtime.snapshot.lock_state is LockState.LOCKED
        await runtime.async_stop()
        manager.async_close.assert_awaited_once()


async def test_runtime_tracks_external_lock_state_and_ignores_unavailable(
    hass: HomeAssistant,
) -> None:
    source_entity = "lock.matter_source"
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            "device_id": "00112233-4455-6677-8899-aabbccddeeff",
            "address": "AA:BB:CC:DD:EE:FF",
            "secret": "00112233445566778899aabbccddeeff",
            "model": 5,
        },
        options={"state_entity_id": source_entity},
    )
    settings = MechSettings(lock_position=100, unlock_position=-100, auto_lock_seconds=0)
    local_locked = make_status(position=100, flags=0x12)
    hass.states.async_set(source_entity, "unlocked")

    with patch("custom_components.sesame_local.runtime.SesameConnectionManager") as cls:
        manager = cls.return_value
        manager.async_sync = AsyncMock(return_value=(local_locked, settings))
        manager.async_close = AsyncMock()
        runtime = SesameRuntime(hass, entry)
        await runtime.async_start()

        assert runtime.snapshot.lock_state is LockState.UNLOCKED

        hass.states.async_set(source_entity, "locked")
        await hass.async_block_till_done()
        assert runtime.snapshot.lock_state is LockState.LOCKED

        hass.states.async_set(source_entity, "unavailable")
        await hass.async_block_till_done()
        assert runtime.snapshot.lock_state is LockState.LOCKED

        await runtime.async_stop()
        hass.states.async_set(source_entity, "unlocked")
        await hass.async_block_till_done()
        assert runtime.snapshot.available is False

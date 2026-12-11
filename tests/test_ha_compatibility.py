from __future__ import annotations

import struct
import uuid
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant import loader
from homeassistant.components.lock import DATA_COMPONENT as LOCK_COMPONENT
from homeassistant.config_entries import SOURCE_USER, ConfigEntries, ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry, entity_registry
from homeassistant.setup import async_setup_component

from custom_components.sesame_local.config_flow import SesameLocalConfigFlow
from custom_components.sesame_local.connection import SesameConnectionError
from custom_components.sesame_local.const import (
    CONF_CONNECTION_MODE,
    CONNECTION_MODE_EVENT,
    DOMAIN,
    SESAME_MANUFACTURER_ID,
    SESAME_SERVICE_UUID,
)
from custom_components.sesame_local.lock import SesameLocalLock
from custom_components.sesame_local.protocol.models import MechSettings, MechStatus
from custom_components.sesame_local.runtime import SesameRuntime


def make_status(*, position: int, flags: int) -> MechStatus:
    return MechStatus.from_bytes(struct.pack("<HhhB", 5500, -32768, position, flags))


def make_service_info(*, has_history: bool, address: str = "11:22:33:44:55:66") -> SimpleNamespace:
    device_id = uuid.UUID("00112233-4455-6677-8899-aabbccddeeff")
    flags = 0x01 | (0x02 if has_history else 0)
    return SimpleNamespace(
        address=address,
        manufacturer_data={SESAME_MANUFACTURER_ID: bytes([5, 0, flags]) + device_id.bytes},
        service_uuids=[SESAME_SERVICE_UUID],
        rssi=-42,
    )


async def test_event_mode_recovers_lock_service_after_offline_refresh(tmp_path: Path) -> None:
    hass = HomeAssistant(str(tmp_path))
    loader.async_setup(hass)
    device_registry.async_setup(hass)
    hass.config_entries = ConfigEntries(hass, {})
    await hass.config_entries.async_initialize()
    try:
        await device_registry.async_load(hass, load_empty=True)
        await entity_registry.async_load(hass, load_empty=True)
        await check_event_mode_recovery(hass)
    finally:
        await hass.async_stop(force=True)


async def check_event_mode_recovery(hass: HomeAssistant) -> None:
    entry = ConfigEntry(
        title="SESAME 5 Local",
        source=SOURCE_USER,
        version=1,
        minor_version=1,
        unique_id="00112233-4455-6677-8899-aabbccddeeff",
        discovery_keys=MappingProxyType({}),
        subentries_data=None,
        domain=DOMAIN,
        data={
            "device_id": "00112233-4455-6677-8899-aabbccddeeff",
            "address": "AA:BB:CC:DD:EE:FF",
            "secret": "00112233445566778899aabbccddeeff",
        },
        options={CONF_CONNECTION_MODE: CONNECTION_MODE_EVENT},
    )
    flow = SesameLocalConfigFlow()
    form = await flow.async_step_user()
    assert form["step_id"] == "user"
    settings = MechSettings(lock_position=100, unlock_position=-100, auto_lock_seconds=0)
    locked = make_status(position=100, flags=0x12)
    unlocked = make_status(position=-100, flags=0x10)

    assert await async_setup_component(hass, "lock", {})
    with (
        patch("custom_components.sesame_local.runtime.SesameConnectionManager") as cls,
        patch("custom_components.sesame_local.runtime.async_track_time_interval"),
        patch(
            "custom_components.sesame_local.runtime.bluetooth.async_register_callback"
        ) as register,
        patch(
            "custom_components.sesame_local.runtime.bluetooth.async_discovered_service_info",
            return_value=[],
        ),
    ):
        manager = cls.return_value
        manager.async_sync = AsyncMock(
            side_effect=[(locked, settings), SesameConnectionError("offline"), (locked, settings)]
        )
        manager.async_unlock = AsyncMock(return_value=(unlocked, settings))
        manager.async_lock = AsyncMock(return_value=(locked, settings))
        manager.async_close = AsyncMock()
        runtime = SesameRuntime(hass, entry)
        await runtime.async_start()
        try:
            entity = SesameLocalLock(runtime)
            # The standalone lock platform has no config entry for device registration.
            entity._attr_device_info = None
            await hass.data[LOCK_COMPONENT].async_add_entities([entity])
            assert entity.entity_id is not None
            notify = MagicMock()
            runtime.add_listener(notify)
            advertisement = register.call_args.args[1]
            advertisement(make_service_info(has_history=True), MagicMock())
            await hass.async_block_till_done()
            assert hass.states.get(entity.entity_id).state == STATE_UNAVAILABLE
            target = {"entity_id": entity.entity_id}
            await hass.services.async_call("lock", "unlock", target, blocking=True)
            manager.async_unlock.assert_not_awaited()

            notify.reset_mock()
            advertisement(make_service_info(has_history=False), MagicMock())
            await hass.async_block_till_done()
            assert manager.async_sync.await_count == 2
            notify.assert_not_called()

            runtime._refresh_retry_at = hass.loop.time()
            advertisement(make_service_info(has_history=False), MagicMock())
            advertisement(make_service_info(has_history=False), MagicMock())
            await hass.async_block_till_done()
            assert manager.async_sync.await_count == 3
            assert hass.states.get(entity.entity_id).state == "locked"
            await hass.services.async_call("lock", "unlock", target, blocking=True)
            manager.async_unlock.assert_awaited_once()
            assert hass.states.get(entity.entity_id).state == "unlocked"
            await hass.services.async_call("lock", "lock", target, blocking=True)
            manager.async_lock.assert_awaited_once()
            assert hass.states.get(entity.entity_id).state == "locked"
        finally:
            await runtime.async_stop()

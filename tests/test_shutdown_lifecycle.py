"""Regression tests for SESAME Local Home Assistant lifecycle ownership."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import patch

from custom_components import sesame_local
from custom_components.sesame_local.runtime import SesameRuntime


class _FakeRuntime:
    def __init__(self, hass: object, entry: object) -> None:
        self.start_count = 0
        self.stop_count = 0

    async def async_start(self) -> None:
        self.start_count += 1

    async def async_stop(self) -> None:
        self.stop_count += 1


class _FakeConfigEntries:
    def __init__(self) -> None:
        self.forwarded = False

    async def async_forward_entry_setups(self, entry: object, platforms: object) -> None:
        self.forwarded = True

    async def async_unload_platforms(self, entry: object, platforms: object) -> bool:
        return True


class _FakeHass:
    def __init__(self) -> None:
        self.config_entries = _FakeConfigEntries()
        self.shutdown_jobs: list[object] = []

    def async_add_shutdown_job(self, job: object, *args: object):
        self.shutdown_jobs.append(job)

        def remove() -> None:
            self.shutdown_jobs.remove(job)

        return remove


class _FakeEntry:
    def __init__(self) -> None:
        self.runtime_data: _FakeRuntime | None = None
        self.unload_callbacks: list[object] = []

    def async_on_unload(self, callback: object) -> None:
        self.unload_callbacks.append(callback)


class _BlockingManager:
    def __init__(self) -> None:
        self.close_count = 0

    async def async_close(self) -> None:
        import asyncio

        self.close_count += 1
        await asyncio.sleep(0.01)


class ShutdownLifecycleTest(unittest.IsolatedAsyncioTestCase):
    async def test_setup_registers_shutdown_job_that_stops_runtime(self) -> None:
        hass = _FakeHass()
        entry = _FakeEntry()

        with patch("custom_components.sesame_local.runtime.SesameRuntime", _FakeRuntime):
            self.assertTrue(await sesame_local.async_setup_entry(hass, entry))

        self.assertEqual(len(hass.shutdown_jobs), 1)
        job = hass.shutdown_jobs[0]
        await job.target()

        self.assertIsNotNone(entry.runtime_data)
        self.assertEqual(entry.runtime_data.stop_count, 1)

    async def test_unload_removes_shutdown_job_and_stops_runtime(self) -> None:
        hass = _FakeHass()
        entry = _FakeEntry()

        with patch("custom_components.sesame_local.runtime.SesameRuntime", _FakeRuntime):
            self.assertTrue(await sesame_local.async_setup_entry(hass, entry))

        self.assertEqual(len(entry.unload_callbacks), 1)
        self.assertTrue(await sesame_local.async_unload_entry(hass, entry))
        for callback in entry.unload_callbacks:
            callback()

        self.assertEqual(hass.shutdown_jobs, [])
        self.assertIsNotNone(entry.runtime_data)
        self.assertEqual(entry.runtime_data.stop_count, 1)

    async def test_concurrent_stop_closes_manager_once(self) -> None:
        entry = SimpleNamespace(
            data={
                "device_id": "00000000-0000-0000-0000-000000000001",
                "address": "AA:BB:CC:DD:EE:FF",
                "secret": "00" * 16,
            },
            options={},
        )
        runtime = SesameRuntime(SimpleNamespace(), entry)
        manager = _BlockingManager()
        runtime._manager = cast(Any, manager)
        runtime._stopped = False

        import asyncio

        await asyncio.gather(runtime.async_stop(), runtime.async_stop())

        self.assertEqual(manager.close_count, 1)


if __name__ == "__main__":
    unittest.main()

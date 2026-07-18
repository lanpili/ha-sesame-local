from __future__ import annotations

from unittest.mock import AsyncMock

from custom_components.sesame_local.connection import GattFrameTransport
from custom_components.sesame_local.const import SESAME_WRITE_UUID


async def test_gatt_transport_writes_without_response() -> None:
    client = AsyncMock()
    transport = GattFrameTransport(client)
    await transport.write(b"\x05payload")
    client.write_gatt_char.assert_awaited_once_with(
        SESAME_WRITE_UUID,
        b"\x05payload",
        response=False,
    )

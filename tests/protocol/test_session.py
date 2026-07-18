from __future__ import annotations

import asyncio

import pytest

from custom_components.sesame_local.protocol.crypto import SesameCipher, derive_session_key
from custom_components.sesame_local.protocol.framing import MessageType, segment_message
from custom_components.sesame_local.protocol.models import MechStatus
from custom_components.sesame_local.protocol.session import SesameSession, SessionState

SECRET = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
TOKEN = bytes.fromhex("a1a2a3a4")


class FakeTransport:
    def __init__(self) -> None:
        self.frames: list[bytes] = []
        self.written = asyncio.Event()

    async def write(self, frame: bytes) -> None:
        self.frames.append(frame)
        self.written.set()


async def authenticated_session() -> tuple[SesameSession, FakeTransport, SesameCipher]:
    transport = FakeTransport()
    session = SesameSession(SECRET, transport, generation=3)
    initial = bytes([8, 14]) + TOKEN
    session.feed_frame(segment_message(initial, MessageType.PLAIN)[0])

    task = asyncio.create_task(session.authenticate(timeout=0.2))
    await transport.written.wait()
    assert transport.frames == [bytes.fromhex("03020b90fbfb")]

    device_cipher = SesameCipher(derive_session_key(SECRET, TOKEN), TOKEN)
    login_response = device_cipher.encrypt(bytes([7, 2, 0, 0, 0, 0, 0]))
    session.feed_frame(segment_message(login_response, MessageType.CIPHER)[0])
    await task
    assert session.state is SessionState.READY
    return session, transport, device_cipher


@pytest.mark.asyncio
async def test_authenticate_and_publish_mech_status() -> None:
    session, _, device_cipher = await authenticated_session()
    updates: list[MechStatus] = []
    remove = session.add_status_listener(updates.append)
    payload = bytes.fromhex("7c1500809aff12")
    publish = device_cipher.encrypt(bytes([8, 81]) + payload)
    session.feed_frame(segment_message(publish, MessageType.CIPHER)[0])
    assert isinstance(session.mech_status, MechStatus)
    assert session.mech_status.position == -102
    assert session.mech_status.in_lock_range is True
    assert updates == [session.mech_status]
    remove()


@pytest.mark.asyncio
async def test_lock_is_encrypted_and_waits_for_matching_response() -> None:
    session, transport, device_cipher = await authenticated_session()
    transport.frames.clear()
    transport.written.clear()

    task = asyncio.create_task(session.lock(timeout=0.2))
    await transport.written.wait()
    assert transport.frames[0][0] == 0x05

    response = device_cipher.encrypt(bytes([7, 82, 0]))
    session.feed_frame(segment_message(response, MessageType.CIPHER)[0])
    await task


@pytest.mark.asyncio
async def test_timeout_invalidates_session() -> None:
    session, transport, _ = await authenticated_session()
    transport.frames.clear()
    with pytest.raises(TimeoutError):
        await session.unlock(timeout=0.01)
    assert session.state is SessionState.INVALID

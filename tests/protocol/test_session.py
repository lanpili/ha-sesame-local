from __future__ import annotations

import asyncio

import pytest

from custom_components.sesame_local.protocol.crypto import SesameCipher, derive_session_key
from custom_components.sesame_local.protocol.framing import (
    FrameError,
    MessageType,
    Reassembler,
    segment_message,
)
from custom_components.sesame_local.protocol.models import MechSettings, MechStatus
from custom_components.sesame_local.protocol.packets import PacketError
from custom_components.sesame_local.protocol.session import SesameSession, SessionState
from custom_components.sesame_local.protocol.transaction import SessionInvalidError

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


@pytest.mark.parametrize(("operation", "item_code"), [("lock", 82), ("unlock", 83)])
@pytest.mark.asyncio
async def test_lock_actions_include_home_assistant_history_tag(
    operation: str, item_code: int
) -> None:
    session, transport, device_cipher = await authenticated_session()
    transport.frames.clear()
    transport.written.clear()

    task = asyncio.create_task(getattr(session, operation)(timeout=0.2))
    await transport.written.wait()
    reassembler = Reassembler()
    command = None
    for frame in transport.frames:
        command = reassembler.feed(frame) or command
    assert command is not None
    assert command.message_type is MessageType.CIPHER
    assert device_cipher.decrypt(command.payload) == bytes([item_code]) + b"\x00\x0eHome Assistant"

    response = device_cipher.encrypt(bytes([7, item_code, 0]))
    session.feed_frame(segment_message(response, MessageType.CIPHER)[0])
    await task


@pytest.mark.asyncio
async def test_timeout_invalidates_session() -> None:
    session, transport, _ = await authenticated_session()
    transport.frames.clear()
    with pytest.raises(TimeoutError):
        await session.unlock(timeout=0.01)
    assert session.state is SessionState.INVALID


@pytest.mark.asyncio
async def test_plain_login_response_is_rejected_and_clears_waiter() -> None:
    transport = FakeTransport()
    session = SesameSession(SECRET, transport, generation=3)
    session.feed_frame(segment_message(bytes([8, 14]) + TOKEN, MessageType.PLAIN)[0])
    task = asyncio.create_task(session.authenticate(timeout=0.2))
    await transport.written.wait()

    with pytest.raises(SessionInvalidError, match="encrypted"):
        session.feed_frame(segment_message(bytes([7, 2, 0]) + bytes(4), MessageType.PLAIN)[0])
    with pytest.raises(SessionInvalidError):
        await task
    assert session.state is SessionState.INVALID
    assert session.pending_count == 0


@pytest.mark.asyncio
async def test_short_encrypted_login_payload_is_rejected() -> None:
    transport = FakeTransport()
    session = SesameSession(SECRET, transport, generation=3)
    session.feed_frame(segment_message(bytes([8, 14]) + TOKEN, MessageType.PLAIN)[0])
    task = asyncio.create_task(session.authenticate(timeout=0.2))
    await transport.written.wait()
    device_cipher = SesameCipher(derive_session_key(SECRET, TOKEN), TOKEN)

    response = device_cipher.encrypt(bytes([7, 2, 0, 0, 0, 0]))
    session.feed_frame(segment_message(response, MessageType.CIPHER)[0])
    with pytest.raises(SessionInvalidError, match="at least four"):
        await task
    assert session.state is SessionState.INVALID


@pytest.mark.parametrize(
    "message",
    [
        bytes([8, 81]) + bytes(7),
        bytes([8, 14]) + TOKEN,
    ],
)
def test_wait_initial_rejects_plain_non_initial_or_cipher_initial(message: bytes) -> None:
    session = SesameSession(SECRET, FakeTransport(), generation=3)
    message_type = MessageType.CIPHER if message[1] == 14 else MessageType.PLAIN
    with pytest.raises(SessionInvalidError):
        session.feed_frame(segment_message(message, message_type)[0])
    assert session.state is SessionState.INVALID


@pytest.mark.asyncio
async def test_ready_rejects_plain_business_packet() -> None:
    session, _, _ = await authenticated_session()
    with pytest.raises(SessionInvalidError, match="encrypted"):
        session.feed_frame(
            segment_message(bytes([8, 81]) + bytes.fromhex("7c1500809aff12"), MessageType.PLAIN)[0]
        )
    assert session.state is SessionState.INVALID


@pytest.mark.parametrize("failure", ["frame", "packet", "crypto"])
@pytest.mark.asyncio
async def test_protocol_errors_invalidate_and_clear_waiter(failure: str) -> None:
    session, transport, device_cipher = await authenticated_session()
    transport.written.clear()
    task = asyncio.create_task(session.lock(timeout=0.2))
    await transport.written.wait()
    if failure == "frame":
        malformed = b"\x00orphan"
        error = FrameError
    elif failure == "packet":
        malformed = segment_message(device_cipher.encrypt(b"\xff"), MessageType.CIPHER)[0]
        error = PacketError
    else:
        malformed = segment_message(b"\xff", MessageType.CIPHER)[0]
        from custom_components.sesame_local.protocol.crypto import CryptoError

        error = CryptoError
    with pytest.raises(error):
        session.feed_frame(malformed)
    with pytest.raises(SessionInvalidError):
        await task
    assert session.pending_count == 0
    assert session.state is SessionState.INVALID


@pytest.mark.asyncio
async def test_write_failure_invalidates_session_and_clears_waiter() -> None:
    session, transport, _ = await authenticated_session()
    transport.write = AsyncFailingWrite()  # type: ignore[method-assign]
    with pytest.raises(OSError, match="write failed"):
        await session.lock(timeout=0.2)
    assert session.pending_count == 0
    assert session.state is SessionState.INVALID


class AsyncFailingWrite:
    async def __call__(self, _frame: bytes) -> None:
        raise OSError("write failed")


@pytest.mark.asyncio
async def test_timeout_covers_send_and_response() -> None:
    session, transport, _ = await authenticated_session()
    blocker = asyncio.Event()

    async def blocked_write(_frame: bytes) -> None:
        await blocker.wait()

    transport.write = blocked_write  # type: ignore[method-assign]
    with pytest.raises(TimeoutError):
        await session.lock(timeout=0.01)
    assert session.pending_count == 0
    assert session.state is SessionState.INVALID


@pytest.mark.asyncio
async def test_wait_for_initial_state_observes_both_encrypted_publishes() -> None:
    session, _, device_cipher = await authenticated_session()
    settings = bytes.fromhex("64009cff0000")
    status = bytes.fromhex("7c150080640012")
    session.feed_frame(
        segment_message(device_cipher.encrypt(bytes([8, 80]) + settings), MessageType.CIPHER)[0]
    )
    task = asyncio.create_task(session.wait_for_initial_state(timeout=0.2))
    await asyncio.sleep(0)
    assert not task.done()
    session.feed_frame(
        segment_message(device_cipher.encrypt(bytes([8, 81]) + status), MessageType.CIPHER)[0]
    )
    mech_status, mech_settings = await task
    assert isinstance(mech_status, MechStatus)
    assert isinstance(mech_settings, MechSettings)

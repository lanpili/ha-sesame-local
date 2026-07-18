"""Connection-scoped SesameOS 3 authenticated session.

The transport is injected and knows only how to write individual ATT values. BLE
connection ownership remains in the Home Assistant runtime layer.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from enum import StrEnum
from typing import Protocol

from .crypto import CryptoError, SesameCipher, derive_session_key
from .framing import MessageType, Reassembler, segment_message
from .models import MechSettings, MechStatus, ModelError
from .packets import Publish, Response, parse_notification
from .transaction import SessionInvalidError, TransactionRouter

ITEM_LOGIN = 2
ITEM_INITIAL = 14
ITEM_MECH_SETTINGS = 80
ITEM_MECH_STATUS = 81
ITEM_LOCK = 82
ITEM_UNLOCK = 83
DEFAULT_HISTORY_TAG = b"\x00\x0e"


class FrameTransport(Protocol):
    async def write(self, frame: bytes) -> None:
        """Write one complete ATT value without response."""


class SessionState(StrEnum):
    WAIT_INITIAL = "wait_initial"
    AUTHENTICATING = "authenticating"
    READY = "ready"
    INVALID = "invalid"
    CLOSED = "closed"


class SesameSession:
    """One token/key/counter pair bound to one physical GATT connection."""

    def __init__(self, device_secret: bytes, transport: FrameTransport, *, generation: int) -> None:
        if len(device_secret) != 16:
            raise ValueError("Device secret must be 16 bytes")
        self._device_secret = device_secret
        self._transport = transport
        self._reassembler = Reassembler()
        self._router = TransactionRouter(generation=generation)
        self._generation = generation
        self._cipher: SesameCipher | None = None
        self._initial_token: bytes | None = None
        self._initial_event = asyncio.Event()
        self.state = SessionState.WAIT_INITIAL
        self.mech_status: MechStatus | None = None
        self.mech_settings: MechSettings | None = None
        self._status_listeners: set[Callable[[MechStatus], None]] = set()

    def add_status_listener(self, listener: Callable[[MechStatus], None]) -> Callable[[], None]:
        self._status_listeners.add(listener)

        def remove() -> None:
            self._status_listeners.discard(listener)

        return remove

    async def _send_message(self, payload: bytes, message_type: MessageType) -> None:
        for frame in segment_message(payload, message_type):
            await self._transport.write(frame)

    async def authenticate(self, *, timeout: float) -> None:
        """Wait for initial, derive a new cipher, and complete plain login."""
        if self.state is not SessionState.WAIT_INITIAL:
            raise SessionInvalidError(f"Cannot authenticate in state {self.state}")
        try:
            await asyncio.wait_for(self._initial_event.wait(), timeout)
        except TimeoutError:
            self.invalidate()
            raise
        token = self._initial_token
        if token is None or len(token) != 4:
            self.invalidate()
            raise SessionInvalidError("Initial token is missing or malformed")

        session_key = derive_session_key(self._device_secret, token)
        self._cipher = SesameCipher(session_key, token)
        self.state = SessionState.AUTHENTICATING

        async def send_login() -> None:
            await self._send_message(bytes([ITEM_LOGIN]) + session_key[:4], MessageType.PLAIN)

        try:
            await self._router.execute(ITEM_LOGIN, send_login, timeout=timeout)
        except BaseException:
            self.invalidate()
            raise
        self.state = SessionState.READY

    async def execute(self, item_code: int, payload: bytes = b"", *, timeout: float) -> bytes:
        """Execute one fully serialized encrypted command."""
        if self.state is not SessionState.READY or self._cipher is None:
            raise SessionInvalidError("Session is not authenticated")

        async def send() -> None:
            assert self._cipher is not None
            encrypted = self._cipher.encrypt(bytes([item_code]) + payload)
            await self._send_message(encrypted, MessageType.CIPHER)

        try:
            return await self._router.execute(item_code, send, timeout=timeout)
        except TimeoutError:
            self.invalidate()
            raise
        except CryptoError:
            self.invalidate()
            raise

    async def lock(self, *, timeout: float, history_tag: bytes = DEFAULT_HISTORY_TAG) -> None:
        await self.execute(ITEM_LOCK, history_tag[:20], timeout=timeout)

    async def unlock(self, *, timeout: float, history_tag: bytes = DEFAULT_HISTORY_TAG) -> None:
        await self.execute(ITEM_UNLOCK, history_tag[:20], timeout=timeout)

    def feed_frame(self, frame: bytes) -> None:
        """Synchronously parse one notification frame and route its complete message."""
        complete = self._reassembler.feed(frame)
        if complete is None:
            return
        try:
            if complete.message_type is MessageType.CIPHER:
                if self._cipher is None:
                    raise SessionInvalidError("Encrypted notification arrived before login")
                body = self._cipher.decrypt(complete.payload)
            else:
                body = complete.payload
            notification = parse_notification(body)
            if isinstance(notification, Response):
                self._router.handle_response(self._generation, notification)
                return
            self._handle_publish(notification)
        except CryptoError, ModelError, SessionInvalidError:
            self.invalidate()
            raise

    def _handle_publish(self, publish: Publish) -> None:
        if publish.item_code == ITEM_INITIAL:
            if len(publish.payload) != 4 or self._initial_token is not None:
                self.invalidate()
                raise SessionInvalidError("Initial token is malformed or duplicated")
            self._initial_token = publish.payload
            self._initial_event.set()
        elif publish.item_code == ITEM_MECH_STATUS:
            self.mech_status = MechStatus.from_bytes(publish.payload)
            for listener in tuple(self._status_listeners):
                listener(self.mech_status)
        elif publish.item_code == ITEM_MECH_SETTINGS:
            self.mech_settings = MechSettings.from_bytes(publish.payload)

    def invalidate(self) -> None:
        self.state = SessionState.INVALID
        self._router.invalidate(SessionInvalidError("Session is invalid"))
        self._reassembler.reset()
        if self._cipher is not None:
            self._cipher.valid = False

    def close(self) -> None:
        self.invalidate()
        self._status_listeners.clear()
        self.state = SessionState.CLOSED

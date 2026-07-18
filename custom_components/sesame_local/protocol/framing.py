"""20-byte ATT framing for SesameOS 3 messages."""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum


class FrameError(ValueError):
    """Raised for malformed, orphaned, or oversized BLE fragments."""


class MessageType(IntEnum):
    """Final assembled message type encoded in header bits 1..7."""

    PLAIN = 1
    CIPHER = 2


@dataclass(frozen=True, slots=True)
class CompleteMessage:
    message_type: MessageType
    payload: bytes


def segment_message(payload: bytes, message_type: MessageType) -> list[bytes]:
    """Split one protocol message into ATT values with at most 19 payload bytes."""
    chunks = [payload[index : index + 19] for index in range(0, len(payload), 19)] or [b""]
    frames: list[bytes] = []
    for index, chunk in enumerate(chunks):
        first = index == 0
        final = index == len(chunks) - 1
        header = (1 if first else 0) | ((int(message_type) << 1) if final else 0)
        frames.append(bytes([header]) + chunk)
    return frames


class Reassembler:
    """Strict, bounded message reassembler."""

    __slots__ = ("_buffer", "_max_size", "_started")

    def __init__(self, *, max_size: int = 512) -> None:
        self._buffer = bytearray()
        self._started = False
        self._max_size = max_size

    def reset(self) -> None:
        self._buffer.clear()
        self._started = False

    def feed(self, frame: bytes) -> CompleteMessage | None:
        if not frame:
            raise FrameError("Empty fragment")
        header = frame[0]
        start = bool(header & 0x01)
        final_type_value = header >> 1

        if start:
            self.reset()
            self._started = True
        elif not self._started:
            raise FrameError("Continuation fragment arrived without a start")

        self._buffer.extend(frame[1:])
        if len(self._buffer) > self._max_size:
            self.reset()
            raise FrameError("Reassembled message exceeds configured limit")

        if final_type_value == 0:
            return None
        try:
            message_type = MessageType(final_type_value)
        except ValueError as err:
            self.reset()
            raise FrameError(f"Unknown final message type: {final_type_value}") from err

        result = CompleteMessage(message_type, bytes(self._buffer))
        self.reset()
        return result

"""SesameOS 3 notification envelopes and result codes."""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum


class PacketError(ValueError):
    """Raised when a decrypted protocol packet is malformed."""


class ResultCode(IntEnum):
    SUCCESS = 0
    INVALID_FORMAT = 1
    NOT_SUPPORTED = 2
    STORAGE_FAILURE = 3
    INVALID_SIGNATURE = 4
    NOT_FOUND = 5
    UNKNOWN = 6
    BUSY = 7
    INVALID_PARAMETER = 8


@dataclass(frozen=True, slots=True)
class Response:
    item_code: int
    result: ResultCode
    payload: bytes


@dataclass(frozen=True, slots=True)
class Publish:
    item_code: int
    payload: bytes


Notification = Response | Publish


def parse_notification(data: bytes) -> Notification:
    """Parse a decrypted response (0x07) or publish (0x08) envelope."""
    if not data:
        raise PacketError("Notification is empty")
    opcode = data[0]
    if opcode == 7:
        if len(data) < 3:
            raise PacketError("Response is shorter than three bytes")
        try:
            result = ResultCode(data[2])
        except ValueError as err:
            raise PacketError(f"Unknown result code: {data[2]}") from err
        return Response(data[1], result, data[3:])
    if opcode == 8:
        if len(data) < 2:
            raise PacketError("Publish is shorter than two bytes")
        return Publish(data[1], data[2:])
    raise PacketError(f"Unknown notification opcode: {opcode}")

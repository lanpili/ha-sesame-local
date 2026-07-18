"""Strict SESAME 5 mechanical models."""

from __future__ import annotations

import struct
from dataclasses import dataclass


class ModelError(ValueError):
    """Raised when a protocol model has an invalid exact length."""


@dataclass(frozen=True, slots=True)
class MechStatus:
    battery_raw: int
    target: int | None
    position: int
    in_lock_range: bool
    critical: bool
    stopped: bool
    battery_critical: bool
    raw: bytes

    @classmethod
    def from_bytes(cls, data: bytes) -> MechStatus:
        if len(data) != 7:
            raise ModelError("SESAME 5 MechStatus must be exactly 7 bytes")
        battery_raw, raw_target, position, flags = struct.unpack("<HhhB", data)
        return cls(
            battery_raw=battery_raw,
            target=None if raw_target == -32768 else raw_target,
            position=position,
            in_lock_range=bool(flags & 0x02),
            critical=bool(flags & 0x08),
            stopped=bool(flags & 0x10),
            battery_critical=bool(flags & 0x20),
            raw=data,
        )


@dataclass(frozen=True, slots=True)
class MechSettings:
    lock_position: int
    unlock_position: int
    auto_lock_seconds: int

    @classmethod
    def from_bytes(cls, data: bytes) -> MechSettings:
        if len(data) != 6:
            raise ModelError("SESAME 5 MechSettings must be exactly 6 bytes")
        return cls(*struct.unpack("<hhh", data))

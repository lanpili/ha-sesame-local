"""SESAME manufacturer-data parsing."""

from __future__ import annotations

import uuid
from dataclasses import dataclass


class AdvertisementError(ValueError):
    """Raised when manufacturer data is malformed or unsupported."""


@dataclass(frozen=True, slots=True)
class SesameAdvertisement:
    """Stable identity and flags extracted from an advertisement."""

    model: int
    registered: bool
    has_history: bool
    device_id: uuid.UUID


def parse_manufacturer_data(
    data: bytes, *, supported_models: frozenset[int] = frozenset({5})
) -> SesameAdvertisement:
    """Parse SESAME 5 manufacturer data as documented by the official SDK."""
    if len(data) < 19:
        raise AdvertisementError("Manufacturer data is shorter than 19 bytes")
    model = data[0]
    if model not in supported_models:
        raise AdvertisementError(f"Unsupported product model: {model}")
    flags = data[2]
    raw_uuid = data[3:19]
    if not any(raw_uuid):
        raise AdvertisementError("Advertisement contains a zero UUID")
    return SesameAdvertisement(
        model=model,
        registered=bool(flags & 0x01),
        has_history=bool(flags & 0x02),
        device_id=uuid.UUID(bytes=raw_uuid),
    )

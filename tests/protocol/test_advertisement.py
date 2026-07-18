from __future__ import annotations

import uuid

import pytest

from custom_components.sesame_local.protocol.advertisement import (
    AdvertisementError,
    parse_manufacturer_data,
)


def test_parse_registered_sesame5_advertisement() -> None:
    device_id = uuid.UUID("00112233-4455-6677-8899-aabbccddeeff")
    payload = bytes([5, 0, 0b00000011]) + device_id.bytes
    adv = parse_manufacturer_data(payload)
    assert adv.model == 5
    assert adv.registered is True
    assert adv.has_history is True
    assert adv.device_id == device_id


def test_rejects_short_or_unsupported_advertisement() -> None:
    with pytest.raises(AdvertisementError):
        parse_manufacturer_data(b"\x05")
    with pytest.raises(AdvertisementError):
        parse_manufacturer_data(bytes([7, 0, 1]) + bytes(16))

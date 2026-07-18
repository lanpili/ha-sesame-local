from __future__ import annotations

import base64
import uuid

import pytest

from custom_components.sesame_local.protocol.qr import KeyFormatError, parse_share_uri


def make_uri(
    *, model: int = 5, secret: bytes | None = None, device_id: uuid.UUID | None = None
) -> str:
    secret = secret or bytes(range(16))
    device_id = device_id or uuid.UUID("00112233-4455-6677-8899-aabbccddeeff")
    raw = bytes([model]) + secret + b"\x11\x22\x33\x44" + b"\x01\x00" + device_id.bytes
    return "ssm://UI?t=sk&sk=" + base64.b64encode(raw).decode()


def test_parse_sesame5_share_uri() -> None:
    parsed = parse_share_uri(make_uri())
    assert parsed.model == 5
    assert parsed.secret == bytes(range(16))
    assert parsed.device_id == uuid.UUID("00112233-4455-6677-8899-aabbccddeeff")
    assert parsed.key_index == 1


def test_base64_plus_is_not_converted_to_space() -> None:
    secret = b"\xfb" * 16
    uri = make_uri(secret=secret)
    assert "+" in uri
    assert parse_share_uri(uri).secret == secret


@pytest.mark.parametrize(
    "uri",
    [
        "https://example.com?t=sk&sk=AAAA",
        "ssm://UI?t=wrong&sk=AAAA",
        "ssm://UI?t=sk&sk=not-base64!",
        "ssm://UI?t=sk&sk=AAAA",
    ],
)
def test_invalid_qr_is_rejected(uri: str) -> None:
    with pytest.raises(KeyFormatError):
        parse_share_uri(uri)

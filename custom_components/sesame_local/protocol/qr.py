"""Share QR parsing for registered SesameOS 3 devices."""

from __future__ import annotations

import base64
import binascii
import urllib.parse
import uuid
from dataclasses import dataclass


class KeyFormatError(ValueError):
    """Raised when a share key URI is malformed or unsupported."""


@dataclass(frozen=True, slots=True)
class SesameKey:
    """Validated local owner/share-key material."""

    model: int
    secret: bytes
    public_key_hint: bytes
    key_index: int
    device_id: uuid.UUID


def _raw_query_values(query: str) -> dict[str, str]:
    """Parse query values without converting '+' to a space."""
    values: dict[str, str] = {}
    for pair in query.split("&"):
        if not pair:
            continue
        key, separator, value = pair.partition("=")
        if not separator:
            continue
        values[urllib.parse.unquote(key)] = urllib.parse.unquote(value)
    return values


def parse_share_uri(uri: str) -> SesameKey:
    """Parse a SESAME `ssm://UI?t=sk&sk=...` share URI."""
    parsed = urllib.parse.urlsplit(uri)
    if parsed.scheme.lower() != "ssm":
        raise KeyFormatError("Share URI must use the ssm scheme")

    values = _raw_query_values(parsed.query)
    if values.get("t") != "sk" or "sk" not in values:
        raise KeyFormatError("Share URI does not contain a Sesame key")

    try:
        raw = base64.b64decode(values["sk"], validate=True)
    except (binascii.Error, ValueError) as err:
        raise KeyFormatError("Share key is not valid Base64") from err

    if len(raw) < 39:
        raise KeyFormatError("SesameOS 3 key data must be at least 39 bytes")

    model = raw[0]
    secret = raw[1:17]
    public_key_hint = raw[17:21]
    key_index = int.from_bytes(raw[21:23], "little")
    raw_uuid = raw[23:39]
    if not any(raw_uuid):
        raise KeyFormatError("Device UUID cannot be zero")

    return SesameKey(
        model=model,
        secret=secret,
        public_key_hint=public_key_hint,
        key_index=key_index,
        device_id=uuid.UUID(bytes=raw_uuid),
    )

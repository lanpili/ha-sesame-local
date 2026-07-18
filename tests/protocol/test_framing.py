from __future__ import annotations

import pytest

from custom_components.sesame_local.protocol.framing import (
    FrameError,
    MessageType,
    Reassembler,
    segment_message,
)


def test_cipher_fragment_vector() -> None:
    raw = bytes(range(40))
    assert [part.hex() for part in segment_message(raw, MessageType.CIPHER)] == [
        "01000102030405060708090a0b0c0d0e0f101112",
        "00131415161718191a1b1c1d1e1f202122232425",
        "042627",
    ]


def test_single_fragment_headers() -> None:
    assert segment_message(b"a", MessageType.PLAIN) == [b"\x03a"]
    assert segment_message(b"a", MessageType.CIPHER) == [b"\x05a"]


def test_reassembly_only_completes_on_final_fragment() -> None:
    reassembler = Reassembler(max_size=64)
    frames = segment_message(bytes(range(40)), MessageType.CIPHER)
    assert reassembler.feed(frames[0]) is None
    assert reassembler.feed(frames[1]) is None
    message = reassembler.feed(frames[2])
    assert message is not None
    assert message.message_type is MessageType.CIPHER
    assert message.payload == bytes(range(40))


def test_continuation_without_start_and_oversize_rejected() -> None:
    reassembler = Reassembler(max_size=5)
    with pytest.raises(FrameError):
        reassembler.feed(b"\x00abc")
    with pytest.raises(FrameError):
        reassembler.feed(b"\x03abcdef")

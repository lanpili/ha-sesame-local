from __future__ import annotations

import pytest

from custom_components.sesame_local.protocol.crypto import (
    CryptoError,
    SesameCipher,
    derive_session_key,
)

SECRET = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
TOKEN = bytes.fromhex("a1a2a3a4")
SESSION_KEY = bytes.fromhex("0b90fbfb24ff4ab6ccfdf2be534fa484")


def test_cmac_session_key_vector() -> None:
    assert derive_session_key(SECRET, TOKEN) == SESSION_KEY


def test_ccm_directional_counter_vectors() -> None:
    cipher = SesameCipher(SESSION_KEY, TOKEN)
    assert cipher.encrypt(bytes.fromhex("52000e6861")) == bytes.fromhex("e4b0a3e5e019c53270")
    assert cipher.encrypt(bytes.fromhex("53000e6861")) == bytes.fromhex("b874cde6c4380d0d9a")
    assert cipher.tx_counter == 2


def test_decrypt_counter_and_invalid_tag() -> None:
    cipher = SesameCipher(SESSION_KEY, TOKEN)
    plaintext = bytes.fromhex("52000e6861")
    encrypted = bytes.fromhex("e4b0a3e5e019c53270")
    assert cipher.decrypt(encrypted) == plaintext
    assert cipher.rx_counter == 1

    broken = bytearray(bytes.fromhex("b874cde6c4380d0d9a"))
    broken[-1] ^= 1
    with pytest.raises(CryptoError):
        cipher.decrypt(bytes(broken))
    assert cipher.valid is False

"""SesameOS 3 CMAC/CCM session cryptography."""

from __future__ import annotations

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import cmac
from cryptography.hazmat.primitives.ciphers import algorithms
from cryptography.hazmat.primitives.ciphers.aead import AESCCM


class CryptoError(ValueError):
    """Raised when session material or authenticated data is invalid."""


def derive_session_key(device_secret: bytes, token: bytes) -> bytes:
    """Derive the 16-byte session key from the owner secret and 4-byte token."""
    if len(device_secret) != 16:
        raise CryptoError("Device secret must be 16 bytes")
    if len(token) != 4:
        raise CryptoError("Initial token must be 4 bytes")
    digest = cmac.CMAC(algorithms.AES(device_secret))
    digest.update(token)
    return digest.finalize()


class SesameCipher:
    """Connection-scoped directional AES-CCM context."""

    __slots__ = ("_aesccm", "_token", "rx_counter", "tx_counter", "valid")

    def __init__(self, session_key: bytes, token: bytes) -> None:
        if len(session_key) != 16 or len(token) != 4:
            raise CryptoError("Session key/token length is invalid")
        self._aesccm = AESCCM(session_key, tag_length=4)
        self._token = token
        self.tx_counter = 0
        self.rx_counter = 0
        self.valid = True

    def _nonce(self, counter: int) -> bytes:
        return counter.to_bytes(8, "little") + b"\x00" + self._token

    def encrypt(self, plaintext: bytes) -> bytes:
        if not self.valid:
            raise CryptoError("Cipher context is invalid")
        encrypted = self._aesccm.encrypt(self._nonce(self.tx_counter), plaintext, b"\x00")
        self.tx_counter += 1
        return encrypted

    def decrypt(self, ciphertext: bytes) -> bytes:
        if not self.valid:
            raise CryptoError("Cipher context is invalid")
        try:
            plaintext = self._aesccm.decrypt(self._nonce(self.rx_counter), ciphertext, b"\x00")
        except InvalidTag as err:
            self.valid = False
            raise CryptoError("AES-CCM authentication failed") from err
        self.rx_counter += 1
        return plaintext

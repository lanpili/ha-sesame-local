# Changelog

## 0.1.0-alpha.1 — unreleased

- Clean-room SesameOS 3 QR, advertisement, framing, CMAC, AES-CCM and packet layers.
- Generation-bound serialized transaction router with timeout invalidation.
- Authenticated session handshake and lock/unlock command primitives.
- Home Assistant config flow, lock entity, diagnostics and config-entry lifecycle.
- HA-owned BLE connection path using fresh `BLEDevice` resolution and
  `bleak-retry-connector`.
- Conservative lock state mapping: no false “unlocked” state without verified
  mechanical settings.

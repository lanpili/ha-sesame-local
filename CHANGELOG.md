# Changelog

## 0.1.0-alpha.3 — unreleased

- When the cached discovery record no longer contains the target SESAME, request an
  active HA Bluetooth scan and wait up to 20 seconds for a fresh connectable FD81
  advertisement before reporting that the device cannot be found.
- Keep QR/device matching local and identity-safe; no UUID, QR payload, or secret is
  written to logs or diagnostics.

## 0.1.0-alpha.2

- Wait for encrypted MechSettings and MechStatus publishes after login instead of
  sending unsupported empty Item 80/81 reads.
- Reject plaintext authenticated traffic and malformed login responses.
- Bind notification/disconnect callbacks to their physical client and session
  generation; stale callbacks can no longer corrupt a new session.
- Invalidate the encrypted session on transport, framing, packet, crypto, or timeout
  ambiguity and apply one timeout to send plus response.
- Refresh the HA-provided connectable BLEDevice before each physical connection
  attempt and remove the ineffective connector callback path.
- Fix mechanical-target wakeup races, prioritize moving states, synchronize settings
  publishes, and improve HA retry/auth/action error mapping.
- Validate FD81 service identity during config flow and add regression coverage for
  the official 19-byte SESAME 5 advertisement layout.

## 0.1.0-alpha.1

- Clean-room SesameOS 3 QR, advertisement, framing, CMAC, AES-CCM and packet layers.
- Generation-bound serialized transaction router with timeout invalidation.
- Authenticated session handshake and lock/unlock command primitives.
- Home Assistant config flow, lock entity, diagnostics and config-entry lifecycle.
- HA-owned BLE connection path using fresh `BLEDevice` resolution and
  `bleak-retry-connector`.
- Conservative lock state mapping: no false “unlocked” state without verified
  mechanical settings.

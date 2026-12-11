# Changelog

## 0.1.0-alpha.8 — 2026-12-11

- Restore event-driven state after a lock returns to Bluetooth range, including advertisements without a history hint. Apply bounded backoff to failed refreshes.
- Verify local credentials before first setup and prompt for reauthentication after explicit credential rejection during operation.
- Disable redundant Home Assistant polling for push-updated entities and skip unchanged snapshot notifications.
- Declare Home Assistant 2026.7.2 as the minimum and add a compatibility job for 2026.12.2.

## 0.1.0-alpha.7 — 2026-07-23

- Label local BLE lock and unlock actions as `Home Assistant` in the SESAME app history instead of leaving the actor unnamed.
- Preserve pure-local operation: the label uses the official OS3 Android-BLE history-tag format and does not add CANDY HOUSE cloud authentication.

## 0.1.0-alpha.6 — 2026-07-23

- Add a diagnostic Bluetooth signal-strength sensor using the RSSI from the latest matching SESAME advertisement received through Home Assistant's selected Bluetooth path.
- Render the sensor with four native mobile-style signal bars that change at -60, -70, -80, and -90 dBm thresholds.
- Keep the RSSI semantics explicit: a persistent GATT connection may suppress ordinary advertisements, so the sensor can retain its last observed value rather than update continuously.

## 0.1.0-alpha.5 — 2026-07-22

- Register shutdown cleanup with Home Assistant so reconnect and refresh tasks are cancelled and awaited cleanly during shutdown.

## 0.1.0-alpha.4 — 2026-07-21

- Add persistent, event-hint with periodic fallback, and periodic connection policies through a Home Assistant `OptionsFlowWithReload` flow.
- Subscribe to connectable FD81 advertisements by stable SESAME UUID, refresh changing BLE addresses at runtime, and wake an existing reconnect loop when the target returns.
- Harden persistent reconnect lifecycle, atomic initial readiness, unload cancellation, watchdog recovery, bounded backoff, and redacted connection diagnostics.
- Keep event-hint mode non-destructive: `has_history` triggers a deduplicated state refresh, but the integration never reads, uploads, acknowledges, or deletes lock history.
- Add a smoothed estimated battery percentage, live voltage sensor, disabled-by-default raw ADC diagnostic, and low-battery binary sensor.
- Add standard reauthentication and manual reconfigure flows; replacement credentials must authenticate against the same stable device UUID before stored data is changed.
- Add English, Simplified Chinese, and Japanese translations, updated documentation, and a tag-driven HACS release archive workflow.
- Continue using Home Assistant Bluetooth's native scanner and connection-slot selection for local adapters and Bluetooth proxies.

## 0.1.0-alpha.3

- When the cached discovery record no longer contains the target SESAME, request an active HA Bluetooth scan and wait up to 20 seconds for a fresh connectable FD81 advertisement before reporting that the device cannot be found.
- Keep QR/device matching local and identity-safe; no UUID, QR payload, or secret is written to logs or diagnostics.

## 0.1.0-alpha.2

- Wait for encrypted MechSettings and MechStatus publishes after login instead of sending unsupported empty Item 80/81 reads.
- Reject plaintext authenticated traffic and malformed login responses.
- Bind notification/disconnect callbacks to their physical client and session generation; stale callbacks can no longer corrupt a new session.
- Invalidate the encrypted session on transport, framing, packet, crypto, or timeout ambiguity and apply one timeout to send plus response.
- Refresh the HA-provided connectable BLEDevice before each physical connection attempt and remove the ineffective connector callback path.
- Fix mechanical-target wakeup races, prioritize moving states, synchronize settings publishes, and improve HA retry/auth/action error mapping.
- Validate FD81 service identity during config flow and add regression coverage for the official 19-byte SESAME 5 advertisement layout.

## 0.1.0-alpha.1

- Clean-room SesameOS 3 QR, advertisement, framing, CMAC, AES-CCM and packet layers.
- Generation-bound serialized transaction router with timeout invalidation.
- Authenticated session handshake and lock/unlock command primitives.
- Home Assistant config flow, lock entity, diagnostics and config-entry lifecycle.
- HA-owned BLE connection path using fresh `BLEDevice` resolution and `bleak-retry-connector`.
- Conservative lock state mapping: no false “unlocked” state without verified mechanical settings.

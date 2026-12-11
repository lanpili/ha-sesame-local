# ha-sesame-local

**English** | [简体中文](README.zh-CN.md) | [日本語](README.ja.md)

Security-first, clean-room Home Assistant integration for controlling a CANDY HOUSE SESAME directly over local Bluetooth.

> **Alpha software.** Tested with one SESAME 5 and Home Assistant 2026.7. Keep the official app, a physical key, SESAME Touch, or Hub 3 + Matter available as a fallback. Do not make this the only way to enter a property.

## Supported

- SESAME 5 with an owner/local share QR key
- Local BLE discovery by stable SESAME UUID (not a permanently stored adapter address)
- Authenticated SesameOS 3 sessions
- Lock, unlock, locking/unlocking/jammed state
- Three connection policies:
  - **Persistent:** fastest response and live status notifications
  - **Event-driven:** uses `has_history` only as a refresh hint, never reads or deletes history, with periodic fallback
  - **Periodic:** connects only on the configured interval or for a command
- Smoothed estimated battery percentage, live voltage, raw ADC diagnostic, and low-battery binary sensor
- Bluetooth signal-strength diagnostic with four native mobile-style bars from the latest matching advertisement; persistent GATT sessions may retain the last value while normal advertising is paused
- Connection/retry diagnostics, watchdog recovery, serialized multi-lock handshakes
- English, Simplified Chinese, and Japanese UI
- Standard Home Assistant reauthentication flow

## Not supported

Registration, reset, DFU, history deletion, cloud unlock, automatic unlock, and unverified device models are intentionally outside the v0.1 scope.

## Installation

Requires Home Assistant Core 2026.7.2 or later. See [project status](PROJECT_STATUS.md) for hardware validation.

### HACS custom repository

1. In HACS, add `https://github.com/lanpili/ha-sesame-local` as an **Integration** custom repository.
2. Install **SESAME Local**.
3. Restart Home Assistant.
4. Open **Settings → Devices & services → Add integration → SESAME Local**.
5. Paste the SESAME share QR URI while the lock is advertising and reachable by a Home Assistant Bluetooth adapter/proxy.
   The integration verifies the key over Bluetooth before saving it.

### Manual

Copy `custom_components/sesame_local/` into Home Assistant's `/config/custom_components/`, restart Home Assistant, then add the integration from the UI.

## Connection policy guidance

- Use **Persistent** when local manual operation and immediate status are the priority.
- Use **Event-driven** to reduce BLE occupancy. A history hint prompts a state refresh, and a matching advertisement can also prompt recovery when the entity is unavailable. The periodic fallback covers a history hint that stays set and recovery attempts that are still pending.
- Use **Periodic** for multiple locks or constrained adapters where connection efficiency matters more than immediate manual-state updates.

Options are applied by automatically reloading only this config entry; a full Home Assistant restart is not required.

## Battery data

The percentage is explicitly an estimate, not the CANDY HOUSE cloud value. It uses the SESAME ADC-derived voltage and a light exponential moving average. The current voltage and untouched ADC value remain available for diagnostics; the raw entity is disabled by default.

## Privacy and safety

- The original share QR URI is never stored.
- Never publish a SESAME QR payload or secret key in an issue or diagnostic bundle.
- Diagnostics expose connection state and error class only; they redact owner credentials and addresses.
- Event-driven mode does not read or delete lock history.

## Development

```bash
uv sync --extra test --extra ha-test
uv run pytest --cov=custom_components.sesame_local
uv run ruff check .
uv run ruff format --check .
uv run mypy
```

Tests use synthetic UUIDs, keys, tokens, and protocol vectors only. See `docs/` for protocol notes and the clean-room development framework.

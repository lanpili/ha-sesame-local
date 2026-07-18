# ha-sesame-local

Clean-room, security-first Home Assistant local Bluetooth integration for CANDY HOUSE SESAME.

> **Status: pre-alpha. The protocol and HA lifecycle paths are simulation-tested;
> real SESAME 5 hardware validation is still pending. Do not use this as the only
> way to enter a property.**

## Initial support target

- SESAME 5 owner/local share key
- Local BLE discovery and authenticated SesameOS 3 sessions
- Lock, unlock, mechanical state and battery raw value
- Home Assistant 2026.7 architecture

## Non-goals for v0.1

Registration, reset, DFU, history deletion, cloud unlock, automatic unlock, and unverified device models.

## Safety

Keep the official app, physical key, SESAME Touch, or Hub 3 + Matter available during testing.
Never publish a SESAME QR payload or secret key in an issue.

## Development

```bash
uv sync --extra test --extra ha-test
uv run pytest --cov=custom_components.sesame_local
uv run ruff check .
uv run mypy custom_components/sesame_local
```

The tests use synthetic UUIDs, keys, tokens, and protocol vectors only. See `docs/`
for the development framework and protocol notes.

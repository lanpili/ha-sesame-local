# Security policy

## Reporting

Do not open a public issue containing a SESAME QR URI, UUID, secret key, session
key, token, nonce, BLE capture, address, or home location. Redact those values and
contact the maintainer privately first.

## Test safety

This project is pre-alpha. Keep the official app, a physical key, SESAME Touch, or
Hub 3 + Matter available. Never test on a door whose failure could lock someone
inside or outside without another entry route.

Diagnostics intentionally redact the device secret and only expose suffixes of the
UUID and BLE address.

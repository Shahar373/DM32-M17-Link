# Raspberry Pi gateway (Phase 12)

Status: **design.** No gateway code in this phase. The SDK already runs on aarch64 Linux (READINESS_MATRIX S15: PASS
under qemu only, not on a Pi).

## 1. Shape

```
DM32 ──USB CDC (KISS)── Raspberry Pi 5 ──gateway service── Internet bridge (e.g. a Telegram bot, e-mail, MQTT)
```
One Python service on the Pi: `KissClient` + `Messenger` (packets, VD messages) or `DataOnly` (stream type 1), plus a
bridge adapter. The radio keeps all TX rules: the Pi cannot arm the radio; the operator arms on the keypad and the
30 s host-silence disarm stays.

## 2. Rules that the design must keep

| Rule | Consequence for the gateway |
|---|---|
| No automatic TX without approval | Internet → RF messages queue as "waiting for operator" and go out only when someone arms the radio; there is no unattended transmit mode. Licensing: unattended third-party traffic is a regulatory question for Shahar before any build |
| SRC = own callsign | Messages from the Internet carry the gateway operator's callsign; the original sender goes inside the text |
| No encryption on air | Bridge content is sent in clear; the gateway refuses to forward content marked encrypted |
| Allow-list | Only listed Internet users and listed callsigns are bridged, both ways |
| Rate limit | per user and per hour; DATA ONLY limited by the radio's max TX time |

## 3. Components

- `gateway/service.py`: asyncio loop, one serial owner (same exclusivity as Studio's PortRegistry), journald logging.
- `gateway/bridge_*.py`: adapter interface `receive() -> (user, text)` and `send(user, text)`; first adapter = a mock
  (files in a folder) for tests, then a real bot. Tokens in an environment file readable by the service user only.
- systemd unit with `Restart=on-failure`; the serial port by udev name (`/dev/serial/by-id/...`).
- Health: the existing `m17link.webstatus` page bound to 127.0.0.1.

## 4. Tests

The two-peer simulator (`m17link.peer_sim`) gives a full RF → gateway → mock bridge path without hardware; then a
bench test with one DM32 and the Pi receiving only (no TX) before any armed test.

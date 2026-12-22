# DM32 gateway: bring-up of the second DM32 (Raspberry Pi 5 `oldsdr`)

**Status: HOST and SIMULATION only. No part of this path has run with a DM32 on the Pi.** The RSP1B receive gateway is
the one that runs in the field today. Nothing below switches to the DM32 by itself, and nothing transmits by itself.

Profile: [`oldsdr-dm32.toml`](../../deployment/raspberry-pi/profiles/oldsdr-dm32.toml). Unit:
[`m17link-dm32.service`](../../deployment/systemd/m17link-dm32.service).

## Short procedure

1. On the radio (not from the Pi): callsign `SHAHARG1`, role **Gateway** if the menu offers it, the M17 channel and CAN
   that SHAHAR-1 uses. The firmware needs the M17Link KISS control extension; TX also needs its channel report, and
   voice needs its stream capabilities. Flashing is not part of this procedure.
2. Connect a dummy load to the radio. Plug the CH340 cable into the radio and the Pi.
3. ```bash
   ls -l /dev/serial/by-id/
   ```
4. ```bash
   cp ~/m17link/FP2/gateway/deployment/raspberry-pi/profiles/oldsdr-dm32.toml ~/m17link/dm32-gateway.toml
   ```
   Edit the lines marked `EDIT`: the port, the frequency, `data_dir` (**the same one the RSP1B configuration uses**) and
   the `[telegram]` section (copy it from the RSP1B configuration).
5. Back up, stop the RSP1B gateway, run the preflight:
   ```bash
   cd ~/m17link/FP2 && PYTHONPATH=gateway/vgw .venv/bin/python -m m17link_vgw backup --config ~/m17link/rsp1b-gateway.toml --out ~/m17link/backup-before-dm32.sqlite3
   ```
   ```bash
   systemctl --user stop m17link-rsp1b-rx.service
   ```
   ```bash
   cd ~/m17link/FP2 && PYTHONPATH=gateway/vgw .venv/bin/python -m m17link_vgw preflight --config ~/m17link/dm32-gateway.toml
   ```
   The preflight never opens the serial port. Fix every `FAIL`, read every `WARN`. The service user needs the
   `dialout` group.
6. ```bash
   cp ~/m17link/FP2/gateway/deployment/systemd/m17link-dm32.service ~/.config/systemd/user/
   ```
   ```bash
   systemctl --user daemon-reload && systemctl --user start m17link-dm32.service
   ```
   ```bash
   systemctl --user status m17link-dm32.service
   ```
   The `Status:` line says separately whether the radio is connected, data is arriving and TX is ready.
7. Follow the checklist below, one stage at a time.

Do not `enable` the unit until stage 5 is done. Enable only one of the two gateway units.

## Back to the RSP1B

```bash
systemctl --user stop m17link-dm32.service
```
```bash
systemctl --user start m17link-rsp1b-rx.service
```

Messages, recordings, station history and settings stay: both configurations use one database. Anything queued for
transmission stays queued (the receive-only gateway cannot send it, and it expires after its time to live); at the next
DM32 start it is **held** until you release it.

## Supervised commissioning checklist

Every step is yours. TX only into a dummy load or a legal test setup, at the lowest power, with your callsign.
Record `PASS`, `FAIL` or `NOT DONE`, with date and time.

| # | Stage | Step | Expected | Result |
|---|---|---|---|---|
| 0.1 | off air | preflight | no `FAIL` | |
| 1.1 | receive, `tx_enabled = false` | start the service; watch the radio while the port opens | the radio never keys (the data line is the PTT line: keep a hand on the plug) | |
| 1.2 | | `GET /api/v1/readiness` | `radio.link_ok`, `receive.ok` with `basis = kiss`, `tx.enabled = false` | |
| 1.3 | | SHAHAR-1 sends a Hebrew SMS | stored once, text exact, in Telegram once | |
| 1.4 | | SHAHAR-1 sends its position and a DT1 report | on the map and the field card | |
| 1.5 | | SHAHAR-1 makes a long voice call while the gateway runs | the DM32 does not key or latch; `health.line.wire.counters.writes_while_radio_sending = 0` (`GET /api/v1/radio/dm32`) | |
| 2.1 | receive voice, `voice_rx = true` | one short call | one voice message, whole, in Telegram once | |
| 3.1 | text TX, `tx_enabled = true`, dummy load | arm in the web page, allow "Host TX?" on the radio | TX ready | |
| 3.2 | | one Hebrew SMS from Telegram | a receiver gets it once; state TRANSMITTED, never "delivered" without a receipt | |
| 3.3 | | put another callsign on the radio | preflight cannot see it; the gateway reports `identity_problem` and refuses TX. Restore `SHAHARG1` | |
| 4.1 | voice TX, `voice_tx = true` | one short Telegram voice note | heard once, ends cleanly | |
| 4.2 | | one note longer than the radio's TX limit | sent in segments, complete | |
| 5.1 | failure | pull the cable while a message is being sent | state DELIVERY_UNKNOWN; after re-plug **nothing is sent again** | |
| 5.2 | | restart the service with a message queued | the message is held; nothing is sent | |
| 5.3 | | disconnect the Internet, receive a message, reconnect | it reaches Telegram once | |
| 5.4 | | reboot the Pi | the DM32 unit (if enabled) comes up, TX is not armed | |

Reliable messaging (receipts and retries) stays off. Turning it on is a separate decision.

## What happens when something fails

| Event | What the gateway does |
|---|---|
| The radio had a frame and no result came (cable, timeout, watchdog) | `DELIVERY_UNKNOWN`, never repeated; a late receipt still acknowledges it; you retry or confirm it |
| The link drops before the radio got the message | taken back, back to the queue; retried within `max_attempts` and its time to live |
| The radio refuses (not armed, inhibit, busy) | the radio did not send; normal bounded retry |
| Voice cut in the middle | `DELIVERY_UNKNOWN`; part of it may have been heard; never resent |
| Gateway restart | sending items become `DELIVERY_UNKNOWN`, queued items are held |
| Telegram or Internet outage | inbound radio traffic is stored; the outbox waits. A send that may have reached Telegram is `UNCERTAIN` and is not resent |
| Another callsign on the connected radio | TX blocked |
| Database damaged | moved aside and reported; restore from your backup |

Known limits: a radio that restarts between two status polls is noticed only when its counters go backwards. Opening a
serial port can move the control lines before the gateway releases them (check 1.1). If Internet loss is not detected,
a Telegram item is marked `FAILED` after `telegram.send_attempts` tries; retry it from the Telegram page. A Telegram
voice note that cannot be downloaded is answered "Voice not queued" and must be sent again.

## For the frontend session (additive; no existing contract changed)

- `GET /api/v1/readiness` (viewer): `{ready, web{ok,uptime_s}, radio{backend,state,link_ok,simulated,detail},
  receive{basis: "iq"|"kiss"|"none", ok, age_s, max_age_s}, tx{enabled,ready,why}, at}`. `ready` means ready to
  receive. Please show the four parts apart; "page loads" is not "radio works". `receive.ok` means data arrives from
  the device, not that a station was heard.
- `GET /api/v1/health` is unchanged (process liveness, unauthenticated).
- `GET /api/v1/radio/dm32` has `identity_problem` (empty, or why TX is blocked): show it prominently.
- Messages and voice can now reach `DELIVERY_UNKNOWN` during normal running, not only after a restart. The text of
  the state should not say "gateway restarted"; offer retry / confirm / cancel as today.

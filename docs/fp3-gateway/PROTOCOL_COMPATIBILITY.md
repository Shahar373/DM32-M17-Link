<!-- SPDX-License-Identifier: MIT -->
# Which protocol goes over which path

"Now" is this branch with firmware that exists. R1–R7: [FIRMWARE_INTERFACE_REQUIREMENTS.md](FIRMWARE_INTERFACE_REQUIREMENTS.md).

| Protocol | Air format | Codec | RSP1B | DM32, FP2 / FP2.1 firmware | DM32, `m17link-fp3-hd-lab` | After R1–R3 | Simulator |
|---|---|---|---|---|---|---|---|
| M17 packet: SMS, M17Link messages | 4FSK 4800 sym/s, M17 | – | RX | RX + TX | RX + TX, if the image keeps KISS messages | same | RX + TX |
| M17 stream voice | M17 | Codec 2 3200; 1600 + data | RX | RX + TX, both off by default | same | same | RX + TX, live |
| DATA ONLY | M17 stream | – | – | – | – | needs its own interface | both |
| HD DATA | HD bursts, HDRAW kinds 1 and 2 | IMBE 4400 or Opus 8000 inside voice objects | RX | – | **RX only** | RX + TX | both |
| HD LIVE | HD stream, sync `F7F5` | IMBE 4400 | RX | – | – | RX + TX (R3) | RX |

## Rules that never bend

- **Kinds are not reinterpreted.** HD LIVE is never put into HD DATA frames, and HD DATA is never played as voice.
- **Codecs are not replaced.** A call without its codec here is kept as it was received and shown as "codec missing". Codec 2 is never used in place of IMBE.
- **Versions are checked.** A raw-frame interface other than version 1 with 4 soft bits shows "unsupported"; nothing is received or sent through it.
- **Private stays private.** HD DATA has no broadcast. A text that cannot go to its station is refused, never sent to @ALL.

## What "sent" means

| Shown | What it rests on |
|---|---|
| Accepted, in the queue | the gateway has it. Nothing was transmitted |
| Given to the radio | written to the cable. **Not** a transmission |
| Accepted by the radio, on air, transmitted | the radio's own report (M17: its counters; HD DATA: TX_STATE) |
| Delivered, acknowledged | an answer from the other station |
| Unknown | it may have been on air and no answer came. It is **never** sent again by itself |
| Held | it waited during a restart or a lost cable. Somebody has to release it |
| Expired, rejected | not transmitted, or refused by the radio or the other station, with the reason |

## Older configurations

All earlier TOML files load unchanged. New settings and their defaults:

| Setting | Default | Meaning |
|---|---|---|
| `radio.rsp1b.hd_live`, `hd_data` | false | listen for them as well |
| `radio.rsp1b_monitor`, `[radio.dual]` | false | RSP1B beside the DM32 |
| `[hddata] transmit`, `telegram` | false | sending; forwarding to Telegram |
| `[[telegram.routes]] forward_files`, `forward_telemetry`, `send_stations` | false, false, every station | per chat |

The database stays at schema 7, as in FP2.1. FP2 or older: see [UPGRADE_ROLLBACK.md](UPGRADE_ROLLBACK.md).

<!-- SPDX-License-Identifier: MIT -->
# Which protocol goes over which path

The contract with the firmware is `HOST_CONTRACT.md`, revision 4. R1–R7: [FIRMWARE_INTERFACE_REQUIREMENTS.md](FIRMWARE_INTERFACE_REQUIREMENTS.md).

| Protocol | Air format | Codec | RSP1B | DM32, FP2 / FP2.1 firmware | DM32, `m17link-fp3-hd-lab` | DM32, `m17link-fp3-full` (simulation only) | Simulator |
|---|---|---|---|---|---|---|---|
| M17 packet: SMS, M17Link messages | 4FSK 4800 sym/s, M17 | – | RX | RX + TX | RX + TX, if the image keeps KISS messages | same | RX + TX |
| M17 stream voice | M17 | Codec 2 3200; 1600 + data | RX | RX + TX, both off by default | same | same | RX + TX, live |
| DATA ONLY | M17 stream | – | – | – | – | needs its own interface | both |
| HD DATA | HD bursts, HDRAW kinds 1 and 2 | IMBE 4400 or Opus 8000 inside voice objects | RX | – | **RX only** | RX + TX | both |
| HD LIVE | HD stream, sync `F7F5` | IMBE 4400 | RX | – | – | RX + TX | both |

## HD LIVE and HD DATA: supported and unsupported paths

Nothing here has run on a radio or a real RSP1B. "yes" = in the software, tested in SIMULATION or with SYNTHETIC IQ.

| Path | Configuration | HD DATA RX | HD DATA TX | HD LIVE RX | HD LIVE TX |
|---|---|---|---|---|---|
| RSP1B alone | `[radio.rsp1b] hd_data` / `hd_live`; `[hddata] source = "rsp1b"` | yes | no, not even a receipt | yes | no |
| DM32, FP2 / FP2.1 | – | no | no | no | no |
| DM32, `m17link-fp3-hd-lab` | `[hddata] source = "dm32"` | yes | no | no | no |
| DM32, `m17link-fp3-full` | `[hddata]`, `[hdlive]` | yes | yes: `transmit`, `real_transmit`, `tx_enabled` | yes | yes: the same three |
| DM32 and RSP1B (`dual`) | DM32's sections, plus `[radio.rsp1b]` | DM32; the RSP1B's copy fills gaps | DM32 only | DM32 and RSP1B | DM32 only |

Refused by the configuration: `source = "rsp1b"` with the DM32 backend; `[hdlive]` without it. Not built: HD DATA to @ALL; live push-to-talk as standard M17 through a real radio; DATA ONLY over a radio;
HD over a serial cable in Studio. Not distributed: the IMBE codec, without which calls are kept and cannot be played.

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
| Accepted by the radio, on air, transmitted | the radio's own report (M17: its counters; HD DATA: TX_STATE). For an M17 text up to host contract revision 3 that is only "the radio has it", and the page says so ([RADIO_STOP.md](RADIO_STOP.md)) |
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
| `[hddata] transmit`, `real_transmit`, `telegram` | false | sending; also through a real radio; forwarding to Telegram |
| `[hdlive] enabled`, `transmit`, `real_transmit` | false | HD LIVE over the DM32's cable: receive; send; also through a real radio |
| `[hdlive] outbound` | `codec2` | what a recorded message goes out as: M17 voice, or `imbe_4400` for HD LIVE |
| `[[telegram.routes]] forward_files`, `forward_telemetry`, `send_stations` | false, false, every station | per chat |

**A program older than FP3 refuses a file with `[hddata]` or `[hdlive]`.** Keep new settings in `dm32-` or `dual-gateway.toml`, which FP2.1 does not read.

The database stays at schema 7, as in FP2.1. FP2 or older: see [UPGRADE_ROLLBACK.md](UPGRADE_ROLLBACK.md).

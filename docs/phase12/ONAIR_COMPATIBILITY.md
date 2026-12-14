<!-- SPDX-License-Identifier: MIT -->
# OnAir compatibility audit (Phase 12, B5)

Status: the plugin is **HOST_VERIFIED** against our stand-in OnAir host (`tests/unit/test_onair_host.c`, which uses
OnAir's ABI header verbatim) and **not verified inside OnAir**. `docs/install/ONAIR.md` keeps the acceptance list.

## What the DM32 sends, and what each receiver shows

| DM32 (M17Link firmware) sends | On air | M17Link SDR receiver (`sdr/`) | OnAir plugin (before Phase 12) | OnAir plugin (Phase 12) |
|---|---|---|---|---|
| Messages → Write message, "Now, as data" | packet, SMS `05 UTF-8 00` | text, strict UTF-8 | text, raw bytes, no UTF-8 check | text, only with a single trailing NUL and strict UTF-8; otherwise "malformed" |
| Message to a station with "Ask for receipts" | packet, `00` + VD (`D1 …`) | text, VD id, receipt flag | "type 0x00, n bytes" | text, firmware VD codec, duplicate filter |
| Text while talking, Codec 2 1600 | VD in the 8 data bytes of each stream frame | text, once (the firmware sends it twice) | voice only | text, once, plus voice |
| Encrypted LSF | — | rejected | packet text shown anyway | "encrypted, not decoded" |
| Voice 3200 / 1600 | stream | counted, not played | played (libcodec2) | played (libcodec2) |

The plugin now links `firmware/apps/m17l_vd.c`, the same VD codec the firmware runs (portable C, MIT), so a VD
message is checked exactly as the DM32 checks it: magic, type, flags, length, CRC-16, strict UTF-8 for text, and the
10-minute (source, id, type) duplicate filter. A VD packet is accepted only if the message fills the packet exactly.

`test_onair_host` checks: the SMS from before; a Hebrew VD text packet (shown once, with the right text and
source); the same VD packet again (no second message); an SMS without its NUL (shown as malformed, not as text); and a VD text in a Codec 2 1600 stream, queued twice as the firmware does (shown once).
Built and tested on Linux. Built with MinGW and MSVC in CI.

## Running OnAir and the SDR receiver together

Don't. OnAir and SDRconnect both want the RSP1A or RSP1B, and only one program at a time can own an SDRplay device. Use one
of them:

- **SDRconnect + M17Link SDR receiver** (`START_SDRPLAY_RX.bat`): the Telegram bridge, the session logs and the IQ
  recorder.
- **OnAir + M17Link plugin**: OnAir's display, with no Telegram.

A recording made by the SDR receiver (`--record`, SigMF ci16) can be opened in OnAir's file source, and OnAir's
SigMF recordings can be replayed by the receiver (`source = "file"`). The plugin asks for 240 kS/s; the receiver
takes any rate from 48 kS/s.

## Unchanged limits

- The plugin is still not verified inside OnAir: loading, settings and the permission prompt.
- The plugin never transmits and has no Telegram path.

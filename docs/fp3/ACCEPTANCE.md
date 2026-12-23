<!-- SPDX-License-Identifier: MIT -->
# FP3 HD laboratory: acceptance matrix

| Label | Meaning |
|---|---|
| **HOST** | the real code ran on this computer against exact expectations |
| **SIMULATION** | as HOST, with made-up radio signals, lines or partners |
| **BUILD** | checked in the linked DM-32 image. Nothing ran on a radio |
| **HARDWARE REQUIRED** | cannot be known without the radio. Step in [HARDWARE_PLAN.md](HARDWARE_PLAN.md) |

No row is HARDWARE verified.

## Radio

| Feature | HOST | SIMULATION | BUILD | HARDWARE REQUIRED | Evidence |
|---|---|---|---|---|---|
| Standard M17 voice and packets, HD off and on | ✔ | ✔ | ✔ | B1–B3 | `tests/fp3`, RadioFoundry's host tests |
| Modem fix; no loss from removing HD's own version | ✔ | ✔ | ✔ | B5 | [study](MODEM_OFFSET_1000HZ.md) |
| Older profiles change by the modem fix only | – | – | ✔ | – | [list](data/profile_identity.json) |
| Transmitter locked | ✔ refusals | – | ✔ link check | **A2** | `build_profiles.sh`, `m17link_hdraw_unit` |
| HD LIVE reception, IMBE 4400, late entry, fades | ✔ | ✔ | ✔ | C1, C3 | `tests/fp3`, `research/…/tests` |
| IMBE encoder, HD voice and data framing (memory only) | ✔ golden checksums | – | ✔ | A3 | self-test |
| HD DATA reception and reassembly, repeats, interruptions | ✔ | ✔ | ✔ | C2, C5 | `tests/fp3`, `tests/hddata` |
| One receiver for M17, HD voice and data | – | ✔ | ✔ | C4 | `tests/fp3` |
| Text, position, telemetry in the messenger | ✔ | ✔ | ✔ | C2 | `m17l_apps_hd_unit`, `tests/fp3` |
| Shared 8 KB block: one owner, refusal with a reason | ✔ | ✔ | ✔ | A3 | `run-m17l-fp3hd`, `run-m17l-atest` |
| Screens in English and Hebrew | – | ✔ | ✔ | A1 | `run-m17l-fp3hd` |
| Raw frames on KISS port 3 | ✔ | ✔ | ✔ | C6 | `m17link_hdraw_unit`, `tests/fp3` |
| Flash and RAM under 85 %, stack floors | – | – | ✔ | A5 | [RESOURCES](RESOURCES.md) |
| Buffers in the modem SRAM: place, alignment, owner | – | – | ✔ | **A6** | `tools/fp3/modem_sram_check.py` |
| Real time | – | estimate only | – | **A4** | [RESOURCES](RESOURCES.md) |
| Voice messages stored on the handheld | not enabled | | | | [why](../hd-data/HANDHELD_VOICE_STORAGE.md) |
| HD transmission | not present | | | | [plan](TX_PLAN.md) |

## Computer

| Feature | HOST | SIMULATION | HARDWARE REQUIRED | Evidence |
|---|---|---|---|---|
| Raw-frame session on the **real firmware code** | ✔ | ✔ | C6 | `tests/fp3/test_firmware_to_host.py` |
| Line faults: restart, lost and damaged messages, cable out | ✔ | ✔ | C6 | `tests/hddata/test_rxsession.py` |
| Independent HD voice and data receiver in the SDR package | ✔ | ✔ synthetic IQ | C3 (RSP1B) | `tests/sdr/test_hd_reception.py` |
| Gateway: HD DATA from a DM32, receive only, beside M17 | ✔ | ✔ | C6 | `test_api_hddata_dm32.py` |
| Web page, English and Hebrew | ✔ | ✔ | – | `gateway/tests/browser/hddata.mjs`, [pictures](img/) |
| Studio tab, simulated link and receive only | ✔ | ✔ | – | `test_hddata_studio.py` |
| Text in Hebrew and English | ✔ | ✔ | C2 | all of the above |
| Position and telemetry stored once, marked, never mixed with simulated stations | ✔ | ✔ | C2 | `test_api_hddata_dm32.py` |
| Voice messages, IMBE and Opus: transfer, playback as WAV | ✔ | ✔ | listening by people | `tests/hddata`, demo |
| Files: progress, resume, SHA of the content | ✔ | ✔ | C5 | `tests/hddata`, `tests/fp3` |
| States: delivered, interrupted, failed, unknown | ✔ | ✔ | T4 and later | `tests/hddata`, web page |
| Nothing of HD reaches Telegram | ✔ mock only | – | – | `test_nothing_of_hd_data_reaches_telegram` |
| No physical transmission possible | ✔ | – | A2 | `tests/hddata/test_boundaries.py` |

"Delivered" can only come from a simulated partner that answers. A DM-32 receives and never answers, so a real sender sees "unknown".

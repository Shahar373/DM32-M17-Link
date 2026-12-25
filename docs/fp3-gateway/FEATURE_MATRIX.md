<!-- SPDX-License-Identifier: MIT -->
# Feature matrix, FP3 gateway

What works through to the end, not what has a button. The live version for a running gateway is on the page **HD DATA → What this link carries** and at
`GET /api/v1/protocols`.

**Class:** IMPLEMENTED (complete in software) · PARTIAL · SIMULATION_ONLY · FIRMWARE_REQUIRED · HARDWARE_REQUIRED (complete, waits for a supervised test) · UNSUPPORTED
**Evidence:** HARDWARE = the operator saw it on the real RSP1B or radio before this work · SYNTHETIC = generated IQ through the real receiver · SIMULATION = virtual DM32 or
simulator · HOST = ordinary software test. **Nothing in this branch has run on a radio, an SDR or the Raspberry Pi.**
**Columns:** ✓ works · sim simulated only · – not there

## Audit

| Feature | Source (under `gateway/vgw/m17link_vgw/`) | Class | RX | TX | Simulator | DM32 | RSP1B | Telegram | Page | Missing | Firmware needs | Evidence | Blocker |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| M17 text, Hebrew | `core/messages.py`, `radio/` | HARDWARE_REQUIRED for the DM32 | ✓ | ✓ | ✓ | ✓ both ways | ✓ RX | ✓ both ways | Messages | none | KISS; channel report (F1) for TX | RSP1B RX: HARDWARE. DM32: SIMULATION | supervised test |
| Reliable text (receipts) | `core/reliable.py`, `radio/dm32/session.py` | HARDWARE_REQUIRED | ✓ | ✓ | ✓ | ✓ | – | state shown | Messages | none | gateway role, bit 12 | SIMULATION | off by default |
| M17 voice, Codec 2 3200 / 1600 | `core/voice.py`, `radio/dm32/voice_*.py` | HARDWARE_REQUIRED | ✓ | ✓ (recording or Telegram note) | ✓ | ✓, both off by default | ✓ RX | ✓ both ways, file if voice notes are forbidden | Voice | libcodec2, ffmpeg | KISS voice stream | RSP1B: SYNTHETIC. DM32: SIMULATION | supervised test |
| Listen live in the browser | `core/live.py`, page `LiveAudio.tsx` | IMPLEMENTED | ✓ | – | ✓ | ✓ after voice RX is on | ✓ | – | Voice | libcodec2 | none | SYNTHETIC, SIMULATION | – |
| Live push-to-talk from the browser | `core/ptt.py`, `radio/dm32/hdvoice.py` | HARDWARE_REQUIRED over HD LIVE; M17 simulated only | – | ✓ | ✓ | ✓ as HD LIVE | – | – | Voice; says why, before a press | the IMBE codec | `m17link-fp3-full` | SIMULATION | firmware on a radio, then supervised test |
| HD LIVE voice, IMBE 4400 | `radio/dm32/hdvoice.py`, `radio/hdair.py`, `core/voice.py` | HARDWARE_REQUIRED | ✓ DM32, RSP1B | ✓ live and recorded, off by default | ✓ both | ✓ both ways | ✓ RX | ✓ both ways; a Telegram note goes out as HD LIVE when `outbound = "imbe_4400"` | Voice | the IMBE codec, which is not distributed | GET_INFO bits 18 and 19 | SIMULATION, SYNTHETIC, with a stand-in codec | firmware on a radio, then supervised test |
| HD DATA: text, files, position, telemetry, voice | `core/hddata.py`, `core/hdair_store.py`, `radio/dm32/hdraw.py`, `radio/dm32/hdtrx.py` | HARDWARE_REQUIRED | ✓ DM32, RSP1B | ✓, off by default | ✓ | ✓ both ways | ✓ RX | files and texts, off by default | HD DATA | libopus for Opus | RX: HDRAW v1. TX: `m17link-fp3-full` with STATUS_GET | SIMULATION, SYNTHETIC | firmware on a radio, then supervised test |
| DATA ONLY (older transfers) | `core/dataonly.py` | SIMULATION_ONLY | sim | sim | ✓ | – | – | – | DATA ONLY | a transport to a radio | a transfer interface over KISS | SIMULATION | no firmware interface |
| Position v1, D1; telemetry DT1 | `rc23.py`, `location/`, `core/stations.py` | IMPLEMENTED | ✓ | see next | ✓ | ✓ | ✓ | position only when allowed; battery summary, off by default | Map, Stations, Telemetry | none | field firmware FP2 or later | firmware's own packets over SYNTHETIC IQ and SIMULATION | – |
| Status back to the handheld (GWS1, D1, DT1) | `returntel.py`, `gwstatus.py` | HARDWARE_REQUIRED | – | ✓, off by default | ✓ | ✓ | – | – | Diagnostics → Telemetry | none | handheld that shows it | SIMULATION | supervised test; it transmits by itself once turned on |
| DM32 and RSP1B together | `core/diversity.py` | HARDWARE_REQUIRED | ✓ | DM32 only | – | ✓ | ✓ | once per message | Radio → Receivers | none | none | SIMULATION + SYNTHETIC | supervised test |
| Lend the RSP1B to another program | same, `m17gw sdr` | IMPLEMENTED | ✓ | – | – | ✓ stays on | ✓ | – | Radio | none | none | SYNTHETIC | – |
| Identity, versions, capabilities, reconnect | `radio/dm32/` | HARDWARE_REQUIRED | ✓ | ✓ | ✓ | ✓ | – | alerts | Radio | none | device record; older firmware shows "unknown" | SIMULATION | – |
| PTT on the radio stops our burst | `radio/dm32/hdtrx.py` | FIRMWARE_REQUIRED | – | ✓ | ✓ | ✓ | – | – | HD DATA, Voice | during our own transmission the radio cannot see its PTT: the call ends for lack of audio, 0.9 to 1.1 s later | TX_STATE | SIMULATION | firmware on a radio |
| Change of channel on the radio | – | FIRMWARE_REQUIRED | – | – | – | – | – | – | shows the configured frequency only | the radio does not report its channel | R7 | – | R7 |
| One transmit gate, one queue, restart holds everything | `radio/scheduler.py`, `radio/txgate.py` | IMPLEMENTED | – | ✓ | ✓ | ✓ | refuses | asks before | Radio, Messages | none | none | SIMULATION | – |
| Disarm, inhibit, cancel and shutdown stop the radio itself, and say whether it confirmed | `radio/dm32/stop.py`, `core/stopwords.py` | HARDWARE_REQUIRED | – | ✓ | ✓ | ✓ | – | says what the radio said | Radio | [RADIO_STOP.md](RADIO_STOP.md) | takes a waiting packet back only with `m17link-fp3-full` | SIMULATION | stage F |
| Message search and export (CSV, JSON, text) | `core/messages.py` | IMPLEMENTED | ✓ | – | ✓ | ✓ | ✓ | – | Messages | none | none | HOST | – |
| Telegram: allow-list, per-chat stations, limits, no repeats | `telegram/` | IMPLEMENTED | ✓ | ✓ | ✓ | ✓ | ✓ RX | – | Telegram | none | none | mock only | the operator's own test |
| Diagnostics archive without secrets, and without coordinates | `api/`, `security/` | IMPLEMENTED | – | – | ✓ | ✓ | ✓ | – | Diagnostics | none | none | HOST | – |
| Install, switch, roll back, preflight | `gateway/deployment/oldsdr/m17gw` | HARDWARE_REQUIRED | – | – | – | – | – | – | – | none | none | HOST, temporary home, stand-in systemctl | first run on the Pi |
| Raw M17 stream data, other vocoders, encryption | – | UNSUPPORTED | – | – | – | – | – | – | – | – | – | – | – |

## What FP3 added

HD LIVE and HD DATA through the RSP1B; HD DATA and HD LIVE both ways through a DM32 (simulated firmware); one list of reasons in Hebrew and English; both receivers together without repeats; live listening; push-to-talk;
Telegram files, voice fallback, battery summaries and per-chat stations; export; the protocol table; the installation tool.

Fixed on the way: a text sent to everybody was shown as sent privately to the gateway (DM32 without the gateway role); the page "not reachable" stopped trying after one attempt.

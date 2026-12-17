# Hardware validation matrix: vehicle gateway

This session had **no access** to a Raspberry Pi, a radio, an SDR or Telegram. Every row is therefore one of the
statuses below. A row becomes HARDWARE_VERIFIED or PI_VERIFIED only with the operator's recorded evidence: date,
unit, setup, log or capture.

**Statuses:**

| Status | Meaning |
|---|---|
| NOT_IMPLEMENTED | no code yet |
| IMPLEMENTED | code exists, not run |
| SIMULATION_VERIFIED | passed in the simulator or with a simulated device |
| HOST_VERIFIED | passed on the development machine (x86_64), including SYNTHETIC IQ/audio |
| PI_VERIFIED | passed on a Raspberry Pi |
| HARDWARE_VERIFIED | passed with real radio/SDR hardware |
| BLOCKED | cannot be done in this session |

**Rules for every hardware step** (repository [AGENTS.md](../../../AGENTS.md) and
`docs/architecture/EXPERIMENTAL_RF_GATEWAY.md` (open PR 22)):

- The operator performs it.
- TX only into a dummy load or a licensed, legal test setup, at the lowest power.
- Use the operator's own callsign.
- Nothing is sent automatically after a restart.

## Raspberry Pi 5 platform

| ID | Check | Current status | Evidence needed |
|---|---|---|---|
| PI-1 | `inspect.sh` and `check-deps.sh` on Raspberry Pi OS 12 (arm64) | IMPLEMENTED; HOST_VERIFIED (lint) | output saved |
| PI-2 | `install.sh` from a release, then `start.sh` → health ok | HOST_VERIFIED under a test root (no systemd, no user creation); BLOCKED on the Pi | install log, `status.sh` output |
| PI-3 | systemd: Type=notify ready, watchdog restart after a hang (kill -STOP), restart after kill -9 | IMPLEMENTED | journal lines |
| PI-4 | Power cut while messages are queued and one is transmitting (simulator backend) → after boot: held + DELIVERY_UNKNOWN, nothing sent | SIMULATION_VERIFIED (recovery tests on host) | DB rows before and after, journal |
| PI-5 | 24 h soak with the simulator: RSS, CPU, DB growth, temperature, throttling | BLOCKED. A 30-minute HOST run (x86_64, simulator, SIGKILL halfway) is in [ENDURANCE_HOST](../reports/ENDURANCE_HOST.md); it says nothing about the Pi | metrics export |
| PI-6 | `upgrade.sh` to a second release and automatic rollback on a failed health check | IMPLEMENTED | log |
| PI-7 | Remote access over Tailscale from a phone (PWA install, Hebrew UI) | IMPLEMENTED; browser tests on host | screenshot from the phone |
| PI-8 | Cellular modem / Wi-Fi switch-over: network screen and the Telegram outbox recover | IMPLEMENTED (detection read-only) | network screen, outbox states |

## Simulator backend (no RF)

| ID | Check | Status |
|---|---|---|
| SIM-1 | Text both ways, Hebrew and English, ACKs, duplicates, out-of-order positions | SIMULATION_VERIFIED |
| SIM-2 | Voice both ways (synthetic speech → Codec 2 → OGG/Opus) | SIMULATION_VERIFIED |
| SIM-3 | Optional real modem path (`sim --modem`: every burst through M17 IQ and the decoder) | SIMULATION_VERIFIED, SYNTHETIC IQ: a 60 s run at time scale 4 received Hebrew and English texts intact through IQ and the decoder; no errors logged. The `rx_invalid` count was not recorded |

## ADALM-PLUTO backend (`pluto`)

| ID | Check | Status | Notes |
|---|---|---|---|
| PL-1 | Open with pyadi-iio, read RX, no TX | IMPLEMENTED; BLOCKED | unit tests use a fake device only |
| PL-2 | Receive an M17 SMS from a DM32 (stock RC1) | BLOCKED | per-unit frequency correction must be measured first. The +3600 Hz seen on one lab Pluto is **not** a default |
| PL-3 | TX into a dummy load at −30 dB attenuation; spectrum check with the RSP1B | BLOCKED | `tx_enabled = true` + admin arm required |
| PL-4 | A DM32 receives an SMS sent by the gateway | BLOCKED | the operator's lab scripts (`telegram_to_m17.py`, `telegram_rc1_once.py`) are not in the repository; compatibility is **not assumed** |
| PL-5 | RX blanking during own TX (no self-decode) | IMPLEMENTED | |
| PL-6 | TX LO powered down and attenuation −89.75 dB between bursts | IMPLEMENTED | measure leakage with the SDR |
| PL-7 | Carrier offset readout (`health.modem.carrier_offset_hz`) agrees with an external measurement of a DM32 | IMPLEMENTED (SYNTHETIC: +3600 Hz read as +3554 Hz) | measurement only, never applied |
| PL-8 | A 30 s voice burst stays under `MemoryMax=600M` on the Pi | HOST measured 392 MB peak RSS (x86_64) | Pi value unknown; `max_tx_iq_mb` refuses larger bursts |
| PL-9 | The Pluto is refused while another program holds its device lock | HOST_VERIFIED with a fake device | check with `m17link_sdr run` holding the same Pluto |

Step-by-step operator procedure for PL-1…PL-9 (receive-only steps first): [PLUTO_PATH_REVIEW.md §14](PLUTO_PATH_REVIEW.md).

## Split SDR backend (`split_sdr`: RSP1B/SDRconnect RX + Pluto TX)

| ID | Check | Status | Notes |
|---|---|---|---|
| SP-1 | RX through SDRconnect WebSocket while SDRconnect also serves other software | IMPLEMENTED; BLOCKED | the gateway never reconfigures SDRconnect |
| SP-2 | RX through SoapySDR | IMPLEMENTED; BLOCKED | |
| SP-3 | RX from an IQ file recorded in the lab | IMPLEMENTED; HOST_VERIFIED with synthetic files | |
| SP-4 | TX through the Pluto as in PL-3/PL-4 | BLOCKED | |

## DM32 serial backend (`dm32`)

| ID | Check | Status | Notes |
|---|---|---|---|
| DM-1 | Open/close the CH340 port never keys PTT | BLOCKED | the repository's HW-D1 (host TNC never validated) |
| DM-2 | GET_INFO / GET_STATUS v3 decode | SIMULATION_VERIFIED | Phase 10 simulated peer |
| DM-3 | Arm request → operator confirms → SMS sent → second radio receives | SIMULATION_VERIFIED; BLOCKED on hardware | |
| DM-4 | Received SMS with correct SRC | SIMULATION_VERIFIED | |
| DM-5 | Voice, location, channel busy, RSSI | NOT_IMPLEMENTED | needs firmware changes F1–F4 ([FIRMWARE_HANDOFF](../integration/FIRMWARE_HANDOFF.md)) |

## Voice verification levels (kept separate on purpose)

| Level | Meaning | Status |
|---|---|---|
| Conversion | OGG/Opus/WAV/any ffmpeg input ⇄ 8 kHz PCM ⇄ OGG/Opus | HOST_VERIFIED |
| Codec interoperability | PCM → Codec 2 (libcodec2) → PCM, 3200 and 1600 | HOST_VERIFIED with libcodec2 1.2. Not compared with a DM32's own Codec 2 output |
| Framing | Codec 2 frames → M17 stream frames (LSF, LICH, FN, EOS) → IQ → decoder → same bytes | HOST_VERIFIED, SYNTHETIC IQ (3200: 800/800 B, 1600: 400/400 B) |
| RF | over the air to and from a real radio | **BLOCKED, not claimed** |

## Telegram

| ID | Check | Status |
|---|---|---|
| TG-1 | Commands, routing, auth, rate limit, outbox, live location against `MockTransport` | HOST_VERIFIED |
| TG-2 | A real bot with a real token | BLOCKED (no real credentials may be used in this session) |

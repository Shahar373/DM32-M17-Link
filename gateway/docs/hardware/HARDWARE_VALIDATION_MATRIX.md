# Hardware validation matrix: vehicle gateway

This session had **no access** to a Raspberry Pi, a radio, an SDR or Telegram. Every row is therefore one of the
statuses below. The hardware evidence so far is two operator reports, below: 2026-12-22 (this gateway with the RSP1B, no files yet)
and 2026-12-17 (the operator's **laboratory scripts**, not this gateway). A row becomes HARDWARE_VERIFIED or PI_VERIFIED only with the operator's recorded evidence: date,
unit, setup, log or capture.

**Statuses:**

| Status | Meaning |
|---|---|
| NOT_IMPLEMENTED | no code yet |
| IMPLEMENTED | code exists, not run |
| SIMULATION_VERIFIED | passed in the simulator or with a simulated device |
| HOST_VERIFIED | passed on the development machine (x86_64), including SYNTHETIC IQ/audio |
| PI_VERIFIED | passed on a Raspberry Pi |
| HARDWARE_VERIFIED | passed with real radio/SDR hardware, by this gateway application |
| OPERATOR_REPORTED | the operator says it works with real hardware in this gateway application; no evidence file yet |
| LAB_VERIFIED | passed with real hardware by the operator's laboratory scripts or bridge (not this gateway); operator-reported, files not yet attached. Proves the physical path, not the gateway code. The operator classifies the short half-duplex demonstration (LAB-10…LAB-14) as HARDWARE_VERIFIED for the independent lab bridge; in this matrix it keeps the LAB tag so it is never read as a result of the gateway application |
| BLOCKED | cannot be done in this session |

**Rules for every hardware step** (repository [AGENTS.md](../../../AGENTS.md) and
`docs/architecture/EXPERIMENTAL_RF_GATEWAY.md` (open PR 22)):

- The operator performs it.
- TX only into a dummy load or a licensed, legal test setup, at the lowest power.
- Use the operator's own callsign.
- Nothing is sent automatically after a restart.

## Operator hardware report, 2026-12-22 (RSP1B gateway, operator-reported)

Reported by the operator in the FP2.1 task. No log, capture or screenshot is in the repository and no agent session saw
the hardware, so these rows are **OPERATOR_REPORTED**, not HARDWARE_VERIFIED. The commit that ran on the Pi was not
stated. Synthetic-IQ and simulator tests are separate evidence and do not add to these rows.

Setup: Raspberry Pi 5 `oldsdr` (Debian 13 ARM64, Python 3.13), SDRplay RSP1B, receive only; field handheld `SHAHAR-1`,
gateway callsign `SHAHARG1`; systemd user service; private Tailscale Serve. No Pluto available.

| ID | Check | Status |
|---|---|---|
| RSP-1 | the gateway application receives SMS off the air | OPERATOR_REPORTED |
| RSP-2 | live voice | OPERATOR_REPORTED |
| RSP-3 | live GPS position | OPERATOR_REPORTED |
| RSP-4 | DT1 device report | OPERATOR_REPORTED |
| RSP-5 | runs as a systemd user service, reached through Tailscale Serve | OPERATOR_REPORTED |

To promote a row: attach the service log, `/api/v1/radio` output and the commit (`git rev-parse HEAD`).
**Still nothing verified for the DM32 cable path** ([DM32_BRINGUP](DM32_BRINGUP.md)); no TX.

## Operator hardware report, 2026-12-17 (LAB_VERIFIED, not the gateway)

Reported by the operator; the evidence files (logs, captures, script versions) are **not yet in the repository**. Each
row says what was run. Nothing here is a claim about this gateway application, and nothing is a claim of continuous
bidirectional operation.

Setup: Raspberry Pi 5 (4 GB, Debian 13 arm64, hostname `oldsdr`), ADALM-PLUTO Rev.C (firmware v0.32), pyadi-iio 0.0.17,
direct IIO connection, DM32-UV running RC1. No Windows computer took part in signal processing.

| ID | Check | Status | Missing for the evidence file |
|---|---|---|---|
| LAB-1 | DM32 → Pluto → Pi → Telegram: real Hebrew messages delivered | LAB_VERIFIED | script name and version, log, the RX frequency correction used, rx gain and mode |
| LAB-2 | Telegram → Pi → Pluto → DM32: a real message received and confirmed by the operator | LAB_VERIFIED | script, log, TX attenuation, the TX frequency correction used, load or antenna, power |
| LAB-3 | Reception reliability: 10 of 10 Hebrew messages decoded | LAB_VERIFIED (a count of 10, no confidence interval; it says nothing about weak signals, other stations or a busy channel) | the 10 messages and their decode log |
| LAB-4 | Direct pyadi-iio reception at 1 MSPS | LAB_VERIFIED | sample-loss or buffer-overrun counts, if kept |
| LAB-5 | One physical TX burst of 242000 encoded IQ samples | LAB_VERIFIED. For scale only, SYNTHETIC: this gateway's modulator makes 241666 samples at 1 MS/s for a 35-character Hebrew text, so the size agrees with a short text (not proof of identical content) | the TX spectrum if captured |

**Not validated (state this wherever the results are quoted):**

| ID | Check | Status |
|---|---|---|
| LAB-6 | Half-duplex switching by the lab bridge | see LAB-10…LAB-14 below: a **short, supervised** demonstration (3 TX cycles); long-term operation NOT VALIDATED |
| LAB-7 | The production gateway application on the Pi (service, API, queue, Telegram bot, TX gate, scheduler) | NOT VALIDATED |
| LAB-8 | Long-term reliability, soak, production readiness | NOT VALIDATED; do not claim it |
| LAB-9 | Voice over RF, location, and **automatic delivery acknowledgements** (the lab bridge has none) | NOT VALIDATED |

### Short supervised half-duplex demonstration by the lab bridge (operator-reported, later 2026-12-17)

Setup: the same Pi 5 and Pluto Rev.C (pyadi-iio 0.0.17), DM32-UV on RC1, the **real Telegram Bot API**, no Windows computer
in the path. This is the operator's independent laboratory bridge script; it is **not** the production gateway.
Single frequency, half-duplex, listen before talk; full duplex is out of scope.

| Parameter | Lab value |
|---|---|
| Channel | 431850000 Hz |
| RX sample rate / TX sample rate | 1000000 / 1200000 |
| RX LO offset | −50000 Hz |
| TX frequency correction | +3600 Hz (hardware-specific to this Pluto; **not** a default) |
| RF bandwidth | 200000 Hz |
| RX gain | manual, 40 dB |
| AFC | enabled |
| Noise reference | local, 18–35 kHz |
| Listen before talk | enabled |

| ID | Result | Status |
|---|---|---|
| LAB-10 | 4 real DM32 messages decoded; 4 Telegram API deliveries accepted (accepted by the API; not read receipts) | LAB_VERIFIED (HARDWARE_VERIFIED for the lab bridge) |
| LAB-11 | 3 Telegram-originated messages received and encoded; 3 physical TX submissions completed | LAB_VERIFIED |
| LAB-12 | 3 automatic returns to RX; real DM32 reception after every TX; no queue expiry, no persistent busy-channel lock, no process restart, no manual step between messages | LAB_VERIFIED (3 cycles: not a soak) |
| LAB-13 | TX function time: 1669, 1654, 1684 ms (mean 1669 ms). This is the time of the TX function only, **not** the complete RX recovery interval | LAB_VERIFIED (3 samples; no distribution) |
| LAB-14 | Finding: a local noise-floor estimate plus **manual** RX gain removed the persistent busy-channel behaviour seen earlier, in this short experiment. The earlier AGC hypothesis is still under investigation | observation, not a root cause |

What this does **not** show: long-term reliability, automatic delivery acknowledgements (addressed ACKs, bounded retries and
duplicate suppression are the selected architecture, not demonstrated here), production readiness, voice, location, or the
gateway application. Three cycles say nothing about drift, load, weak signals, other stations or a busy band.

What the reports move in the Pluto table below: PL-1, PL-2, PL-4 and the half-duplex step are now shown **physically** by the lab path; each
still needs the same check run through the gateway before it can be HARDWARE_VERIFIED (see
[LAB_PATH_INTEGRATION](../integration/LAB_PATH_INTEGRATION.md)).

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
| PL-1 | Open with pyadi-iio, read RX, no TX | LAB_VERIFIED (LAB-4: pyadi-iio 0.0.17, 1 MSPS, direct IIO); gateway: IMPLEMENTED, not yet run on the Pi | unit tests use a fake device only; run `PlutoDevice` through the gateway (PL-14) |
| PL-2 | Receive an M17 SMS from a DM32 (stock RC1) | LAB_VERIFIED (LAB-1, LAB-3: 10/10 Hebrew messages); gateway: not yet run on the Pi | the correction value the lab used must be recorded; the +3600 Hz seen on one lab Pluto is **not** a default |
| PL-3 | TX into a dummy load at −30 dB attenuation; spectrum check with the RSP1B | BLOCKED | `tx_enabled = true` + admin arm required |
| PL-4 | A DM32 receives an SMS sent by the gateway | LAB_VERIFIED for the lab path (LAB-2, LAB-5); **gateway TX not yet run** | the lab scripts (`telegram_to_m17.py`, `telegram_rc1_once.py`) are still not in the repository; compatibility with the gateway is **not assumed** until PL-14/PL-15 pass |
| PL-5 | RX blanking during own TX (no self-decode) | IMPLEMENTED | |
| PL-6 | TX LO powered down and attenuation −89.75 dB between bursts | IMPLEMENTED | measure leakage with the SDR |
| PL-7 | Carrier offset readout (`health.modem.carrier_offset_hz`) agrees with an external measurement of a DM32 | IMPLEMENTED (SYNTHETIC: +3600 Hz read as +3554 Hz) | measurement only, never applied |
| PL-8 | A 30 s voice burst stays under `MemoryMax=600M` on the Pi | HOST measured 392 MB peak RSS (x86_64) | Pi value unknown; `max_tx_iq_mb` refuses larger bursts |
| PL-9 | The Pluto is refused while another program holds its device lock | HOST_VERIFIED with a fake device | check with `m17link_sdr run` holding the same Pluto |
| PL-10 | Receiver selection (contract v1.1): `[radio] receiver = "baseline"` is the default; `"modem"` (PR #27 ModemReceiver, AFC ±8 kHz, `offset_total_hz`) is opt-in until SDR-PL-01…05 pass; a modem failure falls back to baseline (G2–G4) | HOST_VERIFIED, SYNTHETIC IQ (both receivers; ±5 kHz station decoded and reported; constructor and run-time fallback) | `health.modem.receiver_selection` (requested, active, fallbacks, last_fallback) |
| PL-11 | Listen before talk: unknown, stale or inconsistent channel state = no transmission (G1) | HOST_VERIFIED; SIMULATION_VERIFIED (12 h run) | channel state before/during/after a DM32 call |
| PL-12 | RF bandwidth (G6): stays 200 kHz by default (SDR RF_BANDWIDTH_REVIEW: no change until SDR-PL-04 is measured); `rx_rf_bandwidth_hz` / `tx_rf_bandwidth_hz` are configurable and `check-config` notes a channel near the filter edge | HOST_VERIFIED with a fake device (default and a configured value reach the device) | SDR-PL-04: filter floor at 200, 250 and 400 kHz, receive only |
| PL-13 | TX burst edges ramped with m17link_sdr `shape()` (G5), same level | HOST_VERIFIED (equal to `shape()`), SYNTHETIC | spectrum of one burst into a dummy load |

| PL-14 | The gateway (`backend = "pluto"`, `tx_enabled = false`) receives the same DM32 Hebrew messages that LAB-1 received, and forwards them to the (mock or the operator's own test) Telegram chat, using the opt-in `oldsdr-lab.toml` profile (ModemReceiver, AFC, manual gain 40 dB) | NOT RUN: first gateway-on-Pi hardware step; procedure in [RX_ONLY_CHECKLIST](RX_ONLY_CHECKLIST.md); compare with the lab result message by message | `radio.json`, `receiver.json`, the messages |
| PL-15 | The gateway transmits one SMS (armed, lowest power, dummy load or a legal test setup) and the DM32 shows it | NOT RUN: needs PL-14 first; the TX gate stays on | arm record, TX log, DM32 screen |
| PL-17 | Idle channel does not read persistently busy on the gateway with the profile's receiver and manual gain (the lab's earlier false-busy symptom, LAB-14); the noise-reference fix is owned by the SDR session | NOT RUN | `receiver.json` x3 over 60 s |
| PL-18 | Half-duplex timing summary after at least 20 cycles (`timing.json`): receiver blind time, full RX recovery, end to end | NOT RUN: instrumentation implemented and tested on the simulator and a fake Pluto only | `timing.json` |
| PL-16 | Half-duplex switching through the gateway: receive, one transmit, receive again, 20 cycles; no self-decode, no stuck TX, receiver recovers | NOT RUN. The lab bridge did 3 cycles (LAB-12); the gateway has none | counters `blanked_samples`, `rx_invalid`, TX count, channel state after each cycle |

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
| DM-5 | Voice, location, RSSI | NOT_IMPLEMENTED | needs firmware changes F2–F4 ([FIRMWARE_HANDOFF](../integration/FIRMWARE_HANDOFF.md)) |
| DM-6 | Channel state from firmware F1 (`channel_busy`, `rx_active`); without F1 (RC1) the channel is unknown and the gateway does not transmit (G1) | SIMULATION_VERIFIED (peer_sim with and without F1) | an RC1 DM32 therefore cannot transmit through the gateway |
| DM-7 | Line discipline: no write while the radio sends, slow polling ([DM32_LINE_DISCIPLINE](../integration/DM32_LINE_DISCIPLINE.md)) | SIMULATION_VERIFIED (a 40 ms unsolicited stream: 0 writes) | H3 latch test by the operator |

## Autonomous session (G16)

| ID | Check | Status |
|---|---|---|
| AU-1 | Explicit, bounded activation; every end condition; queue held at the end; never resumed after restart | SIMULATION_VERIFIED (28 unit tests, browser test, 12 h run) |
| AU-2 | Refused on every physical backend (`physical_autonomy_not_authorized`, code constant) | HOST_VERIFIED |
| AU-3 | Unattended transmission through a physical radio | **NOT AUTHORIZED**; not to be tested |

Operator evidence form: [OPERATOR_EVIDENCE.md](OPERATOR_EVIDENCE.md), collected with
`deployment/raspberry-pi/collect-evidence.sh`.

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

## DM32 session policy and Pi installation (this round; HOST / SIMULATION only)

| ID | Check | Status | Notes |
|---|---|---|---|
| DM-8 | A status older than 3 s does not drop `armed`; no TX during a received call; rights lapse after 30 s of host silence or a restart and need a newer armed status; one keepalive after a call inside 2 s | SIMULATION_VERIFIED | `tests/unit/test_dm32_session.py` (fake clock + virtual radio + injected cable fault). Hardware H2b/H7/H8 (`docs/post-rc1/SESSION_HOLD_AND_PTT_LINE.md` §6): not run |
| DM-9 | A radio without capability bit 11 produces a visible warning | SIMULATION_VERIFIED (unit) | |
| PI-9 | `install.sh --profile oldsdr-sim` under a test root; profiles load and keep the safety defaults | HOST_VERIFIED | `deployment/test-dry-run.sh`, `tests/unit/test_oldsdr_profile.py`. Not run on the Pi |
| SDR-C13 | `floor_estimator` pass-through, `notify_gain_change()` after gain writes, `afc` floor diagnostics, G1 unchanged (contract v1.3) | HOST_VERIFIED against the SDR branch tree (66 tests) | SDR PR #34 not merged at the time; hardware PL-17 open |
| ENDUR-1 | 12 h simulated endurance | **NOT_COMPLETED** | interrupted twice by container restarts (5.0 h, 4 min); to run on the Pi |

## Reliable messaging (Gateway side), voice engine and release tooling (this round; HOST / SIMULATION only)

| ID | Check | Status | Notes |
|---|---|---|---|
| REL-1 | Unknown peer: one probe, never repeated; receipt proves the capability; old peer demoted to plain after 2 misses; operator word not overruled | SIMULATION_VERIFIED | `tests/unit/test_reliable_gateway.py` |
| REL-2 | Lost receipt: repeat with the same wire id and bytes, peer shows it once, repeat acknowledged "duplicate"; bounded at 3 transmissions; a late receipt still counts | SIMULATION_VERIFIED | simulated peers only |
| REL-3 | Single retry owner (backend owner "radio"/"none" never repeats; owner re-checked; one window = one repeat; restart never repeats; receipt withdraws a queued repeat) | SIMULATION_VERIFIED | |
| REL-4 | Receiver role: one receipt per copy (0 then 1), never broadcast / other destination, TX gate applies, bounded queue | SIMULATION_VERIFIED | |
| REL-5 | A receipt or a VD text over RF; an acknowledged exchange between the Gateway and a real radio | **NOT_VERIFIED** (no physical backend sends VD/ACKREQ; R-TX-1, R-SDR-1, Q1) | |
| VOI-1 | Real `m17link_dv` through `VoiceService`: Telegram voice to radio frames and back to OGG; DM32 live call to Telegram voice; key click ignored; rejections; TX gate holds voice | SIMULATION/SYNTHETIC_VERIFIED against the PR #39 head | skipped while `datavoice/` is not in the tree |
| VOI-2 | G-1: Codec 2 1600 and 3200 through the real datavoice, modulator, demodulator and scheduler: frame counts, audio duration, RF duration, scheduler occupancy, `max_voice_tx_seconds` | SIMULATION/SYNTHETIC_VERIFIED | `tests/unit/test_voice_modes_real.py` (9), `tests/datavoice` integration |
| REL-7 | Reliable messaging through the real SDR modem path: ACK before/after the timeout, lost and duplicate ACK, duplicate message, busy/UNKNOWN channel, restart with a pending delivery, voice and inbound GPS while pending, legacy radio, unsupported physical backend | SIMULATION/SYNTHETIC_VERIFIED | `tests/integration/test_reliable_air.py` (16), `tests/unit/test_reliable_adapters.py`; the receipt hand-over is mocked until R-SDR-1 |
| VOI-3 | G-3: received voice records carry missing frames / loss (`lost`, `engine_lost`, `untrusted`, `rx`) | SIMULATION/SYNTHETIC_VERIFIED | `tests/unit` voice tests; PR #44 strict xfail XPASSes in the composite |
| REL-8 | Real SDR receipts (PR #48): wire metadata, `ack` event, `vd_repeats` suppress/report, acknowledged exchange, lost receipt, duplicate/late/wrong-station/unknown-id | SYNTHETIC_VERIFIED against the PR #48 head | `tests/integration/test_reliable_sdr_real.py` (6); skipped without PR #48 |
| REL-9 | Busy channel does not consume a reliable attempt; never-sent message EXPIRES; `receipt_missing` in the browser | SIMULATION_VERIFIED | `test_busy_deferral.py`, browser `receipt_missing` (EN desktop, HE mobile) |
| DM32-1 | DM32 management view: identity, role, session, channel, reliable owner, inbound metadata, GPS, voice, RSSI, health; unsupported features explicit; static config validation; SIMULATED DM32 | SIMULATION_VERIFIED | `test_dm32_mgmt.py`, `test_api_dm32.py`, browser "DM32 management"; hardware NOT_VERIFIED |
| FLD-1 | Single field handheld default destination, other stations not attributed to it | SIMULATION_VERIFIED | `test_field_handheld.py`, `test_api_field.py` |
| REL-6 | `run-endurance.sh` detached start, progress, interrupted run keeps evidence, no directory reuse (stub runner) | HOST_VERIFIED | `tests/unit/test_run_endurance_sh.py`; the real 12 h run is ENDUR-1 |


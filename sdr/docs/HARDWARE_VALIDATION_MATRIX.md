# SDR modem: hardware validation matrix

Status (2026-12): **Stage A of `sdr/pi/rx_validate.sh` has been run by the operator on a physical Raspberry Pi 5 with
synthetic IQ** (PI_VERIFIED, see [PI5_STAGE_A.md](PI5_STAGE_A.md)). **The first physical reception is also operator-reported** (DM32 RC1 -> M17 RF -> ADALM-PLUTO -> Raspberry Pi 5 ->
`ModemReceiver` -> one Hebrew SMS; see [PLUTO_IIO_RECEPTION.md](PLUTO_IIO_RECEPTION.md)). A later operator report adds
both directions with a single Pluto and the Pi 5, **each validated independently by laboratory scripts** (see
PLUTO_IIO_RECEPTION.md, "Operator report 2"). **Latest operator report (HARDWARE_VERIFIED, short supervised laboratory
demonstration, independent lab bridge script only):** continuous single-frequency half-duplex on one Pluto Rev.C +
Pi 5 (see "Operator report 3" below). Still **not verified**: the production Gateway application on the Pi, calibration,
RF voice, sensitivity, long-term reliability, delivery acknowledgements, production readiness, and the SDRplay. The development sessions
had no hardware and transmitted nothing.

- Every row says what has been shown without hardware: SYNTHETIC, FILE_REPLAY, HOST, ARM64_CI.
- Every row also says what a physical test must still show.
- The step-by-step procedures (in Hebrew) are in [LAB_VALIDATION_HE.md](LAB_VALIDATION_HE.md).

Labels: NOT_IMPLEMENTED, IMPLEMENTED, SYNTHETIC_VERIFIED, FILE_REPLAY_VERIFIED, HOST_VERIFIED, ARM64_CI_VERIFIED,
PI_VERIFIED, HARDWARE_VERIFIED, BLOCKED.

## Classes of test

| Class | RF emission | Who emits | Needs |
|---|---|---|---|
| **R0** | none | nobody | the Pluto connected, antenna port terminated (50 Ω) |
| **R1** | yes, from the operator's own licensed radio (DM32) | the operator | a dummy load or attenuated cable path, the operator's licence, the DM32's own normal operation |
| **T** | yes, from the Pluto | the gateway (never `m17link_sdr`) | `tx_enabled`, the gateway's arming procedure, a dummy load and attenuators, a second receiver to observe it, the operator's licence |

**R0 and R1 tests never transmit from the Pluto.** `m17link_sdr` cannot transmit: `hw/pluto.py` refuses TX unless
`allow_tx=True` **and** `arm()` was called, and no CLI command sets either. T tests run through the gateway.

## Matrix

| ID | Class | What it validates | Status now | Gateway / other IDs |
|---|---|---|---|---|
| SDR-PL-01 | R0 | Installation and `doctor` on the lab machine (Windows/Pi): one package copy, native library, Codec 2 | HOST_VERIFIED (Linux, clean venv); **PI_VERIFIED on the Pi 5 (Stage A, `doctor` exit 0, 25/25 compatibility checks)**; Windows lab machine not run | K18 |
| SDR-PL-02 | R0 | `hw-inspect`: read-only identity, capabilities, configuration checks of a real Pluto | IMPLEMENTED; SYNTHETIC_VERIFIED with the fake IIO device (41 tests). **Operator-reported on a real Rev.C (fw v0.32): it ran, and it wrongly listed 1 MS/s as unsupported (the device lists 2083333 S/s as its minimum without a FIR). Capability logic corrected (FIR-aware; API minimum 521 kS/s per the pyadi-iio source; only 1 MS/s verified), HOST_VERIFIED with the fake only, not re-run on the device** | PL-1 |
| SDR-PL-03 | R0 | Idle noise capture: activity IDLE, noise floor, no false sync, telemetry, overflow behaviour | SYNTHETIC_VERIFIED (noise → IDLE, 0 false detections in 2 × 1 h endurance) | PL-1, SP-3 |
| SDR-PL-04 | R0 | Channel position in the analog passband (`rf_bandwidth` vs `lo_offset`), DC spike distance | IMPLEMENTED (`validate()` rule); not measured | G6, PL-1 |
| SDR-PL-05 | R1 | Frequency offset of the RX path from a DM32 M17 burst → calibration profile (per serial) | IMPLEMENTED; SYNTHETIC_VERIFIED (`calibration-report` −9 Hz on a 0 Hz fixture) | PL-2 prerequisite |
| SDR-PL-06 | R1 | Hebrew / English / mixed SMS from a DM32 decoded exactly; baseline vs modem on the same recording | SYNTHETIC_VERIFIED, FILE_REPLAY_VERIFIED (synthetic SigMF). **Operator-reported HARDWARE reception: first one Hebrew SMS (`בדרך`), then 10/10 Hebrew messages decoded (DM32 RC1 / DM32-UV, Pluto Rev.C, Pi 5, lab script path); DM32 -> Pluto -> Pi -> Telegram delivered real Hebrew messages. 10/10 is a small sample (95 % Wilson lower bound about 72 %), at one unmeasured signal level: not a sensitivity or long-term reliability figure. No baseline-vs-modem comparison on the same real recording yet** | PL-2, DM-4, SP-3 |
| SDR-PL-07 | R1 | Channel activity on a real channel: IDLE, M17_DETECTED (DM32), OTHER_ACTIVITY (FM), stale → busy | SYNTHETIC_VERIFIED; thresholds not tuned on air | G1, G4 |
| SDR-PL-08 | R1 | Relative sensitivity: success rate against a calibrated step attenuator | NOT run. Only relative dB unless the attenuators and the source level are calibrated | — |
| SDR-PL-09 | R1 | DM32 voice (3200) received: frame map, missing/duplicate counts, audio by ear | SYNTHETIC_VERIFIED (golden bit-exact) | — |
| SDR-PL-10 | R0/R1 | Raspberry Pi benchmark and a 1-hour live run (`run --receiver modem`) | **PI_VERIFIED for Stage A (synthetic IQ on the physical Pi 5): throughput, 1 MS/s real-time, 602.7 s endurance.** Live: operator-reported 999966 S/s measured over 10 s / 306 buffers from the Pluto on the Pi (streaming only); the 1-hour live run is pending | Pi validation |
| SDR-PL-11 | R1 | Recording → replay determinism: the same recording decodes the same way twice, on two machines | FILE_REPLAY_VERIFIED (synthetic) | SP-3 |
| SDR-PL-12 | T | TX waveform into a dummy load, observed by a second SDR: ramp, OBW, deviation, out-of-band energy | SYNTHETIC_VERIFIED (analyzer). Operator-reported: one physical single-burst transmission (242 000 encoded IQ samples) by a lab script; ramp/OBW/deviation/out-of-band **not measured** | PL-3, PL-6, SP-4 |
| SDR-PL-13 | T | A DM32 receives a Hebrew SMS sent through the gateway with the shaped burst | **Operator-reported HARDWARE: Telegram -> Pi -> Pluto -> DM32, a real message received and confirmed by the operator, via a laboratory script (not the production gateway application, not this package's shaped-burst code unless the operator says so). Through the production Gateway: NOT verified** | PL-4, DM-3 |
| SDR-PL-14 | T | Half duplex: no self-decode during own TX; RX recovers; RX→TX→RX switching time measured | IMPLEMENTED (state machine, 20 tests). **HARDWARE_VERIFIED, short supervised laboratory demonstration (operator-reported, independent lab bridge script, NOT the production Gateway):** 3 TX cycles, each followed by an automatic return to RX and real reception, TX function 1669 ms average (1669/1654/1684 ms, TX function only, not the end-to-end RX recovery interval), no queue expiry, no persistent busy lock, no restart, no manual intervention. **Not verified:** long-term reliability, the full RX-recovery interval, production Gateway | PL-5 |
| SDR-PL-15 | T | TX frequency correction sign and size: the DM32/second SDR measures the Pluto's carrier | IMPLEMENTED (sign test); not measured | PL-2/PL-3, G8 |

## Mapping to the gateway's IDs

| Gateway ID | Covered by |
|---|---|
| PL-1 (open with pyadi-iio, read RX, no TX) | SDR-PL-02, SDR-PL-03, SDR-PL-04 |
| PL-2 (receive an M17 SMS from a DM32) | SDR-PL-05 → SDR-PL-06 |
| PL-3 (TX into a dummy load, spectrum check) | SDR-PL-12, SDR-PL-15 |
| PL-4 (a DM32 receives an SMS from the gateway) | SDR-PL-13 |
| PL-5 (RX blanking during own TX) | SDR-PL-14 |
| PL-6 (LO powered down between bursts) | SDR-PL-12 (leakage between bursts) |
| SP-3 (RX from a lab IQ file) | SDR-PL-06, SDR-PL-11 |
| SP-4 (TX through the Pluto) | SDR-PL-12, SDR-PL-13 |
| DM-3 / DM-4 | SDR-PL-13 / SDR-PL-06 |
| SP-1, SP-2, DM-1, DM-2 | not SDR-modem tests (SDRconnect/Soapy source, DM32 serial). Unchanged |

## Order

1. SDR-PL-01 to SDR-PL-04 (R0). Stop on any failure.
2. SDR-PL-05, then SDR-PL-06, SDR-PL-11, SDR-PL-07, SDR-PL-09, SDR-PL-08, SDR-PL-10 (R1).
3. T tests only after every R test passed, with the gateway's own PL-3 procedure. SDR-PL-12 first, then SDR-PL-15,
   SDR-PL-14 and SDR-PL-13.

`PI_VERIFIED` means the software ran on the physical Pi with synthetic or replayed IQ. It says nothing about the
Pluto, the SDRplay, an antenna or RF sensitivity.

Only after a pass may a row say HARDWARE_VERIFIED, and then only for the device serial, firmware, host and cabling
in its evidence.

## Operator report 3: continuous single-frequency half-duplex (HARDWARE_VERIFIED, short supervised laboratory demonstration)

Operator-reported; applies to the independent laboratory bridge script, **not** to the production Gateway.

Configuration: Raspberry Pi 5 4GB (Debian 13 ARM64, hostname oldsdr), ADALM-PLUTO Rev.C, pyadi-iio 0.0.17, DM32-UV RC1,
real Telegram Bot API, no Windows computer in the path. Channel 431 850 000 Hz; RX 1 MS/s, TX 1.2 MS/s; RX LO offset
-50 000 Hz; TX correction +3600 Hz (an operator-measured laboratory value, not a default of this package); RF bandwidth
200 kHz; RX gain manual 40 dB; AFC on; local noise reference 18-35 kHz; listen-before-talk on.

Results: 4 real DM32 messages decoded and 4 Telegram API deliveries accepted; 3 Telegram-originated messages received and
encoded; 3 physical TX submissions completed; 3 automatic returns to RX with real reception after every TX; no queue
expiry, no persistent busy-channel lock, no process restart, no manual intervention between messages. TX function time
1669, 1654, 1684 ms (mean 1669 ms); this is the TX function only, not the complete end-to-end RX recovery interval.

Findings: the local noise-floor reference together with manual RX gain removed the previously observed persistent busy
channel in this short experiment. The earlier AGC hypothesis remains under investigation (the AGC and the reference
are confounded in this run). Why the wide reference failed and what replaces it: [NOISE_FLOOR_ESTIMATOR.md](NOISE_FLOOR_ESTIMATOR.md)
(the 18-35 kHz reference is also blind when a neighbouring channel is occupied; SYNTHETIC).

Not claimed: long-term reliability, automatic delivery acknowledgements, production readiness, full duplex (out of scope),
the production Gateway. Selected architecture: single-frequency half-duplex, listen before talk, addressed delivery
acknowledgements, bounded retries, duplicate suppression.

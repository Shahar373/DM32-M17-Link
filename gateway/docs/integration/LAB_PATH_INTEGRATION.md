# Integrating the operator's proven laboratory path into the gateway

**Status of this page: a plan and a checklist. Nothing here was run on hardware by this gateway.**
Evidence labels: LAB_VERIFIED = the operator's laboratory scripts on real hardware (operator-reported); HOST and
SYNTHETIC = this development machine; the gateway on the Pi is NOT VALIDATED.

## 1. What the operator proved (2026-12-17)

One ADALM-PLUTO Rev.C (firmware v0.32) on a Raspberry Pi 5 (Debian 13 arm64, hostname `oldsdr`), pyadi-iio 0.0.17,
direct IIO, a DM32-UV on RC1. No Windows computer in the signal path.

- DM32 → Pluto → Pi → Telegram: real Hebrew messages delivered; 10 of 10 decoded.
- Telegram → Pi → Pluto → DM32: one real message received and confirmed.
- pyadi-iio reception at 1 MSPS, and one physical TX burst of 242000 encoded IQ samples.

Each direction was first proven on its own. A later, short supervised demonstration by the operator's lab bridge ran
single-frequency half-duplex with listen before talk and the real Telegram Bot API: 4 DM32 messages decoded, 4 Telegram
deliveries accepted, 3 Telegram messages transmitted, 3 automatic returns to receive, with real reception after every
transmission and no manual step between messages (matrix LAB-10…LAB-14). **Not proven:** long-term reliability, automatic
delivery acknowledgements, production readiness, and anything about the gateway application on the Pi. The selected
architecture is single-frequency half-duplex; full duplex is out of scope. The matrix rows are
[LAB-1…LAB-9](../hardware/HARDWARE_VALIDATION_MATRIX.md).

## 2. What is already the same in the gateway

These are facts about this repository's code, not about the lab scripts (which are not in the repository and which this
session has not read).

| Item | Gateway (`radio/pluto`, `radio/modem.py`) | Lab report |
|---|---|---|
| Library and link | pyadi-iio `adi.Pluto(uri)`, `usb:` or `ip:` | pyadi-iio 0.0.17, direct IIO |
| Sample rate | 1 MS/s default | 1 MSPS |
| Receive path | `M17Demodulator`, baseline `Decoder` by default | decoded 10/10 |
| Transmit path | text as an M17 SMS (type 0x05, UTF-8, one NUL); 161666 to 241666 samples at 1 MS/s for short texts (SYNTHETIC) | 242000 samples |
| Safety | `tx_enabled = false`, admin arm, TX gate, airtime budgets, listen before talk, TX watchdog | the lab scripts' own procedure |

## 3. Lab values against the gateway's (filled in from the operator's second report)

The lab scripts are not in the repository and nothing about them is assumed beyond what the operator reported. A
different value is not a bug: it is a question for the next step. Lab column: the short supervised half-duplex
demonstration (see the matrix, LAB-10…LAB-14).

| Parameter | Gateway | Lab | Note |
|---|---|---|---|
| Channel | `frequency_hz`, default 433475000 | 431850000 Hz | configuration only |
| RX sample rate | `pluto.sample_rate`, 1000000 | 1000000 | same |
| **TX sample rate** | the same `pluto.sample_rate` (one value for the device and the modulator) | 1200000 (then back to 1000000 for RX) | differs; a historical choice per the operator, not a requirement. See D1 |
| RX LO offset | `lo_offset_hz` (default 100000; RX tuned that far below the channel) | `rx_lo = FREQ - 50000` (readback 431799998 Hz) | the same as `lo_offset_hz = 50000`; no sign conflict (operator-confirmed). Set in the oldsdr profile only |
| TX frequency correction | `tx_freq_correction_hz = 0` | +3600 Hz | hardware-specific to this Pluto, never a default; the gateway's sign convention is in `config/example.toml` |
| RX frequency correction | `rx_freq_correction_hz = 0` | not reported | ask the operator |
| RF bandwidth | 200000 | 200000 | same |
| RX gain | default `slow_attack` (AGC), 40 dB | manual, 40 dB | the oldsdr profile sets `manual`; the global default is unchanged. See D2 |
| AFC | opt-in `receiver = "modem"` (baseline has none) | enabled | the gateway's default receiver has no AFC |
| Noise reference | baseline: the decoder's carrier flag; modem: the ActivityDetector's own noise-floor estimate | local, 18–35 kHz | the lab's estimate is its own; not the same code |
| Listen before talk | G1: only a fresh, consistent, known idle report clears the channel | enabled | same intent |
| TX attenuation | `-30 dB` | not reported | ask the operator |
| TX function time | scheduler records TX time | 1669 ms mean (1654…1684, 3 samples) | the lab figure is the TX function only |

## 3a. Operator decisions (2026-12-17) and what they changed

- **D1, sample rate: decided.** No separate RX/TX rate configuration as a production requirement. The lab's 1.0 / 1.2 MS/s
  split is a historical implementation choice, not a hardware requirement. The lab bridge sets `sample_rate` to 1000000 for
  RX, 1200000 for TX, then back to 1000000; its TX function also contains two intentional sleeps (0.5 s after TX
  configuration, 0.6 s after submission): **1100 ms of the 1669 ms mean is sleep.** Order of investigation: (A) a common
  1.2 MS/s, (B) a common 1.0 MS/s, (C) separate rates only on physical evidence. 1.2 MS/s has 250 samples per symbol and an
  integer ratio of 25 to the 48 kHz baseband. The software side is evaluated offline on synthetic IQ in
  [SAMPLE_RATE_EVALUATION](../reports/SAMPLE_RATE_EVALUATION.md); hardware compatibility is **not** claimed from it.
- **D2, gain and receiver: decided.** The initial physical integration uses manual RX gain (40 dB) and the opt-in
  ModemReceiver, in a dedicated profile for `oldsdr` (`deployment/raspberry-pi/profiles/oldsdr-lab.toml`). No global default
  changed. The LO convention is confirmed: the lab's `rx_lo = FREQ - 50000` is `lo_offset_hz = 50000` here, no sign conflict.
- **D3, acknowledgements.** The selected architecture (addressed acknowledgements, bounded retries, duplicate suppression) is
  proposed in [RELIABLE_MESSAGING_PROPOSAL](RELIABLE_MESSAGING_PROPOSAL.md); nothing is implemented, and a broadcast or plain
  SMS is never retried automatically.
- **D4, noise reference.** The permanent fix belongs to the SDR session; see [SDR_DEPENDENCIES](SDR_DEPENDENCIES.md).

## 4. Order of integration (each step keeps every safety control)

1. **Attach the lab evidence** to the repository documents (scripts or their description, logs, the 10 messages,
   the correction values). Until then the matrix says "not yet attached".
2. **PL-14, receive only** (`tx_enabled = false`): the gateway on the Pi receives the same DM32 Hebrew messages and
   forwards them. Telegram stays the mock or the operator's own test chat; the gateway never sends anything by itself.
   Compare with LAB-1, message by message.
3. **Compare** the table in section 3 with the values the gateway used. Change only per-unit settings in the
   operator's own config file, never a default.
4. **PL-15, one transmission**: `tx_enabled = true` and an administrator arming it, lowest power, a dummy load or a
   legal test setup, the operator's own callsign. One SMS, then disarm. Compare with LAB-2.
5. **PL-16, half-duplex switching**: 20 cycles of receive, transmit, receive. This is the first time the gateway's
   blanking, channel-state recovery and TX watchdog meet real hardware. Only after this can anyone say "bidirectional",
   and "continuous" needs a longer run on top (the PL-16 count is a start, not a soak).
6. Only then: Telegram live mode on the Pi (an explicit operator decision), voice, location, the 24 h soak (PI-5).

## 5. Note from the SDR session (information; PR 32, not merged)

- A single Pluto is opened **once**, for receive and transmit together. The gateway does this (one `PlutoDevice`, and
  the device lock refuses a second program, PL-9). Do not run an `m17link_sdr` `pluto_iio` source (receive only) and a
  separate transmit process on the same Pluto while the gateway runs.
- The Pluto lists a minimum sample rate of 2.08 MS/s but accepts 1 MS/s (the SDR session's HAL reports the effective
  minimum, about 65 kS/s). The gateway sets 1 MS/s directly and its configuration allows 521 kS/s and up, so nothing
  changes here. This comes from the SDR session's reading of the operator's report; the gateway has not checked it
  on hardware.

## 6. Open points that this report does not settle

- **Channel state on the Pluto.** With the baseline receiver the channel state comes from the decoder's carrier flag,
  which sees only M17 and is known only while IQ flows (G1: unknown means no transmission). With the opt-in modem
  receiver, an ActivityDetector also sees other activity. Which one to use on the Pi is an operator decision after
  PL-14. (The "RC1 DM32 cannot transmit through the gateway" limit applies to the DM32 KISS backend, not to the Pluto.)
- **The lab scripts' own TX sequence** may differ from the gateway's (guard times, LO handling). PL-15 and PL-16 will
  show whether it matters; no change is made on the strength of a report alone.
- **Autonomous operation** stays simulator-only. A physical unattended session is not authorized, whatever these
  results show.

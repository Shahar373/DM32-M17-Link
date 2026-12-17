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

Each direction was proven on its own, by the lab scripts. **Not proven:** continuous half-duplex switching, the
production gateway on the Pi, and therefore continuous bidirectional operation. The matrix rows are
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

## 3. What must be compared before the gateway can be trusted on the Pi

The lab scripts are not in the repository and nothing about them is assumed. The operator should attach them (or a
description) so each value can be compared. A different value is not a bug: it is a question for the next step.

| Parameter | Gateway default | Lab value (operator to fill in) | Why it matters |
|---|---|---|---|
| RX frequency correction | `rx_freq_correction_hz = 0` | | the +3600 Hz of one lab Pluto is hardware-specific, never a default; sign convention in `config/example.toml` |
| TX frequency correction | `tx_freq_correction_hz = 0` | | the DM32 must decode the gateway's burst |
| LO offset | `lo_offset_hz = 100000` | | where the channel sits in the baseband |
| RX gain mode and gain | `slow_attack`, 40 dB | | decode reliability |
| TX attenuation | `-30 dB` | | the first transmission goes into a dummy load or a legal test setup at the lowest power |
| RF bandwidth | 200 kHz (SDR review) | | unmeasured (SDR-PL-04) |
| RX buffer size | 50 ms | | overruns at 1 MS/s |
| TX buffer | non-cyclic, LO powered down between bursts | | no carrier left on after a burst |
| Burst edges | raised-cosine ramps from `m17link_sdr` `shape()` when present | | one more difference from a raw burst |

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

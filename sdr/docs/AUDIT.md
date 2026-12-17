# SDR modem audit (S0)

Base: `develop` @ `b7d2421` (2026-12-17). Gateway reviewed read-only at `origin/feature/gateway` @ `eacd1df`
(PR open, not merged). The firmware RC1 image and `firmware/upstream.lock` were not touched.

## Components

| Component | Path | Role in the SDR path | Changed here? |
|---|---|---|---|
| M17 core (C) | `core/src/m17_iq.c`, `m17_rx.c`, encoder files | IQ front end (tune, 2-stage decimation, channel filter, FM discriminator, resample to 48 k), RRC, sync fit, soft Viterbi, LICH, packet/stream reassembly, TX symbol generation and FM IQ | no |
| Python bindings | `host/sdk/python/m17link/core.py` | `IqReceiver`, `synth_*_baseband`, `m17_fm_iq`, CRC/Golay/callsign | no |
| SDR receiver package | `sdr/m17link_sdr/` (existing: `decoder.py`, `sources.py`, `runner.py`, `cli.py`, `bridge.py`, …) | sources (SDRconnect, SoapySDR, Pluto RX, file, synthetic), `Decoder` (validation, UTF-8, duplicates), session logs, Telegram bridge | additive only (see below) |
| Gateway radio layer | `gateway/vgw/m17link_vgw/radio/` (feature branch) | `PlutoBackend` (pyadi-iio), `M17Modulator`/`M17Demodulator`, scheduler, `split_sdr` | no (proposals in GATEWAY_SESSION_HANDOFF.md) |
| Codec 2 | built by `tools/scripts/build_codec2.sh` (LGPL, dynamic) | voice encode/decode | no |

## Changes to existing files in `sdr/` (all backward compatible)

| File | Change | Default behaviour |
|---|---|---|
| `decoder.py` | `channel_bw_hz` kwarg (passed to `IqReceiver`); `measure_level` kwarg | unchanged (`0.0` = core default 8 kHz; `True`) |
| `runner.py`, `cli.py` | `run --receiver {baseline,modem}`; `labcli.register` | `baseline` (unchanged) |
| `__init__.py` | version 0.5.0, `provenance()` | — |

Everything else in `sdr/` is new. `tests/sdr` (114 passed, 1 skipped) is unchanged and passes.

## Receive signal chain: measured or assumed

| Stage | Parameter | Source | Status |
|---|---|---|---|
| Pluto RX | 1 MS/s, LO 100 kHz below the channel, `rx_rf_bandwidth` 200 kHz, slow AGC | gateway code | **assumed** (no hardware) |
| Pluto ADC scaling | 12-bit, full scale 2^11 | gateway code, pyadi-iio | assumed |
| Pluto frequency error | +3600 Hz once observed on one lab unit | operator report | **not a default**; per-device profile only |
| Channel filter | 8 kHz (core default) → 6 kHz (modem) | sweep `channel_bw` | measured (SYNTHETIC) |
| AFC range | ±8 kHz (limited by `rate/2 − \|offset\| − 7 kHz`) | code + CFO sweeps | measured (SYNTHETIC) |
| Timing | re-acquired at every sync burst (core) | SRO sweep ±2000 ppm | measured (SYNTHETIC) |
| DM32 TX deviation and frequency error | unknown | — | **unknown**; SDR-PL-05/06 |
| Channel activity thresholds | 3 dB on / 1.5 dB off over the learned floor, 4 ms segments | code | not tuned on air (SDR-PL-07) |

## Findings

| # | Finding | Severity | Where | Action |
|---|---|---|---|---|
| A1 | Baseline decoding collapses for \|CFO\| ≥ 5 kHz (0 % at CNR 8–12 dB); 6 kHz is already 0 % at CNR 12 | high for a Pluto with a large frequency error | core front end (fixed channel filter, no AFC) | `ModemReceiver` AFC (this branch) |
| A2 | The gateway's `channel_busy()` can return `None`, which the scheduler treats as "clear" | high (TX gate) | gateway | G1 |
| A3 | Gateway voice concatenates payloads in arrival order (no FN ordering, duplicates, untrusted frames) | medium | gateway `M17Demodulator` | G3 / `VoiceAssembler` |
| A4 | TX bursts switch on and off without a ramp (−43.8 dBc beyond ±12.5 kHz against −72.8 dBc with a ramp) | medium (spectral, SYNTHETIC) | gateway `_iq_for` | G5 / `modem_tx.shape` |
| A5 | `rx_rf_bandwidth` 200 kHz with the channel 100 kHz off the LO (filter edge) | low–medium, unmeasured | gateway | G6, SDR-PL-04 |
| A6 | No packaging metadata for `sdr/` (gateway K18) | low | `sdr/` | `sdr/pyproject.toml` (this branch) |
| A7 | An installed `m17link-sdr` shadows the checkout copy that `_paths.py` adds | low | packaging | `doctor` reports copies; G7 |
| A8 | A short packet's mean instantaneous frequency is about +340 Hz (data-dependent) | info | — | calibration uses the sync residual, not the mean |
| A9 | pyadi-iio exposes no RX overflow counter; `read(timeout)` ignores its timeout | medium for diagnostics | pyadi-iio | the HAL counts timeouts, errors and reconnects as gaps and reports overflows as unknown (`None`) |
| A10 | The AFC (first version) was pulled by a strong adjacent channel (+40 dB at 12.5 kHz: 72 % vs 97 %) | found and fixed in this branch | `modem_rx.py` | per-bin background; regression test |
| A11 | The AFC treated only `sync` events as lock evidence, so during a long packet or a voice stream it re-estimated every 200 ms, adopted the signal itself as background and applied a wrong estimate to the last frames (the `long_mixed` text failed in 1 of 20 campaign trials at CNR 15) | found and fixed in this branch | `modem_rx.py` | `packet_frame`, CRC-valid LSF and trusted stream frames count as lock; regression test on the failing seed |

Findings A1–A5 and A10 come from sweeps or code reading on this branch. A9 is from reading the pyadi-iio
API and is implemented against the fake device only.

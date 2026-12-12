# SDR decoder (M17Link Core)

A clean-room C11 implementation of the M17 2.2.0 receiver and transmitter. MIT licensed, no dependencies. Codec 2
is optional and loaded at run time.

## Inputs
| Input | API | Notes |
|---|---|---|
| Symbols (−3/−1/+1/+3) | `m17_rx_feed` with sps = 1 | |
| FM discriminator baseband (deviation in Hz, 48 kHz) | `m17_rx_feed`, sps = 10 | Same tap as a radio's discriminator output |
| Complex IQ (any rate; tested 48 k, 240 k, 1.92 M) | `m17_iq_rx_*` | Tune, low-pass, decimate, discriminate, resample to 48 k |
| Synthetic | `m17link gen`, `core.synth_*` | Always tagged synthetic |
| Recordings | `adapters/replay/m17_replay.py` | SigMF datatypes `cf32_le`, `ci16_le`, `ci8`, `cu8`, `rf32_le`, or raw files |
| Live SDR | `adapters/soapy/m17_soapy_rx.py` | Receive only. RSP1B and PLUTO through SoapySDR. HARDWARE_UNVERIFIED |
| WAV | `m17link decode --format wav` | Discriminator audio |

## Receiver
1. Optional RRC matched filter (α = 0.5, span 8).
2. Sync search: least-squares fit of the 8-symbol sync word to the samples. This gives gain, DC offset, timing and
   fit error. Candidates are accepted below a threshold, then confirmed by decoding.
3. Tracking: the timing is refined at each frame's sync, with parabolic interpolation. If a sync is damaged, the
   flywheel coasts for at most two frames, and only frames that pass a quality check are kept.
4. Decoding:
   - de-randomize, de-interleave, de-puncture
   - soft Viterbi
   - Golay for LICH
   - CRC for LSF and packets
5. **Trust.** Stream frames have no CRC. A stream frame is marked `trusted` only if all of these hold:
   - the LICH Golay decode succeeds, its counter is 0–5 and its reserved bits are zero
   - the LICH chunk matches the known LSF, once one is known
   - the Viterbi decoder changed at most 18 type-3 bits
   - the frame number follows on from the last trusted frame

   Untrusted frames are still reported. Studio, the OnAir plugin and the TNC simulator only act on trusted frames.
6. Late entry: an LSF is assembled from six consecutive LICH chunks.

## Statistics: estimated vs measured
- **Estimated raw BER**: the type-3 bits that the Viterbi decoder changed. It is labelled "an estimate, not a
  measurement" in every output.
- **Measured BER**: only with known data, using BERT (PRBS9) frames.
- **CRC**: LSF and packet CRC pass/fail counters.
- **PER**: from known payloads in tests.

## Conformance
- **Official harness** `M17-Project/m17-conformance` f11283b, run through `tests/conformance/run.sh` (Go ≥ 1.24):
  **969 pass, 0 fail, 0 skip, 0 error, 17 info**. Layers 1–5: 608 / 163 / 21 / 57 / 120. Results are in
  `tests/conformance/results/`. Re-run on 2026-12-12 at HEAD with the same totals.
- **Independent implementation:** SP5WWP's `M17_Implementations` (GPL-2.0, run as separate processes, nothing
  linked) at the commits in [CROSSCHECK.md](../development/CROSSCHECK.md). Four checks pass: stream mode in both
  directions at symbol level; packet mode their encoder → our analyzer (48 kHz baseband, and IQ at 240 kS/s 25 kHz
  off centre with noise, FM-modulated by numpy rather than by our core); packet mode our generator → their decoder.
  Voice frames and 1600 voice+data are not cross-checked against another implementation yet. mobilinkd
  `m17-cxx-demod` was not used.

## Recording analyzer (`tools/analyzer/m17analyze.py`)
Receive and decode only, on the shared core (`adapters/replay/m17_replay.py`). One record per transmission:
source, destination, mode (packet, data stream, voice 3200, voice+data 1600, BERT), CAN, encryption and signature
bits (reported, never decrypted), frames, first and last FN, FN gaps, EOS, LICH failures, untrusted frames,
FEC-corrected bits, packets, packet CRC failures, payload bytes, SMS text.

| Output | Option |
|---|---|
| Every decoder event and every transmission, JSON lines | `--jsonl FILE` |
| One row per transmission | `--csv FILE` |
| Payloads: data `.bin`, packets `.bin`, Codec 2 `.c2`, decoded `.wav` (when Codec 2 loads) | `--payload-dir DIR` |
| Retry at the usual SDR rates when nothing decodes | `--rate-scan` |

Inputs: SigMF (RSP1B, PLUTO and OnAir exports with `core:sample_rate` and `core:frequency`), raw `cf32`/`ci16`/
`ci8`/`cu8` IQ, `rf32` baseband. A capture labelled `m17link:synthetic` is reported as SYNTHETIC everywhere.

Tested on SYNTHETIC captures (`tests/integration/test_analyzer.py`): every mode; exports identical to the CLI
decoder; channel offset; a declared rate of 240,000 for a 288,000 S/s capture (no sync, then `--rate-scan` names
288,000); a truncated file (partial last sample trimmed, warning); a damaged burst; empty, noise-only, missing and
rate-less files. Studio's **SDR research** tab runs the same analyzer and exports, and adds a raw-bits view and
voice playback. **No real RSP1B or PLUTO capture has been analysed yet** (hardware gate HW7 in
`docs/release/READINESS_MATRIX.md`).

## Simulation results (synthetic AWGN, not hardware)
From `tools/benchmark/sweep.py` and `tests/simulation/sweep_results.md`. Signal: FM IQ at 48 kS/s; CNR in 9 kHz.

**Packet error rate, 100-byte packets, 40 per point:**

| CNR dB | 4 | 6 | 8 | 10 | 12 | 15 | 20 |
|---|---|---|---|---|---|---|---|
| PER | 1.000 | 1.000 | 0.250 | 0 | 0 | 0 | 0 |

**Frequency offset** −3 … +3 kHz at CNR 20 dB: 20/20 packets at every point.

**BERT after FEC, measured with PRBS9:**

| CNR dB | Bits | Errors | BER |
|---|---|---|---|
| 4 | 108 | 9 | 8.3e-2 |
| 6 | 3574 | 31 | 8.7e-3 |
| 8 | 39176 | 0 | 0 |
| 10 | 39373 | 0 | 0 |
| 12 | 39373 | 0 | 0 |

**False trusted payloads in AWGN** (15 seeds × 60 frames per point):

| CNR dB | Wrong trusted payloads |
|---|---|
| 6 | 35 of 408 |
| 7 | 17 of 831 |
| 8 | 4 of 891 |
| 9 | 0 |
| 10 | 0 |

Below 9 dB, "trusted" is not proof of correctness. Use packet mode or application CRCs for data.

**Noise only:** no trusted output (test_pipeline).

## Performance (host CPU, measured)
Hardware: Intel Xeon @ 2.1 GHz (container, 4 vCPU). Signal: 60.5 s BERT stream. The `m17link decode` CLI runs on
one thread.

| Input | CPU time | Speed | Share of one core | Peak RSS |
|---|---|---|---|---|
| Baseband 48 kHz | 0.25 s | 243× real time | 0.4 % | 14 MB |
| IQ 48 kS/s | 0.41 s | 148× | 0.7 % | 14 MB |
| IQ 240 kS/s | 0.88 s | 68× | 1.5 % | 14 MB |
| IQ 1.92 MS/s (single stage, Phase 3) | 3.2 s | 19× | 5.3 % | 14 MB |

Phase 4 two-stage decimator, wall time including file reading, 15.1 s BERT stream, same machine: 1.92 MS/s 0.57–0.64 s (about 25× real time); 6 MS/s 1.5–2.0 s (about 8–10×). BERT errors 0 in both.

**Processing latency:** one 40 ms frame plus filter delay. Events are emitted when a frame's last symbol arrives.

On a Raspberry Pi 5 these numbers will be lower. **Not measured.**

## Known limitations
- Above 384 kS/s the front end decimates in two stages (wide anti-alias FIR to 192–384 kS/s, then the 8 kHz channel
  filter). Before Phase 4 a single stage capped at 511 taps let a neighbour 25 kHz away and 20 dB stronger block
  decoding at 6 MS/s; now 2.016, 2.4 and 6 MS/s decode next to a neighbour 40 dB stronger (`test_sdr_rates_reject_strong_adjacent_channel`,
  synthetic). Rates up to 100 MS/s are accepted. Not yet run on RSP1B or PLUTO captures (gate HW8).
- No AFC beyond the offset estimate. Offsets of ±3 kHz are tested.
- Tested against 20 % over-deviation followed by hard clipping at ±2600 Hz (all frames trusted). Under-deviation is
  not swept yet.
- Codec 2 1600 audio is not bit-exact across Codec 2 builds. The tests compare bits, not audio.

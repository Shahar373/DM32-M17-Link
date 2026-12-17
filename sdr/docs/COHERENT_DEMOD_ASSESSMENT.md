# Coherent demodulator: assessment before implementation

Status: **assessment only.** No coherent detector is wired into a receiver. Every number below is **SYNTHETIC**
(generated IQ, ideal symbol timing, on the development host); nothing was measured on hardware.

Reproduce: `PYTHONPATH=sdr python sdr/benchmarks/demod_study.py` (≈ 3 min). Results:
[`../results/demod_study/demod_study.json`](../results/demod_study/demod_study.json).

## 1. What M17 puts on the air

The core modulator (`m17_modulate_baseband`) sends 4FSK symbols a ∈ {−3, −1, +1, +3} at 4800 Bd. They are shaped by
the RRC filter (α = 0.5, span 8, energy-normalised taps, area 1.0008 symbol) and drive an FM modulator at 800 Hz per
unit:

  s(t) = exp(j φ(t)),  φ(t) = 2π · 800 · Σ_k a_k ∫ g(τ − kT) dτ,  T = 1/4800.

This is **continuous-phase modulation (CPM)**. Each symbol advances the phase by a·2π·800·T = a·π/3, so the modulation
index is h = 1/3 and the phase at symbol boundaries takes one of 6 values (2π/6 steps). The frequency pulse g is the
RRC, which is **not** time-limited and has negative lobes. The signal therefore has memory: the phase increment in
symbol k depends on the neighbouring symbols.

The core's receiver (and both of our receivers, baseline and modem) is an **FM discriminator**: arg(x[n]·x*[n−1]),
an RRC matched filter on the instantaneous frequency, then slicing at 0 and ±1600 Hz. It is non-coherent: it ignores
the carrier phase and the CPM memory. That makes it robust to frequency offset, phase noise and fading, and simple.
But it has two known weaknesses:

* **FM threshold and click noise.** Below a carrier-to-noise ratio of roughly 10 dB in the discriminator's bandwidth,
  the noise phasor occasionally encircles the origin and the phase jumps by 2π. The output then shows an impulse of
  area 2π, a "click" that corrupts about one symbol. This is the knee of the discriminator's error curve.
* **Lost phase memory.** The discriminator differentiates the phase, which doubles the noise at high frequencies,
  and it decides each symbol alone.

The optimum receiver for CPM in AWGN is **maximum-likelihood sequence detection (MLSE)**: a Viterbi search over the
CPM trellis, with matched filters on the complex signal.

## 2. The trellis the study uses

* Pulse model: the RRC truncated to ±2 symbols (L = 4 symbol intervals) and renormalised to area 1. The tail
  truncation is modelling error that the detector has to absorb; it is part of the result.
* State: the last 3 symbols (4³ = 64) × the accumulated phase (6 values) = **384 states**, 4 branches each.
* Branch metric: Re{Σ r[n] · s*_branch[n]} over the 10 samples of the interval (sps 10 at 48 kS/s). This is the
  correlation with a precomputed waveform W[256 symbol patterns, 10], rotated by the state's phase.
* **D2 `mlse_genie`**: the carrier phase is known. This is an upper bound for this pulse model.
* **D3 `mlse_psp`**: per-survivor processing. Each survivor runs its own second-order phase/frequency loop
  (μ = 0.15, ν = 0.006) on its decision-directed error. The carrier phase is random, and a residual CFO (25 Hz) is
  added.
* **D1 `discriminator`**: the core's chain with ideal gain and DC: a 6 kHz channel LPF, the discriminator, the RRC
  matched filter, and slicing.

All three use ideal symbol timing, so only the demodulation is compared. Es/N0 relates to CNR in 12.5 kHz as
CNR = Es/N0 − 4.16 dB.

## 3. Results

### 3.1 Uncoded symbol error rate (20 000 symbols per point)

| Es/N0 dB | CNR(12.5k) dB | D1 discriminator | D2 MLSE genie | D3 MLSE PSP |
|---:|---:|---:|---:|---:|
| 4 | −0.2 | 0.347 | 0.151 | 0.174 |
| 6 | 1.8 | 0.206 | 0.047 | 0.057 |
| 8 | 3.8 | 0.096 | 0.0105 | 0.0126 |
| 9 | 4.8 | 0.052 | 0.0028 | 0.0036 |
| 10 | 5.8 | 0.0236 | 0.00076 | 0.00086 |
| 11 | 6.8 | 0.0092 | 0.00015 | 0.0002 |
| 12 | 7.8 | 0.0029 | 0 | 0 |

Es/N0 each detector needs (log-linear interpolation):

| target SER | D1 | D2 | D3 | gain D3 vs D1 |
|---|---:|---:|---:|---:|
| 0.1 | 7.89 | 4.70 | 5.00 | **2.9 dB** |
| 0.05 | 9.05 | 5.88 | 6.18 | **2.9 dB** |
| 0.01 | 10.91 | 8.04 | 8.18 | **2.7 dB** |

PSP is within 0.15–0.3 dB of the genie bound, so phase tracking costs little once it has locked.

### 3.2 Coded: the core's rate-1/2 K=5 code (150 frames × 200 bits per point, no puncturing)

The convolutional code is M17's (G1 = 0b11001, G2 = 0b10111), terminated and decoded by soft Viterbi.
"discriminator_soft" uses the **core's bounded soft demapper** (`m17_rx.c`: MSB = clip(u, −1, 1),
LSB = clip(2 − |u|, −1, 1), u in symbol units). The MLSE detectors give **hard** decisions here (fed as ±1).

| Es/N0 dB | disc. soft FER | disc. hard FER | MLSE genie hard FER | MLSE PSP hard FER |
|---:|---:|---:|---:|---:|
| 5 | 1.00 | 1.00 | 0.85 | 0.91 |
| 6 | 0.99 | 1.00 | 0.35 | 0.60 |
| 7 | 0.88 | 0.96 | 0.067 | 0.19 |
| 8 | 0.63 | 0.74 | 0.027 | 0.087 |
| 9 | 0.19 | 0.29 | 0 | 0.047 |
| 10 | 0.047 | 0.067 | 0 | 0.027 |

FER 50 % (interpolated):

| detector | Es/N0 |
|---|---:|
| discriminator, soft | 8.3 dB |
| discriminator, hard | 8.5 dB |
| MLSE genie, hard | 5.7 dB |
| MLSE PSP, hard | 6.25 dB |

So even with hard outputs, PSP-MLSE is about **2 dB** ahead at FER 50 %.

What the coded table also shows:

* **PSP has an error floor** at about 3–5 % FER from 9 dB upwards. In this study the loop starts from only 3 known
  symbols with phase 0, and some frames lose phase lock (cycle slips of 2π/6). M17 gives the receiver a 40 ms preamble
  and an 8-symbol sync word for data-aided acquisition, which this study does not use. Removing the floor is a
  requirement (§5).
* **Soft output is missing.** A soft-input Viterbi typically gains about 2 dB over hard decisions with this code. To
  keep that gain behind an MLSE, the detector has to deliver soft bits: SOVA, or max-log BCJR, over the 384-state
  trellis. This is an expectation from coding theory and was **not measured** here.
* The discriminator's soft gain is only about 0.2 dB, because the core's demapper is bounded to one level around
  each threshold. That bound is deliberate: an unbounded LLR from a discriminator lets FM clicks dominate the
  metric. An earlier unbounded variant of this study's demapper was worse than hard decisions, which shows why.

### 3.3 Tolerance of PSP to an uncorrected frequency offset (loop starts at 0 Hz)

| residual CFO | SER at Es/N0 8 dB | SER at 10 dB |
|---:|---:|---:|
| 0–75 Hz | 0.010–0.016 | ≈ 0.001 |
| 100 Hz | 0.13 | — |
| 150 Hz | 0.18 | — |

Exact values are in `psp_residual_cfo_tolerance`. The pull-in range is about ±75 Hz. The modem receiver's AFC alone is
coarse (p95 error 230–915 Hz), and its sync-fit total `cfo_total_hz` has a p95 error of 22–113 Hz (RECEIVER_DSP.md
§4, SYNTHETIC). Both exceed or touch the pull-in range at low CNR. A coherent stage therefore needs its own
**data-aided frequency estimate** on the preamble and sync word before the trellis starts: 40 ms of known
symbols support a residual of a few Hz in principle. This is not demonstrated here.

## 4. Engineering assessment

| Aspect | Finding |
|---|---|
| Potential gain | 2.7–2.9 dB uncoded (SYNTHETIC, ideal timing). About 2 dB coded with hard output. With soft output, more is expected but not measured. In the CNR sweep the modem's 50 % point is 5.6 dB CNR (`compare` tool), so a 2–3 dB gain would move it to about 3 dB. |
| Where it helps most | Weak, static or slowly varying links. That is the case for a fixed gateway and a handheld at a fixed location. |
| Where it does not help | Fast fading (phase changes faster than the loop: fd ≥ 20 Hz on a 5 Hz loop bandwidth), and long echoes: the trellis has no channel model, see [MULTIPATH_FADING.md](MULTIPATH_FADING.md). Large residual CFO without pre-correction. |
| Transmitter assumptions | MLSE uses the waveform model: h = 1/3 and the RRC frequency pulse. The DM32 drives its FM modulator from the core's baseband. Any deviation error, audio-path filtering (DC coupling, pre-emphasis) or non-linear FM changes the phase trajectory. A deviation error of e % accumulates a phase error of e % × a·π/3 per symbol, which PSP partly absorbs as frequency error. **This must be measured on a real DM32 recording** (the `analyze` tool, then a fit of h) before any gain is claimed. |
| Complexity | **Corrected (research branch).** The branch correlations are shared between states: there are only 4^4 = 256 distinct waveforms, so the branch stage is 256 × 10 = 2560 complex MAC per symbol, not 384 × 4 × 10 ≈ 15 k. Plus 384 × 4 = 1536 add-compare-selects. At 4800 Bd that is about 12.3 M complex MAC/s and 7.4 M ACS/s, not 74 M MAC/s. Measured on the development host in C (single core, `sdr/research/coherent/native/mlse_bench.c`, HOST x86_64, other jobs running): about 2.9 µs for the correlations plus 0.65 µs for the ACS per symbol, i.e. 1.7 % of one core per real-time channel. See [COHERENT_RESEARCH.md](COHERENT_RESEARCH.md). Python/NumPy is far slower than this (interpreter overhead). Reduced-state (shorter pulse) did not work, see the research doc. |
| Soft output | Max-log BCJR doubles the trellis work (forward + backward). SOVA is about 1.5×. |
| Compatibility | The detector replaces only the symbol decisions. The sync, the deinterleaver, the depuncturing and the Viterbi stay. Golden vectors (`compat-check`) and a bit-exact replay of the existing corpus at high CNR are the acceptance tests. |
| Risk | Medium. The gain depends on the transmitter matching the model and on phase stability (Pluto TCXO, DM32 PLL). The non-coherent path must remain as the fallback. |

## 5. Recommendation

**GO for an offline prototype, NO-GO for integration now.**

1. **Prerequisite: physical recordings.** Run stage B of the Pi package ([`../pi/README_HE.md`](../pi/README_HE.md))
   to get SigMF recordings of real DM32 transmissions. Fit h and the pulse from them (`analyze`), and measure the
   phase noise. Do not start an implementation in `core/` before this evidence exists.
2. **Prototype (Python, offline, FILE_REPLAY):** data-aided CFO and phase estimate on the preamble and sync; the PSP
   trellis with max-log BCJR soft output; replay on the recordings and on the synthetic corpus. Acceptance: no wrong
   payload; bit-exact on the golden vectors; on the CNR sweep's paired trials, a significant gain by the `compare`
   tool (McNemar p < 0.01) with no sweep significantly worse; on the real recordings, at least as many messages as the
   baseline.
3. **Only then:** a C implementation in `core/`, on a branch owned by the core, with the SP5WWP conformance vectors,
   a NEON benchmark on a real Pi, and a switch `--receiver coherent`. The discriminator stays the fallback and the
   default until physical validation passes (the same rule as for the modem receiver).

## 6. What this study does not cover

* Symbol timing recovery, and sync detection at the low SNR where MLSE starts to win. Timing jitter costs a coherent
  detector more than a discriminator.
* Puncturing (P1/P2/P3), LSF/LICH and multi-frame packets.
* Phase noise of real oscillators.
* Adjacent-channel interference. The coherent detector sees the same 6 kHz-filtered signal.

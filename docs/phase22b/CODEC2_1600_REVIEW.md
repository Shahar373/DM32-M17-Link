<!-- SPDX-License-Identifier: MIT -->
# Phase 22B.5: Codec 2 1600 investigation

Evidence: **HOST**, inputs **SYNTHETIC**. Backends: `radio-fx` (the radio's c2fx 1.0.0 / in-tree c2x1600 built for
the host from the pinned sources), `reference` (pycodec2 / libcodec2 1.2), `ref-pinned` (libcodec2 c7d739e built
here). Data: [results/codec1600.json](../../research/audio-lab/phase22b/results/codec1600.json) / `.md`. No
production code was changed; test vectors (`audiolab/golden_vectors.json`, c2fx's own vectors) are untouched and all
still pass (`selftest --require-full`: 13/13, golden vectors for all four backends and the c2fx first frame).

## 1. Findings

| # | Topic | Result | Severity |
|---|---|---|---|
| 1 | Hiss on digital silence | 1600: −63.7 dBFS RMS (radio-fx), −64.4 (reference): the same steady hiss, centroid ≈ 300 Hz. 3200: −73.4 / −72.2. With a −70 dBFS floor at the input both modes are at the floor (−70.8 / −72.5) | Low: inherent to the mode, matches the reference (KI-22A-8 confirmed and quantified) |
| 2 | **Start-up transient, 1600 radio-fx** | the first 40 ms of a fresh decoder on silence peak at **−30.7 dBFS** (max \|x\| 956); reference −49.6 dBFS. After it the level is the steady hiss | Low–Medium: an audible click at the start of every take/over; new (KI-22B-2) |
| 3 | **Decoder saturation** | input peak −4 dBFS → radio-fx 1600 output hits full scale (3 samples); −3 dBFS → 3200 (1) and 1600 (14); 0 dBFS → 229 / 247 samples per 6 s. The reference decoders never exceed −0.77 dBFS | Medium: the radio's limiter lets the encoder input reach −1.37 dBFS (ceiling 28000), so shouted speech saturates the fixed-point decoder (KI-22A-7, now shown under the real chain). Fix candidate: [LIMITER_COMPARISON.md](LIMITER_COMPARISON.md) |
| 4 | Repeatability | radio-fx: bits and PCM identical across fresh sessions. Reference: bits identical, PCM differs by up to 3,235 (1600) / 2,530 (3200), because `codec2_rand()` is process-global (KI-22A-1) | Information: the radio is deterministic; host comparisons must use bits, not PCM |
| 5 | Decoder initialisation | `c2x1600_dec_init` + first frame: deterministic; the transient in #2 comes from the initial state (synthesis memory starts at zero energy history), not from uninitialised memory: identical across runs, and the diagnostic module with both codecs runs valgrind-clean (0 errors, no leaks; `research/audio-lab/phase22b/valgrind_adiag.c`, `results/valgrind_adiag.txt`) | see #2 |
| 6 | Buffers | encode/decode in 160-sample halves (`*_half`, used by the diagnostic) decode to exactly the lab's whole-frame `c2x1600_encode`/`decode` output (`test_native_direct_equals_lab_radio_fx[1600]`); the diagnostic stores 4 B per half | OK |
| 7 | Partial frames | the radio never has a partial 20 ms block. A direct 1600 take that ends on an odd block is completed with one zero half and rounded up to a whole 40 ms frame; a COMPARE take drops the odd last block. The lab pads its last frame with zeros | OK (tested: `test_direct_kinds`) |
| 8 | Reference differences | the fixed-point **encoders** do not produce the reference's frames: shifted by their one-frame look-ahead, 61.4 % of 3200 frames and 49.7 % of 1600 frames are identical; unshifted 0 %. Decoders differ by design (different synthesis) | Information; the Phase 22A wording "re-checked 3200 encoder equality" overstates it (KI-22B-1) |
| 9 | Timing | HOST only (22A bench); no C-SKY timing exists. The diagnostic's 1600 test runs the encoder in the audio task's 20 ms block like TX, so the radio run will measure it (H-22B-4) | Open: HARDWARE |

## 2. Interpretation

- The "hiss in 1600" heard in Phase 22A is two things: a steady −64 dBFS floor that the reference has too, and a
  start-up click that only the fixed-point decoder has. The steady part is not a defect of the port.
- Saturation is the more audible problem on loud voices, and it is avoidable upstream of the codec: keep the encoder
  input peak at or below about −6 dBFS. With the radio's +33 dB default gain, normal speech peaks around −15 dBFS
  (limiter idle) and shouting reaches the limiter ceiling; see the limiter study.
- Encoder frame differences do not break interoperability (any frame is a valid frame; decoding is defined by the bit
  layout), but they mean "bit-identical to the reference encoder" is not a valid test for c2fx; compare decoded
  quality or use c2fx's own vectors, which pass.

## 3. Proposed follow-ups (documented here, not implemented; production code untouched)

| Item | Where | Owner |
|---|---|---|
| Fade in the first 40 ms of decoded 1600 output (or prime the decoder with one silent frame) | c2x1600 decoder, `research/codec2/c2x1600` → overlay 0005 | firmware audio session (IR-22B-3) |
| Lower the miclimit ceiling to ≈16000 for M17 voice | overlay on RadioFoundry `m17Voice.c` | firmware audio session (IR-22B-2) |
| Correct the 22A encoder-equality sentence | docs/phase22a/CODEC_AUDIT.md §1 | docs owner (IR-22B-6) |

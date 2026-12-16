# Phase 25.1: audio diagnostics review (Phase 22B)

**Labels:** HOST, SYNTHETIC. No microphone, speaker, radio or transmitter was used. The diagnostic module
(`tools/audio-lab/native/adiag/m17l_adiag.{h,c}`) is **not in any firmware image or overlay**; it is compiled only for
the PC audio lab.

## 1. Module checks

| Check | Result | Evidence |
|---|---|---|
| No transmit dependency | only codec symbols (c2fx_*, c2x1600_*) are undefined in the object | SOURCE REVIEW, `nm` |
| No automatic microphone access | new Python/JS code uses synthetic audio or a file the user loaded; lab consent gates and `AUDIOLAB_NO_DEVICES` unchanged; `/api/selflisten/*` behind the Host/Origin checks | SOURCE REVIEW |
| No physical device dependency | none | SOURCE REVIEW |
| No dynamic allocation | none in `m17l_adiag.c` (the only `calloc` is in the host shim) | SOURCE REVIEW |
| Static context size | 408 B context, 56 B status on 32-bit; now a `_Static_assert` (checked with csky-elf-gcc 14.2.0, ck803s) | BUILD (object) |
| 1600 and 3200 modes | both covered by the lab tests and the fuzz harness | HOST |
| Unavailable memory | pool NULL or too small: recording refuses with `E_NO_MEMORY`, monitoring still works | fuzz (16 pool sizes incl. 0 and NULL) |
| Codec state isolation / shared union | each encoder/decoder is re-initialised before use; one codec at a time; fuzz with the encoder and decoder memory overlaid as on the radio: 0 errors, guard bytes intact, pool wiped on exit | HOST (ASan + UBSan) |
| Diagnostics disabled | with `M17L_AUDIO_DIAG` undefined or 0 the object has no symbols and empty sections | BUILD (object) |
| Standalone size (not linked) | 3,624 B text, 0 data, 0 bss at -O2 for ck803s; plus 408 B context and the caller's pool when instantiated | BUILD (object) |
| Test classification | the lab labels synthetic corpora and reference/radio-fx backends; no hardware claim | SOURCE REVIEW |

Tests: `pytest tests/audio-lab` (FULL mode) 207 passed, 0 skipped; self-test 13/13 FULL.

## 2. Limiter (production 28000 vs proposed 16000)

The full `run_22b.py limiter` study took longer than 13 minutes here and was stopped. A spot check of the loud and shout
rows (male and female synthetic voices, microphone gain steps 5 and 10, radio fixed-point codecs; script
`research/audio-lab/phase25-1/limiter_spot.py`) reproduced **all 24 rows of `limiter.json` exactly**, for example:

| Case | 28000 (production) | 16000 (candidate) |
|---|---|---|
| male shout, step 5, 3200 | STOI 0.765, 0.4348 % clipped | 0.8619, 0 % |
| male shout, step 10, 1600 | 0.7296, 0.4118 % | 0.8532, 0.0049 % |

At normal level both ceilings give identical results. **The production limiter is unchanged.** 16000 is not ready for
production: the evidence is synthetic voices through a model of the radio's chain; no recording from the radio's
microphone path exists (hardware plan H-AUD-1).

## 3. The 1600 start-up click (about 40 ms)

Phase 22B attributed it to the decoder's initial state (IR-22B-3, KI-22B-2). Phase 25.1 localised it to the
**encoder's first output frame**, an all-zero placeholder (`research/codec2/c2x1600/c2x1600.c:402`,
`c2x1600_idx z = {0}`, also carried by overlay 0005); the diagnostic stores it as frame 0.

Probe: `research/audio-lab/phase25-1/click_probe.c` (HOST, digital silence in, peak |x| per 10 ms out):

| Case | 0–80 ms | steady |
|---|---|---|
| as shipped | 106, 385, 772, **956**, 486, 304, 251, 61 | 73 |
| zero frame dropped | ≤ 91 | 73 |
| decoder state primed, zero frame kept | 917 | – |
| reference Codec 2 decoder fed the fixed-point bits | 1570 | – |
| reference encoder and decoder | ≤ 109 | – |

956 is the documented −30.7 dBFS. Priming the decoder does not help; a 40 ms fade-in leaves −36.6 to −42 dBFS at
40–70 ms against a steady −53 dBFS.

**Remedies that change no codec or golden vector:** in the diagnostic, start 1600 playback at frame 1, or replace
slot 0 with a neutral silence frame. **Upstream remedy:** the encoder emits a valid silence frame (uniform LSPs,
lowest energy) instead of all zeros; that changes the 1600 golden vectors and belongs to the codec owner
(IR-25.1-A1). **Open question:** whether the radio's 1600 TX path transmits this placeholder frame, so that other
receivers would click too, is NOT VERIFIED (source review of the TX path and an SDR capture, hardware plan C-3).

## 4. Encoder frame equality (Phase 22A vs 22B)

- Phase 22A, `docs/phase22a/CODEC_AUDIT.md` line 26: "re-checked 3200 encoder equality on its own corpus". Its
  TEST_RESULTS has no such check; the underlying fact (line 24) is that the *reference* encoder matches c2fx's vectors.
- Phase 22B (KI-22B-1, `CODEC2_1600_REVIEW.md` #8): 61.4 % (3200) and 49.7 % (1600) of frames identical after a
  one-frame shift, 0 % unshifted.
- Phase 25.1 independent check (`research/audio-lab/phase25-1/enc_equality.py`, six-item corpus, both reference builds):

| Mode | shift −1 | unshifted | shift +1 | shift +2 |
|---|---|---|---|---|
| 3200 | 0.1 % | 0.4 % | **61.4 %** (1048/1706) | 0.6 % |
| 1600 | 0 % | 0.1 % | **49.6 %** (425/856) | 0.1 % |

**Conclusion:** 22B is right; the 22A sentence overstates (the radio encoder is not frame-equal to the reference; it
is one frame later and about half to two thirds identical). Unshifted equality is 0.4 % / 0.1 %, not exactly 0 %.

## 5. Licensing items (unchanged, still open)

- c2fx 3200 table licence (IR-22A-6): MIT grant requested at Codec 2 issue 81 on 2026-11-30; no answer recorded; not
  re-checked online in this phase.
- Path B (replace the table by its formula: two uniform grids) needs the owner's legal judgement.
- c2fx's generated table header says "not yet requested", contradicting its NOTICE (KI-22B-4).
- IR-22B-5 documentation updates (`CODEC2_LICENCE_PATHS.md` §3, `docs/LICENSES.md`) not done.
- No firmware image with c2fx/c2x1600 may be published; a firmware build that links the diagnostic would inherit this.

## 6. Self-listen in firmware?

**No.** Audio self-listen (record → codec → play back locally) exists only in the PC lab and as a host-tested C module.
It is not linked into any image; wiring it needs IR-22B-1 (pool, codec memory hand-over, UI) and a hardware test.

<!-- SPDX-License-Identifier: MIT -->
# Phase 22B master checklist

Legend: ✅ done (evidence named) · ⚠️ done with a stated limit · ⏳ needs hardware or the owner · ❌ not done.

## Review (read before work)
- ✅ AGENTS.md, docs/phase22a/*, phase19a UI audit and screens, docs/memory (RAM_ANALYSIS, STACK_REPORT, BASELINE),
  firmware profiles/README/build_profiles.sh/sync_tree.sh, `m17l_vmsg.h`, CODEC2_LICENCE_PATHS, LICENSES,
  THIRD_PARTY_NOTICES, central INTEGRATION_REQUESTS register, phase18a (storage–audio rules), phase16-1/phase12 index.
- ✅ Codec 2 implementations (c2fx 1.0.0, c2x1600, reference c7d739e), scratch buffers, fixed point, clipping
  (miclimit, decoder saturation), silence hiss, licensing, stack margins.

## 22B.1 Self-listen architecture
- ✅ Menu (Test microphone, Original playback, Codec2 3200, Codec2 1600, Audio levels, Audio diagnostics, Exit) —
  SELF_LISTEN_ARCHITECTURE.md
- ✅ Record-then-play; no live mic→speaker on the radio; no TX operation (symbol test)
- ✅ Independent of the RF path (no PTT/radio/modem symbols; menu refused during calls: IR-22B-1 e)

## 22B.2 Functional simulator
- ✅ Synthetic microphone through the radio's chain; original playback; real 3200/1600 round trip (radio fixed-point
  codecs); level visualisation; recording/playback progress; remaining time; cancel; memory unavailable; codec init
  failure; empty recording; clipping and silence warnings — `/selflisten`, AUDIO_DIAGNOSTICS.md
- ✅ No fake measurements: every figure from the engine status
- ✅ Optional embedded code behind `M17L_AUDIO_DIAG` (default off, compiles to 0 B), in dedicated files, not in any
  profile, no overlay added (reason: overlays apply to all profiles); overlay 1000 requested (IR-22B-1)
- ✅ Microphone in the desktop demo only by explicit user action (lab's consent dialog, then "lab recording" source)

## 22B.3 Memory
- ✅ PCM / A-law / 1600 / 3200 at 1, 2, 3, 5, 10, 15, 30 s with all overheads; feasible durations per profile and
  per pool — MEMORY_ANALYSIS.md, results/memory.json
- ✅ Bounded owned buffers, no heap; task margins (audio ≈ 1,560 B expected) ⚠️ static analysis, ⏳ watermark H-22B-3

## 22B.4 Limiter
- ✅ Original, soft limit, hard-clip reference, existing HPF, HPF + limiter, gain variants, look-ahead, three lower
  ceilings; STOI, clipping, silence, cost — LIMITER_COMPARISON.md, results/limiter.json
- ✅ Production processing unchanged; measured recommendation: ceiling 16000 ⏳ listening H-22B-5

## 22B.5 Codec2 1600
- ✅ Hiss, quantisation/saturation, repeatability, decoder init, buffers, partial frames, reference differences —
  CODEC2_1600_REVIEW.md ⏳ timing on radio (H-22B-4)
- ✅ Test vectors preserved (golden all pass); production changes documented only (IR-22B-3)

## 22B.6 Hebrew
- ✅ Recording campaign and guide (Hebrew), offline blinded A/B (Original, 3200, 1600, Processed 3200, Processed
  1600), local results only, never uploaded — HEBREW_LISTENING_TEST.md, listening-test/
- ⏳ Hebrew recordings and ratings by the owner (KI-22B-7)

## 22B.7 UI
- ✅ 240×320 screens EN + HE with the existing bitmap fonts, high contrast, keypad navigation, accurate units, no
  invented values — UI_DESIGN.md, gallery (19 × 2) ⏳ on-display check H-22B-6

## 22B.8 Licensing
- ✅ IR-22A-6 reviewed from primary sources; new fact: the 3200 table is two uniform grids; notices untouched; no
  binaries — LICENSING_REVIEW.md, licence_check.py ⚠️ issue 81 status not re-checked online

## Tests
- ✅ 22A tests, self-test, golden vectors, new tests (73), memory/stack analysis, cleanup, repeated cancel, invalid
  input, unavailable memory, repeated entry/exit, offline checks, no device access, no transmit path, repeated
  cycles, leaks (tracemalloc, RSS, valgrind) — TEST_RESULTS.md

## Deliverables
- ✅ 15 documents in docs/phase22b/ (+ USER_GUIDE_HE.md)
- ✅ Offline HTML gallery; genuine processed audio examples; Windows launchers (`START_AUDIO_TEST_SIM.bat`,
  `OPEN_PHASE22B_GALLERY.bat`, `BUILD_LISTENING_TEST.bat`); Hebrew user instructions; machine-readable data
  (`research/audio-lab/phase22b/results/*.json`, `screens.json`, `audio/manifest.json`); before/after comparison
  (LIMITER_COMPARISON §2, gallery audio table)
- ⚠️ Windows launchers not executed here (no Windows host)

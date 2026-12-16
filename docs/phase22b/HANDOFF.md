<!-- SPDX-License-Identifier: MIT -->
# Hand-off: Phase 22B (local audio diagnostics, Codec 2 loopback, voice quality)

- Branch and last commit: `feature/audio-loopback` @ see `git log` (based on `develop` @ 9aab6e6); PR: see the PR
  "Phase 22B: local Audio Test (self-listen) candidate, simulator and voice-quality studies" → develop (not merged
  by this session).
- Done (with evidence label):
  - HOST + CSKY-BUILD: C candidate `tools/audio-lab/native/adiag/m17l_adiag.[ch]` behind `M17L_AUDIO_DIAG`
    (default off → 0 B); record-then-play for original (A-law), live 3200, live 1600 and compare takes; levels,
    warnings, errors; no heap, no TX symbols; 2,864 B text (−Os) on ck803s; valgrind-clean.
  - SIMULATION: `/selflisten` page in the local lab (keypad, real engine, synthetic mic, EN/HE radio screens);
    gallery of 19 screens × EN/HE; Windows launchers.
  - HOST, SYNTHETIC: memory table and per-profile feasibility; limiter study (bit-exact port of the radio's
    HPF + miclimit; recommendation ceiling 16000); Codec 2 1600 study (hiss, start-up transient, saturation,
    repeatability, encoder-frame differences).
  - Tools: offline blinded listening test (Hebrew first), recording guide.
  - Primary-source licence facts for IR-22A-6 (3200 table = two uniform grids).
- Not done / blocked (and why): firmware integration (overlay 1000 reserved, IR-22B-1: overlays apply to every
  profile and the brief forbids enabling diagnostics in daily/lean/integration); any radio run (hard rule); Hebrew
  recordings and listening (owner, locally); issue 81 status re-check (no access outside this repository).
- Tests run and results (commands): `AUDIOLAB_REQUIRE_FULL=1 python -m pytest -q -p no:cacheprovider tests/audio-lab`
  → 207 passed, 0 skipped; same without the RadioFoundry tree → Phase 22B tests 73 passed; `python -m audiolab
  selftest --require-full` → 13/13 FULL; valgrind harness → 0 errors; `csky_adiag.sh` → sizes above. Details:
  TEST_RESULTS.md.
- Contracts changed (old version still supported?): none outside `tools/audio-lab`. Inside: new lab routes
  `/selflisten`, `/api/selflisten/*`; `serve --page`; `rfdsp.m17_tx_chain` info gains `low_q8`. Existing routes and
  commands unchanged.
- Integration requests for other owners: IR-22B-1 … IR-22B-8 (INTEGRATION_REQUESTS.md), incl. root docs and the
  central register (IR-22B-7).
- Hot files touched: `tools/audio-lab/audiolab/server.py` (additive routes), `audiolab/cli.py` (`--page`),
  `audiolab/static/index.html` (one link), `audiolab/static/app.css` (one rule), `tools/audio-lab/.gitignore`,
  `native/CMakeLists.txt`, `build_native.sh`. No file outside the phase's ownership was changed.
- Hardware checks needed before this can be called validated: H-22B-1 … H-22B-10 (HARDWARE_VALIDATION_PLAN.md),
  first of all H-22B-1 (no transmission from the menu) and H-22B-3 (stack watermark).
- Next step: owner listens (gallery audio, then own Hebrew recordings); firmware audio session takes IR-22B-1 and
  IR-22B-2 into a test build behind `CONFIG_M17LINK_AUDIO_DIAG=n` by default.

## Map of the work

| Path | What |
|---|---|
| `tools/audio-lab/native/adiag/` | C candidate, host shim (ABI 2), RadioFoundry chain reference (built only with a fetched tree) |
| `tools/audio-lab/audiolab/adiag.py`, `rfdsp.py`, `selflisten.py`, `radioscreen.py` | engine bindings + Python model, mic-chain port, simulator, renderer |
| `tools/audio-lab/audiolab/static/selflisten.*` | simulator page |
| `tools/audio-lab/scripts/make_phase22b_gallery.py`, `make_listening_test.py`, `listening_test/` | gallery, listening test |
| `tools/audio-lab/fetch_rf_reference.sh` | pinned sparse fetch of RadioFoundry fonts and DSP headers (git-ignored) |
| `research/audio-lab/phase22b/` | studies, C-SKY build script, valgrind harness, licence check, results (JSON + MD) |
| `tests/audio-lab/test_phase22b_*.py`, `phase22b_rfdsp_golden.json` | 73 tests, golden values |
| `docs/development/ui-previews/phase22b/` | gallery, audio examples, listening-test demo |

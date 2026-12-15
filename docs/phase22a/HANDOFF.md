<!-- SPDX-License-Identifier: MIT -->
# Hand-off: Session Phase 22A (offline audio lab)

- **Branch and last commit:** `feature/offline-audio-lab` @ the head of PR
  [#7](https://github.com/Shahar373/DM32-M17-Link/pull/7) → `develop` (open, not merged). Commits: `e761595` core
  + audit, `c59cec3` UI/server/CLI, `36f2b30` tests/launchers/studies/gallery, `5e7ca1f` JPEG gallery + docs,
  `34af0f6` remaining docs + dashboard, then this hand-off and the Hebrew report.
- **Done (evidence):**
  - Offline audio lab (`tools/audio-lab/`): WAV import, demo corpus, consented recording, original / 3200 / 1600
    A/B at the same position, metrics, spectrograms, export, EN/HE dark UI, live loopback with gates (HOST).
  - Four codec backends: pycodec2, system libcodec2, radio fixed-point c2fx/c2x1600 and the pinned reference,
    built locally (HOST).
  - Studies (HOST with SYNTHETIC inputs; Codec 2 samples local only): codec comparison, pre-processing,
    benchmarks, storage.
  - Docs in `docs/phase22a/`, the screenshot gallery with codec-output WAVs, and the research dashboard.
- **Not done / blocked:**
  - Windows run: no Windows host (KI-22A-2).
  - C-SKY build: no toolchain in the session (KI-22A-4).
  - Anything on the radio: out of scope.
  - Hebrew speech corpus: no licensed sample, so a recording script is provided instead.
  - Raw `.c2` frame export (KI-22A-9).
- **Tests run:**
  - `python -m pytest -q tests/audio-lab`: 133 passed on Python 3.12.3 and 3.13.18.
  - `python -m audiolab selftest`: 13/13 passed.
  - `install_audio_lab.sh` and `test_audio_lab.sh`: pass.
  - Other suites (gateway, home_station, station_map, system) were not run: no shared file was changed.
- **Contracts changed:** none. New report schema `m17link.audiolab.report.v1` and native ABI `al_abi_version() == 1`,
  both lab-internal.
- **Integration requests:** IR-22A-1…8 in [INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md). The main ones:
  - root docs entry;
  - on-radio self-listen mode;
  - limiter before the encoder;
  - Phase 18 voice-message storage;
  - an optional CI job.
- **Hot files touched:** none outside the five owned directories.
- **Hardware checks needed before "validated":** H-22A-1…4 in
  [HARDWARE_VALIDATION_PLAN.md](HARDWARE_VALIDATION_PLAN.md): owner listening, 1600 timing via existing diagnostics,
  mic headroom through a future self-listen mode.
- **Next step:**
  1. The owner runs the lab on Windows and records the Hebrew script.
  2. Review PR #7; a squash merge keeps the superseded 9.6 MB PNG gallery out of `develop`'s history (KI-22A-11).
  3. Firmware sessions then take up IR-22A-2 and IR-22A-3.

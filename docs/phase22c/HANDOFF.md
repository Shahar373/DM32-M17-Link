<!-- SPDX-License-Identifier: MIT -->
# Hand-off: Session 2 (Phase 22C, Audio Test)

- **Branch and last commit:** `feature/audio-selftest` (from `develop` @ 3112850). The PR to `develop` is listed in the
  PR itself, and the commit is its head.
- **Done (with evidence label):**
  - Audio Test glue `m17l_atest` (levels 0..3, state machine, meter, test signal, telemetry v1) (HOST).
  - Engine additions: PCM16 kind, 1600 play options (HOST).
  - Overlay 1300 (C-SKY BUILD, SIMULATION):
    - `CONFIG_M17LINK_AUDIO_TEST` and `_POOL`, default 0;
    - the voice-path diag route with refusals and preemption;
    - the HAL `mic_local` hook and the DM32 hook;
    - menu row, three screens, Hebrew;
    - the uiSim stand-in, 8 sim flows, `m17VoiceAtestTest`.
  - Start-up click and limiter studies (HOST, SYNTHETIC).
  - Offline reproduction `audiolab atest`, synthetic samples, comparison page, Windows launcher, Hebrew recording
    script, results form (HOST, SYNTHETIC).
  - Gallery of 84 shots (SIMULATION) and the docs in this folder.
- **Not done / blocked:**
  - Everything HARDWARE ([HARDWARE_VALIDATION_PLAN.md](HARDWARE_VALIDATION_PLAN.md)). The DM32 mic route is
    unverified (KI-22C-1).
  - No profile enables the feature. That belongs to the integration session (IR-22C-1).
- **Tests run:**
  - `build_profiles.sh m17link-lean` on a fresh pinned tree;
  - `make stack-check` and `stack_gate.py` at levels 0..3, Lean and Experimental;
  - `make -C tests/host` (whole run) and `run-ui`;
  - `tests/audio-selftest/run_all.sh`;
  - `pytest tests/audio-lab` (one failure that needs pycodec2, which this container lacks; CI has it);
  - the Phase 25.1 engine fuzz;
  - `check_links.py`, `make_project_dashboard.py --check`.

  Details: [TEST_RESULTS.md](TEST_RESULTS.md).
- **Contracts changed:**
  - `m17l_adiag` host ABI 2 → 3 (adds `ah_play_start_opt`; old calls unchanged).
  - New: `m17l_atest_tlm_t` v1 (64 B), `ui_m17a_atest_kv`, `m17VoiceDiag*` (under the switch only).
- **Integration requests:** [INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md):
  - IR-22C-1 profile (Session 1);
  - IR-22C-2 menu placement (Session 1);
  - IR-22C-3 telemetry (Session 3);
  - IR-22C-4 1600 frame 0 (codec owner).
- **Hot files touched** (all inside overlay 1300, all under `CONFIG_M17LINK_AUDIO_TEST`): `core/m17/m17Voice.c/.h`,
  `core/ui/ui_menus.c`, `core/ui/ui_nav.h`, `core/ui/ui_app.c`, `core/ui/lang/he.po` (appended block),
  `config/features.mk`, `core/config.h`, `Makefile`, `hal/hal_audio.h`, `boards/dm32/*`, `core/radio/radio_m17.*`,
  `tests/host/Makefile`, `tests/host/m17VoiceTest.c`, `tools/stack_check_edges.txt`. In this repository:
  `firmware/scripts/sync_tree.sh` (copies the engine). Not touched: `STATUS.md`, root docs, CI, profiles,
  `upstream.lock`.
- **Hardware checks needed before "validated":** H-22C-1 (no TX), H-22C-2 (mic route), H-22C-4 (stack watermarks),
  H-22C-8 (codec timing), and then the rest of the plan.
- **Next step:** the integration session merges after Session 1's menu work and adds level 3 to the Preview profile.
  Then the owner runs H-22C-1 and H-22C-2 with a dummy load.

## Merge notes

- Overlay 1300 is last in order and applies on 0001..1100. If Session 1 or 3 adds overlays that touch `ui_menus.c`
  (the `ml_rows` enum and table), `ui_nav.h` (screen ids after `SCR_M17A_SCOPE`) or `he.po` (end of file),
  regenerate 1300 on top of them: apply them, re-apply this branch's edits, then
  `git diff <base> > firmware/overlays/1300-m17link-audio-test.patch`.
- The `.m17link-overlays` stamp makes an existing `firmware/_work/pr` refuse a new overlay set. Reset that tree first.

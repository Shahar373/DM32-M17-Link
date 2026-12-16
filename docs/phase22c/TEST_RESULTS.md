<!-- SPDX-License-Identifier: MIT -->
# Phase 22C: test results

All results are HOST, SIMULATION, SYNTHETIC or C-SKY BUILD. None is HARDWARE.

## Firmware tree (overlays 0001..1300 on the pinned 56417e3e, prepared fresh by `build_profiles.sh`)

| Check | Result |
|---|---|
| Every overlay applies in order to a fresh worktree; the result equals the development tree | pass |
| `build_profiles.sh m17link-lean` (switch off) | 643,968 B, zero warnings |
| Lean and experimental at levels 0..3 | zero warnings, sizes in [MEMORY_REPORT.md](MEMORY_REPORT.md) |
| `make stack-check` + `tools/fwmatrix/stack_gate.py` floors | pass at every level of both profiles |
| `make -C tests/host` (the whole default run, including `check-run`) | pass |
| `make -C tests/host run-ui` | pass |
| `m17VoiceAtestTest`: grant, refusals, preemption by TX start and call end, 1000 grant/release cycles | 1,771 checks, pass, also under ASan + UBSan |
| `m17VoiceTest`, `m17VoiceTxTest`, `m17VoiceC1600Test` (production voice path unchanged) | 248 / 1,564 / 1,716 checks, pass |
| `run-m17l-atest`: 8 uiSim flows (menu, meter, record 3200 then play, leave wipes, PTT preempts, no session, statistics, level 1 menu) | pass |

## Glue and engine (`tests/audio-selftest/run_all.sh`)

| Run | Checks | Result |
|---|---|---|
| Level 1 (100 cycles) | 53 | 0 failed |
| Level 2 (100 cycles) | 704 | 0 failed |
| Level 3 (1000 record-and-play cycles) | 3,968 | 0 failed |
| Fuzz, seed 7, 200 rounds, 12,000 random operations, invariants after every 20 ms step, levels 1/2/3 | 2.78 M / 2.78 M / 2.76 M | 0 failed |
| Level 3 under ASan + UBSan: 1000 cycles, then fuzz seed 11 | 3,968 + 1.40 M | 0 failed |
| Level 3 under Valgrind (memcheck, leak check): 200 cycles, then fuzz seed 3 | 1,568 + 279,665 | 0 errors |
| Phase 25.1 engine fuzz under ASan + UBSan (all 5 kinds incl. PCM16), seed 1604 | 80,000 calls | pass |

The fuzz visits every state. At level 3, seed 7: idle 358 k steps, acquiring 9.5 k, meter 69 k, recording 35 k,
processing 126, recorded 24 k, playing 5 k, stopping 518, error 210 k. It also produces every refusal: busy, no
session, no memory, codec, empty, timeout, preempted.

## Python (`tests/audio-lab/test_phase22c_atest.py`, in CI's audio-lab job)

23 tests, pass:
- PCM16 is bit-exact.
- The 1600 play options are exclusive and change only the first 40 ms (native engine).
- Native and Python agree on the skip option.
- The glue at levels 1..3, under ASan + UBSan, and in the fuzz.
- Level 0 compiles to nothing.
- The glue's external symbols are only the engine and memset.
- The overlay defaults off, no profile enables it, and the diagnostic voice branch never reaches the encoder or the TX
  queue.
- The offline reproduction follows the radio's pool, shows the click and its fix, and the CLI works.
- The committed audio comparison matches its generator.

The whole `tests/audio-lab` suite in this container: 1 failure, `test_listening_variants_loudness_matched_and_candidate_differs`,
because pycodec2 is not installed here. CI installs it. The failure is unrelated to this phase.

## Screens

84 gallery shots (21 states x English/Hebrew x dark/light), each with `expect:` checks: pass
([gallery](../development/ui-previews/phase22c/GALLERY.html)).

## Repository checks

`tools/repo/check_links.py` and `tools/repo/make_project_dashboard.py --check`: pass.

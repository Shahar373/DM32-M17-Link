<!-- SPDX-License-Identifier: MIT -->
# Phase 19B: test results

All runs in this session's container (Linux x86-64, gcc for host, csky-elf-gcc 14.2.0 for the images). Nothing ran on
a radio; nothing transmitted; no Telegram call was made.

| Suite | Command | Result | Label |
|---|---|---|---|
| Messenger view model and 19B host tests, three builds each (ASan+UBSan, long store, -O2 -Werror) | `make -C tests/messenger-ui run` | 0 failed: `m17l_conv` 254/262/254; conversations 72 x3; search 67 x3; quick replies 74/84/74; storage adapter 1,366/1,606/1,366 | HOST, SIMULATION (flash) |
| Simulator flows (Phase 19A and 19B, EN and HE) | `python3 tools/messenger-simulator/messenger_sim.py flows` | **133 PASS, 0 failed** (83 Phase 19A runs, 50 Phase 19B runs) | SIMULATION |
| Messenger UI pytest (the CI job) | `python -m pytest -q tests/messenger-ui` | 2 passed | SIMULATION |
| Gallery | `messenger_sim.py gallery19b --before-tree <19A tree>` | 73 captures, every check passed (6 concept, 54 with a before capture) | SIMULATION |
| Firmware images | `firmware/scripts/build_profiles.sh m17link-lean m17link-experimental m17link-integration` | built; every image check passed | HOST (build) |
| Lean evaluation | `tools/messenger-simulator/lean_eval.sh` | 4 images built without warnings; stack-check OK; **stack gate PASS** | HOST (build) |
| Menu audit | `tools/memory/menu_audit.sh` | integration 81, lean 75, lean-net 76, experimental 83 screens; navigation checks passed; equal to Phase 19A | SIMULATION |
| Overlays on a clean tree | every `firmware/overlays/*.patch` in order on a fresh worktree of the pinned commit | all applied | HOST |
| SDK | `python -m pytest -q tests/sdk` | 313 passed, 3 skipped | HOST |
| Firmware validation | `python -m pytest -q tests/firmware_validation` | 28 passed | HOST |
| Memory | `python -m pytest -q tests/memory` | 30 passed, 6 skipped | HOST |
| Storage (Phase 18A) | `python -m pytest -q tests/storage` | 19 passed | SIMULATION |
| System scenarios | `python -m pytest -q tests/system` (after `pip install fastapi httpx uvicorn`) | 50 passed | SIMULATION |
| Timing | `make -C tests/messenger-ui bench` | redraw 6.1 µs, thread 0.14 µs, search 11.9 µs (Phase 19A: 6.6 / 0.08 / 2.5) | HOST |
| RadioFoundry host tests | `make -C firmware/_work/pr/tests/host` | all test programs passed (exit 0; uiFlowTest PASSED with its crawls), no compiler warning | HOST |

## No step sends anything

Every flow and every gallery capture ends with `expect:m17a_sends=<n>`, where n is the number of packets the
scenario's own setup sends (`setup_sends()` in messenger_sim.py). Navigation, opening a chat, information pages,
search, filters, favorites, marking read, deletion and its confirmation, quick-reply preview, use, edit, duplicate,
move and delete, the voice concept, and a restart (`m17apps:restart`) added none. The storage adapter tests check the
fake radio's packet count after save, load and 20 s of polling: unchanged; only an explicit Resend sends.

## Builds and the stack

| Image | Flash | RAM | UI free | Stack gate |
|---|---|---|---|---|
| m17link-lean | 643,784 | 164,584 | 640 | PASS |
| lean + V2 (evaluation) | 666,212 | 165,320 | 640 | PASS (lean floors) |
| m17link-experimental | 782,932 | 185,184 | 628 | PASS |
| m17link-integration | 759,968 | 184,448 | 640 | PASS |

A warning (`-Wshadow` in the Chats list row) was found by `lean_eval.sh` in the V2 images and fixed in this phase.

## Not run

- HIL and anything on a radio (forbidden in this phase).
- The gateway, Home Station, Station Map and Studio suites: no file of theirs changed.

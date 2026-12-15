# Phase 19A: test results

Every result here is **HOST** (a build or test on the Linux container) or **SIMULATION** (RadioFoundry's uiSim running
the radio's own screen code). Nothing is **HARDWARE**: no radio was connected, flashed or keyed. All messages and
contacts are **SYNTHETIC**.

Tree: RadioFoundry at the pinned PR 1593 (`firmware/upstream.lock` unchanged) with overlays 0001-0601 and the new
0900, built by `firmware/scripts/build_profiles.sh`.

## Firmware builds (HOST)

V2 is on in m17link-experimental only (corrected in the integration review; see MEMORY_REPORT.md).

| Profile | V2 | Flash before | Flash after | Δ | RAM before | RAM after | Δ | Image check |
|---|---|---|---|---|---|---|---|---|
| experimental | on | 760,032 | 780,708 | +20,676 | 184,448 | 185,168 | +720 | OK |
| integration | off | 759,500 | 759,784 | +284 | 184,448 | 184,448 | 0 | OK |
| lean | off | 643,304 | 643,596 | +292 | 164,584 | 164,584 | 0 | OK |
| lean-net | off | 670,864 | 671,156 | +292 | 172,648 | 172,648 | 0 | OK |
| daily | off | 684,104 | 684,104 | 0 | 183,640 | 183,640 | 0 | OK |

The few hundred bytes in the images without V2 are language-table slots for the new keys (no code, no RAM). Daily
is byte-for-byte the same size. Reserves: lean has 257,524 B flash and 46,872 B RAM free; experimental has 120,412 B
and 26,288 B. All are above the 32 KiB flash and 8 KiB RAM floors. With V2 on in lean (measured as a test), lean
would be +20,684 B flash and +712 B RAM, with 237,132 B and 46,160 B free. Details: [MEMORY_REPORT.md](MEMORY_REPORT.md).

## Stack gate (HOST, `make stack-check`)

| Profile | UI task free before | UI task free after | Result |
|---|---|---|---|
| daily | 640 | 640 | pass |
| lean | 640 | 640 | pass |
| lean-net | 640 | 640 | pass |
| integration | 640 | 640 | pass |
| experimental (V2 on) | 628 | 628 | pass |
| lean with V2 on (test build) | 640 | 640 | pass |

The deepest UI path is unchanged. The Chats draw into a 64-byte static line buffer instead of a stack buffer. Every
task fits; the least free is the idle task at 120 B, as before.

## View model unit tests (HOST)

`make -C tests/messenger-ui run` builds `test_m17l_conv.c` three ways: with ASan+UBSan (254 checks), with the long
store (262 checks) and at `-O2` (254 checks). **0 failed.** The tests cover grouping, ordering, the 8-state mapping
(SENT never DELIVERED, DELIVERED never READ, broadcast stays SENT), filters, search, delete and clear-read, favorites,
the draft row, the quick helpers, and the memstore save and restore of the "M17C" image, including corrupt images.

## Simulator flows (SIMULATION)

`python3 tools/messenger-simulator/messenger_sim.py --tree firmware/_work/pr-ui flows`

- **44 flows, 83 runs** (every flow in English; 39 also in Hebrew): `# flows: 0 failed`.
- Each run asserts on the screen state through `expect:` keys and also asserts that `m17a_sends` did not change
  unless the flow pressed Send itself, and that the layout check (`m17a_layout`: text outside the panel, overlapping
  rows, clipped labels) found nothing.
- The 8 `rtl-*` flows check the Hebrew mirroring of the Chats, the thread, the information page, the menus, the
  confirmation and the quick replies.

`python3 -m pytest -q tests/messenger-ui` with `M17LINK_FW_TREE=firmware/_work/pr-ui`: **2 passed**. It skips when
the tree has no overlay 0900, which is what a fresh clone without a build does.

## No UI operation transmits (SIMULATION)

Each flow ends with `expect:m17a_sends=<n>`, where `n` is the number of `m17apps:send` commands the flow itself
issued. This covers opening, scrolling and filtering the Chats, the information page, marking read and unread,
favorites, deleting a message, deleting a chat, clearing read messages, search, opening the quick replies,
previewing one, and leaving the editor with a draft. Each of these leaves the count unchanged. No new timer, retry or
automatic reply was added. In `m17link_ui.c` the messenger's send (`m17l_msgr_send_text_opts`) is called from one
place only: the Send row of the existing Write screen (`co_select`). Every Phase 19A path (Reply, quick reply,
draft) ends in `compose_open()`, which shows Write with its destination, so the operator's Send there is always the
confirmation.

## Sanitizers (HOST)

The simulator was rebuilt with `-fsanitize=address,undefined` and all 116 flow and gallery runs were repeated:
**0 findings**.

## Existing suites (HOST)

| Suite | Command | Result |
|---|---|---|
| Native library | `ctest --test-dir build` | 15/15 passed |
| Simulator suites | `make run-m17l-input run-m17l-reasons run-m17l-lq run-m17l-vmsg` | all pass |
| Menu audit | `tools/memory/menu_audit.sh` (3 profiles) | pass, counts unchanged 79/73/74 (see K-19A-7) |
| firmware_validation | `python -m pytest -q tests/firmware_validation` | 28 passed |
| memory | `python -m pytest -q tests/memory` | 16 passed |
| sdk | `python -m pytest -q tests/sdk` | first run 1 failed, 311 passed; two full reruns **312 passed, 3 skipped**. No SDK file changed. |
| tools | `python -m pytest -q tests/tools` | 142 passed, 1 failed (pyserial and PySide6 are not installed here: environmental) |
| gateway | `python -m pytest -q tests/gateway` | 2 collection errors: fastapi is not installed in this container |
| system | `python -m pytest -q tests/system` | skipped: fastapi is not installed |

The gateway, system and tools failures are missing packages in this container, not changes from Phase 19A. Phase
19A touches none of those components.

## Gallery (SIMULATION)

`messenger_sim.py gallery`: **52 screens, 0 failed** (24 screens before and after, in English and Hebrew, plus the two
themes and the two concept drawings). The output is in
[docs/development/ui-previews/phase19a/](../development/ui-previews/phase19a/), with `index.html` (offline) and
`gallery.pdf`.

## Performance (HOST)

`make -C tests/messenger-ui bench` (x86-64, `-O2`): rebuilding a 20-chat list takes **3.4 µs**, a thread takes
**63 ns**, and a search over a full store takes **1.4 µs**. These are host numbers. The CK803S is much slower, but
the work is bounded by the store (20 messages), so it stays far under one frame. This has not been measured on the radio.

## Not tested

- Nothing on a radio (HARDWARE): the panel, the keypad's feel, the time per frame on the CK803S, the real messenger
  receive path. The checklist is in [HANDOFF.md](HANDOFF.md).
- Persistence: nothing is stored yet (K-19A-1).

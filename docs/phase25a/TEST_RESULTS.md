<!-- SPDX-License-Identifier: MIT -->
# Phase 25A: test results

Run on this branch, 2026-12-16. Labels: **HOST** (C or Python on this computer), **SIMULATION** (uiSim),
**BUILD** (firmware built with `csky-elf-gcc` 14.2.0, not run). **No test ran on a radio. Nothing transmitted.**

| ID | Test | Command | Result | Label |
|---|---|---|---|---|
| T-01 | E.3 meter logic | `python -m pytest -q tests/home-e3` (compiles `test_e3_meter.c` with `-Wall -Wextra -Werror`) | 3868 checks, 0 failed | HOST |
| T-02 | E.3 simulator states (24 cases: clock gating, meter words, awaiting/delivered/failed, empty inbox, unread, average with and without data, M17/DMR/FM/AM/VFO, host linked/armed, empty name, display only) | `python -m pytest -q tests/home-e3` | 28 passed (3 static + 1 make target + 24 states) | SIMULATION |
| T-03 | E.3 uses only existing translation keys; no transmit, setting-write or heap calls | `tests/home-e3/test_home_e3.py` | passed | HOST |
| T-04 | RadioFoundry host suite with overlays, including `run-m17l-home-e3` (idle, receiving, TX, no reading, small screen declines) | `make -C firmware/_work/pr/tests/host -j` | exit 0, zero compiler warnings | HOST, SIMULATION |
| T-05 | UI navigation (uiFlowTest crawls), layout check (`uiSim --layout`), Hebrew input (`m17lInputTest`), send-failure reasons in English and Hebrew (`m17lReasons*`) | part of T-04 | passed | SIMULATION |
| T-06 | Menu audit for integration, lean, lean-net, experimental | `sh tools/memory/menu_audit.sh <out>` | 81 / 75 / 76 / 83 screens, navigation checks passed | SIMULATION |
| T-07 | Messenger UI regression | `python -m pytest -q tests/messenger-ui` | 2 passed | SIMULATION |
| T-08 | Memory and stack-gate tooling | `python -m pytest -q tests/memory tests/tools` | 30 passed, 6 skipped; 145 passed, 5 skipped | HOST |
| T-09 | Firmware validation suite | `python -m pytest -q tests/firmware_validation` | 28 passed | HOST |
| T-10 | Display only | T-02 `display_only` (frequency unchanged after receive, end and a message); T-03 (no call that keys TX, tunes, or writes a setting); TX guard symbols present and no stub entry request in every evaluation image (`build_eval.sh`) | passed | HOST, SIMULATION, BUILD |
| T-11 | E.3 firmware builds: lean, integration, experimental with `CONFIG_M17LINK_HOME=6`, and D/E references | `tools/home-e3/build_eval.sh` | 7 of 7 built, zero warnings; stack-check "every task fits", UI free 640 B | BUILD |
| T-12 | Standard profiles unchanged | daily, lean, lean-net, integration, experimental built in this tree and in a `develop` tree with develop's identity | 5 of 5 byte-identical ([data/byte_identity.tsv](data/byte_identity.tsv)) | BUILD |
| T-13 | Stack floors | `make stack-check` per E.3 image, then `tools/fwmatrix/stack_gate.py --floors firmware/stack_floors.json` (lean, integration, experimental); floors file unchanged | gate: ok, ok, ok; UI free 640 ≥ floors (608 / 596) and ≥ CI's 384 | BUILD |
| T-14 | Gallery renders | `tools/home-e3/render_gallery.py` | 100 screenshots, 240x320 | SIMULATION |
| T-15 | Redraw and draw time | `tools/home-e3/measure.sh` | [PERFORMANCE.md](PERFORMANCE.md) | HOST, SIMULATION |

## Checked by reading the pictures

Every gallery picture was looked at: no text overlaps, no section is cut in half, Hebrew labels sit at the right and
numbers read left to right, colored states have words, the TX state shows no power, "No messages yet" with an empty
inbox, "awaiting receipt" without a receipt.

## Not tested

| Item | Why |
|---|---|
| Anything on a DM-32UV | Not allowed in this phase (hardware rules). See [HANDOFF.md](HANDOFF.md). |
| Panel timing of partial updates | Needs the radio |
| Real RSSI behavior (noise, AGC, battery save cycles) | Needs the radio and a signal source |
| Gateway, Home Station, Station Map, SDR suites | Not touched by this phase |
| Menu audit with E.3 selected | The audit builds each profile's own home; E.3 adds no menu, screen or key binding |

<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The DM32-M17-Link Authors -->
# Integration requests and open known issues: central register

This is the one place to look for open integration requests (IRs) and known issues from Phases 16, 16.1, 16.2,
17A, 18A, 19A and 22A, extended in Phase 25.1 with the integration of 18B, 19B, 22B and 25A (their own registers:
[18B](../phase18b/INTEGRATION_REQUESTS.md), [19B](../phase19b/INTEGRATION_REQUESTS.md),
[22B](../phase22b/INTEGRATION_REQUESTS.md), [25A](../phase25a/INTEGRATION_REQUESTS.md),
[25.1](../phase25-1/INTEGRATION_REQUESTS.md)). Each phase's own register stays where it is and remains the source text. This file
deduplicates them, records their status as of Phase 16.4 (CI consolidation), and links back to the source.

Baseline: `develop` @ `e77c3ac` plus the Phase 16.4 commits on `chore/phase16-4-ci-consolidation`. Updated in Phase 25.1 on
`develop` after the merges of PRs #14, #13, #12 and #11.

## How to use this register

- **Adding a row.** Keep the source phase's own ID in "Original ID(s)" and link the document that defines it. If a
  new item duplicates an existing row, add its ID to that row instead of making a new one. Give each new row the
  next free number in its area (C, F, M, S, A, G, D, X).
- **Closing a row.** A row becomes RESOLVED only when the row names the evidence: a CI job, a test file, a commit or
  a document line. A claim without evidence stays OPEN.
- **ID prefixes added here.** Phase 16.1 numbers its requests `IR1`…`IR7` and Phase 16 and 18A both number known
  issues `K1`…. To keep IDs unique this register writes `16.1-IR1`, `16-K1`, `18A-K1`, `16.2-N9`, `16.2-U3`. Items
  that had no ID get `<phase>-HO-n` (from a hand-off) or `<phase>-FU-n` (a follow-up from another document).
- **Priority** is the source document's. "(inferred)" means the document gave none and this register estimated one.

Status vocabulary:

| Status | Meaning |
|---|---|
| OPEN | Not done. Can be worked on now, or needs a decision. |
| IN_PROGRESS | Someone is working on it now. |
| RESOLVED | Done in Phase 16.4 or earlier. The row names the evidence. |
| BLOCKED_BY_HARDWARE | Can only be closed by a supervised run on a radio, a Pi, an end user's Windows PC or a bench. |
| PAUSED | Belongs to work the owner has paused (encryption, frequency hopping). Not open work. |
| SUPERSEDED | No longer applies. The row says what replaced it. |

Remaining-verification text uses the labels HOST, SIMULATION, SYNTHETIC and HARDWARE as in AGENTS.md.

## Summary

Counted from the main table below (70 rows; Phase 25.1 added F10–F12, M07, S10–S12 and A07 and resolved M02 and
M03).

| Status | Rows |
|---|---|
| OPEN | 41 |
| IN_PROGRESS | 0 |
| RESOLVED | 13 |
| BLOCKED_BY_HARDWARE | 4 |
| PAUSED | 12 |
| SUPERSEDED | 0 |

KI-22A-11 is SUPERSEDED but is a known issue, not a register row; it is listed under
[Resolved, with evidence](#resolved-with-evidence).

## Main register

### CI and tooling

| Row | Original ID(s) | Source phase | Owner | Description | Priority | Dependencies | Status | Remaining verification | Link |
|---|---|---|---|---|---|---|---|---|---|
| C01 | IR-18A-1 | 18A | Integration and CI | Build and test the research store under ASan in CI, and run `tests/storage` in its own pytest process | Not stated; Medium (inferred) | none | RESOLVED (Phase 16.4). Evidence: job `storage` in `.github/workflows/ci.yml` (ASan/UBSan build and CTest, bounded synthetic campaign with seed 1604, `pytest tests/storage`); weekly job `storage-endurance` in `.github/workflows/long.yml` (full campaign, seed 18) | First green run of both jobs on a PR to `develop` (SIMULATION, synthetic NOR flash) | [phase18a/INTEGRATION_REQUESTS.md](../phase18a/INTEGRATION_REQUESTS.md) |
| C02 | IR-19A-7 | 19A | CI owner | Run `tests/messenger-ui` in CI on a tree that has overlay 0900, so the 83 simulator flow runs happen instead of being skipped | Not stated; Medium (inferred) | Pinned firmware tree with overlay 0900 | RESOLVED (Phase 16.4). Evidence: job `messenger-ui` in `ci.yml` fetches the pinned tree, runs `build_profiles.sh --prepare`, runs `pytest tests/messenger-ui` with `M17LINK_REQUIRE_SIM=1` (a missing simulator fails, not skips), asserts 83 flow runs, and runs the menu audit | First green CI run (SIMULATION) | [phase19a/INTEGRATION_REQUESTS.md](../phase19a/INTEGRATION_REQUESTS.md) |
| C03 | IR-22A-5 | 22A | CI owners | Run `tests/audio-lab` and `tools/audio-lab/build_native.sh` in CI | Optional | numpy, `pycodec2==4.1.1` | RESOLVED (Phase 16.4). Evidence: job `audio-lab` in `ci.yml` (pycodec2 reference and native backend built on the runner, not uploaded; `AUDIOLAB_REQUIRE_FULL=1` turns skips into failures; `selftest --require-full`; reduced mode checked separately) and Windows job `windows-labs` (launchers from a path with a space and Hebrew letters, offline wheelhouse, missing-dependency ERROR 13, read-only analysis of a SYNTHETIC backup) | First green CI run (HOST). The native backend on Windows is still not built: see G02 | [phase22a/INTEGRATION_REQUESTS.md](../phase22a/INTEGRATION_REQUESTS.md) |
| C04 | 16.1-IR1 | 16.1 | 16.2 (workflows) / CI owner | Run `python -m pytest -q tests/firmware_validation` in CI in its own pytest process | **High** | none (stdlib; one test needs host `cc`) | RESOLVED (Phase 16.4): step "Firmware validation toolkit tests" in job `memory-and-docs`, own pytest process | Green CI run on `develop` (HOST) | [phase16-1/INTEGRATION_REQUESTS.md](../phase16-1/INTEGRATION_REQUESTS.md) |
| C05 | 16.1-IR3 | 16.1 | 16.2 (workflows) / CI owner | Run `tools/firmware-validation/feature_matrix.py` after the profile build in the firmware job and fail on exit 1 | **Medium** | Firmware job (profile build) | RESOLVED (Phase 16.4): step "Feature preservation matrix" in job `firmware`, after the RX+TX build; exit 1 fails the job | Green CI run on `develop` (HOST, BUILD) | [phase16-1/INTEGRATION_REQUESTS.md](../phase16-1/INTEGRATION_REQUESTS.md) |
| C06 | 16.1-IR2, 16.1-IR7, IR16.2-1, IR16.2-2 | 16.1, 16.2 | CI owner (standing constraints) | Keep running the RadioFoundry host tests after the overlays (includes `m17lStackViewTest`); never lower the ui or dmrrf stack floors without the gate failing; keep the `firmware-evidence` artifact and its `image_bytes`/`image_sha256` fields; never re-add a firmware binary upload | IR2 **High**; IR7 **Info**; 16.2 items non-blocking | none | RESOLVED (met as of Phase 16.4). Evidence: the firmware job in `ci.yml` runs `make -C firmware/_work/pr/tests/host` (default goal `run`; overlay 0601 adds the stack view test), `tools/fwmatrix/stack_gate.py --floors firmware/stack_floors.json`, and `check_no_binaries.py` before the `firmware-evidence` upload; `tests/tools/test_ci_policy.py` guards the upload | Standing: re-check whenever `ci.yml` changes | [phase16-1/INTEGRATION_REQUESTS.md](../phase16-1/INTEGRATION_REQUESTS.md), [phase16-2/INTEGRATION_REQUESTS.md](../phase16-2/INTEGRATION_REQUESTS.md) |
| C07 | IR16.2-4 | 16.2 | Owner | Make `windows-apps` a required status check on `develop` once it has been green for a week | Not stated; Low (inferred) | `windows-apps` stable | OPEN: not verifiable from a session. The branch-protection details returned HTTP 403 | Owner reads Settings, Branches | [phase16-2/INTEGRATION_REQUESTS.md](../phase16-2/INTEGRATION_REQUESTS.md) |
| C08 | IR-17A-10 | 17A | CI owner | Optional host-only CI job for `research/phase17a` (`build.sh host`, `xcheck.py`, KAT); needs network to fetch pinned libraries | Optional | Network access in CI | PAUSED: encryption research is paused; reopen if a Phase 17B is approved | – | [phase17a/INTEGRATION_REQUESTS.md](../phase17a/INTEGRATION_REQUESTS.md) |
| C09 | 19A-FU-3 (K-19A-13) | 19A | Owner of the SDK | One SDK test failed once and passed on two reruns; looks timing-dependent | Low (inferred) | none | OPEN: not investigated | CI history (HOST) | [phase19a/KNOWN_ISSUES.md](../phase19a/KNOWN_ISSUES.md) |
| C10 | 16.2-FU-1 | 16.2 | not named | Merge the three launchers (`launch_demo.py`, Studio `services.py`, the endurance harnesses) | Low (inferred) | none | OPEN | HOST tests | [phase16-2/APPLICATION_AUDIT.md](../phase16-2/APPLICATION_AUDIT.md#7-duplication) |

### Firmware and memory

| Row | Original ID(s) | Source phase | Owner | Description | Priority | Dependencies | Status | Remaining verification | Link |
|---|---|---|---|---|---|---|---|---|---|
| F01 | IR-19A-5 | 19A | Memory budget owner | Add Messenger V2 (Phase 19A) as a MEASURED item in `firmware/memory/budgets.json` | Not stated; Low (inferred) | none | RESOLVED (Phase 16.4). Evidence: item `M` in `firmware/memory/budgets.json`, MEASURED 20,684 B flash / 712 B RAM, in FULL FEATURE only; the L safety margin stays in every scenario; `tests/memory/test_profile_feature_switches.py` | `tests/memory` in CI (job `memory-and-docs`) | [phase19a/INTEGRATION_REQUESTS.md](../phase19a/INTEGRATION_REQUESTS.md) |
| F02 | IR-19A-6, K-19A-7 | 19A | Tools owner | `tools/memory/menu_audit.sh` should follow each screen's `#` action as well as OK, so it reaches the Chats | Not stated; Low (inferred) | none | RESOLVED (Phase 16.4). Evidence: `firmware/rf_tree/tests/host/m17lMenuAudit.c` and `tools/memory/menu_audit.sh` follow `#`, add the experimental profile (Chats reached only there), and `--check` fails if a step through `#` asks for TX, a send or a codeplug write; run in job `messenger-ui` | SIMULATION (menu walk) | [phase19a/KNOWN_ISSUES.md](../phase19a/KNOWN_ISSUES.md) |
| F03 | 19A-FU-4 (no source ID: the Messenger V2 switch leaked into `UI3_EXP`, found while integrating Phase 19A) | 19A | Firmware profiles owner | Messenger V2 must be on in `m17link-experimental` only, not in `UI3_EXP` (which feeds integration, lean and lean-net) | High (inferred: changes other profiles' images) | none | RESOLVED (Phase 16.4). Evidence: regression tests in `tests/memory/test_profile_feature_switches.py` (`test_ui3_exp_does_not_carry_v2`, `test_v2_off_by_default`) | HOST | [phase19a/INTEGRATION_REQUESTS.md](../phase19a/INTEGRATION_REQUESTS.md) |
| F04 | 16-K1, 16-K2, 16-K5, 16-HO-1 (HANDOFF "Hardware checks needed": HW-F3…F9, location fixes, two-radio position), 16.1 HARDWARE_CHECKLIST A–C, K16.1-1, K-19A-11, 19A-HO-1 (HANDOFF hardware checks 1–10), KI-22A-3, KI-22A-12, H-22A-1…4 | 16, 16.1, 19A, 22A | Owner / supervised hardware session | Run the supervised hardware checklists: lean on a DM32; lean-net with two clients; must-keep functions; location fixes; two-radio position report; `m17_stack` after boot and under load (16.1 B1–B7); Chats on the panel with send/receive states and CK803S timing (19A); listening tests and codec timing (22A) | High (inferred) | Owner flashes the profiles; H-22A-3 needs A01 (IR-22A-2) | BLOCKED_BY_HARDWARE: no phase since 12.1 ran these on a radio | HARDWARE | [phase16/HARDWARE_CHECKLIST.md](../phase16/HARDWARE_CHECKLIST.md), [phase16-1/HARDWARE_CHECKLIST.md](../phase16-1/HARDWARE_CHECKLIST.md), [phase19a/HANDOFF.md](../phase19a/HANDOFF.md), [phase22a/HARDWARE_VALIDATION_PLAN.md](../phase22a/HARDWARE_VALIDATION_PLAN.md) |
| F05 | IR-17A-02, 16-K3, 16-K4, K16.1-5, 17A Q1, 17A Q4, 17A RK8 | 16, 16.1, 17A | Firmware owner, next hardware session | Record task stack high-water marks and heap low-water under load on the radio (ui, dmrrf, host, radio tasks) to cross-check the static figures | IR-17A-02 **Medium** | F04 | BLOCKED_BY_HARDWARE. Static part done in 16.1 (overlay 0600: ui 640 B, dmrrf 396 B STATIC; floors gated in CI). No runtime reading exists | HARDWARE | [phase17a/INTEGRATION_REQUESTS.md](../phase17a/INTEGRATION_REQUESTS.md), [phase16/KNOWN_ISSUES.md](../phase16/KNOWN_ISSUES.md), [phase16-1/KNOWN_ISSUES.md](../phase16-1/KNOWN_ISSUES.md) |
| F06 | K16.1-4 | 16.1 | Owner (decision) | `m17link-experimental` ui task is 12 B short of the 640 B target (628 B); 12 more words cost 48 B RAM | Low | Owner decision | OPEN | BUILD (stack gate) | [phase16-1/KNOWN_ISSUES.md](../phase16-1/KNOWN_ISSUES.md) |
| F07 | K16.1-2, K16.1-3, K16.1-6, K16.1-8 (pre-16 overlap: SESSION3 S2-8) | 16.1 | RadioFoundry upstream / later UI pass | Idle-task headroom (upstream decision); a locked snapshot for the torn read of `ui_view()`; high-contrast theme chip colours; shorter "Band scope (RX only)" label (both catalogues) | Low / cosmetic | Upstream | OPEN | SIMULATION, STATIC | [phase16-1/KNOWN_ISSUES.md](../phase16-1/KNOWN_ISSUES.md) |
| F08 | IR16.2-3, 16-K10 | 16, 16.2 | Firmware (profile decision) | Format B location (fix time, source) is host and simulation only. Announce any location wire-format change, because the Station Map's schema copy would need a new version | Non-blocking; Low (inferred) | Firmware profile decision | OPEN | HARDWARE (two radios) | [phase16-2/INTEGRATION_REQUESTS.md](../phase16-2/INTEGRATION_REQUESTS.md), [phase16/KNOWN_ISSUES.md](../phase16/KNOWN_ISSUES.md) |
| F09 | IR16.2-6, 16.2-N9 (lock-folder part) | 16.2 | Firmware tooling | If CPS or flashing scripts add a device lock, use `m17link.devlock` with `/run/m17link` on Linux. The Gateway lock folder still defaults to `<data_dir>/run` | Non-blocking; Low (inferred) | Triggered only if firmware tooling adds a lock | OPEN (conditional, not triggered: no `devlock` use under `firmware/`) | HARDWARE P7 (two programs, one radio) | [phase16-2/INTEGRATION_REQUESTS.md](../phase16-2/INTEGRATION_REQUESTS.md) |
| F10 | IR-25.1-H1, KI-25.1-1 | 25.1 (from 25A review) | E.3 / UI owner | "Last heard" on homes E and E.3 counts only reports, not texts or voice: rename it or feed it from the call source | Medium | owner decision | OPEN | SIMULATION, then HARDWARE (hardware plan A-4) | [phase25-1/INTEGRATION_REQUESTS.md](../phase25-1/INTEGRATION_REQUESTS.md) |
| F11 | IR-25.1-H2, KI-25.1-2, KI-25.1-3 | 25.1 | E.3 / UI owner | E.3: RTL alignment of the VFO name row, translated "TX" label, received-stream codec, ellipsis on long channel names | Low | none | OPEN | SIMULATION | [phase25-1/INTEGRATION_REQUESTS.md](../phase25-1/INTEGRATION_REQUESTS.md) |
| F12 | IR-25.1-C1, IR-25A-06 | 25.1, 25A | Owner | Choose whether Lean + E.3 + V2 (evaluation configuration D, within every budget) becomes a profile, after hardware plan group A | Low (inferred) | F10, F04 | OPEN | Owner decision, then HARDWARE | [phase25-1/MEMORY_REPORT.md](../phase25-1/MEMORY_REPORT.md) |

### Messenger

| Row | Original ID(s) | Source phase | Owner | Description | Priority | Dependencies | Status | Remaining verification | Link |
|---|---|---|---|---|---|---|---|---|---|
| M01 | IR-18A-7, IR-19A-1, K-19A-1, K-19A-12 | 18A, 19A | Messaging UI ↔ storage | 18A asks the messenger side to review `m17m@0.1` (HELD handling, 255-byte limit). 19A asks storage to implement `m17l_conv_store_t` (133 B image): restore at start, save on idle after `cs.gen` changes, add a `cs` accessor or idle hook. Makes favorites and the filter survive a restart and could lift the 20-conversation limit | 18A-7 non-blocking; 19A-1 about 300 B flash; Medium (inferred) | S01 (approved area), S04 | OPEN: Phase 19B implements the store side in SIMULATION (`tools/messenger-simulator/storage_adapter/m17l_m17m.c` on m17m) and Phase 25.1 makes it share the contract m17a@1.1 with the 18B store; nothing runs on a radio store (S01) | HOST integration test, then HARDWARE (19A check 10) | [phase18a/MESSAGING_INTERFACE.md](../phase18a/MESSAGING_INTERFACE.md), [phase19a/STORAGE_INTERFACE.md](../phase19a/STORAGE_INTERFACE.md) |
| M02 | IR-19A-2, K-19A-3 | 19A | Messenger store owner (decision) | Keep a received message's destination or a "was broadcast" flag (bit 0x80 of `flags`) in the save image (version bump), so received broadcasts go to "Everyone" | Not stated; Medium (inferred) | Owner decision | RESOLVED (Phase 19B, merged in Phase 25.1). Evidence: a received message's destination is kept in the save image (`dst` byte in padding, older images load "not recorded"); broadcasts are grouped under Everyone; `tests/messenger-ui` C tests and the 133 simulator flows | HARDWARE (two radios; Phase 25.1 hardware plan D-2) | [phase19a/INTEGRATION_REQUESTS.md](../phase19a/INTEGRATION_REQUESTS.md) |
| M03 | IR-19A-3, K-19A-2 | 19A | Phase 19A owner | Fold Hebrew final forms and strip niqqud in `m17l_conv_match` (about 40 B) | Not stated; Medium (inferred) | none | RESOLVED (Phase 19B, merged in Phase 25.1). Evidence: `cp_fold` in `firmware/apps/m17l_conv.c` folds final forms and skips niqqud and bidi marks; search tests in `tests/messenger-ui` (67 checks × 3 builds) | Keypad on the radio (Phase 25.1 hardware plan A-7) | [phase19a/INTEGRATION_REQUESTS.md](../phase19a/INTEGRATION_REQUESTS.md) |
| M04 | IR-19A-4, K-19A-6 (pre-16 overlap: SESSION3 S2-6, S2-11) | 19A | Radio core / link-quality owner | Expose RSSI or link quality of the frame that carried each received message (1–2 B a message) | Not stated; Low (inferred) | Radio support at that point | OPEN | HARDWARE | [phase19a/INTEGRATION_REQUESTS.md](../phase19a/INTEGRATION_REQUESTS.md) |
| M05 | 19A-FU-1 (K-19A-5), 19A-FU-2 (K-19A-8) | 19A | not named | A cancel action for queued messages (CANCELLED is defined but never set); consider a callsign picker for search | Low (inferred) | Messenger change | OPEN | SIMULATION | [phase19a/KNOWN_ISSUES.md](../phase19a/KNOWN_ISSUES.md) |
| M06 | IR-22A-8 | 22A | Messaging UI session | If voice messages get a UI, show duration and size from VOICE_RECORDING_FEASIBILITY §1 | Low (inferred) | A voice-message feature | OPEN (conditional, not triggered) | SIMULATION | [phase22a/INTEGRATION_REQUESTS.md](../phase22a/INTEGRATION_REQUESTS.md) |
| M07 | IR-25.1-M1, KI-25.1-4, KI-25.1-5, KI-25.1-6 | 25.1 | Messenger owner | Hebrew Everyone rows: space between text and sender; ellipsis side in RTL search; favorites cleanup limit of 16 per save | Low | none | OPEN | SIMULATION | [phase25-1/INTEGRATION_REQUESTS.md](../phase25-1/INTEGRATION_REQUESTS.md) |

### Storage

| Row | Original ID(s) | Source phase | Owner | Description | Priority | Dependencies | Status | Remaining verification | Link |
|---|---|---|---|---|---|---|---|---|---|
| S01 | IR-18A-2, 18A-K1, 16.1 EXTERNAL_FLASH_AUDIT R1–R3 and "Category D" | 16.1, 18A | Owner + RadioFoundry maintainers | Decide whether M17Link gets an application area in data flash, granted upstream (e.g. `apps_addr/apps_size` in `hal_flash_map_t`, listed in `board.toml`'s protect list). Before first use: read-only CRC check and a backup on the owner's radio | Blocking for persistence on a radio | Upstream agreement; S02 | OPEN: no `apps_addr` in the repository; no range approved | Owner decision, then read-only HARDWARE check (16.1 R2/R3) | [phase18a/INTEGRATION_REQUESTS.md](../phase18a/INTEGRATION_REQUESTS.md), [phase18a/FLASH_OWNERSHIP.md](../phase18a/FLASH_OWNERSHIP.md), [phase16-1/EXTERNAL_FLASH_AUDIT.md](../phase16-1/EXTERNAL_FLASH_AUDIT.md) |
| S02 | IR-18A-11 | 18A | Memory docs owner | Withdraw the 16.1 R1 candidate 0x70B000–0x70DFFF: RadioFoundry reserves it for EEPROM-image growth | Not stated; Medium (inferred: an owner could approve a reserved range) | none | OPEN: `docs/phase16-1/EXTERNAL_FLASH_AUDIT.md` still calls it the default candidate | Docs review | [phase18a/INTEGRATION_REQUESTS.md](../phase18a/INTEGRATION_REQUESTS.md) |
| S03 | IR-18A-6, 18A-K2, 18A-K10, 18A-K11 (18A HARDWARE_VALIDATION_PLAN stages 0–3) | 18A | Hardware owner (with consent) | Answer the NOP question for the fitted flash part (up to 29 partial programs per page seen in simulation): datasheet first, then bench erase/program timing and power-cut tests | Before a radio uses the store; High (inferred) | Stage 0: datasheet only. Later stages: hardware and consent | OPEN: stage 0 (datasheet) needs no hardware and has not been done; stages 1–3 are HARDWARE | Datasheet check, then HARDWARE bench | [phase18a/HARDWARE_VALIDATION_PLAN.md](../phase18a/HARDWARE_VALIDATION_PLAN.md) |
| S04 | IR-18A-9, 18A-K3, 18A-K4, 18A-K5, 18A-K6, 18A-K7, 18A-K15 | 18A | Firmware owner (when integrating) | Integration rules: one task with at least 2.5 KB stack and a 1–4 KB work buffer; `M17S_MAX_SECTORS` ≤ 64 or larger logical sectors; not reentrant. Follow-ups: header-only mount, RAM cache of recent addresses, `m17s_gc_step` only in idle time | Not stated; Medium (inferred) | S01 | OPEN (design guidance; nothing integrated) | HOST, then HARDWARE timing | [phase18a/MEMORY_BUDGET.md](../phase18a/MEMORY_BUDGET.md), [phase18a/KNOWN_ISSUES.md](../phase18a/KNOWN_ISSUES.md) |
| S05 | IR-18A-8, IR-22A-4 | 18A, 22A | Audio session ↔ storage session | Agree storage-vs-audio rules: Codec 2 1600 frame 8 B / 40 ms, no erase while a voice frame is due, GC only in idle time; take 22A's voice-message record format into the store design | Non-blocking; Medium (inferred) | S01, S04 | OPEN: the two documents are consistent (22A STORAGE_INTERFACE uses 8 B per 40 ms and "program in idle time") but no agreement is recorded and the record formats are not reconciled | Session or owner decision; HOST model | [phase18a/INTEGRATION_REQUESTS.md](../phase18a/INTEGRATION_REQUESTS.md), [phase22a/STORAGE_INTERFACE.md](../phase22a/STORAGE_INTERFACE.md) |
| S06 | IR-18A-3 | 18A | RadioFoundry maintainers | Reserve RFKV key numbers for M17Link settings, or agree that settings stay in the M17Link area | Non-blocking; Low (inferred) | S01 | OPEN (upstream; not verifiable here) | Upstream answer | [phase18a/INTEGRATION_REQUESTS.md](../phase18a/INTEGRATION_REQUESTS.md) |
| S07 | IR-18A-4 | 18A | RadioFoundry maintainers | Clarify three POTENTIALLY USED ranges: image 0x10000–0x2FFFF and 0x90000–0x9AFFF; voice prompts at 0x7AF400; satellite store with `CONFIG_SATELLITE_TLE=n` | Non-blocking; Low (inferred) | none | OPEN (upstream) | Upstream answer | [phase18a/INTEGRATION_REQUESTS.md](../phase18a/INTEGRATION_REQUESTS.md) |
| S08 | IR-18A-5 | 18A | RadioFoundry maintainers | Fix the stale Puya trap in `hardware-dm32.md` §16 item 11; add the 0x14A000 and 0x176000 gaps and the 0x278000 overlap to the stock table | Non-blocking; Low (inferred) | none | OPEN (upstream) | Upstream docs | [phase18a/INTEGRATION_REQUESTS.md](../phase18a/INTEGRATION_REQUESTS.md) |
| S09 | 18A-K8, 18A-K9 | 18A | not named ("document for users") | User documentation: deletion is not a secure erase (optional "wipe" is the follow-up); going back to stock firmware may overwrite 0x6DC000–0xFFFFFF | Low (inferred) | S01 | OPEN | Docs review | [phase18a/KNOWN_ISSUES.md](../phase18a/KNOWN_ISSUES.md) |
| S10 | IR-25.1-S1, KI-25.1-7 | 25.1 (from 18A code) | Storage owner | Record sequence-number wrap: saturate and go read-only (or renumber) before 0xFFFFFFFF | Medium | none | OPEN | HOST test from `seqwrap.c` | [phase25-1/INTEGRATION_REQUESTS.md](../phase25-1/INTEGRATION_REQUESTS.md) |
| S11 | IR-25.1-S2, KI-25.1-8 | 25.1 | Messenger + storage owners | Route the 19B adapter's message and conversation writes through `m17a_*` (one writer for m17a@1.1) | Low | none | OPEN | HOST (`test_phase19b_store`, `tests/storage`) | [phase25-1/INTEGRATION_REQUESTS.md](../phase25-1/INTEGRATION_REQUESTS.md) |
| S12 | IR-25.1-S3, KI-25.1-9 | 25.1 | Storage owner | Migration for an m17a@1.0 store with a station at conversation id 1 or 2, if such a store can exist on a radio | Low | S01 | OPEN | HOST test with a 1.0 image | [phase18b/STORAGE_CONTRACT.md](../phase18b/STORAGE_CONTRACT.md) |

### Audio and codec

| Row | Original ID(s) | Source phase | Owner | Description | Priority | Dependencies | Status | Remaining verification | Link |
|---|---|---|---|---|---|---|---|---|---|
| A01 | IR-22A-2 | 22A | Firmware (future session) | On-radio "codec self-listen" diagnostic mode with no TX (design in LOOPBACK.md) | Not stated; Medium (inferred) | Needed by H-22A-3 (F04) | OPEN (design only) | HARDWARE | [phase22a/INTEGRATION_REQUESTS.md](../phase22a/INTEGRATION_REQUESTS.md), [phase22a/LOOPBACK.md](../phase22a/LOOPBACK.md) |
| A02 | IR-22A-3, KI-22A-7 | 22A | Firmware audio (future session) | Evaluate a look-ahead or soft limiter before the encoder so the fixed-point decoder does not saturate on hot input; keep the upstream HPF/limiter; no spectral NR, no gate | Not stated; Medium (inferred) | none | OPEN | HOST, then HARDWARE listening | [phase22a/INTEGRATION_REQUESTS.md](../phase22a/INTEGRATION_REQUESTS.md) |
| A03 | IR-22A-6 | 22A | Codec licence track | Resolve the licence of the c2fx 3200 table (codec2 issue 81). Blocks redistribution of a radio-fx binary and of RX+TX firmware images | Not stated; High (inferred: blocks distribution) | Upstream licence answer | OPEN: `ci.yml` still builds the native backend on the runner without uploading it, because the licence is unresolved | Legal / upstream | [phase22a/INTEGRATION_REQUESTS.md](../phase22a/INTEGRATION_REQUESTS.md), [CODEC2_LICENCE_PATHS.md](CODEC2_LICENCE_PATHS.md) |
| A04 | IR-22A-7, KI-22A-1 | 22A | Owner's choice (upstream Codec 2) | Report upstream that `codec2_rand()` state is process-global, so decoders interfere | Optional | Owner approves an outbound report | OPEN: upstream issue not filed | – | [phase22a/INTEGRATION_REQUESTS.md](../phase22a/INTEGRATION_REQUESTS.md) |
| A05 | 22A-FU-1 (KI-22A-9) | 22A | not named | Raw `.c2` frame export from the lab, for storage tests | Low (inferred) | Useful for S05 | OPEN | HOST | [phase22a/KNOWN_ISSUES.md](../phase22a/KNOWN_ISSUES.md) |
| A06 | 22A-HO-2 (KI-22A-5), 22A-FU-2 (KI-22A-4) | 22A | Owner; next session with a C-SKY toolchain | Owner records the Hebrew and English scripts (kept locally); re-run the `research/codec2` C-SKY build when a toolchain is available | Low (inferred) | Owner consent; toolchain | OPEN | HOST (C-SKY build); owner recordings | [phase22a/HANDOFF.md](../phase22a/HANDOFF.md), [phase22a/KNOWN_ISSUES.md](../phase22a/KNOWN_ISSUES.md) |
| A07 | IR-25.1-A1, KI-25.1-10, IR-22B-3 (re-diagnosed) | 22B, 25.1 | c2x1600 / codec owner | The 1600 start-up click comes from the encoder's all-zero first frame: emit a valid silence frame, update the golden vectors, check whether the radio transmits it | Medium | none (code); SDR capture for the TX question | OPEN | HOST, then HARDWARE (plan C-3) | [phase25-1/AUDIO_REVIEW.md](../phase25-1/AUDIO_REVIEW.md) |

### Gateway, Home Station, Station Map, SDR and Studio

| Row | Original ID(s) | Source phase | Owner | Description | Priority | Dependencies | Status | Remaining verification | Link |
|---|---|---|---|---|---|---|---|---|---|
| G01 | IR16.2-5 (P1/P2 part), 16-K15, 16-HO HW-P4, 16.2-N14, 16.2-N9 (Gateway unit limits part), 16 HOME_STATION_INTEGRATION §4 (Pi measurements) | 16, 16.2 | Owner | 24 h run on a Pi 5 with `tools/phase16_2/pi_validation.py`: Pi performance numbers, decide whether the Gateway RSS floor rise (68.6 → 75.8 MB in 120 min) is a leak or a cache, then set the Gateway unit's memory and task limits | Not stated; Medium (inferred) | Pi 5 | BLOCKED_BY_HARDWARE: the runner exists; nothing has run on a Pi | HARDWARE (Pi) | [phase16-2/HARDWARE_CHECKLIST.md](../phase16-2/HARDWARE_CHECKLIST.md), [phase16-2/KNOWN_ISSUES_REVIEW.md](../phase16-2/KNOWN_ISSUES_REVIEW.md) |
| G02 | IR16.2-5 (W1–W6 part), 16-K16 (end-user part), 18A-K12, KI-22A-2, 22A MASTER_CHECKLIST "Windows 11 run", 22A-HO-1, 16-FU-1 (HOME_STATION_INTEGRATION §4: SDRconnect lock across sleep/resume) | 16, 16.2, 18A, 22A | Owner | On an end user's Windows PC: app checks W1–W6; the 18A backup-analyzer launcher (synthetic file first); the 22A audio lab including the native radio-fx backend (never built with MSVC or MinGW); SDRconnect lock across sleep/resume | Not stated; Medium (inferred) | Windows PC | BLOCKED_BY_HARDWARE. CI side covered: `windows-apps` (16.2) and `windows-labs` (Phase 16.4: launchers, offline install, reduced-mode self-test, synthetic backup). Not covered by CI: native backend on Windows, a real user PC, sleep/resume | HARDWARE (end-user Windows) | [phase16-2/HARDWARE_CHECKLIST.md](../phase16-2/HARDWARE_CHECKLIST.md), [phase18a/KNOWN_ISSUES.md](../phase18a/KNOWN_ISSUES.md), [phase22a/KNOWN_ISSUES.md](../phase22a/KNOWN_ISSUES.md), [phase16/HOME_STATION_INTEGRATION.md](../phase16/HOME_STATION_INTEGRATION.md#4-open-items) |
| G03 | 16.1-IR6 | 16.1 | 16.2 (Studio) | Optionally show `m17_stack` (`stk.<task>`, `warn_tasks`, `valid`) in the Studio diagnostics view | **Low** | none | OPEN: no `m17_stack` or `warn_tasks` under `studio/` | SIMULATION; HARDWARE for live values | [phase16-1/INTEGRATION_REQUESTS.md](../phase16-1/INTEGRATION_REQUESTS.md) |
| G04 | 16.2-N13 | 16.2 | not named | Station Map `GET /api/v1/stations` is linear in the station count (200 ms p95 at 1000). Paging or a bounding box is an API change | Not stated; Low (inferred) | API change decision | OPEN | Scale run (SIMULATION) | [phase16-2/KNOWN_ISSUES_REVIEW.md](../phase16-2/KNOWN_ISSUES_REVIEW.md) |
| G05 | 16.2-HO-1 | 16.2 | not named | Gateway `/conversations` still scans every message; a summary table needs a schema change | Low (inferred) | Schema change | OPEN | Performance run (SIMULATION) | [phase16-2/HANDOFF.md](../phase16-2/HANDOFF.md) |
| G06 | 16.2-U3, 16.2-U4, 16.2-U5, 16.2-U6 (uptime format), 16.2-U8 | 16.2 | "next UI pass" | Studio toolbar and status bar stay English in Hebrew mode; "Check components" output is English; empty area on the start page at 1440×900; Home Station uptime format; no automated contrast check for dark themes | Low / cosmetic | none | OPEN | SIMULATION screenshots | [phase16-2/UI_REVIEW.md](../phase16-2/UI_REVIEW.md) |

### Docs and process

| Row | Original ID(s) | Source phase | Owner | Description | Priority | Dependencies | Status | Remaining verification | Link |
|---|---|---|---|---|---|---|---|---|---|
| D01 | 16.1-IR4, 16.1-IR5, IR-18A-10, IR-22A-1, 16.4-HO-1 (no source ID: root docs not updated since Phase 16) | 16.1, 18A, 22A (and 16.2, 17A, 19A, which filed no request) | Maintainer / docs owner | Record the post-Phase-16 phases in the root documents: STATUS firmware row for 16.1 (ui 640 B / dmrrf 396 B STATIC; `m17_stack` view NOT HARDWARE VERIFIED) and a CHANGELOG entry; link `docs/phase18a/` from `docs/INDEX.md` with the STATUS line "research store, SIMULATION only; no physical area approved"; Phase 22A in STATUS, INDEX and ROADMAP ("HOST_VERIFIED (133 tests, selftest 13/13); radio NOT VERIFIED") | 16.1-IR4 **Medium**; 16.1-IR5 **Low**; others Low (inferred) | none | RESOLVED (Phase 16.4 docs update of STATUS.md, ROADMAP.md, CHANGELOG.md, docs/INDEX.md and README.md) | Confirm each quoted line is present once the Phase 16.4 docs commit lands; docs link check (job `memory-and-docs`) | [phase16-1/INTEGRATION_REQUESTS.md](../phase16-1/INTEGRATION_REQUESTS.md), [phase18a/INTEGRATION_REQUESTS.md](../phase18a/INTEGRATION_REQUESTS.md), [phase22a/INTEGRATION_REQUESTS.md](../phase22a/INTEGRATION_REQUESTS.md), [STATUS.md](../../STATUS.md) |
| D02 | IR-17A-01 | 17A | Docs owner | Correct `docs/architecture/FUTURE_CAPABILITIES.md` §1 ("STM32F4 has no AES hardware" does not describe the DM-32UV: HR_C7000 / C-SKY CK803S), and add pointers to `docs/phase17a/` from `docs/planning/PHASE17_SECURITY_DESIGN.md` and ROADMAP Phase 17 | **Low** | Ideally with 17A D10 (one stated policy) | OPEN: the correction is a factual docs fix, not encryption work. `FUTURE_CAPABILITIES.md` still has the sentence; `PHASE17_SECURITY_DESIGN.md` has no `phase17a` link. ROADMAP.md has no `phase17a` link either, including in the uncommitted Phase 16.4 docs update | Docs review | [phase17a/INTEGRATION_REQUESTS.md](../phase17a/INTEGRATION_REQUESTS.md), [FUTURE_CAPABILITIES.md](../architecture/FUTURE_CAPABILITIES.md) |
| D03 | IR-18A-12 | 18A | Release owner | Add to `HARDWARE_VALIDATION_MATRIX.md`: "Persistent storage (research store `M17P`): NOT VERIFIED on hardware" | Not stated; Low (inferred) | none | RESOLVED (Phase 16.4): row HW-ST1 names `M17P`, links HARDWARE_VALIDATION_PLAN.md and is BLOCKED (no owner-approved area); HW-ST2 covers the backup analyzer on a real backup | Hardware run once an area is approved (HW-ST1) | [phase18a/INTEGRATION_REQUESTS.md](../phase18a/INTEGRATION_REQUESTS.md), [HARDWARE_VALIDATION_MATRIX.md](../release/HARDWARE_VALIDATION_MATRIX.md) |
| D04 | IR16.2-7 | 16.2 | Owner | Release notes of the next release must say that legacy Gateway tokens stop working 30 days after the upgrade to schema v5 (16-K12) | Not stated; Medium (inferred: operator lock-out) | Next release (none exists) | OPEN: CHANGELOG has no release entry for schema v5 or legacy tokens | Release checklist | [phase16-2/INTEGRATION_REQUESTS.md](../phase16-2/INTEGRATION_REQUESTS.md) |
| D05 | IR-17A-04 | 17A | Core owner | When `core/src/m17_rx.c` is next touched, cite M17 2.2.0 §3.1.2 (packet discard rule) | **Low** | Next edit of the file | OPEN (trigger not reached: the comment still says only "spec 3.1.2") | Code review | [phase17a/INTEGRATION_REQUESTS.md](../phase17a/INTEGRATION_REQUESTS.md) |

### Security research (Phase 17A; encryption paused)

Encryption implementation is PAUSED. Phase 17A was research and design only. Everything here waits for an owner
decision to start a Phase 17B; none of it is open work.

| Row | Original ID(s) | Source phase | Owner | Description | Priority | Dependencies | Status | Remaining verification | Link |
|---|---|---|---|---|---|---|---|---|---|
| X01 | 17A D1, D2, D3, 16-K17, RK3, RK4 | 17A (16) | Owner (decision) | Decisions that gate a 17B design: D1 (CTR only vs CTR + MAC / AEAD), D2 (legal path: licence category and band; no on-air use before written confirmation), D3 (accept the key-custody model) | High (inferred) | Regulatory answers Q-REG-1…7 | PAUSED | Owner decision; independent review | [phase17a/OPEN_QUESTIONS.md](../phase17a/OPEN_QUESTIONS.md) |
| X02 | IR-17A-03, 17A D5, 17A Q10, RK1 | 17A | Firmware owner + RadioFoundry; owner (D5) | Can an M17Link field be appended to RF's `settings_t` for a counter reservation, and how is it written? Or is the key RAM-only, reloaded at each boot? | **High (before 17B)** | D5 | PAUSED | Upstream answer; HARDWARE (write endurance) | [phase17a/INTEGRATION_REQUESTS.md](../phase17a/INTEGRATION_REQUESTS.md) |
| X03 | IR-17A-06, 17A D4, 17A Q12, RK2 | 17A | Firmware owner; owner (D4) | Audit DebugLink views, `READ_MEM` windows, the crash record and uiSim capture for key or plaintext exposure; evaluate a protected profile without `READ_MEM` on SRAM | **High** | D4 | PAUSED | STATIC audit, then HARDWARE | [phase17a/INTEGRATION_REQUESTS.md](../phase17a/INTEGRATION_REQUESTS.md) |
| X04 | IR-17A-05 | 17A | Studio / SDK owner | Design only: a write-only key-provisioning command with on-radio confirmation (`cps.write_to_radio` refuses today) | **High (17B design)** | X01 | PAUSED | Design review | [phase17a/INTEGRATION_REQUESTS.md](../phase17a/INTEGRATION_REQUESTS.md) |
| X05 | IR-17A-07, RK6 | 17A | Applications (16.2) | Add "network key" and future key-file patterns to the diagnostics-ZIP redaction list and its tests (Home Station, SDR, Studio) | **Medium** | No key file exists yet | PAUSED (no key exists to redact; not in the code today) | HOST tests | [phase17a/INTEGRATION_REQUESTS.md](../phase17a/INTEGRATION_REQUESTS.md) |
| X06 | IR-17A-08, 17A D6, RK5 | 17A | Gateway / SDR owner; owner (D6) | Decide Telegram and export behaviour for protected content before any exists; proposed default "do not forward" | **Medium** | D6 | PAUSED | Owner decision; HOST tests with `MockTelegramApi` | [phase17a/INTEGRATION_REQUESTS.md](../phase17a/INTEGRATION_REQUESTS.md) |
| X07 | IR-17A-09, 17A D7, RK9 | 17A | Repository owner; owner (D7) | When a library is chosen: vendor it pinned, add its licence to `THIRD_PARTY_NOTICES.md`, run SP 800-38A F.5.5/F.5.6 vectors in CTest and the firmware test harness | **Medium (17B+)** | D7 | PAUSED (no library chosen) | CI (CTest) | [phase17a/INTEGRATION_REQUESTS.md](../phase17a/INTEGRATION_REQUESTS.md) |
| X08 | 17A D8, D9, D10, D11, RK14, RK15 | 17A | Owner (decision) | Who decrypts on the receive side (D8), which profiles (D9), amend `PHASE17_SECURITY_DESIGN.md` to one policy (D10), cryptoperiod (D11) | Not stated; Medium (inferred) | X01 | PAUSED | Owner decision | [phase17a/OPEN_QUESTIONS.md](../phase17a/OPEN_QUESTIONS.md) |
| X09 | 17A Q1–Q14 (Q1, Q4, Q10, Q12 also in F05, X02, X03), Q-REG-1…7 | 17A | Design / radio / datasheet / desk check | Open technical and regulatory questions: entropy source, HR_C7000 crypto blocks, sender prefix, counter-block format, protected indicator, padding, key check value, clone detection, Mbed TLS 4.x size, re-check of the 2026-11 advisory ID | Not stated; Medium (inferred) | various | PAUSED | As listed in the source | [phase17a/OPEN_QUESTIONS.md](../phase17a/OPEN_QUESTIONS.md), [phase17a/REGULATORY_REVIEW.md](../phase17a/REGULATORY_REVIEW.md) |
| X10 | RK11, RK12, RK16 | 17A | Design; next 17x session | Risk-register items with no IR: interoperability confusion with other M17 radios (RK11); M17 spec churn (RK12); 17A memory figures predate 16.1 ("UI task 416 B free"; 16.1 raised it to 640 B STATIC) and MEMORY_FEASIBILITY was never re-checked (RK16) | Low (register scores 4–8) | none | PAUSED | Desk re-check when 17B starts | [phase17a/RISK_REGISTER.md](../phase17a/RISK_REGISTER.md) |
| X11 | 17A RK7, RK13 | 17A | Design | Silent cleartext fallback (RK7) and users reading "[P]" as "verified sender" (RK13): UX rules exist as concepts only | Low (register scores 8–9) | X01 | PAUSED (register: "Concept only") | Design review | [phase17a/RISK_REGISTER.md](../phase17a/RISK_REGISTER.md), [phase17a/UX_CONCEPTS.md](../phase17a/UX_CONCEPTS.md) |

## Known issues still open

Known issues that stay open. Most are tracked by a register row; the rest are accepted limitations with no action
planned, and are listed so they are not lost.

| ID | Phase | Issue | Status | Row |
|---|---|---|---|---|
| 16-K1, 16-K2, 16-K5 | 16 | Nothing new in Phase 16 is hardware-validated; lean never run on a DM32; lean-net with two clients untested | BLOCKED_BY_HARDWARE | F04 |
| 16-K3, 16-K4 | 16 | dmrrf and UI stack high-water not measured at runtime (static: 396 B / 640 B after 16.1) | BLOCKED_BY_HARDWARE | F05 |
| 16-K10 | 16 | Format B location is host and simulation only; v1 has no fix time | OPEN | F08 |
| 16-K14 | 16 | `tests/sdk/test_file_session.py` is slow under CPU load | OPEN (no action planned) | – |
| 16-K15 | 16 | No Pi performance numbers | BLOCKED_BY_HARDWARE | G01 |
| 16-K16 | 16 | Windows launcher and lock not run on an end user's PC (CI part resolved by `windows-apps`) | BLOCKED_BY_HARDWARE | G02 |
| 16-K17 | 16 | No external security review; encryption not implemented | PAUSED | X01 |
| K16.1-1 | 16.1 | Nothing from 16.1 has run on a radio | BLOCKED_BY_HARDWARE | F04 |
| K16.1-2, K16.1-3, K16.1-6, K16.1-8 | 16.1 | Idle-task headroom; torn `ui_view()` read; high-contrast chip text; "Band scope (RX only)" label | OPEN | F07 |
| K16.1-4 | 16.1 | Experimental ui task 628 B, 12 B short of target | OPEN | F06 |
| K16.1-5 | 16.1 | Static checker: 91 estimated functions, 2 unresolved indirect calls | BLOCKED_BY_HARDWARE | F05 |
| K16.1-7 | 16.1 | Boot splash "LINK"/"M17" touch | OPEN (cosmetic, no fix planned) | – |
| K16.1-9 | 16.1 | `m17-full-exp` lab margins | OPEN (accepted for a lab profile) | – |
| K16.1-10 | 16.1 | Reproducibility depends on the commit time of `HEAD` | OPEN (by design, documented) | – |
| K16.1-11 | 16.1 | `test_phase9_kit.py` needs pyserial, PySide6 and libegl1 locally | OPEN (documented) | – |
| K16.1-12 | 16.1 | `tests/memory` skips 6 tests (B00/B18/B19 not measured) | OPEN (run `tools/memory/build_matrix.sh B00 B18 B19` when needed) | – |
| 16.2-N9 | 16.2 | Gateway lock folder is not `/run/m17link`; Gateway unit has no memory or task limits | OPEN / BLOCKED_BY_HARDWARE | F09, G01 |
| 16.2-N13 | 16.2 | Station Map `/stations` linear in station count | OPEN | G04 |
| 16.2-N14 | 16.2 | Gateway RSS floor rise: leak or cache undecided | BLOCKED_BY_HARDWARE | G01 |
| 16.2-U3, U4, U5, U6, U8 | 16.2 | Open UI findings | OPEN | G06 |
| RK1–RK6, RK8, RK9, RK11, RK12, RK14–RK16; RK7, RK13 | 17A | Risk register (Phase 17A has no KNOWN_ISSUES file; RK10 is closed by recommendation) | PAUSED | X01–X11, F05 |
| 18A-K1 | 18A | No physical area approved | OPEN | S01 |
| 18A-K2, 18A-K10, 18A-K11 | 18A | NOP of the fitted flash unknown; device times are estimates; torn-write models may differ from a real chip | OPEN | S03 |
| 18A-K3…K7, 18A-K15 | 18A | Mount time, lookup scans, foreground GC, 1.7 KB worst stack, index RAM, not reentrant | OPEN | S04 |
| 18A-K8, 18A-K9 | 18A | Deletion is not a secure erase; going back to stock may overwrite the area | OPEN | S09 |
| 18A-K12 | 18A | Windows launcher not run on an end user's Windows PC (CI run added in Phase 16.4: `windows-labs`) | BLOCKED_BY_HARDWARE | G02 |
| 18A-K13 | 18A | Analyzer sector classes are heuristics | OPEN (documented limit) | – |
| 18A-K14 | 18A | Capacity model is a conservative lower bound | OPEN (no action) | – |
| K-19A-1, K-19A-12 | 19A | Local state is volatile; 20-conversation limit comes from the store | OPEN | M01 |
| K-19A-2 | 19A | Search folds ASCII case only | OPEN | M03 |
| K-19A-3 | 19A | Destination of a received message not stored | OPEN | M02 |
| K-19A-4 | 19A | TRANSMITTING is radio-level evidence | OPEN (documented, no follow-up) | – |
| K-19A-5, K-19A-8 | 19A | CANCELLED never set; callsign search is slow | OPEN | M05 |
| K-19A-6 | 19A | No per-message RSSI or channel | OPEN | M04 |
| K-19A-9 | 19A | Arrow marks not mirrored in Hebrew | OPEN (cosmetic, no follow-up) | – |
| K-19A-10 | 19A | Characters outside the font draw as `?` | OPEN (font scope, no follow-up) | – |
| K-19A-11 | 19A | CK803S timing and panel rendering not measured | BLOCKED_BY_HARDWARE | F04 |
| K-19A-13 | 19A | Possible flaky SDK test | OPEN | C09 |
| KI-22A-1 | 22A | `codec2_rand()` state is process-global | OPEN | A04 |
| KI-22A-2 | 22A | Windows native backends NOT VERIFIED | BLOCKED_BY_HARDWARE | G02 |
| KI-22A-3, KI-22A-12 | 22A | No hardware run; STOI is not a quality measure, listening is required | BLOCKED_BY_HARDWARE | F04 |
| KI-22A-4, KI-22A-5 | 22A | No C-SKY figures in this phase; no real or Hebrew speech in the corpus | OPEN | A06 |
| KI-22A-6 | 22A | Reference heap figure differs from the historical one; both are quoted | OPEN (unresolved, no action planned) | – |
| KI-22A-7 | 22A | Fixed-point decoder saturates on hot input | OPEN | A02 |
| KI-22A-8 | 22A | 1600 adds low-level noise on digital silence | OPEN (characterised only) | – |
| KI-22A-9 | 22A | No raw-frame export | OPEN | A05 |
| KI-22A-10 | 22A | Loopback latency is a browser estimate | OPEN (documented) | – |
| KI-22A-13 | 22A | Benchmark tails are noisy on a shared VM | OPEN (documented) | – |
| KI-22A-14 | 22A | The 8 kHz AudioContext may be refused by some browsers; verified with Chromium only | OPEN (documented) | – |
| KI-25.1-1 | 25.1 | "Last heard" on homes E/E.3 counts only reports | OPEN | F10 |
| KI-25.1-2, KI-25.1-3 | 25.1 | E.3: Hebrew VFO name row alignment, "TX" label, codec label; long names cut without ellipsis | OPEN | F11 |
| KI-25.1-4, KI-25.1-5, KI-25.1-6 | 25.1 | Hebrew Everyone sender spacing; RTL search ellipsis; favorites cleanup 16 per save | OPEN | M07 |
| KI-25.1-7, KI-25.1-8, KI-25.1-9 | 25.1 | Storage sequence wrap; two writers of m17a@1.1; 1.0 → 1.1 id migration | OPEN | S10, S11, S12 |
| KI-25.1-10 | 25.1 | 1600 start-up click from the encoder's zero first frame | OPEN | A07 |
| KI-25.1-12 | 25.1 | Nothing from Phase 25.1 ran on a radio, SDR, Pi or Windows laptop | BLOCKED_BY_HARDWARE | F04 |

Sources: [phase16/KNOWN_ISSUES.md](../phase16/KNOWN_ISSUES.md), [phase16-1/KNOWN_ISSUES.md](../phase16-1/KNOWN_ISSUES.md),
[phase16-2/KNOWN_ISSUES_REVIEW.md](../phase16-2/KNOWN_ISSUES_REVIEW.md), [phase16-2/UI_REVIEW.md](../phase16-2/UI_REVIEW.md),
[phase17a/RISK_REGISTER.md](../phase17a/RISK_REGISTER.md), [phase18a/KNOWN_ISSUES.md](../phase18a/KNOWN_ISSUES.md),
[phase19a/KNOWN_ISSUES.md](../phase19a/KNOWN_ISSUES.md), [phase22a/KNOWN_ISSUES.md](../phase22a/KNOWN_ISSUES.md).

## Resolved, with evidence

Phase 16.4 (this phase):

- **IR-18A-1** (C01): jobs `storage` (`ci.yml`) and `storage-endurance` (`long.yml`).
- **16.1-IR1** (C04): `tests/firmware_validation` in job `memory-and-docs`.
- **16.1-IR3** (C05): `feature_matrix.py` in job `firmware`.
- **IR-18A-12** (D03): row HW-ST1 of the hardware validation matrix.
- **IR-19A-7** (C02): job `messenger-ui` with `M17LINK_REQUIRE_SIM=1` and an asserted 83 flow runs.
- **IR-22A-5** (C03): jobs `audio-lab` (`AUDIOLAB_REQUIRE_FULL=1`, `selftest --require-full`) and `windows-labs`.
- **IR-19A-5** (F01): item `M` in `firmware/memory/budgets.json` (MEASURED 20,684 B flash / 712 B RAM, FULL FEATURE;
  L margin kept), tested by `tests/memory/test_profile_feature_switches.py`.
- **IR-19A-6, K-19A-7** (F02): `firmware/rf_tree/tests/host/m17lMenuAudit.c` and `tools/memory/menu_audit.sh` follow
  `#`, include the experimental profile, and fail `--check` on a step through `#` that asks for TX, a send or a
  codeplug write.
- **Messenger V2 leak into `UI3_EXP`** (F03): `tests/memory/test_profile_feature_switches.py`.
- **Root docs stale since Phase 16; 16.1-IR4, 16.1-IR5, IR-18A-10, IR-22A-1** (D01): Phase 16.4 docs update of
  STATUS.md, ROADMAP.md, CHANGELOG.md, docs/INDEX.md and README.md.
- **16.1-IR2, 16.1-IR7, IR16.2-1, IR16.2-2** (C06): standing constraints, still met by the firmware job in `ci.yml`
  after the Phase 16.4 changes (host tests, stack gate, `check_no_binaries.py`, `firmware-evidence`).

Earlier phases:

- **16-K6** (daily image built from a modified tree): [phase16-1/REPRODUCIBILITY.md](../phase16-1/REPRODUCIBILITY.md)
  §1 shows `m17link-daily` identical in four builds from two clean clones of `97df1ee`.
- **16-K7** (firmware image uploaded as a CI artifact): fixed in 16.2 (PR #4). `ci.yml` uploads only
  `firmware-evidence` after `check_no_binaries.py`; `tests/tools/test_ci_policy.py` guards it.
- **16-K8** (default branch and protection): the GitHub REST API (read-only, 2026-12-15) reports `default_branch:
  main` and `main`/`develop` as `protected: true`. The required checks could not be read (HTTP 403), so C07 stays open.
- **16-K9** (PRs #1 and #2 open): both closed (not merged); the historical branches listed in REPOSITORY_CLEANUP §2
  are gone. They had no unique commits.
- **16-K11** (Studio starts EmbeddedStationMap): fixed in 16.2; `studio/m17link_studio/hub_view.py`,
  `tests/system/test_studio_services.py`.
- **16-K12** (legacy tokens never expire): fixed in 16.2 (schema v5, 30-day grace), `tests/gateway/test_k12_legacy_tokens.py`.
  The operator notice is still open (D04).
- **16-K13** (conftest package names): `tests/{gateway,home_station,station_map}/__init__.py` exist and the `apps` job
  runs the four suites in one process.
- **16-K16, CI part**: job `windows-apps`. The end-user part stays in G02.
- **16-K18** (Station Map age-based eviction): `tests/station_map/test_k18_retention.py` (Station Map schema v3).
- **Session 3 IR-1…IR-9** ([home-station/INTEGRATION_REQUESTS.md](../home-station/INTEGRATION_REQUESTS.md)): done in
  Phase 16 and re-verified in 16.2 ([phase16-2/IR_VERIFICATION.md](../phase16-2/IR_VERIFICATION.md)); IR-7 finished in
  16.2 (`synthetic_repeat` in `sdr/m17link_sdr/config.py`, `runner.py`, `cli.py`).
- **16.2-N1…N8** fixed with tests; **N10** runner infrastructure; **N11, N12** by design or cosmetic
  ([phase16-2/KNOWN_ISSUES_REVIEW.md](../phase16-2/KNOWN_ISSUES_REVIEW.md)).
- **16.2-U1, U2, U7** fixed ([phase16-2/UI_REVIEW.md](../phase16-2/UI_REVIEW.md)).
- **IR-19A-8**: no action needed; the source says so.
- **18A-K16** (alignment and HELD-count bugs): fixed in 18A with regression tests. **18A-K17**: branch naming only.
- **17A RK10** (wolfCrypt GPL-3.0): closed by recommendation in the risk register.
- **KI-22A-11** (9.6 MB PNG gallery in history; squash merge suggested): SUPERSEDED. PR #7 was merged with a merge
  commit (`9ceb71e`), so commit `36f2b30` is in the history of `develop`. Removing it would need a history rewrite,
  which AGENTS.md forbids. Accepted as is.

## Notes and ambiguities

1. **"PR left open" in the hand-offs is stale.** The hand-offs of 16.1 (#5), 16.2 (#4), 17A (#6), 22A (#7), 18A (#8)
   and 19A (#9) say their PR was left open. All of PRs #4–#9 are merged into `develop` (merge commits `ce90d3f`,
   `e417448`, `237bc1c`, `9ceb71e`, `9d1fbb4`, `e77c3ac`).
2. **D01 is marked RESOLVED on the strength of the Phase 16.4 docs update.** When this register was written, that
   update was in the working tree but not yet committed: STATUS.md, ROADMAP.md, CHANGELOG.md and docs/INDEX.md now have
   rows for 16.1–22A. The wording is not word for word what the requests asked (for example, the 22A STATUS row
   now gives "133 tests, self-test 13/13"). If a later update drops these rows, reopen D01.
3. **CI items checked and left open.** IR-18A-10 and IR-22A-1 were flagged as possibly CI-related; they are root-doc
   requests and are covered by D01, not by a CI job. IR-18A-12 is a release-matrix row (D03), resolved by HW-ST1.
   16.1-IR1 and 16.1-IR3 (C04, C05) were added to CI in Phase 16.4 after this register's first draft.
4. **Statuses mapped from the inventory.** "PARTIAL" (F05, S05) and "STANDING" (C06) are not in this vocabulary.
   F05's static part is done and the rest needs a radio, so it is BLOCKED_BY_HARDWARE. S05 has compatible documents but
   no recorded agreement, so it is OPEN. C06 is met today and marked RESOLVED with a standing re-check.
5. **Encryption and frequency hopping are PAUSED.** Every Phase 17A item is PAUSED (X01–X11, C08), including the
   redaction request X05, because no key exists yet. The two 17A items that are not encryption work stay OPEN: D02
   (a factual docs correction) and D05 (a spec citation). No integration request in these phases concerns frequency
   hopping.
6. **Hardware.** Nothing listed here has been verified on hardware since Phase 12.1. Hardware-only rows are
   BLOCKED_BY_HARDWARE. S03 is OPEN rather than blocked because its first stage needs only the datasheet.
7. **ID collisions.** 16.1's `IR1–IR7` and Session 3's `IR-1–IR-9` overlap, as do the `K` series of Phase 16 and 18A.
   The `16.1-`, `16-` and `18A-` prefixes are added here and do not appear in the source documents. F03 and D01 carry
   IDs made up here (`19A-FU-4`, `16.4-HO-1`) because the source had none.
8. **Missing root-doc requests.** 16.2, 17A and 19A filed no request to update STATUS.md or `docs/INDEX.md`; D01
   covers them anyway.
9. **Upstream items** (S06–S08, parts of S01, X02, A03, A04) cannot be verified from this repository.
10. **Merged phase branches** are still on GitHub (`fix/firmware-stabilization`, `fix/application-stabilization`,
    `docs/phase17a-security-research`, `feature/offline-audio-lab`, and two `claude/*` branches). No document asks to
    delete them. Observation only.
11. **Inferred priorities** are a starting point. "Non-blocking" in a source table was not read as Low by itself.

## Session 4 (DATA ONLY and voice), 2026-12-18

Product decision: **no stored voice on the DM32** (see [data-only-voice/ARCHITECTURE.md](../data-only-voice/ARCHITECTURE.md)). Rows M06 and S05 (and the stored-voice parts of
IR-18B / IR-22A) are **proposed SUPERSEDED** by that decision; their owners decide, this session did not change their status.
Details and proposed patches: [data-only-voice/INTEGRATION_CONTRACT.md](../data-only-voice/INTEGRATION_CONTRACT.md).

| ID | Area | To | Request | Status |
|---|---|---|---|---|
| IR-S4-1 | G | Gateway session | Call `m17link_dv.bridge.to_radio/to_telegram` for voice conversion; record `VoicePlan.report()` / `CallResult.stats` as evidence | OPEN |
| IR-S4-2 | F | Reliable-messaging session | Own the `ReliabilityPort` policy (retry, TTL, immediate ACK) for DATA ONLY; agree the handheld duplicate window (C layer: 8) | OPEN |
| IR-S4-3 | F | Firmware session | Integrate `datavoice/c/m17l_aplmin` behind a new switch; measure flash/RAM/stack with `m17_stack`; add the transfer screen to the UI simulator | OPEN (not applied; HOST estimate 2.8 KB code, ~1.3 KB RAM) |
| IR-S4-4 | S | SDR session | Add a real DM32 **voice** recording to the IQ recording requirements; keep `VoiceStream.frames` public | OPEN |
| IR-S4-5 | X | Owner | Run `datavoice/pi/run_pi_validation.sh` on the Pi 5, then the physical checklist ([HE](../data-only-voice/HARDWARE_CHECKLIST_HE.md)) | BLOCKED_BY_HARDWARE |
| IR-S4-6 | G | Gateway session | **G-1:** in codec mode 1600 `core/voice_engine.py` sends 16-byte payloads to a modulator that wants 8-byte codec frames (airtime x2). Patch: [gateway-voice-engine-1600.patch](../data-only-voice/patches/gateway-voice-engine-1600.patch). **G-2:** inbound VD dedup key `in:vd:<src>:<id>` is permanent and ignores the CRC, so a restarted handheld reusing an id loses the new text (PR #40 section 4: source+id+type+CRC, 10 min). Also: implement the PR #40 section 8 roles (ack once per copy, never a broadcast; same-bytes retries, <= 3 on-air copies, one counter with the radio-failure retry); accept a late ack after DELIVERY_UNKNOWN | Open |
| IR-S4-7 | S | SDR session | Two-ray multipath with delay near one symbol and echo >= 0.5 is ISI the receiver cannot equalise (phase dependent; `data/multipath_map.json`); one wrong frame in 4800 at the extreme (no frame CRC). Optional: a decision-feedback / sync-trained equaliser | Open (optional) |
| IR-S4-8 | S | SDR session | The passband floor estimator (PR #34) loses the second call after digital-zero gaps of 0.3 s / 0.6 s (noiseless synthetic gaps only). Please confirm it cannot happen with a real front end | Open |

## Older registers

These registers predate Phase 16. They are historical and were not re-inventoried here; their statuses were not
checked.

- [coordination/SESSION1_REQUESTS.md](../coordination/SESSION1_REQUESTS.md),
  [coordination/SESSION2_REQUESTS.md](../coordination/SESSION2_REQUESTS.md),
  [coordination/SESSION3_REQUESTS.md](../coordination/SESSION3_REQUESTS.md): the Phase 8–11 parallel-session cycles.
- [memory/INTEGRATION_REQUESTS.md](../memory/INTEGRATION_REQUESTS.md): Phase 15A memory work.

Overlaps noticed in passing: SESSION3 S2-6 and S2-11 (link quality) with M04; SESSION3 S2-8 (Band scope label) with
F07; SESSION3 S2-9 (persist keypad settings) with S01 and M01. The process for filing a request is in
[PARALLEL_SESSIONS.md](PARALLEL_SESSIONS.md).

# Known issues (Phase 11)

Nothing in Phase 11 ran on a radio. Every item below is from the host tests, uiSim or the image checks. "Pre-existing" means it was there at the Phase 10 head (affdf56).

## Radio UI

| # | Issue | Where | Since | Plan |
|---|---|---|---|---|
| 1 | Home D in Hebrew draws "-95 dBm" as "dBm 95-": the bidi layer places the minus sign at the end of a right-to-left line. Home E draws values apart from their labels and is correct. | `m17l_home.c` (D) | Phase 9 | Use E's `value_line` in D if D stays the integration home |
| 2 | Two English rows of Messages > Sharing and receipts are cut: "New me…ges go" always, and "Final letters by themselves" when its value is "Off". The Hebrew rows were fixed (0307). Fixing the English needs a new English source string, which touches every catalog. | `m17link_ui.c` `set_item` | Phase 9 | Shorter English labels in a catalog-wide change |
| 3 | English "Band scop…RX only)" is cut on M17 Apps & Link. | `m17link_ui.c` | pre-existing | As 2 |
| 4 | The M17 Apps screens are not in RadioFoundry's `uiSim --ellipsis` sweep; cut text there is found only through the visual package. | tests/host | Phase 9 | Add the M17 Apps screens to the sweep (an overlay on uiSim.c) |
| 5 | Home D and E take "Heard" from station reports only: a station heard only through a message or voice does not show there. | `m17l_home.c` | Phase 9 | Needs the last-heard list from the radio core |
| 6 | No automated test checks that the words of the host TX lines on M17 Apps & Link follow `last_result`. The uiSim screenshots show them, but no flow asserts them. | tests/host | Phase 9 | An `expect:shows` flow per `m17host:` state |
| 7 | `m17link_host_cancel` is not used by any screen. Disarm already stops a host transfer; a separate "Stop this transfer" row is DESIGN_ONLY (TX-adjacent, a decision for Shahar). | `m17link_ui.c` | Phase 10 | Decision |
| 8 | The receipt wait (2 minutes before "delivery unknown") is a compile-time constant (`M17A_RECEIPT_WAIT_MS`). The settings prototype has a field for it, but no image stores settings. | `m17link_ui.c` | Phase 11 | With settings persistence |
| 9 | Messages settings, the draft and the keypad layout last until power-off: no flash area is approved (SETTINGS_PERSISTENCE.md). | | pre-existing | Decision on a flash area |

## Localization

| # | Issue | Since |
|---|---|---|
| 10 | The es, fr, it and zh catalogs lack the M17Link strings (359 untranslated each); `tools/i18n.py --check` exits 1 because of them. No M17Link profile builds those languages. | pre-existing |
| 11 | he.po has 206 untranslated keys, all from features the Hebrew profiles do not build (zone share, trunking, SFR, satellite, APRS, hotspot, USB network). | pre-existing, reduced from 1226 |
| 12 | RadioFoundry's `tools/layout.py --check` reports 92 layout issues. None comes from a Phase 11 string. | pre-existing |

## Resources

| # | Issue | Since |
|---|---|---|
| 13 | m17link-msg-long has 332 B free on the UI task, under the 384 B target. It is an experimental profile, not a candidate. | Phase 9 |
| 14 | The UI task has 392 B free in integration and experimental: 8 B above the target. A new screen on the UI task's deepest path would break the CI gate added in Phase 11. | Phase 9 |

## Gateway

| # | Issue | Plan |
|---|---|---|
| 15 | A link lost while a message is in flight sets FAILED, although the message may have gone out. Decision 4 wants DELIVERY_UNKNOWN. | Phase 12 (GATEWAY_DECISIONS.md) |
| 16 | API tokens do not expire. | Phase 12 (decision 2) |
| 17 | The radio's identity is its callsign plus the fixed id `gateway-radio`. | Needs a unique ID from the TNC (decision 3) |
| 18 | The API accepts any HTTP `Host` header (DNS rebinding reaches the token check). | Phase 12 (decision 6) |

## Prototypes

| # | Issue |
|---|---|
| 19 | Voice messages (`m17l_vmsg`) and the settings record (`m17l_settings`) are host-only prototypes. The firmware compiles both files empty, and `build_profiles.sh` fails an image that links them. |
| 20 | The voice message screen exists only in the simulator build (`uiSimVmsg`). It records and plays nothing, and says so. |

## CI

| # | Issue | Plan |
|---|---|---|
| 21 | The pull_request run of `3620d9b` (49294222148) hung in the linux job's "Integration tests" step: still running after 30 minutes, where that step takes about 6 (the push run of the same commit took 6 min 13 s). The cause is unknown: GitHub gives a job's log only once it ends, and this session may not cancel runs (HTTP 403). The runs of `ff809d7` and `f99836b` passed, push and pull_request. Not retried to get a pass. The step now has `timeout-minutes: 20`, so a hang ends as a red job with its log. | Read the log once the run ends; if it recurs, add per-test timeouts to find the test |
| 22 | **Fixed (test race).** The push run of `fddeb56` (49302148605; a ROADMAP-only commit) failed `tests/integration/test_files_studio.py::test_files_tab_sends_receives_and_shows_progress`: the received file was saved and listed, but the label still read "File #1 queued.". The SDK lists the file before it emits `received`, which reaches the label through a queued Qt signal, so the row can show one event before the label. The test asserted the label at once; it now waits for it (30 s, as for the row). Pre-existing since Phase 9; the pull_request run of the same commit passed. | Done |

## Environment

- The Windows build is cross-compiled with MinGW, and its tests are built but not run here (no Wine). The `windows-validation` and `windows-msvc` CI jobs run them on Windows.
- The fresh-tree check used RadioFoundry's `third_party/` from the existing checkout (`RFOUNDRY_THIRD_PARTY`), because a new worktree has no submodules.

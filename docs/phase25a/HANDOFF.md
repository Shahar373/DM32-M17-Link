<!-- SPDX-License-Identifier: MIT -->
# Hand-off: Phase 25A (home design E.3 Technical)

Template: [PARALLEL_SESSIONS.md](../development/PARALLEL_SESSIONS.md).

- **Branch and last commit:** `claude/fervent-newton-brdrgn` (the permitted session branch, used in place of
  `feature/home-e3`), from `develop` @ `9aab6e6`. PR #11 → `develop`, left open for owner review.
- **Done** (HOST / SIMULATION / BUILD; nothing HARDWARE):
  - E.3 firmware UI: `core/ui/m17l_home_e3.c`, `m17l_home_e3.h`, `m17l_e3_meter.h`, selected by
    `CONFIG_M17LINK_HOME=6`, which no profile selects ([HOME_E3_ARCHITECTURE.md](HOME_E3_ARCHITECTURE.md)).
  - Overlay 1100: E.3 above the M17 call lines while receiving; uiSim target and checks; four synthetic sim tokens.
  - Signal meter with hysteresis and host unit test ([SIGNAL_METER.md](SIGNAL_METER.md)).
  - 25 states, transitions, signal levels; 100 genuine simulator screenshots, comparison sheets, offline HTML
    gallery, offline selector, PDF ([gallery](../development/ui-previews/phase25a/)).
  - Memory, stack and redraw measurements ([MEMORY_REPORT.md](MEMORY_REPORT.md), [PERFORMANCE.md](PERFORMANCE.md)).
  - Every standard profile image byte-identical to `develop`.
- **Not done / blocked:**
  - No hardware check (not allowed). The concept image was not attached (K-01).
  - Central integration register and `STATUS.md` not edited (shared documentation, excluded by the brief). Rows to
    copy: [INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md). Suggested `STATUS.md` line: "Home E.3 (Phase 25A):
    evaluation build only, SIMULATION and BUILD verified, hardware NOT_VERIFIED".
- **Tests run:** [TEST_RESULTS.md](TEST_RESULTS.md) (T-01 to T-15, all passed).
- **Contracts changed:** none. `CONFIG_M17LINK_HOME` gains the value 6; values 0 to 5 are unchanged.
- **Integration requests:** IR-25A-01 (messaging guard, done, needs review) to IR-25A-08.
- **Hot files touched:**
  - `firmware/rf_tree/core/m17link/m17link_ui.c`: one `#if` widened (5 → 5 or 6). Messaging-owned.
  - `firmware/rf_tree/core/ui/m17l_home.c`, `m17l_home.h`: guard and comment (6 excluded from A to E).
  - No build script, CI workflow, profile, `upstream.lock` or root document changed.
- **Hardware checks needed before E.3 can be called validated** (supervised by the owner, receive only except
  item 6):
  1. Build the evaluation image: `tools/home-e3/build_eval.sh` writes `build/home-e3-lean-e3/rfoundry_dm32.bin` in
     `firmware/_work/pr`. Do not publish it.
  2. Idle on an M17 channel: layout matches the gallery; text readable indoors and outdoors.
  3. Receive M17 and FM signals at several levels: meter rises and falls without flicker; "-- dBm" when no reading;
     "Power saving" during battery save.
  4. Receive on the air band (AM): "Air Band AM", "RX only".
  5. Hebrew UI: every row as in the Hebrew gallery.
  6. Short TX into a dummy load (owner only): red TX, elapsed time, time-out countdown; no power figure.
  7. Messages: incoming, outgoing awaiting receipt, delivered, failed.
  8. Display update: no visible tearing or lag when RSSI changes.
- **Next step:** owner review of the gallery against the concept image; decide IR-25A-06 (which profile, if any,
  uses E.3); hardware checklist above.

## Reproduce

```bash
firmware/scripts/build_profiles.sh --prepare          # RF tree with overlays (fetch scripts first on a new machine)
python -m pytest -q tests/home-e3                     # unit + simulator checks
make -C firmware/_work/pr/tests/host run-m17l-home-e3 # the overlay's own checks
tools/home-e3/render_gallery.py                       # gallery (about 30 s)
tools/home-e3/measure.sh                              # draw time and redraw rows
tools/home-e3/build_eval.sh                           # firmware builds D / E / E.3, stack-check (several minutes)
```

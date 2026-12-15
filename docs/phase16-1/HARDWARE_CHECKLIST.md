<!-- SPDX-License-Identifier: MIT -->
# Phase 16.1 hardware checklist (for the owner, supervised)

Phase 16.1 did not touch a radio. This list covers what only the owner's DM32 can show, in a safe order. Nothing here
was done by the session that wrote it. Each row's result is **NOT VERIFIED** until the owner records it.

It adds to, and does not replace, [docs/phase16/HARDWARE_CHECKLIST.md](../phase16/HARDWARE_CHECKLIST.md). Run that
list's section A with the image you install here.

## Safety for every step

- Build the image yourself from the PR's final commit. Use `sh firmware/scripts/build_profiles.sh m17link-lean`, or
  `firmware/lean/build_lean.sh --twice m17link-lean` to also check that the build is reproducible. Then compare the
  SHA-256 with `tools/firmware-validation/VERIFY_BUILD.bat` (or `fwval.py verify-image`) **before** you flash.
- Keep [RECOVERY.md](../hardware/RECOVERY.md) at hand. Keep your stock backup and calibration backup where you can
  reach them.
- For TX steps, use a dummy load or the lowest power, and send only your own callsign. RX steps stay receive-only.
- Stop at the first crash report, reset loop or FAIL from the toolkit, and send the results folder.

## A. Install and identify (about 10 minutes)

| # | Step | Expected | Result |
|---|---|---|---|
| A1 | Flash `m17link-lean` from this PR (owner only) | Boots to the home screen; the identity screen shows the build identity | |
| A2 | `READ_DIAGNOSTICS.bat` (read only) | Version and profile shown; SHA matches the build record | |
| A3 | `READ_STACK_USAGE.bat`, profile `m17link-lean`, right after boot | `m17_stack.built=1`, `schema=1`, `valid=1`, `margin_build=1`; every task PASS | |
| A4 | Read the upstream `tasks` section once by hand (`rfoundry_debug.py view --section tasks`, read only) and compare with A3 | Same per-task free bytes as `m17_stack` | |

## B. Stack under load (about 30 minutes)

Read `READ_STACK_USAGE.bat` again after each block. The figure is the least free space since boot, so it can only go
down. PASS means at least 128 B free and at least what the static analysis allows (its free figure plus its 128 B
margin). WARN means the static analysis missed a path: stop and report it.

| # | Step | What it loads | Expected | Result |
|---|---|---|---|---|
| B1 | Open every Messages screen in Hebrew; write a 200-character Hebrew message; read it in the conversation view | ui task (deepest UI chains) | PASS (lean: ui ≥ 768 B, which is the static 640 B plus the 128 B margin) | |
| B2 | Home screen in dual-watch (the upstream dual home draw is the deepest UI path found) | ui | as B1 | |
| B3 | DMR scan over a codeplug zone for 5 minutes, receive only | dmrrf task | PASS (lean: dmrrf ≥ 564 B; integration ≥ 524 B) | |
| B4 | Receive M17 voice and an M17 text message (SDR or a second radio, on your own callsign) | radio, audio, host tasks | each PASS | |
| B5 | Send one M17 broadcast text into a dummy load | radio, audio, host tasks | each PASS; delivery state shown | |
| B6 | FM VHF/UHF, broadcast FM and airband receive, each for a minute | radio, audio | each PASS | |
| B7 | `GENERATE_REPORT.bat`, then attach `report.html` | | no FAIL, no WARN | |

## C. No regression of protected functions (about 15 minutes)

| # | Step | Expected | Result |
|---|---|---|---|
| C1 | DMR emergency menu present; do not trigger it on air | Menu opens | |
| C2 | Low battery warning (run the battery down, or note it as NOT VERIFIED) | Warning shown | |
| C3 | Crash report screen: none appears in normal use | No crash report | |
| C4 | Settings survive a power cycle (language, callsign) | Unchanged | |
| C5 | Power-cycle 3 times | Boots each time; no reset loop | |

## D. Not to do in this phase

- Do not write external flash or test a persistent message store (that is Phase 18, see
  [EXTERNAL_FLASH_AUDIT.md](EXTERNAL_FLASH_AUDIT.md)).
- Do not change calibration or codeplug data.
- Do not try encryption or frequency hopping (Phase 17 and later).

<!-- SPDX-License-Identifier: MIT -->
# Phase 26A: hardware validation plan

Kind: **HARDWARE**, to be run by the owner when they choose. **Status: NOT TESTED.** Phase 26A had no hardware access
and ran none of these tests.

The kit: [hardware_kit/](hardware_kit/README.md). Every test, its steps and its expected result:
[hardware_kit/CHECKLIST.md](hardware_kit/CHECKLIST.md). Results: [hardware_kit/results_form.html](hardware_kit/results_form.html)
(offline; Export JSON).

## Equipment

Windows laptop (Python 3.12 x64), one Baofeng DM-32UV, a CH340 programming cable, an SDRplay RSP1B (receive only), a
Raspberry Pi 5 (optional, receive only), a multimeter, a dummy load or the radio's own antenna.

## Before you start

1. The radio already runs a firmware built with `CONFIG_M17LINK_DEVDIAG=1` or `2`. Building and installing it is the
   owner's own decision and step; this kit does not flash, and this phase publishes no image.
2. Make a read-only backup with your usual tool if you want test I2 ([BACKUP_GUIDE_HE.md](BACKUP_GUIDE_HE.md)).
3. Run `INSTALL_DIAGNOSTICS.bat` once (test A1).

## Groups and order

| Group | What | Radio needed | Time |
|---|---|---|---|
| A | Computer only: install, demo dashboard offline, self-check, backup analyzer on synthetic images | No | 15 min |
| G1 | Start the SDR monitor on the radio's channel and keep it running | SDR | (throughout) |
| B | Read-only device health: port, first snapshot, uptime and reset, heap and stacks, error log, no transmission | Yes | 15 min |
| C | Device info screen: open, scroll, Hebrew, Back without side effects | Yes | 10 min |
| D | Battery: voltage against a meter, percent and level, charging flag (unsupported: a dash) | Yes + meter | 15 min |
| E | GPS: present and enabled, fix and satellites outdoors, no coordinates in any file | Yes, outdoors | 20 min |
| F | Local audio diagnostics (build with the Audio Test): section 53, counters, codec timing, no transmission | Yes | 15 min |
| G2 | Receive a local signal; receive state changes; no message contents in the snapshot | Yes | 10 min |
| H | Eight hours idle on receive, heap and stack trends, 20 collections in a row | Yes | 8 h |
| I | Before/after comparison, backups unchanged, export the results | Yes | 15 min |

## Pass rules

- A test passes when the observed result matches the expected one in the checklist. Write what you saw, even on PASS.
- **Stop at once** if the TX LED lights or the SDR shows a carrier from the radio at any time (B6, F4, G1). Record FAIL
  and do not continue.
- A dash where the checklist expects a value is a FAIL with a note, not a guess.
- Attach the snapshot file named in each row (the collector saves them under `results\`).

## What the results decide

| Result | Decision |
|---|---|
| All of A to I pass | The diagnostics can be enabled in a Preview build for wider use |
| B or C fails | Keep `CONFIG_M17LINK_DEVDIAG=0`; report with the snapshot |
| D or E values are off | Document the offset; the values stay labeled as the radio's own estimate |
| F fails | Section 53 stays off (diagnostics level 1) until Session 2 and Session 3 agree a fix |
| H shows a trend | Investigate before any long-running use |
| Any transmission | Stop; nothing in the diagnostics should transmit: report as a blocker |

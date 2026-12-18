<!-- SPDX-License-Identifier: MIT -->
# Automatic position reports from a handheld to the vehicle gateway (readiness)

**Question.** Can a DM32 with GPS send its position on its own, periodically or when it moves, so the vehicle gateway
shows it on the map?

**Labels.** SOURCE REVIEW; HOST tests (the decision component and its binding in the apps service); SIMULATION (the
UI simulator with a synthetic GPS). No GPS fix has been seen on the operator's DM32. Nothing here has transmitted.

**Status.** Implemented behind `CONFIG_M17LINK_POSREP` (overlay 1620), which is off by default in `features.mk` and on
only in `m17link-preview-next`. In that image the two settings are off at every power-up and never stored. Not
verified on hardware.

## Readiness

| Area | State |
|---|---|
| GPS hardware on the DM32 | RadioFoundry builds the GPS for the DM-32UV: the `gps` task is in every RC1-family image, with 988 B stack free. Upstream records "GPS data seen, no fix yet" on its DM-32UV. **The operator's radio: not verified** (HW-F5…F7 open) |
| GPS in RC1 | Built in, user-switchable in RadioFoundry's Location settings. Device info shows `gps_present`, `gps_enabled`, `gps_running`, fix, satellites and fix age (Phase 26A) |
| Position on the air today | Only **one location message attached to each 1600 voice transmission**, when the user turned Location sharing on. Sharing is off after every reboot |
| Periodic / movement-based reports | **Implemented** behind `CONFIG_M17LINK_POSREP` (below). HOST and SIMULATION only |
| Gateway side | A received location packet reaches the host on ports 1 and 0 (F2). RX_META flags it (F3, `m17link-preview-next`) |

## The position packet (unchanged)

M17Link VD location v1 (`docs/protocol/M17LINK_VD.md`), sent as an M17 packet of type 0x00 RAW:

| Part | Bytes |
|---|---|
| VD header (magic `0xD1`, type 2, flags, id, len) | 6 |
| Body: lat ×1e7 (i32), lon ×1e7 (i32), altitude m (i16), flags (u8) | 11 |
| VD CRC | 2 |
| M17 packet type byte and CRC | 3 |

That is 22 bytes, one packet frame. The estimated airtime is about 160 ms: preamble, LSF, one frame and EOT, plus the
radio's CSMA wait.

**Limits of v1:**
- No fix time and no source, so receivers treat a v1 position as "recent", never "fresh".
- Format B (16 bytes, with fix time and source) exists for host and simulation only, behind `M17L_VD_LOC_V2`.
- Turning it on is a profile decision. It also needs a two-radio test.

## Reporting policy (proposed; `m17l_posrep`, host-tested)

| Rule | Default |
|---|---|
| Only with Location sharing on. Sharing stays off after every reboot; turning it off forgets the last report | — |
| Only a valid fix from the radio's own receiver | a typed-in position, no fix: never |
| Never a stale fix | fix older than **10 s** |
| First report as soon as sharing is on and a fix is valid | — |
| Moved from the last report | **100 m**, but not within **30 s** of the last report |
| Otherwise a report every | **300 s** |
| Low battery (the radio's own low level) | both intervals doubled |
| The radio may not transmit now (TX inhibit, no callsign, busy channel, a transmission under way) | wait, check again. Nothing is queued |

Distance uses integer arithmetic (equirectangular approximation), within 1 % below 100 km. The tests also cover the
southern and western hemispheres, the antimeridian, the poles and clock wrap.

**Tests.** `tests/unit/test_m17l_posrep.c`: 76 checks, clean under ASan and UBSan (HOST).

**Cost** (C-SKY, `-Os`, compiled, not linked into any image): about 940 B code + 182 B table, and 32 B state. A
binding would add an estimated 200–400 B.

## Battery (estimates, not measured)

| Item | Estimate |
|---|---|
| One report on the air | about 0.2 s of TX |
| Reports per hour | 12 when standing (300 s), up to 120 when moving fast (30 s) |
| TX time per hour | 2.4 s to 24 s, a small part of a normal duty cycle |
| GPS receiver | Draws power continuously while on. **Likely the larger cost.** It is the user's RadioFoundry setting, unchanged |

Hardware check G4 measures both.

## Fix validity and staleness

| Item | State |
|---|---|
| Fix | The binding reads `position_now()` (a bool). Its error radius and DMR source are ignored today. Fix age is available from `position_fix()` and shown in Device info |
| Proposal | `m17l_posrep` takes the fix time and refuses a fix older than 10 s. A typed-in (fixed) position is never sent as GPS (Phase 16D rule) |
| Gateway | A v1 position has no fix time, so it should be shown as "received at", not "fixed at" |

## Integration (implemented: `CONFIG_M17LINK_POSREP`)

| Part | Where | What |
|---|---|---|
| Switch | overlay 1620: `config/features.mk`, `core/config.h` | `CONFIG_M17LINK_POSREP ?= n`. Needs APPS and MENU; an RX-only image refuses it. Defines `M17L_APPS_POSREP` for the apps service |
| Decision | `firmware/apps/m17l_posrep.c` | As above. New: `move_m = 0` turns movement reports off, `max_interval_s = 0` periodic ones |
| Binding | `firmware/apps/m17l_apps.c` (`pr_tick`, once a second in the UI task's apps poll) | Reads the fix, asks `posrep_tx_ok`, sends one VD location packet to broadcast through `m17l_msgr_send_location`. A report the radio does not send is not counted and is retried after 30 s. Turning sharing off forgets the last report |
| Radio ops | `firmware/rf_tree/m17link_apps/m17l_rf_glue.c` | `p_fix`: `position_report()`; only `POSITION_SRC_GPS` counts as a receiver fix, and the fix time is the position service's last update. `p_tx_ok`: an M17 channel, a station address, receiver quiet (no carrier, no M17 stream), no transmission, scan, hotspot or TX inhibit, and the packet slot free. `p_low`: battery at or under 20 % |
| Settings | M17 > Messages > Sharing and receipts | "Automatic position": Off, every 1, 2, 5 or 10 min. "When I move": Off, 50, 100, 250 or 500 m. Both need "Share my position". RAM only, off at every power-up. Only the radio's keys change them: no host command does |
| Text | `m17link_ui.c`, `he.po` | The screen's text says the radio transmits by itself while these are on. Hebrew included |
| Diagnostics | `m17l_apps_view` | `posrep.every_s`, `move_m`, `last` (the last decision), `sent`, `failed`, `blocked`, `stale`, `no_fix` |

What did not change:
- The packet is the VD location v1 above, on the air as before, through the radio core's packet path. TX inhibit, busy
  channel, band limits, the TX guard and the time-out timer apply as to any packet.
- Location sharing stays off after every reboot. A report inside a 1600 voice transmission works as before.
- Nothing is stored. Nothing is resent from before a restart.

**Regulatory.** Automatic transmissions carry the callsign in every LSF. The operator turns them on and must check
local rules for unattended beacons. A report is about 160 ms on the air.

### Tests

| Test | Checks | Label |
|---|---|---|
| `tests/unit/test_m17l_posrep.c` | 85 (the decision; movement-only, periodic-only and neither) | HOST |
| `tests/unit/test_m17l_apps_posrep.c` | 42: off at power-up; sharing alone or the setting alone sends nothing; first, periodic and moved reports; low battery; no fix, typed-in, invalid and stale fixes; TX blocked; a report the radio refused or did not send; sharing off forgets; a restart turns both off | HOST, SIMULATION |
| `run-m17l-next` (uiSimNext) | 7 flows on the real screens with a synthetic GPS | SIMULATION |

### Cost (`m17link-preview-next`, C-SKY, measured)

| | Flash | RAM | Stack |
|---|---|---|---|
| With the switch on | +3,680 B | +80 B | UI task 640 B free, unchanged (the deepest UI path is still the home screen's draw) |
| Every image, switch off | +20 B | 0 | unchanged |

The 20 B in every image are the six new text keys' empty slots in each built language table (RadioFoundry's i18n keeps
one per key). There is no code.

## Hardware checks (operator)

| # | Check | Pass |
|---|---|---|
| G1 | Outdoors, GPS on, Device info | `gps_fix` = 1, satellite count, fix age < 2 s; time to first fix recorded |
| G2 | Location sharing on, a 1600 voice transmission | the position arrives at a second radio or the SDR. The gateway's map shows it (F2) |
| G3 | After G1–G2, reboot | sharing is off; no position is sent |
| G4 | Battery: 1 h idle with GPS off, then on, then with automatic reports every 5 min | current or charge difference recorded |
| G5 | `m17link-preview-next`, sharing on, Automatic position every 1 min, outdoors with a fix; a second radio or the SDR listens | one report about every 60 s; the receiver shows the position; Diagnostics `posrep.sent` counts them |
| G6 | As G5, "When I move" 100 m, walk or drive 500 m | a report after each 100 m, never two within 30 s |
| G7 | As G5, then indoors until the fix is lost | reports stop; `posrep.last` = `stale` or `no_fix`; they resume outdoors |
| G8 | As G5, then restart the radio | both settings and sharing are Off; nothing is sent |
| G9 | As G5 with TX inhibit on, and during a received call | nothing is sent; `posrep.last` = `tx_blocked` |

## GPS reporting v2 (branch `claude/post-rc1-gps-reporting-v2`, overlay 1640)

Same switch (`CONFIG_M17LINK_POSREP`, off by default), same privacy rules: sharing is off at every power-up, the
automatic settings are RAM only, typed-in coordinates are never sent, nothing is resent after a restart.
Labels: HOST (unit tests, 119 + apps tests), SIMULATION (uiSimNext flows), BUILD (C-SKY images). Not verified on hardware.

| Request | Implementation |
|---|---|
| Intervals 15, 30, 60, 120, 300, 600 s | `PR_EVERY_S` table; minimum interval between automatic reports is 10 s (`M17L_POSREP_MIN_S`), so 15 s works |
| Movement 25, 50, 100, 250, 500 m | `PR_MOVE_M` table |
| Movement-dependent reporting | a movement report needs the distance to hold on 2 checks in a row (`confirm_n`) |
| GPS jitter | distance is measured from the last report sent; the threshold grows to twice the fix error (`acc_m`); confirm_n = 2. A position wobbling around the threshold reports once |
| Reduced reporting while stationary | after 2 reports within 25 m of the one before, the periodic interval is multiplied by 2 (cap 1 h); a report that moved ends it |
| Manual "Send my location now" | Sharing screen, last row. Needs sharing on and a fresh receiver fix; refuses typed coordinates, repeats within 5 s, a busy channel; the row shows the answer. Works with the automatic settings off |
| Fix age and validity | unchanged: receiver source, not older than 10 s |
| Accuracy filter | "Only if accurate to" Off / 20 / 50 / 100 m; accuracy is HDOP x 5 m from the radio's own GPS data; an unknown accuracy passes |
| Channel occupancy | the radio must have been free at the previous check as well (1 s debounce), on top of the existing "not receiving, not transmitting, packet slot free" test |
| Low battery | 20 % or less: intervals doubled. 10 % or less: no automatic reports at all; a manual one still goes out |
| Clear indication | the M17 menu title reads "M17 POS" while position sharing is on; the Sharing screen shows every setting; no home-screen change (stack margin) |

Not done: a "stationary" detector based on speed (the radio's GPS speed is only on the screen, not in a service API), and an
indicator on the home screen (overlay 1100, UI stack free 640 B).

### Resource cost (C-SKY images, this branch merged with develop 7b9e233)

| Image | Flash | RAM | Change |
|---|---|---|---|
| `m17link-preview` (RC1 configuration, switches off) | 697,404 | 175,888 | +48 B flash over the frozen RC1 (697,356): 20 B from the six POSREP keys (approved) and 28 B from the eight GPS v2 keys, all empty slots in the translation tables. RAM identical |
| `m17link-preview-next` (all five switches, GPS v2) | 703,808 | 176,032 | v2 adds 1,528 B flash and 16 B RAM over the combined image without v2 (702,280 / 176,016) |

Stack free is unchanged in every task (ui 640, input 396, dmrrf 436, host 1,228, radio 716); `stack_gate` ok for both
profiles. Preview preflight against the Lean reference passes for both (misses only Lean's network features).

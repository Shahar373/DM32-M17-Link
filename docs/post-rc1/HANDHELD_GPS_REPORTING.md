<!-- SPDX-License-Identifier: MIT -->
# Automatic position reports from a handheld to the vehicle gateway (readiness)

**Question.** Can a DM32 with GPS send its position on its own, periodically or when it moves, so the vehicle gateway
shows it on the map?

**Labels.** SOURCE REVIEW, plus a HOST-tested decision component (`firmware/apps/m17l_posrep.c`). No GPS fix has been
seen on the operator's DM32. Nothing here transmits.

## Readiness

| Area | State |
|---|---|
| GPS hardware on the DM32 | RadioFoundry builds the GPS for the DM-32UV: the `gps` task is in every RC1-family image, with 988 B stack free. Upstream records "GPS data seen, no fix yet" on its DM-32UV. **The operator's radio: not verified** (HW-F5…F7 open) |
| GPS in RC1 | Built in, user-switchable in RadioFoundry's Location settings. Device info shows `gps_present`, `gps_enabled`, `gps_running`, fix, satellites and fix age (Phase 26A) |
| Position on the air today | Only **one location message attached to each 1600 voice transmission**, when the user turned Location sharing on. Sharing is off after every reboot |
| Periodic / movement-based reports | **Not implemented.** The decision logic exists as a tested component (below). The binding, the setting and the screen do not exist yet |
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

## Integration plan (not implemented; needs approval)

1. Add a switch, `CONFIG_M17LINK_POSREP`.
2. Write the binding in `m17l_rf_glue.c`, once a second in the apps tick:
   - read the fix and its time;
   - work out `tx_ok` from TX inhibit, the callsign, a busy channel and the current state;
   - on a send decision, send the VD location through the messenger's existing location path, to broadcast.
3. Add a setting: Automatic position "Off / 1 min / 5 min". It is part of sharing, so it is off after reboot as well.
4. Test it in the UI simulator with synthetic fixes. On hardware, check G1–G4.
5. Regulatory: automatic transmissions carry the callsign in every LSF. The operator turns them on and must check
   local rules for unattended beacons.

## Hardware checks (operator)

| # | Check | Pass |
|---|---|---|
| G1 | Outdoors, GPS on, Device info | `gps_fix` = 1, satellite count, fix age < 2 s; time to first fix recorded |
| G2 | Location sharing on, a 1600 voice transmission | the position arrives at a second radio or the SDR. The gateway's map shows it (F2) |
| G3 | After G1–G2, reboot | sharing is off; no position is sent |
| G4 | Battery: 1 h idle with GPS off, then on, then (after integration) with automatic reports | current or charge difference recorded |

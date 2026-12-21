<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The DM32-M17-Link Authors -->
# RC2.3 Phase C1: telemetry UI, configuration and receive-side integration

Branch `integration/rc23-telemetry-ui`. It is based on Field Preview 1 (`integration/rc21-field-preview-1`
at `5240e8f`) and merges PR #68 (RC2.3 Phases A and B). PR #68 stays reviewable on its own. Neither the FP1
branch nor its binary changes.

**DRY RUN.** This build cannot send automatic location or telemetry reports. Choosing a setting never enables
transmission. The build check proves that `m17l_rpol_commit`, `m17l_d1_encode`, `m17l_dt1_encode`, `m17l_rsrc_d1`
and `m17l_rsrc_dt1` are not linked. Every setting lives in RAM. Sharing is Off and the Gateway is unset after every
restart. Nothing is written to flash.

Result labels: BUILD (pinned C-SKY GCC 14.2.0), SIMULATION (the RadioFoundry UI simulator), HOST (unit tests).
Hardware is **not verified**.

## What was added

| Piece | Where |
|---|---|
| Location menu (8 rows) and the RC2.3 pages | `firmware/rf_tree/core/m17link/m17link_rc23_ui.{c,h}` |
| Screen ids, registration, 131 Hebrew strings, simulator targets | overlay `1696-m17link-rc23-ui.patch` |
| Integer distance and bearing (no floating point, no allocation) | `firmware/apps/m17l_geo.{c,h}`, `tests/unit/test_m17l_geo.c` |
| Profile `m17link-rc23-field` = `m17link-preview-rc21` + `CONFIG_M17LINK_RC23=y` | `firmware/scripts/build_profiles.sh` |
| Main menu row 4 opens the Location menu; Home status words | `m17link_rc21.c`, `m17l_home_e3.c` (both under `CONFIG_M17LINK_RC23`) |

### Location menu

| # | Row | Opens |
|---|---|---|
| 1 | My position | the existing position page (`SCR_INFO`) |
| 2 | GPS status | the existing GPS page (`SCR_GPS`) |
| 3 | Gateway | choose a contact, type a callsign, recent stations (confirmation), clear |
| 4 | Location sharing | Off / Directed to the Gateway / Broadcast to everyone (dry run) |
| 5 | Reporting policy | v1/D1, fixed/adaptive, the four intervals, device telemetry and its interval, low battery |
| 6 | Device telemetry | this radio's battery, voltage, charging (not measured), configured TX power, GPS, sats, uptime |
| 7 | Peer information | the Gateway's last D1 and DT1, local and remote RSSI, distance and bearing |
| 8 | Reporting statistics | movement, tokens, hourly limits, last recommendation, next eligibility, deferral reason |

Rows 1 and 2 reuse the existing pages, so nothing is duplicated.

### Gateway rules

- The radio never picks a Gateway by itself. RSSI is shown in the recent list and never used to choose.
- A recent station needs a second step (Use as Gateway / Cancel).
- Callsigns are checked twice: by the Phase B model (`m17l_rcfg_callsign`, 9 characters of the M17 alphabet), then
  as a station (3 to 9 characters, a letter and a digit, no space). `.`, `--` and reflector names are refused.
- Changing the Gateway clears the previous peer's D1, DT1 and remote RSSI (`m17l_rtel_set_peer`).
- Clearing the Gateway while sharing is Directed turns sharing Off, never Broadcast.

### Peer information rules

- Unknown values show `Unknown`; zero is never used for unknown.
- Every section has its own age. A report older than the receiver's stale limit shows `, stale` and is dimmed.
- Local RSSI is this radio's measurement (Link Quality). Remote RSSI is what the Gateway reported, with its age.
  If it measured another station, the row shows `Of another station` and no level.
- Distance and bearing need both a fix of this radio no older than 60 s and a peer D1 that is not stale.
  The bearing is in degrees from true north with a compass point. The radio has no magnetometer, so no
  heading-relative arrow is drawn.
- Reports from any station other than the Gateway are ignored by the receiver and never shown.

### Home screen

The GPS state is already shown by the existing status-strip icon (none, off, searching, fix), so it is not duplicated.
The status line adds `Telemetry dry run` while sharing is not Off, and `New peer report` (warning color) until the
Peer page has been opened. The RC2.1 layout is unchanged.

## Resources (BUILD, C-SKY GCC 14.2.0, `dm32`)

| Image | Flash | RAM | Heap (`ucHeap`) | UI stack free | Other tasks |
|---|---|---|---|---|---|
| FP1 `m17link-preview-rc21` (5240e8f) | 723,096 B | 178,544 B | 33,696 B | 640 B | baseline |
| This branch, `m17link-preview-rc21` (RC23 off) | 723,412 B (+316) | 178,544 B (0) | 33,696 B | 640 B | identical |
| This branch, `m17link-rc23-field` | **744,504 B (+21,408)** | **179,688 B (+1,144)** | 33,696 B | **640 B** | identical |

- The +316 B with the switch off are empty translation slots. RadioFoundry numbers every text key in the tree, so each
  of the 131 new keys costs one empty slot per language table. The code is unchanged.
- Flash split (approx.): Phase B receiver and dry run 6.1 KB, pages 6.9 KB, distance/bearing 1.8 KB, English
  text 2.1 KB, Hebrew text 3.1 KB.
- RAM: Phase B 592 B, page state 546 B. No dynamic allocation, no floating point.
- Stack gate (`tools/fwmatrix/stack_gate.py`) passes for both profiles. No floor was lowered and no task stack grew.
  `m17link-rc23-field` uses the FP1 floors.
- Build checks pass: RX+TX image with the TX guard; RC2.3 receiver linked; no commit and no D1/DT1 encoder;
  `m17t_hub_value` and `m17t_home_status` linked. Zero warnings.
- sha256 of the measured builds (not published): `m17link-rc23-field` `e0902117…`, `m17link-preview-rc21` `afc06899…`.

## Validation (SIMULATION, SYNTHETIC inputs)

`make -C tests/host run-m17l-rc23`: 35 checked English scenes and 9 Hebrew renders, all expectations met.
`run-m17l-rc21` and `run-m17l-rc21-home` still pass. Native 240×320 frames are in [screens/c1](screens/c1/).
See also the [contact sheet](screens/C1_CONTACT_SHEET.png).

| Case | Scene(s) |
|---|---|
| Valid positions, distance and bearing | `peer`, `peer_dev`, `loc_fix` |
| Missing position / invalid fix | `peer_nopos` |
| Missing satellites and battery | `peer_missing`, `dev_unknown` |
| Stale reports | `peer_stale` |
| Another station's reports and RSSI | `peer_other`, `peer_rssi_other` |
| No own fix (no distance) | `peer_noown` |
| Longitude wrap (179.95° E to 179.95° W, 11.0 km, 090° T) | `peer_wrap` |
| Gateway by contact, typed, recent with confirmation, cancel | `gw_contact`, `gw_typed`, `gw_recent`, `gw_recent_ok`, `gw_recent_cancel` |
| Invalid callsign refused | `gw_bad` |
| Gateway replacement clears the old reports | `gw_replace` |
| Directed without a Gateway refused | `share_need_gw` |
| Policy change, transmission off, hourly limits | `policy_fixed`, `stats`, `stats_active` |
| Broadcast chosen: no legacy automatic report, nothing sent (`m17a_locs=0`, `m17a_sent=0`) | `stats_active` |
| Restart clears every setting | `reboot` |
| Home indicators | `home_none`, `home_search`, `home_dry`, `home_new` |
| Hebrew (RTL) | `he_*` (9) |

Host: `ctest -R m17l_geo` (797,438 checks against a double-precision haversine reference, 0 failures: distance within
0.5 % + 2 m, bearing within 1.5°, up to 500 km and |lat| ≤ 80°). `tests/preview`, `test_phase22c_atest`: 85 passed.

## Capability matrix

| Capability | State in C1 |
|---|---|
| Receive D1 / DT1 from the configured Gateway | Done (Phase B), shown on Peer information |
| Gateway selection (contact / typed / recent + confirm) | Done, RAM only |
| Sharing Off / Directed / Broadcast | Choosable; **dry run**, nothing sent |
| Reporting policy settings | Choosable; feed the dry run only |
| Distance and bearing (true north) | Done, integer math |
| Magnetic heading arrow | Not possible: no magnetometer |
| Charging state | Not measured on this radio, shown as such |
| Automatic transmission | **Not available** (link-time check) |
| Persistent settings | **Not available** (Off and unset after restart) |
| Hardware | **Not verified** |

## Phase C2 integration checklist

- [ ] Owner decision: allow `m17l_rpol_commit` and one encoder in a separate profile; keep `m17link-rc23-field` dry.
- [ ] Wire the policy's recommendation to the existing send path, behind its own switch and the TX guard.
- [ ] Keep the legacy automatic position report (overlay 1620) mutually exclusive with RC2.3 sharing.
- [ ] Charge the allowance only on an actual transmission (Phase A rule), never on a recommendation.
- [ ] Decide whether any setting may be stored; until then RAM only.
- [ ] Re-measure flash, RAM, heap and stacks against this table; stack gate with the FP1 floors.
- [ ] Physical checks on a DM32 by the owner: GPS fix states, the Peer page with a real Gateway, Hebrew layout.
- [ ] Translate the C2 strings in `he.po`.

## CI

PR #68 head `820178f` (link fix for `memory-and-docs`). The CI result is recorded in the session report.
`integration/rc23-telemetry-ui` has no PR.

# RC2.3 Phase B: real data sources, D1 / DT1 receive, dry-run policy (experimental profile)

Status: **EXPERIMENTAL, behind `CONFIG_M17LINK_RC23` (overlay 1695, default off).** Only the new profile
`m17link-rc23-telemetry` (= `m17link-preview-reliable-roles` + RC23) turns it on. It **never transmits, queues,
acknowledges or stores** anything: there is no live automatic reporting, no new UI and no TX path change. The other
profiles are unchanged; the roles image is identical in code to the one before Phase B (only the build timestamp from
the HEAD commit time and its checksum differ). Builds from Phase A: [PHASE_A.md](PHASE_A.md). Results are labelled
HOST (host build and tests), SIMULATION or BUILD (C-SKY image, static analysis). Nothing here was run on a radio.

| Module | Role |
|---|---|
| `firmware/apps/m17l_rsrc.{h,c}` | Read-only adapters: firmware values → `m17l_rpol_in_t`, D1 fields, DT1 fields |
| `firmware/apps/m17l_rtel.{h,c}` | Receiver: D1 / DT1 from the configured peer, a bounded snapshot, per-result counters |
| `firmware/apps/m17l_rdry.{h,c}` | Dry run: the Phase A policy on real inputs, every recommendation cancelled, diagnostics |
| `m17l_apps.{h,c}` (`#if M17L_RC23`) | one `rc23` instance, a 1 s tick, the receive hook, `m17l_apps_rc23_view` |
| `m17l_rf_glue.c` (`CONFIG_M17LINK_RC23`) | `rc23_inputs`: reads the sources below, no driver change and no new polling |

## Owner decisions applied

| # | Decision | Where | Verified (HOST, SIMULATION) |
|---|---|---|---|
| 1 | Position bucket starts EMPTY; capacity 20, refill 100/h, ≤ 120 per rolling hour | `M17L_RPOL_BOOT_TOKENS 0` | first position 36 s after start; ≤ 120 in every rolling hour over 6 h with random reboots and config toggles |
| 2 | DT1 ≤ 12 per rolling hour, across reboots | a start counts as a DT1; config changes keep the DT1 interval | first DT1 at 300 s; gaps ≥ 300 s; ≤ 12 in every rolling hour (same run) |
| 3 | Gateway address RAM only; sharing OFF after reboot | `m17l_rcfg` defaults; `m17l_apps_rc23_set_cfg` | `rc23.sharing=0` after init; the receiver has no peer until a config sets one |
| 4 | D1 = experimental Location v2 | receive only (decoder linked, no encoder) | build check below |
| 5 | DT1 = VD type 9 (provisional); GWS1 = type 10 reserved (proposal only) | — | types 9 and 10 are unused on develop, PR #67 (595b6a4) and PR #42 (ebab788): `M17L_VD_TYPE_MAX` is 8 and the Python SDK's `TYPE_MAX = ECHO` everywhere. No code uses 10 |
| 6 | No fallback from directed to broadcast | `m17l_rpol` (unchanged from A) | Phase A tests |
| 7 | Unknown stays UNKNOWN | adapters | tests below |

Test `test_reboot_owner_budgets` (`tests/unit/test_m17l_rpol.c`): 6 h, a reboot every 0–250 s, sharing and
DT1 toggles, measured by an external log rather than the policy's own counters.

## Data sources (RadioFoundry 56417e3 + M17Link glue; read, not changed)

| Value | Source | Units, validity | Sent as |
|---|---|---|---|
| Position | `position_report()` | only `src == GPS` counts as our receiver; HOST and FIXED never do | no fix otherwise |
| Lat / lon | `f.lat`, `f.lon` | 1e-7° | D1 quantization (Phase A) |
| Altitude | `f.alt_m` (GGA) | m; `POSITION_ALT_NONE` | unknown outside −500..7688 m |
| Speed | `f.speed_kmh` (RMC kn·1.852, rounded) | km/h; 0xFFFF unknown | cm/s = (kmh·250+4)/9; unknown above 12724 |
| Course | `f.course` | 0..359°; 0xFFFF unknown, also at speed 0 | cdeg; unknown if ≥ 360 |
| Fix age | `f.ms` | `hal_millis`; stale after 60 s | `m17l_d1_age_s` |
| Satellites | `position_gps().sats` | GGA; 0 before the first | unknown if 0 or > 30 |
| Fix 2D/3D | `g.mode` (GSA, `CONFIG_GPS_SKY`) | 0 unknown, 1 none, 2, 3 | 3D only if 3; otherwise GNSS / FIX |
| Accuracy | `g.hdop10` | HDOP, not metres | **UNKNOWN** (`M17L_RSRC_ACC_FROM_HDOP 0`) |
| Battery | `ui_view()->battery_mv`, `battery_pct` | 0 = unknown; % is a linear estimate from voltage | mV unknown above 40940; level OK unless % known |
| Charging | none (`hal_power_t` has no field) | — | **always UNKNOWN** |
| TX power | `view->power`, `board.power_count` | level index; DM32 has 5 levels (0.5/1/2.5/5/8 W) | LOW, LOW, MEDIUM, HIGH, HIGH; UNKNOWN on any other board |
| Uptime | `hal_millis()` | wraps at 49.7 days | wraps counted, seconds |
| Peer RSSI | `m17l_lq_station(peer)` | dBm, `INT16_MIN` none; 8-station cache | only for the peer, only with a source tag; otherwise UNKNOWN |
| Channel busy | `p_tx_ok(NULL)`, VD queue, `m17l_msgr_reliable_busy` | — | policy defers |

## Receiver (`m17l_rtel_rx`, called from `deliver_pkt` before the link-test / messenger path)

Only a 12-byte LOCATION body with known flags (D1) or a VD type 9 frame (DT1) is claimed; everything else, the
11-byte v1 location included, returns PASS and takes the old path (counted as `rx_pass`). In order: flags → truncation
→ CRC → DT1 length → destination (envelope DST if present, else LSF DST; broadcast or our own address; an all-zero
envelope DST is MALFORMED) → source must equal the configured peer (no peer: NO_PEER; another source: OTHER_SRC) →
decode (unsupported version: BAD_VERSION) → duplicate (same id and CRC within 600 s) → D1 order (OLDER if its fix is
more than 2 s older than the one held). A claimed packet that is dropped is not passed on, so the messenger never sees
a 12-byte location. Snapshot: one D1 and one DT1 (no table); ages in seconds, stale flags (D1 > 120 s, DT1 > 900 s);
`rssi_ours` only if the DT1's source tag matches our own address. Changing the peer clears the reports and keeps the
counters. State: 152 B (host).

## Dry run and diagnostics

Each second (UI task, after the POSREP timer): inputs → `m17l_rpol_check` → `cancel` for both kinds. **No commit is
linked into the image** (build check), so the budget counters never move: `commits_pos` and `commits_tel` are always 0
and `pos_tokens` only grows to 20. Diagnostics (`m17l_apps_rc23_view`) are added to the debug link's `m17link` view
only, not to `m17l_apps_view` (the radio's Health screen): `rc23.mode=dry_run`, `sharing`, `rec`, `hold`
(deferral reason), `last_rec`, `move`, `next_pos_s` (max of budget and interval wait), `pos_tokens`, `pos_hour`,
`tel_rec`, `tel_hold`, `next_tel_s`, `tel_hour`, `gps_valid`, `fix_age_s`, `checks`, `recs_pos`, `recs_tel`,
`commits_*`, `uptime_s`, `peer_set`, `rx_<result>` counters, `d1_rx_age_s`, `dt1_rx_age_s`. `next_*_s` assumes that
nothing else changes. State: 432 B (host).

## Tests

| Test | Label | Result |
|---|---|---|
| `tests/unit/test_m17l_rc23.c` (ctest `m17l_rc23_unit`) | HOST / SIMULATION: unit conversions and limits, missing GPS, invalid speed/course, HOST/FIXED sources, battery and satellite limits, RSSI of another station, uptime rollover; receiver: legacy, D1/DT1, bad version, every malformed and truncated form, destinations, peer, duplicates, stale, older; dry run: zero commits over long runs, budgets unchanged; apps integration with M17L_RC23 | 92,818 checks, 0 failed |
| `tests/unit/test_m17l_rpol.c` | SIMULATION: Phase A plus owner budgets across reboots | 1,970 checks, 0 failed |
| full ctest; ASan/UBSan on rc23, rpol, d1_dt1, apps, apps_posrep, apps_dataonly | HOST | 27/27; all clean |
| `tests/sdk/test_rc23_firmware_codecs.py` | HOST interop with the Python reference of PR #66 head `f47b676` (`git archive` when not on the branch); a missing compiler fails, no silent skip | 11 passed, 0 skipped |

## Resources (BUILD, C-SKY GCC 14.2.0, `m17link-rc23-telemetry` vs `m17link-preview-reliable-roles`)

| | Baseline | RC23 | Delta |
|---|---|---|---|
| Flash (text + data) | 711,912 | 718,032 | **+6,120 B** |
| Static RAM | | | **+592 B** (the `rc23` member of the static apps instance) |
| Heap | | | 0 (no allocation) |
| 64-bit helpers | `__divdi3`, `__udivdi3`, `__moddi3`, `__umoddi3`, `__muldi3` already linked | | 0 |
| Task stacks (free B) | start 676, host 1228, input 396, radio 716, ui 640, audio 1620, dmr 708, dmrrf 436, gps 988, timer 532, idle 120 | identical | 0; stack gate ok, floors and stacks unchanged |
| Warnings | | 0 | |

Biggest symbols: `m17l_rpol_check` 772 B, `m17l_rtel_rx` 756, `m17l_dt1_decode` 472, `m17l_d1_decode` 390,
`rc23_view_dry` 366. Two stack fixes: the view rows were moved out of `m17l_apps_view` (host task −60 B otherwise),
and the receiver call goes through the 3-argument `rc23_rx` (its 7 arguments added 8 B to the UI task's deepest
frame when `deliver_pkt` is inlined into `m17l_apps_poll`).

## Coexistence (temporary worktree, local merges only, nothing pushed; BUILD)

Merged this branch with PR #67 (RC2.1, `595b6a46ae00`) and PR #42 (boot, `ebab7887f9a5`), then built
`m17link-preview-rc21` (reliable messaging, roles, DATA ONLY, RC2.1) with and without `CONFIG_M17LINK_RC23=y`.

- **Conflicts:** `firmware/stack_floors.json` (both add a profile: union); overlay number 1690 was also used by #67, so
  ours is now **1695**; #42's overlay 1675 changed the lines our overlay anchored to, so it now anchors after the
  POSREP lines and applies on both trees. `docs/INDEX.md` conflicts between #67 and #42 only.
- **Resources:** rc21 without RC23: flash 722,192 B; with RC23: 728,200 (+6,008), RAM +592, every task's free stack
  identical (ui 640), stack gate ok, 0 warnings. Reliable messaging, DATA ONLY and the boot sequence are untouched by
  RC23 (no shared symbols except `deliver_pkt`'s PASS path).

## Phase C integration checklist

1. Owner approval for live TX; keep `CONFIG_M17LINK_RC23` experimental and off in release profiles.
2. `m17l_vd.c` `body_ok` / `encode`: accept 12 B LOCATION and type 9 under `M17L_D1` / `M17L_DT1` only.
3. Sender: on `rec`, build v1 or D1 (`m17l_rsrc_d1`) or DT1 (`m17l_rsrc_dt1`), LSF DST = `rec.dst`, through the
   existing VD queue; `commit` only when the radio accepted the packet, `cancel` otherwise. Never fall back to broadcast.
4. Keep the dry-run diagnostics; add `commits_*` from the real commit; recheck the build symbol check (commit and
   encoders will then be linked).
5. Settings: a RAM `m17l_rcfg_t` editor (sharing defaults OFF); storage only with owner approval.
6. Re-measure flash, RAM and every task's stack against the floors; deepest UI path is `pr_tick`.
7. Decide charging and HDOP-based accuracy sources (UNKNOWN until then), and GWS1 (type 10) allocation.
8. Rebase on #67 and #42 when they land: overlay 1695 and `stack_floors.json`.
9. Hardware: over-the-air checks with two radios and the Gateway (HARDWARE, not done).

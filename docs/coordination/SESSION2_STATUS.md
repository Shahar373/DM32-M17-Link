<!-- SPDX-License-Identifier: MIT -->
# Session 2 status: firmware core, DSP, Codec 2, performance

Branch `claude/gracious-curie-y7kgt7` (from `codex/c1a-timing` at `8d7c583`). Not merged anywhere. No radio was
touched, nothing was transmitted, no binary was published.

| Phase | Work | Status |
|---|---|---|
| F1 | Baseline: built daily, experimental, c1a, rx-only at `8d7c583`; recorded sizes and hashes; host suites pass | BUILD_VERIFIED |
| F2 | Diagnostic audit: found the `m17_cal` reply truncation (1,253 of 1,002 bytes) that cut off bench keys; listed hypotheses H1-H5 | CONFIRMED (code + host test) |
| F3 | Profiling: `m17_c16` view (own vs stolen time, steal-by task, measured tick rate, cold/warm, halves, percentiles, misses, histogram); gate unchanged | BUILD + HOST verified; **radio reading needed** |
| F4 | Codec 2: golden gate (4 digests, 3 build variants); 2 bit-exact experiments rejected on evidence; FFT-in-RAM A/B profile | HOST verified; no speed-up shipped |
| F5 | RTOS: `audio` and `dmr` both priority 5 with time slicing (H1); no priority changed without radio evidence | code reading |
| F6 | Memory: release RAM +24 B; stacks unchanged; 82 % candidates listed, none applied | BUILD verified |
| F7 | DATA ONLY: path traced; 240-frame unit test; CAN pitfall documented; tail-cut bug fixed | HOST + SIMULATION verified |
| F8 | Backend API: TNC status extension CR-003..006; host-stream status hooks | BUILD + HOST verified |
| F9 | Hardware package: NEXT_HARDWARE_TEST.md at `fef59f1` | ready, not run |

## Commits

| Commit | Content |
|---|---|
| `f758e3e` | overlay 0100 (C1a breakdown), 0101, CR-003..006, golden gate |
| `7d4e5a3` | overlay 0102 and profile `m17link-c1a-ramfft` |
| `fef59f1` | encryption refusal code for streams; `tnc_status.py` |
| (docs) | this documentation set, DATA ONLY unit test |

## Images at `fef59f1` (local builds; c2fx linked: not for distribution)

| Profile | Flash | RAM | SHA-256 |
|---|---|---|---|
| m17link-c1a | 664,244 | 182,136 (86.13 %) | `c03fd29a6761bf9e351bdc2fa01f7558cf1f3a1d9a439b5e80ea0d99294f976e` |
| m17link-c1a-ramfft | 664,240 | 86.68 % | `2dc9f39742944781ca94d240e24b5296ea4ea5f1905eb07e47f0089bafe8f0b1` |
| m17link-daily | 660,784 | 181,640 (85.90 %) | `475195dd441e9997c1e2e9d014b2f25e381d355dd775cf68c2c5b3cd1c53f9b9` |
| m17link-experimental | 660,788 | 181,640 | `8b7d333797198169674a598866e98cc37407eda7db1c6a9f2f98bad4c5fc0e9b` |
| daily-rx-only | 585,476 | 172,808 (81.72 %) | `c04b8b486bd66c95dae9a2ffa775ee0b325901ebcc47fe50ed047bd058ac48f4` |

Note: the DATA ONLY unit test was added after `fef59f1`; it changes no firmware source, so the images above stay
valid for the hardware package.

## Open

- C1a cause: waits for the radio (NEXT_HARDWARE_TEST.md).
- RAM 85.90 %: above the 82 % aspiration; needs heap and ring high-water readings first.
- ~~Known warning `m17l_rf_glue.c:306 -Wformat-truncation`~~: fixed in cycle 2 (`dea440b`); every profile builds with
  zero warnings.

## Cycle 2 (firmware backend, memory, integration readiness)

| Item | Work | Status |
|---|---|---|
| D1 dmr task | Traced: on M17 it is the soft-modem receiver (10 ms poll, 256-sample halves every 32 ms). `air.rx_work_us` is only printed while the air bench is open. Alternatives in RTOS_TIMING_AUDIT.md section 7; **no priority changed** | code reading; radio needed |
| D2 FFT in RAM | stays an A/B profile (`m17link-c1a-ramfft`, +1.2 KB); not in daily | waits for measurement |
| D3 / P4 link quality | `m17l_lq` collector: frames, failures, LICH failures, gaps, Viterbi-corrected bits, RSSI; 8 stations, saturating; +480 B RAM in daily | BUILD + HOST verified |
| P1 combined build | with Session 3 `337af06`: 21 overlays apply, six profiles zero warnings, ctest 11/11, pytest 225 | BUILD + HOST verified (SESSION2_INTEGRATION_REPORT.md section 10) |
| P2 long messages | `m17link-msg-long`: TEXT 160, QUICK 12 × 48; +2,136 B RAM; UTF-8 safe cuts, flags LONG/CUT; VD wire stays 80 | BUILD + HOST verified; not in daily |
| P3 quick replies | `m17link.quick_replies` v1 record (C + Python, shared test vector); transport is a proposal | HOST verified |
| P5 UI APIs | host status fields, `m17link_host_cancel`, `m17link_tx_inhibited`, link quality readers, `ui_svc_m17_linkq` | BUILD + HOST verified |
| P6 reliability | TNC abort during drain; refused host stream left a cancel pending (overlay 0103); glue format warning; TNC fixtures | HOST verified |
| Hardware kit | `tools/diagnostics/hw_collect.py` (collect, compare, plan); read-only commands only | HOST verified with a fake radio; **not run on a radio** |

### Cycle 2 commits

| Commit | Content |
|---|---|
| `dea440b` | reliability fixes, overlay 0103, host status API, long messages (0104), quick reply record, TNC fixtures |
| `40d1b3b` | link quality collector, quick reply tool, hardware kit, docs |
| `c56dbef` | last RSSI, `ui_svc_m17_linkq` backing |
| (docs) | this update |

### Images at `c56dbef` (local builds, Session 2 alone; not for distribution)

| Profile | Flash | RAM |
|---|---:|---:|
| m17link-daily | 663,384 | 182,136 (86.13 %) |
| m17link-experimental | 663,388 | 182,136 |
| m17link-c1a | 666,840 | 182,632 |
| m17link-c1a-ramfft | 666,836 | 183,792 |
| daily-rx-only | 585,696 | 172,808 (81.72 %) |
| m17link-msg-long | 663,544 | 184,272 (87.14 %) |

Stacks free (daily): audio 1,620, host 948, radio 680, ui 428, dmr 708, idle 120; msg-long: ui 400.
The hardware package stays at `fef59f1`: its images are the ones to flash for C1a; nothing in cycle 2 is needed for it.

### Tests at `c56dbef`

| Suite | Result |
|---|---|
| ctest | 9/9 (`m17l_apps_unit` and `m17l_apps_long_unit` included) |
| pytest | 211 passed, 41 skipped (new: `test_quick_replies` 18, `test_hw_collect` 4, `test_tnc_fixtures`) |
| RadioFoundry host suite (Session 2 alone) | exit 0, zero warnings |
| RadioFoundry host suite (combined with Session 3) | running when this was committed; result follows in the next commit |

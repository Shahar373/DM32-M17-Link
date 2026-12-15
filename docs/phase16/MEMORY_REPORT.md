# Phase 16C: memory report

All numbers come from builds with the pinned toolchain (C-SKY GCC 14.2.0, RadioFoundry PR 1593 `56417e3`).
Flash region 901,120 B (880 KiB), RAM 211,456 B. Static accounting by `tools/memory/analyze_firmware.py`
(every byte attributed, three cross-checks, "accounting OK"). **Static sizes only**; heap and stack use on the
radio are NOT VERIFIED. Data: [data/build_matrix_run1.json](data/build_matrix_run1.json),
[data/memory/](data/memory/) (per-profile `analysis.json`, `groups.csv`, `objects.csv`, `report.html`).

## 1. Owner decisions applied

| Decision | Applied |
|---|---|
| `m17link-lean` is the preferred daily profile, pending hardware | yes (docs, STATUS, hardware matrix HW-F3); `m17link-integration` stays the default build because only it is hardware-checked |
| Keep `m17link-integration` | yes, unchanged |
| `m17link-lean-net` stays optional, prefer one TCP connection | yes: `TCP_CONNS=1` (was 2) |
| Must keep: DMR emergency, crash reporting, FM VHF/UHF, broadcast FM, airband, M17 | all on in lean and lean-net (switch lists in the build matrix data; `DMR_EMERGENCY` and `CRASH_REPORT` keep the DMR data core) |
| Not needed in lean: Band Scope, advanced DMR | off: `M17LINK_SCOPE`, `INBOX_ALL`, `DMR_SMS/GPS/LRRP/ARS/SIGNALING/ROAMING/PRIVACY/TALKER_ALIAS`, `IDDB_COMPACT` |
| No removal only to reach a percentage | nothing else was removed in Phase 16 |

## 2. The three main profiles

| Profile | Flash used | Flash % | Flash free | RAM used | RAM % | RAM free | Targets met |
|---|---|---|---|---|---|---|---|
| m17link-integration | 758,716 | 84.20 | 142,404 | 184,520 | 87.26 | 26,936 | none |
| **m17link-lean** | 642,520 | 71.30 | 258,600 | 164,632 | 77.86 | 46,824 | Target A, Target B |
| m17link-lean-net (2 TCP, run 1) | 670,604 | 74.42 | 230,516 | 174,168 | 82.37 | 37,288 | none (RAM 82.37 > 82) |
| **m17link-lean-net (1 TCP, Phase 16)** | 670,080 | 74.36 | 231,040 | 172,688 | 81.67 | 38,768 | Target A |

Targets (Phase 15A, `docs/memory/data/targets.json`): A = RAM ≤ 82 %, flash ≤ 78 %; B = RAM ≤ 80 %, flash ≤ 75 %;
Stretch = RAM ≤ 75 %, flash ≤ 65 % and ≥ 50 KiB RAM / 300 KiB flash free. No profile reaches Stretch without
removing a must-keep feature ([docs/memory/DMR_DEPENDENCIES.md](../memory/DMR_DEPENDENCIES.md), row B20a).

## 3. Change since Phase 15A (merged sessions + Phase 16 fixes)

Same profile, Phase 15A measurement → Phase 16 build, by functional group (bytes):

| Group | Flash | RAM |
|---|---|---|
| UI | +2,817 | +158 |
| Radio core | +1,552 | +152 |
| Merged strings | +1,295 | 0 |
| Messenger | +640 | +9 |
| M17 | +584 | 0 |
| Diagnostics | +16 | 0 |
| GPS | −40 | 0 |
| **Total (lean)** | **+6,872** | **+328** |

Integration shows the same pattern (+6,912 B flash, +320 B RAM). The growth is the Session 1 work (CSMA
diagnostics overlay 0309, reason-specific Messenger results 0310, their EN/HE strings) plus the Phase 16 location
fixes (+116 B flash in lean). Nothing was added to the lean profiles beyond merged, reviewed features.

## 4. One TCP connection (lean-net)

| | 2 connections | 1 connection | Δ |
|---|---|---|---|
| Flash | 670,604 | 670,080 | −524 |
| RAM | 174,168 | 172,688 | −1,480 |
| host task free stack | 904 | 912 | +8 |

Effect: only one TCP connection can be open at once. The gateway and Studio poll `/status` with short requests, so
taking turns is expected to work. Two simultaneous long-lived clients are NOT VERIFIED (HW-F4).

## 5. All profiles

The full 20-profile table (flash, RAM, free, warnings, SHA-256, switches) is in [BUILD_REPORT.md](BUILD_REPORT.md).
The Phase 15A dashboard ([docs/memory/MEMORY_DASHBOARD.html](../memory/MEMORY_DASHBOARD.html)) remains the reference
for per-switch costs. Phase 16 regenerated the per-profile analyses (`data/memory/*/report.html`) rather than the
whole Phase 15A matrix, because no switch changed except `TCP_CONNS` in lean-net.

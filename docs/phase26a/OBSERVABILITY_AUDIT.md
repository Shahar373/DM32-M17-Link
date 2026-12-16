<!-- SPDX-License-Identifier: MIT -->
# Phase 26A: baseline observability audit

What the DM-32UV firmware (RadioFoundry pinned by `firmware/upstream.lock`, plus the DM32-M17-Link overlays on
`develop` 3112850) can tell about itself, before this phase added anything. Kind: **HOST** (source reading and
builds); no radio was read.

Classes:

- **Available now**: an existing interface already reports it (debug link, a screen).
- **Existing instrumentation**: the firmware already measures it, but nothing reports it in one place; the diagnostics
  module only has to read it.
- **Lightweight instrumentation**: a small, bounded addition would measure it; not done unless noted.
- **Hardware validation**: the number exists, but only a real radio can show it is right.
- **Unsupported**: the hardware or the firmware cannot measure it; the diagnostics show a dash.

| Measurement | Class | Source | In Phase 26A |
|---|---|---|---|
| Firmware version, commit, dirty flag, commit time | Available now | `RFOUNDRY_GIT`, `RFOUNDRY_GIT_TIME`, `crash_build_id()` | `dd.fw`, `dd.build_id`, `dd.dirty`, `dd.git_time` |
| Build profile name | Lightweight | not recorded in the image before | `M17LINK_PROFILE` make variable becomes `dd.profile` |
| Board, preset | Available now | `board.name`, `build_preset` | `dd.board`, `dd.preset` |
| Uptime | Available now | `hal_millis()` (32-bit, wraps after 49.7 days) | `dd.uptime_s`, extended across wraps (`dd.wraps`) |
| Reset cause | Existing instrumentation | `crash_reset()` | `dd.reset`, `dd.reset_why` |
| Crash record from before this start | Existing instrumentation | `crash_last()` | `dd.crash`, `dd.crash_kind`, `dd.crash_task` (no registers, no stack words) |
| Heap free, lowest ever | Available now | `xPortGetFreeHeapSize()`, `xPortGetMinimumEverFreeHeapSize()`; section 49 | `dd.heap_free`, `dd.heap_min_free` |
| Heap largest block, allocation counts | Existing instrumentation | `vPortGetHeapStats()` | level 2: `dd.heap_largest`, `dd.heap_allocs`, `dd.heap_frees` |
| Static RAM and flash use | Available now (build time) | linker map, `csky-elf-size` | host side only ([MEMORY_REPORT.md](MEMORY_REPORT.md)) |
| Per-task stack high-water mark | Available now | `task_stack_snapshot()`, section 49 `m17_stack` | summary in `dd.stk_*`, per task from section 49 |
| IRQ stack free | Available now | `hrc_irq_stack_free()`, section 49 | read from `m17_stack.irq_free` |
| Static worst-case stack | Available now (build time) | `make stack-check`, `firmware/stack_floors.json` | unchanged; see [STACK_DIAGNOSTICS.md](STACK_DIAGNOSTICS.md) |
| CPU load per task | Unsupported in these profiles | `CONFIG_TASK_CPU=0` in every M17Link profile | not added (it costs RAM and a timer) |
| Battery voltage, percent, warning level | Available now + hardware validation | the radio view's `battery_mv`, `battery_pct`, `battery` | `dd.batt_mv`, `dd.batt_pct`, `dd.batt_level`; accuracy is hardware test D1 |
| Charging state | **Unsupported** | `hal_power_t` has no charge state | `dd.charging=-` always |
| Supply voltage (separate from battery) | Unsupported | no interface | field kept at its sentinel |
| GPS present, enabled, running, fix, satellites, fix age | Available now | `board_has_gps()`, `board_gps_running()`, `position_gps_enabled()`, `position_gps()`, `position_fix()` | `dd.gps_*` (never coordinates) |
| NMEA good and bad sentences | Existing instrumentation | `board_gps_counts()` | `dd.nmea_bad` |
| Messages in the RAM store | Available now | the messenger's counts | `dd.msgs` (counts only, never contents) |
| Voice underruns, overruns | Existing instrumentation | `m17VoiceGetCounts()` | level 2: `da.underruns`, `da.overruns` |
| Codec 2 encode/decode time, late frames | Existing instrumentation, 1600 builds only | `m17VoiceGet1600Counts()` (`CONFIG_M17LINK_C2_1600`) | level 2: `da.enc_us_*`, `da.dec_us_*`, `da.late`; a dash elsewhere |
| Codec CPU cycles, buffer occupancy, saturation | Lightweight (not done) | no counter today | fields kept at their sentinel |
| Audio Test state and counters (Phase 22C) | Available with overlay 1300 | `ui_m17a_atest_kv()`, 22 `atest.*` keys | level 2 + Audio Test: section 53 |
| RSSI, receive state | Available now | radio view, home screen | not repeated in the snapshot (the home screen shows it) |
| Temperature | Unsupported on DM32 builds | `CONFIG_THERMAL=0`, `RFOUNDRY_TEMP=0` in the M17Link profiles | not reported |
| Flash wear, external flash contents | Out of scope | would need flash reads | never read by the diagnostics |
| Battery capacity, health | Unsupported | the board's curve is not a capacity estimate | not reported |
| Real codec timing on the radio, accuracy of every value | Hardware validation | needs the owner's radio | [hardware kit](hardware_kit/CHECKLIST.md) groups B to H |

## What this phase added

Only the profile name (one string) is new instrumentation. Everything else in the snapshot reads an interface the
firmware already had. Nothing reads memory by address, and the module adds no command that takes an address, a length
or a file name.

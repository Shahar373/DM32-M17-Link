<!-- SPDX-License-Identifier: MIT -->
# Phase 26A: telemetry schema

Two layers: the radio's **debug-link text** (firmware schema 1) and the host collector's **snapshot JSON**
(`m17link.devdiag.v1`). Both are versioned separately.

## Versioning rules

- `dd.schema` (`M17L_DIAG_SCHEMA`, now 1) is bumped when a key changes meaning or goes away. New keys keep it.
- `dd.module` (`M17L_DIAG_MODULE_VER`, now 1.0.0) is the firmware module's own version.
- The collector reads schema 1. A newer schema is parsed for the keys it knows, and `compat.state` says so; unknown keys
  are listed in `unknown_fields` and never shown as values.
- A value of `-` means "this radio or build does not measure it". The collector turns it into `null` and the dashboard
  into a dash; it is never guessed or replaced by 0.

## Debug-link text

Each section is `key=value` lines, at most 1024 B per reply. Numbers are decimal unless the key says otherwise.

### Section 50 `m17_diag` (`dd.`), level 1 and 2

| Key | Meaning | Unit |
|---|---|---|
| `built`, `schema`, `module`, `level`, `synthetic`, `seq` | Module presence, schema, version, level, 1 for host-made data, snapshot counter | |
| `fw`, `profile`, `board`, `preset` | Firmware version text, build profile, board, preset | |
| `git_time`, `build_id`, `dirty` | Commit time (Unix s), commit's first 8 hex digits, local changes | |
| `uptime_s`, `wraps` | Uptime, and how often the 32-bit ms clock wrapped | s |
| `reset`, `reset_why`, `prev_uptime_ms` | Reset cause (crash log name), what asked for it, the previous run's length | ms |
| `crash`, `crash_kind`, `crash_task` | A crash record exists, its kind, the task it names (no registers, no stack words) | |
| `heap_total`, `heap_free`, `heap_min_free` | FreeRTOS heap size, free now, lowest free ever | B |
| `heap_largest`, `heap_allocs`, `heap_frees` | Level 2: largest free block, successful allocations and frees | B, count |
| `stk_count`, `stk_warn`, `stk_min_free`, `stk_min_task` | Tasks tracked, tasks below 128 B, the lowest free stack and its task | B |
| `batt_mv`, `batt_pct`, `batt_level`, `charging` | Battery voltage, the board's percent curve, 0 ok / 1 low / 2 critical, charging (always `-` on DM32) | mV, % |
| `gps_present`, `gps_enabled`, `gps_running`, `gps_fix`, `gps_sats`, `gps_fix_age_ms`, `nmea_bad` | GPS state only. **No coordinates.** | ms, count |
| `msgs` | `inbox/capacity,sent/capacity` of the RAM message store. **No contents.** | count |
| `err`, `err_sev` | Error log: `used,total,dropped`, highest severity | |

### Section 51 `m17_diag_audio` (`da.`), level 2

`built`, `schema`, `seq`, `audio_iface` (1), `audio_src` (1 = the voice engine's counters), `audio_present` (hex bit
mask of the fields filled), `codec` (0 unknown, 1 Codec 2 3200, 2 Codec 2 1600), `test` (unused on the radio),
`enc_us_avg`, `enc_us_peak`, `dec_us_avg`, `dec_us_peak` (µs per 20 ms half; 1600 builds only), `enc_cyc`, `dec_cyc`,
`peak_us`, `buf` (used/capacity), `underruns`, `overruns`, `saturations`, `late` (counts since start).

### Section 52 `m17_diag_err` (`de.`), level 2

`built`, `schema`, `seq`, `err.count`, `err.total`, `err.dropped`, `err.evicted`, `err.saturated`, then oldest first
`e<k>=t_s,first_s,subsystem,code,severity,count`. Codes: [ERROR_LOG.md](ERROR_LOG.md).

### Section 53 `m17_diag_atest` (`dat.`, `atest.`), level 2 with the Audio Test

`dat.built`, `dat.schema`, `dat.seq`, then the Phase 22C Audio Test's 22 keys exactly as `ui_m17a_atest_kv()` gives them:

`atest.version level state mode play source last_error pool_bytes pool_used codec_last_us codec_max_us codec_avg_us
saturated out_clipped underruns overruns blocks sessions cycles errors rec_ms cap_ms`

then `dat.keys` (accepted) and `dat.dropped` (refused). The filter accepts only these 22 names, each once, with a value
of 1 to 12 characters from `[0-9a-z_?]`. Anything else is dropped and counted, never printed. Details:
[AUDIO_INTERFACE.md](AUDIO_INTERFACE.md).

### Section 49 `m17_stack` (existing)

Read by the collector for the per-task runtime marks: `m17_stack.units=bytes`, `count`, `untracked`, `min_free`,
`min_task`, `irq_free`, `heap_free`, `heap_min_free`, and `stk.<task>=<free bytes>`. See
[STACK_DIAGNOSTICS.md](STACK_DIAGNOSTICS.md).

## Snapshot JSON (`m17link.devdiag.v1`)

Written by `devdiag.py collect` and `parse`. Top level:

| Key | Content |
|---|---|
| `schema`, `tool_version`, `kind`, `source`, `label`, `collected_utc` | `kind` is `HARDWARE`, `SYNTHETIC` or `FILE` |
| `compat` | `state`, `firmware_schema`, `tool_reads`, `notes` |
| `sections` | Which sections answered |
| `identity` | product, firmware, commit, dirty, profile, board, preset, build time, module version, level |
| `uptime`, `reset` | As above, with a readable uptime |
| `memory` | heap figures in bytes, `heap_peak_used_pct`, `state` |
| `stacks` | `units: bytes`, `source` (`m17_stack` or `tasks`), per-task `min_free_b` and state, IRQ free |
| `battery`, `gps`, `messages` | As above; `gps.coordinates` and `messages.contents` are always `"never collected"` |
| `audio`, `audio_test` | Sections 51 and 53; `recordings: "never collected"` |
| `errors` | Error log summary and entries with readable meanings |
| `privacy` | Six flags, all `false`: coordinates, message contents, call signs, audio, raw memory, crash registers were not collected |
| `overall` | `PASS`, `WARN`, `FAIL` or `UNKNOWN` |
| `unknown_fields`, `parse` | Keys refused or not understood, line counts |

Thresholds: a task below 128 B free is WARN (as section 49), below 64 B FAIL (RadioFoundry's own floor); heap lowest free below 1024 B is WARN (`M17L_DIAG_HEAP_LOW`).

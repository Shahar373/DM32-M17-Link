<!-- SPDX-License-Identifier: MIT -->
# Phase 26A: the bounded volatile error log

## Shape

- 16 entries of 12 B (`m17l_err_t`), 212 B in all with the counters. Static, in RAM, empty at every power-on.
  **Never written to flash.**
- One entry per (subsystem, code) pair: a repeat raises its `count` (saturating at 65535) and updates its last time.
- When all 16 are used, a new pair takes the oldest slot. The evicted entry's count goes to `dropped`, and `evicted`
  counts the overwrites. A bad argument (unknown subsystem or severity) is also counted in `dropped`, never stored.
  Nothing is lost silently. A repetition never lowers an entry's severity.
- `total` counts every event, repetitions included; `saturated` counts repetitions not added because a count was full.
  All four counters saturate at 2³²−1.
- Adding is O(16) with no allocation. On the radio, `m17l_devdiag_error()` and the snapshot's own derivation take a
  critical section for the few instructions they need.

## Entry

`de.e<k>=t_s,first_s,subsystem,code,severity,count` (oldest first). `t_s` is the uptime in seconds when last seen,
`first_s` when first seen (saturating at 65535 s).

## Subsystems and severities

Subsystems: 1 system, 2 memory, 3 stack, 4 audio, 5 codec, 6 GPS, 7 battery, 8 radio, 9 messages, 10 UI,
11 diagnostics. Severities: 0 info, 1 warning, 2 error.

## Codes the snapshot derives itself

| Subsystem | Code | Severity | When |
|---|---|---|---|
| system | 1 | error | This start was a watchdog reset (logged at the first snapshot) |
| system | 2 | warning | This start was a brownout reset |
| system | 3 | error | A crash record from before this start exists |
| memory | 1 | warning | Heap lowest free fell below 1024 B (once per crossing) |
| stack | 1 | warning | A task's runtime mark fell below 128 B free (once per crossing) |
| audio | 1 / 2 | warning | Voice underruns / overruns grew since the last snapshot (count = the growth) |
| audio | 3 | info | Saturations grew (where a provider counts them) |
| codec | 1 | warning | Late codec frames grew (1600 builds) |
| GPS | 1 | info | Bad NMEA sentences grew |
| battery | 1 / 2 | warning / error | Battery low / critical (once per crossing) |
| diagnostics | 1 | info | A counter went backwards (its owner restarted, or it wrapped); the new value is the base |

"Once per crossing" means the entry is added when the condition starts and again only after it has cleared.
Conditions are checked when a snapshot is taken, not continuously: the log records what the snapshots saw.

## Other modules

`void m17l_devdiag_error(uint8_t subsys, uint16_t code, uint8_t sev)` is available to other firmware modules in a build
with diagnostics (the declaration is in `m17link_devdiag.h`). No module calls it yet; codes other modules use must be
added to this table.

## What an entry never holds

No text, no message content, no address, no register, no call sign, no position. Only the six numbers above.

## Host side

The collector shows each entry with a readable meaning (`ERROR_MEANING` in `devdiag.py`), in the radio's order
(oldest first), and shows `dropped` and `evicted` so a full log is obvious.

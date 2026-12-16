# Phase 18B.6: performance of the store, 64 KiB to 1 MiB

**Label: SIMULATION.**
- Counts of flash operations are measured in the simulator.
- Device times are **estimates**: 21 MHz SPI reads, 0.7 ms per 256-byte page program, 45 ms per 4 KiB erase.
  These are typical datasheet values. With worst-case values (FLASH_DATASHEETS 1), erases can be 9× slower.
- CPU time is not included.
- Results: `research/storage/results/phase18b/perf.{txt,json}`, from `m17b_campaign perf`.
- **Workload:** each area is filled to 6 × its size in KiB messages (the endurance text mix), with the default
  quotas. Retention keeps the store at its quota.

## 1. Per operation

| Area | Messages kept | Add, mean / max | Get | List 16 | Mount + open | GC step | Index RAM | Text ÷ flash programmed |
|---|---:|---|---:|---:|---|---|---:|---:|
| 64 KiB | 209 | 34 / 180 ms | 12.8 ms | 6.4 ms | 53 + 38 ms | 107 ms | 520 B | 14 % |
| 128 KiB | 470 | 60 / 471 ms | 25.4 ms | 12.7 ms | 117 + 76 ms | 118 ms | 712 B | 22 % |
| 256 KiB | 992 | 109 / 869 ms | 50.4 ms | 25.2 ms | 309 + 148 ms | 94 ms | 1,096 B | 32 % |
| 512 KiB | 1,963 | 216 / 1,822 ms | 100 ms | 50 ms | 887 + 270 ms | 87 ms | 1,864 B | 42 % |
| 1 MiB | 4,011 | 417 / 3,798 ms | 199 ms | 100 ms | 2,869 + 575 ms | 59 ms | 3,400 B | 51 % |

**The key finding: cost grows linearly with the area.**
- There is no persistent index, so `get`, `add` (id floor, duplicate check) and `list` scan the area's live records.
- At 512 KiB and above, a single read takes ≥ 0.1 s, a mount takes ≥ 1 s, and the worst add takes ≥ 1.8 s. That is
  user-visible.

## 2. Recommendations

| Area | Verdict |
|---|---|
| 64–128 KiB | Fine with no index; typical operations under 60 ms |
| 256 KiB | **Recommended size.** Acceptable if mount runs in the storage task after the UI is up, and `m17s_gc_step` runs in idle time so that adds rarely hit foreground GC (max 869 ms otherwise) |
| 512 KiB – 1 MiB | Needs a RAM index first (message id → address, about 6 B per message: 12 KB for 2,000 messages), or larger logical sectors with per-sector summaries. Not recommended for the first integration |

## 3. Comparison with Phase 18A

18A data: `docs/phase18a/STRESS_TESTS.md`, 100k-operation runs. 18B data: perf campaign. The workloads differ, so
compare orders of magnitude.

| Metric | 18A 64 KiB | 18B 64 KiB | 18A 256 KiB | 18B 256 KiB |
|---|---:|---:|---:|---:|
| add a message, mean / max (ms) | 56 / 292 | 34 / 180 | 215 / 1,147 | 109 / 869 |
| read a message (ms) | 13 | 12.8 | 56 | 50 |
| mount + open (ms) | 71 | 91 | 459 | 457 |
| messages at quota | 222 | 209 | 974 | 992 |

What changed in 18B:
- **Adds are faster.** 18B changed flag updates to in-place records, wrote settings from a single buffer, and
  removed some re-reads. The workloads also differ (18B's text mix is shorter on average), so part of the gain is the
  workload. The split between those two causes was not measured.
- **Mount + open at 64 KiB is slightly higher.** 18B's mount also erases all-dead USED sectors, and may move the head
  to the sector with the most room. Both are power-cut fixes (RECOVERY_TESTS 3). With no dead sector they only add
  a scan of the sector table. The difference is within what the workload difference can explain.

## 4. Write amplification and wear

From the endurance runs ([ENDURANCE.md](ENDURANCE.md)):
- Write amplification is 1.6–1.7 with a normal fill. That is flash bytes programmed ÷ text bytes, counting record
  headers, delivery records, settings and GC copies.
- It rises to 13 when every operation is cut by a power loss (re-copies after each cut).
- Erase spread across sectors stays within about ±16 erases of the mean (wear levelling, `wear_delta` 16).
- At 100,000 cycles per sector and the 64 KiB normal fill (148 erases per 100k operations), the area wears out after
  about **67 million operations**.

## 5. Cost of the fallback "single program per page" mode

This applies only if a part turns out to forbid multiple programs of one page (FLASH_DATASHEETS 3, H-18B-2).

**Assumption:** every record starts on a fresh 256-byte page, and its commit and obsolete marks move to a separate
status page (one program per page between erases).

| | Now | Single-program mode (estimate) |
|---|---:|---:|
| Mean message record on flash (64 KiB run: 18,504 B ÷ 209 msgs) | 89 B | 256 B + status |
| Messages in 64 KiB | 209 | about 70 |
| Messages in 256 KiB | 992 | about 340 |

That is about **3× less capacity** for short texts. Voice clips lose little (1 KiB appends fill four pages
exactly). This mode is designed, not implemented (KNOWN_ISSUES K18B-1).

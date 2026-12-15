# Phase 18A.7: stress tests

**Label: SIMULATION** on synthetic NOR flash. These are not physical endurance results: wear numbers are erase
counts in the simulator; device times are estimates (21 MHz reads, 0.7 ms per page program, 45 ms per 4 KB erase,
flash time only). Raw results: `research/storage/results/ops_{64,128,256}k.{txt,jsonl}`.

```
cmake -S research/storage -B b -DCMAKE_BUILD_TYPE=Release && cmake --build b
b/m17s_campaign ops --count 100000 --kib 64  --seed 18 --json ops_64k.jsonl
b/m17s_campaign ops --count 100000 --kib 128 --seed 18 --json ops_128k.jsonl
b/m17s_campaign ops --count 100000 --kib 256 --seed 18 --json ops_256k.jsonl
```

## 1. Workload (100,000 operations per size, through the `m17m` model)

| Share | Operation | Detail |
|---:|---|---|
| 45% | add a message | mixed lengths (10–80, 10–160 bytes, or the full 255), 60% Hebrew words, 10% unknown time, 8 conversations |
| 20% | set delivery state | one of the 20 newest |
| 20% | read a message | text checked to be valid UTF-8 |
| 8% | delete | random among the 50 newest |
| 3% | write a setting | 5 groups × 10 tags |
| 3% | list 10 newest | |
| 1% | restart (mount + open) | about 990 per run |

Quotas: messages 70% of the limit, delivery records 10%; settings unlimited. When the message quota is full the
model deletes the oldest non-favourite message (retention).

## 2. Results

| Metric | 64 KiB (16 sectors) | 128 KiB (32) | 256 KiB (64) |
|---|---:|---:|---:|
| errors | 0 | 0 | 0 |
| consistency check at end | pass | pass | pass |
| messages at end | 222 | 468 | 974 |
| retention deletions | 17 | 20 | 19 |
| write amplification (flash bytes programmed ÷ text bytes) | 1.70 | 1.70 | 1.60 |
| erases per sector, min–max | 148–149 | 73–74 | 33–34 |
| max programs of one 256-byte page between erases | 28 | 29 | 29 |
| host run time | 15.5 s | 32.7 s | 67.5 s |

Erases are spread almost perfectly (spread ≤ 1). Write amplification counts the record envelope, delivery records,
settings and GC copies against the text bytes alone (5.59 MB of text per run).

### Estimated device latency (ms, mean / max)

| Operation | 64 KiB | 128 KiB | 256 KiB |
|---|---:|---:|---:|
| add a message | 56 / 292 | 110 / 579 | 215 / 1,147 |
| set delivery state | 17 / 127 | 33 / 148 | 64 / 166 |
| read a message | 13 / 16 | 27 / 31 | 56 / 61 |
| delete | 22 / 91 | 44 / 132 | 90 / 202 |
| write a setting | 27 / 129 | 52 / 152 | 102 / 169 |
| list 10 newest | 7 / 8 | 14 / 15 | 28 / 30 |
| mount + open | 71 / 80 | 177 / 192 | 459 / 502 |

Most of the time is reading: lookups scan the store (no persistent index), so cost grows linearly with the area. The
maxima are garbage collection inside a write (copy + 45 ms erase). Mitigations: idle-time `m17s_gc_step`, a RAM cache
of recent message addresses, header-only mount (KNOWN_ISSUES K3–K5). For a messaging UI, 64–128 KiB keeps typical
operations under about 50 ms.

## 3. Other stress items

| Brief item | Run | Result |
|---|---|---|
| 10,000 restarts | `restarts --count 10000 --seed 18` | see RECOVERY_TESTS.md |
| 10,000 interrupted writes | `powercut --count 10000 --seed 18` | see RECOVERY_TESTS.md |
| full cycles | scenario `repeated_full_storage_cycles` (20 delete-half/refill cycles at 100%) | pass |
| mixed sizes | ops (10–255 B), powercut (records up to 1.6 KB, blobs) | pass |
| multiple capacities | ops at 64/128/256 KiB; powercut on 5 geometries (1 KB and 4 KB sectors, 5–32 sectors, program units 1/4/8/16); capacity fills 16 KiB–4 MiB | pass |
| random deletion | ops (8%), powercut | pass |
| long Hebrew | scenario `long_hebrew_strings` (127 letters); 60% Hebrew in ops | pass |
| invalid Unicode | scenario `invalid_unicode_inputs`; model tests | refused, or sanitised to U+FFFD |
| repeated migrations | scenario `repeated_schema_migrations` (50 rounds) | pass |

## 4. Sanitizers

The C unit tests (`ctest`, 7 tests) and reduced campaigns (2,000 power cuts, 20,000 ops at 128 KiB, 2,000 restarts,
500 corruptions, all scenarios) were run with `-fsanitize=address,undefined`: see
`research/storage/results/asan_*.txt`.

## 5. Memory during the runs

Static: `m17s_t` 684 B for 32 sectors (12 B per sector), `m17m_t` 32 B; work buffer 4 KB in the campaigns; heap 0.
The host build uses `M17S_MAX_SECTORS=1024` only for the 4 MiB capacity fill.

# Phase 18A.6/7: recovery tests

**Label: SIMULATION** on synthetic NOR flash ([STORAGE_SIMULATOR.md](STORAGE_SIMULATOR.md)). Every number below comes
from `research/storage/results/*.txt` / `*.jsonl`; seed 18 unless noted. Not a physical result.

## 1. Interrupted writes: `powercut --count 10000 --seed 18`

A reference model (4 record types × 40 ids, plus 8 blobs) runs random puts, deletes, blob writes and GC steps on five
geometries: 4 KB × 8 sectors (unit 4), 4 KB × 16 (unit 1), 4 KB × 5 (unit 16), 1 KB × 12 (unit 8), 4 KB × 32
(unit 4). 70% of operations are armed with a cut: early in the operation, deep enough to land in GC, or on the next
erase (10%). After each cut the flash "boots" (mount, sometimes cut again during mount) and every key and blob is
compared with the model. The interrupted key may hold its old or its new value, nothing else.

| Metric | Value |
|---|---:|
| cuts | 10,005 (prefix 5,092, scatter 4,913; inside GC 2,829; inside mount 130) |
| interrupted key kept its old value | 8,514 |
| interrupted key holds its new value | 1,116 |
| lost records | **0** |
| duplicated records | **0** |
| phantom records | **0** |
| full comparisons with the model | 16,333 |
| consistency-check failures | 0 |
| simulator rule violations (page, alignment, 0→1) | 0 |
| host time | 97.47 s |

The remaining cuts hit operations with no user key in flight (GC steps, mount); they are checked the same way.

## 2. Clean restarts: `restarts --count 10000 --seed 18`

| Metric | Value |
|---|---:|
| restarts (with random work between) | 10,000 |
| comparisons with the model, all matched | 10,000 |
| check failures | 0 |
| mount time on the host, mean / max | 132.4 µs / 346.0 µs |
| estimated device mount, worst | 20.47 ms |

## 3. Corruption isolation: `corrupt --count 2000 --seed 18`

One random bit flipped in a random live record; mount; check every other record.

| Metric | Value |
|---|---:|
| single-bit flips | 2,000 |
| other records intact | **2,000 / 2,000** |
| other records damaged | 0 |
| hit record dropped / kept | 1,987 / 13 |
| wrong data returned | **0** |

The hit record is usually dropped (its CRC fails). The few kept cases are most likely flips in bytes no check covers
(record padding) that leave the payload intact; the campaign verifies their data, and it was correct. **Wrong data was never returned.**

## 4. Named scenarios: `scenarios`

| Scenario | Result | Detail |
|---|---|---|
| `erased_memory_mounts_empty` | PASS | 8 blank sectors |
| `sector_boundaries_large_records` | PASS | 1.0-1.6 KB records, 10 keys, 200 writes |
| `program_restrictions_respected` | PASS | page 0, alignment 0, 0->1 0 |
| `invalid_record_length_isolated` | PASS | the record after the bad header is found by resync |
| `duplicate_record_ids_resolved` | PASS | newest kept, older marked obsolete at mount |
| `full_storage_exhaustion` | PASS | 105 records of 200 B fit; then FULL with nothing lost |
| `repeated_full_storage_cycles` | PASS | 20 delete-half/refill cycles at 100 % use |
| `independent_categories` | PASS | a full message quota does not block or touch settings |
| `repeated_boot_writes_nothing` | PASS | 1000 boots wrote 0 bytes and erased 0 sectors |
| `interrupted_gc_and_erase` | PASS | 300 erases torn inside garbage collection; every completed write survived |
| `repeated_schema_migrations` | PASS | 50 rounds of v0 records upgraded to v1 |
| `unknown_record_version_preserved` | PASS | version 200 record: NEWER, never rewritten |
| `invalid_unicode_inputs` | PASS | refused as is; accepted after sanitizing (U+FFFD) |
| `long_hebrew_strings` | PASS | 127 Hebrew letters (254 bytes) round-trip |
| `location_sharing_off_after_restart` | PASS | RAM only; no stored tag can turn it on |

## 5. Unit tests

`test_m17s_basic` (container) and `test_m17s_model` (data model, 564 checks), with ASan and UBSan in
`ctest`: all pass. They include cutting power after every possible program count in small cases, foreign and
newer-format areas, quota independence, HELD after restart, location sharing never stored, forbidden tags,
id floors, UTF-8 sanitising and v0 → v1 migration.

## 6. Under sanitizers (seed 5, reduced counts)

- `asan_powercut.txt`: powercut: cuts 2005 (in mount 18), old kept 1725, new kept 215, lost 0, duplicate 0, phantom 0, verifications 2989, check failures 0, 119.1 s; powercut: PASS (0 failures)
- `asan_ops.txt`: ops 128 KiB: 20000 ops in 30.2 s; messages now 487; retention deleted 11; WA 1.71 (flash bytes programmed per text byte); erases min 12 max 16 mean 13.7 sd 0.88; max programs per page 26; errors 0; ops: PASS (0 failures)
- `asan_restarts.txt`: restarts: cuts 0 (in mount 0), old kept 0, new kept 0, lost 0, duplicate 0, phantom 0, verifications 2000, check failures 0, 4.0 s; restarts: 2000, mount host mean 465.8 us max 1277.8 us, estimated device mount max 20.12 ms; restarts: PASS (0 failures)
- `asan_corrupt.txt`: corrupt: 500 single-bit flips; others intact in 500, others damaged 0; the hit record kept 3, dropped 497, wrong data 0, 1.9 s; corrupt: PASS (0 failures)
- `asan_scenarios.txt`: scenarios:; scenarios: PASS (0 failures)

No sanitizer report appeared in any run.

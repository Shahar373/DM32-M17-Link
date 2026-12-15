# Phase 18A.6/7: recovery tests

**Label: SIMULATION** on synthetic NOR flash ([STORAGE_SIMULATOR.md](STORAGE_SIMULATOR.md)). Every number below comes
from `research/storage/results/*.txt` / `*.jsonl`; seed 18 unless noted. Not a physical result.

## 1. Interrupted writes: `powercut --count 10000 --seed 18`

A reference model (4 record types × 40 ids, plus 8 blobs) runs random puts, deletes, blob writes and GC steps on five
geometries: 4 KB × 8 sectors (unit 4), 4 KB × 16 (unit 1), 4 KB × 5 (unit 16), 1 KB × 12 (unit 8), 4 KB × 32
(unit 4). 70% of operations are armed with a cut: early in the operation, deep enough to land in GC, or on the next
erase (10%). After each cut the flash "boots" (mount, sometimes cut again during mount) and every key and blob is
compared with the model. The interrupted key may hold its old or its new value, nothing else.

__POWERCUT__

## 2. Clean restarts: `restarts --count 10000 --seed 18`

__RESTARTS__

## 3. Corruption isolation: `corrupt --count 2000 --seed 18`

One random bit flipped in a random live record; mount; check every other record.

__CORRUPT__

The hit record is usually dropped (its CRC fails). The few kept cases are most likely flips in bytes no check covers
(record padding) that leave the payload intact; the campaign verifies their data, and it was correct. **Wrong data was never returned.**

## 4. Named scenarios: `scenarios`

__SCENARIOS__

## 5. Unit tests

`test_m17s_basic` (container) and `test_m17s_model` (data model, 564 checks), with ASan and UBSan in
`ctest`: all pass. They include cutting power after every possible program count in small cases, foreign and
newer-format areas, quota independence, HELD after restart, location sharing never stored, forbidden tags,
id floors, UTF-8 sanitising and v0 → v1 migration.

## 6. Under sanitizers (seed 5, reduced counts)

__ASAN__

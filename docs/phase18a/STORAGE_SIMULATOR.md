# Phase 18A.6: storage simulator

**Label: SIMULATION.** `research/storage/lib/m17s_sim.{h,c}` models SPI NOR flash in RAM. Every destructive test in
this phase runs on images it creates; nothing opens a device or a file other than its own outputs.

## What the model does

| Behaviour | Model |
|---|---|
| Erased state | 0xFF; erase sets a whole sector to 0xFF |
| Program | AND with the data (bits only go 1 → 0); a 0 → 1 attempt is counted as a violation (or fails in strict mode) |
| Pages | a program crossing a 256-byte page is counted as a violation (or fails in strict mode) |
| Alignment | programs not aligned to the program unit are counted (or fail in strict mode) |
| Partial programs | programs per page since the last erase are counted (`max_page_progs`): the NOP question |
| Wear | erase count per sector; optional `wear_limit` after which erases fail (bad sector) |
| Power cut during a program | `m17s_sim_cut_after(n, mode)`: the cut lands inside the n-th program; PREFIX writes a prefix of the bytes, SCATTER writes a random subset of bits that should have gone to 0 |
| Power cut during an erase | `m17s_sim_cut_erase(mode)`: the next erase is torn: PREFIX erases part of the sector, SCATTER leaves random bits |
| After a cut | every operation fails until `m17s_sim_power_on` (the next "boot") |
| Bit rot | `m17s_sim_flip(off, bit)` |
| Timing | estimated device time: 21 MHz SPI reads, 0.7 ms per page program, 45 ms per 4 KB erase (typical, not worst case) |

Every run is deterministic for its seed (xorshift64*); the seed is printed and stored in each result.

## Covered situations

| Brief item | Where |
|---|---|
| erased memory | scenario `erased_memory_mounts_empty` |
| sector boundaries | scenario `sector_boundaries_large_records` (1.0–1.6 KB records) |
| program restrictions | scenario `program_restrictions_respected` (strict mode: page 0, alignment 0, 0→1 0), all campaigns count violations |
| interrupted write | `powercut` campaign (10,005 cuts), unit tests |
| delete and garbage collection | `ops`, scenarios `repeated_full_storage_cycles`, `interrupted_gc_and_erase` |
| shutdown (clean restart) | `restarts` campaign, scenario `repeated_boot_writes_nothing` |
| corrupted records | `corrupt` campaign (single-bit flips) |
| invalid lengths | scenario `invalid_record_length_isolated` |
| duplicate ids | scenario `duplicate_record_ids_resolved` |
| unknown versions | scenario `unknown_record_version_preserved` |
| full storage / exhaustion | scenarios `full_storage_exhaustion`, `repeated_full_storage_cycles`; `capacity` fills |
| repeated boot | `restarts`, `repeated_boot_writes_nothing` |
| migration | scenario `repeated_schema_migrations`, model tests |
| partial updates | `powercut` (a cut between new copy, commit and obsolete mark) |
| independent categories | scenario `independent_categories` |
| UTF-8 / Hebrew | scenarios `invalid_unicode_inputs`, `long_hebrew_strings` |
| location sharing after restart | scenario `location_sharing_off_after_restart` |

## Recovery guarantees (what the tests check)

1. **Atomic record writes.** After a cut at any byte of a put, the key reads either the old value or the new one,
   never a mix, never garbage, never missing (if it existed before).
2. **Atomic deletes.** After a cut during a delete, the record is either still there (old) or gone.
3. **Atomic blobs.** A recording is either complete (meta committed) or absent; its chunks never show up alone.
4. **Isolation.** A damaged record (bad CRC, bad header, bad length) is dropped alone; mount resynchronises to the next
   record, and every other record still reads back correctly.
5. **No phantom data.** Mount never returns a key that was never written, or a deleted key whose deletion completed.
6. **No duplicates.** Two live copies of one key (cut between commit and obsolete mark) resolve to the newer one.
7. **Clean boots write nothing.** Mount and open of a clean store program and erase nothing.
8. **Foreign or newer data is never overwritten** without an explicit format.

What is **not** guaranteed: a write that returned an error after a cut may be present or absent (old or new); data
in a sector whose erase was torn is gone if the GC had already copied it elsewhere (it was) or the sector was the
free one (it had nothing live). Physical behaviour of real chips under a cut may differ from both models: see
[HARDWARE_VALIDATION_PLAN.md](HARDWARE_VALIDATION_PLAN.md).

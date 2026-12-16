# Phase 18B.7: recovery tests

**Label: SIMULATION.**
- Synthetic NOR flash; torn-write models PREFIX and SCATTER ([../phase18a/STORAGE_SIMULATOR.md](../phase18a/STORAGE_SIMULATOR.md)).
- None of this shows how a real chip behaves when power fails mid-program or mid-erase (HARDWARE_VALIDATION_PLAN
  H-18B-3).
- Phase 18A's recovery tests still run unchanged (ctest `m17s_*`). Its campaign `scenarios` now writes up to 160
  records per trial instead of 40, so its "torn > 250" requirement still holds after the 18B fixes made torn sectors
  reusable: 300 torn cuts.

## 1. What is tested, where

| Campaign | Where | What |
|---|---|---|
| Messenger operations, cut at every program and erase | `msgr_sim` part A step 13–14 | 10 application operations × each device operation × 2 tear models = 276 cuts; single-record operations end old or new; multi-record ones in valid intermediate states |
| Phase 19A image rewrite | `msgr_sim` part B step 4 | 32 cuts: old or new image, never anything else |
| Endurance with an application model | `m17b_campaign endurance` ([ENDURANCE.md](ENDURANCE.md)) | random mixed operations; cuts at a random device operation, 10 % of them again **inside recovery**; every message and clip compared with a shadow model |
| Corrupted records and indexes | `m17b_campaign corrupt` (ctest `m17b_corrupt`) | 25 hand-made corruptions of valid CRC-protected records |
| Interrupted voice recording | `m17b_campaign voice` | 176 cuts over a 15 s recording |
| Id exhaustion and forged floors | `test_m17a` | `test_id_space_exhausted`, `test_conv_ids_not_reused` |

## 2. Corrupted indexes and records (25 cases, 0 bad)

A store with 30 messages, a draft, settings, a conversation and a voice clip. One record or sector header is edited
**with its CRC recomputed**: a CRC alone would catch a random error, and this tests the decoding.

After each edit the campaign mounts, opens, reads all 30 messages, writes one more, and runs the consistency check.

| Group | Cases | Result |
|---|---|---|
| Record header: length 0xFFFF, length +4, length 0, type changed to CHUNK, id collides with a live message, seq 0xFFFFFFFF, F_BLOB on a message, version 0xFF | 8 | mount ok; the damaged record is skipped (28–30 of 30 readable); writes ok; consistent |
| Blob meta: chunk count 0xFFFF, total 0xFFFFFFFF, 1-byte meta; chunk owner changed | 4 | mount ok; all 30 messages readable; writes ok; consistent |
| Payloads: peer length 200, text past the end, TLV past the end, conversation peer 60, draft past the end, settings TLV overrun, original encoding 99, contract stamp of 7 bytes | 8 | mount ok; a damaged message reads as invalid (29 of 30), other records unaffected; writes ok; consistent |
| Message id floor forged to 0xFFFFFFFF | 1 | mount ok; **new messages refused** (`FULL`), nothing written; ids never wrap |
| Sector header: erase count 0xFFFFFFFF, sequence floor 0xFFFFFFF0, magic broken | 3 | mount ok; all 30 readable; writes ok; consistent |
| Sector header: sector-size field wrong | 1 | **FOREIGN**: the store refuses the area and writes nothing (expected: it may be another layout) |

## 3. Defects found by the 18B campaigns, and fixed

Every row was reproduced first, then fixed. Each has a regression test. All are in the research store; production
firmware is untouched.

| # | Defect | How it showed | Fix | Regression test |
|---|---|---|---|---|
| D1 | A forged or exhausted message id floor wrapped `next_id` to 0: a restart could show old ids as new outgoing messages (rule S3) | corruption campaign | `next_id` saturates at `M17M_ID_LAST`; adds return `FULL`; stored ids above it read HELD | test_m17a `test_id_space_exhausted`, corrupt case "message id floor" |
| D2 | Deleting the newest conversation let its id be handed out again | contract review + test | META 4 conversation id floor, written before the delete | test_m17a `test_conv_ids_not_reused` |
| D3 | The voice id floor could wrap | review | saturates at 2^24 | test_m17a |
| D4 | After a cut, no sector was free and the head sector was too full for the smallest GC victim: the store reported FULL with 22 KB reclaimable | endurance, seed 7 | `move_head`: move the head to the used sector with the most room when the victim fits there | ctest `m17b_endurance_regress_nofree` |
| D5 | Wear levelling picked a cold sector whose live data fit nowhere with no free sector: FULL with 3.3 KB live | endurance, seed 3 | the cold sector is chosen only if a sector is free or its data fit in the head | ctest `m17b_endurance_regress_wear` |
| D6 | A cut between deleting the newest message and writing the id floor let that id be reused | endurance (shadow model) | floor first, then delete; same in voice delete and conversation delete | endurance runs; test_m17a |
| D7 | A torn write closed its sector for good. With cuts during recovery as well, every sector ended closed and the store wedged | endurance, cut every operation | `tail_after_garbage`: writing resumes at the first page after the torn bytes; mount erases USED sectors with no live data | endurance seed 3, 3,000 ops, cut every op (section 4) |

Found in the test code (not the store):
- a hard-coded string length;
- legacy messages missing from the shadow model's retention;
- a check run while the simulated power was off;
- an analyzer test whose erase straddled two sectors;
- the endurance harness picked random ids from every id ever issued, so in long runs most favorite and delete
  operations found no target. Its verification walked every id ever issued, so long runs became quadratic.
  - Now it keeps a list of live ids.
  - It also checks that retention removed only the oldest non-favorites, so a lost message cannot be excused as
    retention.
  - The long runs in [ENDURANCE.md](ENDURANCE.md) use this harness.
  - The two regression seeds keep the original pick (`--pick legacy`), and replay identically.

## 4. Key results

| Run | Cuts landed | Lost / wrong | Errors | Notes |
|---|---:|---:|---:|---|
| msgr_sim part A | 276 | 0 | 0 | 82 valid intermediate states in multi-record operations |
| msgr_sim part B | 32 | 0 | 0 | 20 old, 12 new |
| voice, interrupted 15 s recording | 176 | 0 | 0 | clip absent every time; nothing else touched |
| endurance seed 3, 64 KiB, a cut at **every** operation, 3,000 ops (ASan + UBSan) | 1,522 (18 inside recovery) | 0 | 0 | WA 13.3, max 19 programs per page, 69 head moves, 0 bytes programmed twice |
| long runs: 500k ops, 10k restarts, 20k+ cuts, ASan | see [ENDURANCE.md](ENDURANCE.md) | | | |

## 5. Not covered

- Real torn-write behaviour: weak bits after an interrupted erase, a partly programmed byte that reads differently
  on each read (H-18B-3).
- Bit errors that develop over years (retention). They are caught by the CRCs, but there is no repair (no ECC).
- Two tasks calling the store at once: the store is not reentrant by design (18A K15).

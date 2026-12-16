# Phase 18B.7: endurance

**Label: SIMULATION.**
- Synthetic NOR flash: 4 KiB sectors, 256 B pages, torn-write models PREFIX and SCATTER.
- These runs say nothing about a real chip's endurance or power-cut behaviour (HARDWARE_VALIDATION_PLAN H-18B-2 …
  H-18B-5).
- Results: `research/storage/results/phase18b/{restarts_10k,cuts_20k,endurance_asan}.{txt,json}` (the 500k run has none: section 4).

## 1. Method

`m17b_campaign endurance` drives the application contract `m17a@1.0` with a random mix. Per 1,000 operations:

| Share | Operations |
|---:|---|
| 33 % | receive (15 % of texts are Hebrew/Unicode edge cases, 5 % are 255-byte Hebrew, plus invalid UTF-8 and ISO-8859-8) |
| 9 % | send |
| 8 % | favorite toggle |
| 6 % | mark a conversation read |
| 9 % | delete a message |
| 1.5 % | delete a conversation |
| 5 % | drafts |
| 2 % | preferences |
| rest | voice recording and deletion, legacy v0 records with migration runs, reads |

**The shadow model:**
- It is an independent model of every live message (CRC of its original bytes, conversation, favorite) and every
  clip.
- It is compared with the store after every restart and every power cut, and whenever retention runs.

**Failure criteria:** any of the following fails the run.
- **Lost:** in the model, not in the store.
- **Phantom:** in the store, not in the model.
- **Mismatch:** different content.
- **Favorite lost.**
- **Retention out of order:** a non-favorite message taken as retention while an older one is still kept.
- **Error:** any error result other than not-found or quota.
- **Simulator rule violation:** page crossing, misalignment, or programming a 0 back to 1.

**Restarts and cuts:**
- **Restarts:** remount and reopen, then a full comparison.
- **Power cuts:** at a random device operation inside the next operation. 10 % of the cuts are followed by a
  second cut **inside the recovery mount**.
- After a cut, the interrupted operation may show its old or its new state, nothing else.

The harness keeps a list of live ids (RECOVERY_TESTS 3, test-code fixes). All four long runs use it.

## 2. Results

| Run | Command | Result |
|---|---|---|
| 500,000 mixed ops | `endurance --ops 500000 --restarts 2000 --cuts 2000 --kib 64 --seed 1` | **not completed**: stopped at 200,000 operations by the 2-hour job limit, no result (section 4) |
| 10,000 restarts | `endurance --ops 60000 --restarts 10000 --cuts 0 --kib 128 --seed 2` | **PASS** |
| 20,000+ interrupted ops | `endurance --ops 80000 --restarts 0 --cuts 42000 --kib 64 --seed 3` | **PASS** |
| Sanitizers (ASan + UBSan) | `endurance --ops 12000 --restarts 300 --cuts 1200 --kib 64 --seed 4` | **PASS** |

| Metric | 10k restarts (128 KiB) | 43k cuts (64 KiB) | ASan (64 KiB) |
|---|---:|---:|---:|
| operations | 60,000 | 80,000 | 12,000 |
| received / sent | 19,673 / 5,428 | 9,002 / 2,521 | 3,744 / 1,037 |
| deletes / favorite toggles | 5,463 / 4,773 | 6,340 / 1,931 | 1,011 / 916 |
| conversation deletes / drafts / preferences | 903 / 3,104 / 1,157 | 23 / 2,696 / 209 | 131 / 580 / 212 |
| voice recorded / deleted | 4,754 / 2,070 | 0 / 0 (a cut every other operation; a recording takes many device operations, so none completed: the interrupted case is in VOICE_STORAGE 4) | 823 / 395 |
| legacy v0 records migrated (runs) | 516 (173) | 0 (204) | 87 (37) |
| restarts | 10,000 | 0 | 300 |
| power cuts landed (in recovery) | 0 | **43,050 (821)** | 593 (7) |
| full comparisons | 10,904 | 43,074 | 1,457 |
| lost / phantoms / mismatches / favorites lost / errors | **0 / 0 / 0 / 0 / 0** | **0 / 0 / 0 / 0 / 0** | **0 / 0 / 0 / 0 / 0** |
| retention: messages (out of order) / clips | 0 (0) / 2,672 | 0 (0) / 0 | 847 (0) / 398 |
| full-area rewrites | 155 | 140 | 71 |
| erases per sector, min–max (mean) | 154–171 (162) | 824–1,323 (1,044) | 71–88 (77) |
| write amplification | 1.56 | 18.6 | 2.06 |
| max programs of one page between erases | 29 | 24 | 24 |
| bytes programmed twice (programs) | **0** | **292 (15)**: see section 3 | **0** |
| head moves (after cuts) | 0 | 2,108 | 12 |
| host time | 3,202 s | 2,709 s | 570 s |

**How to read it:**
- **Write amplification** is flash bytes programmed ÷ text bytes. It counts headers, delivery records, settings and
  GC copies. It rises to 18.6 when every other operation is cut, because each cut costs a re-copy.
- **Erase spread:** within ±10 % of the mean with normal use. It widens under constant cuts, because recovery erases
  dead sectors early.
- **Endurance:** at 100k cycles per sector, the 64 KiB normal-use rate of about 1.5 erases per 1,000 operations
  (18A) gives about 67 million operations.

## 3. Finding: re-programming after a cut that changed nothing

Over 43,050 cuts, 15 programs wrote to 292 bytes that an **interrupted** program had already targeted. The same
count is 0 in every run without cuts.

**How it happens:**
1. A program is cut before it changes a single bit. Its bytes still read 0xFF.
2. After the restart, the store cannot tell those bytes from erased flash.
3. It writes the next record there.

This differs from the double programming that NOR datasheets warn about: the store never programs a byte it knows
it has programmed. But a cell whose program was interrupted may hold a partial charge (a "weak bit") that reads as 1
and behaves differently when programmed again.

None of the 7 datasheets addresses either case (FLASH_DATASHEETS 5).

**What would remove it:**
- At mount, skip the head sector's write position to the next page boundary. That costs at most 255 B per restart.
- After a torn record, skip to the end of the record's stated length, when its header is readable.

This was not implemented in 18B: the bench test H-18B-3 should first show whether it matters (KNOWN_ISSUES
K18B-14).

## 4. The 500,000-operation run

**Not completed. No result.** The run used the fixed harness; its 2,000 restarts and 2,000 cuts land about every
250 operations. The 18B session's background jobs stop after 2 hours, and the run was stopped at its progress line
"200000 ops, 800 restarts, 404 cuts, 6264 s". It slows as the store fills (about 23 operations a second near the end),
so it needs about 6 hours on one core. The harness verifies and reports only at the end, so the 200,000 operations
say nothing either way: they are **not** counted as a pass. The other long runs (sections 2 and 3) completed.

To run it outside a session limit (about 6 hours, writes only files under `research/storage/results/`):

```bash
cmake -S research/storage -B build-storage -DCMAKE_BUILD_TYPE=Release && cmake --build build-storage --target m17b_campaign
build-storage/m17b_campaign endurance --ops 500000 --restarts 2000 --cuts 2000 --kib 64 --seed 1 \
  --json research/storage/results/phase18b/endurance_500k.json > research/storage/results/phase18b/endurance_500k.txt
```

The first attempt was stopped after 116,000 operations: the old harness had become quadratic (RECOVERY_TESTS 3).
That attempt reports results only at the end, so it says nothing either way.

## 5. Not covered

- Years of retention, read disturb, temperature: simulation cannot show them.
- Real torn-write behaviour (H-18B-3).
- More than one storage task (the store is not reentrant by design).

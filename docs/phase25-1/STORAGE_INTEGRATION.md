# Phase 25.1: storage integration (Phase 18B with Phase 19B)

**Label: HOST / SIMULATION.** Every result here was produced on a synthetic NOR flash in RAM (`m17s_sim.c`). No
radio flash region is selected, approved or written (IR-18A-2 is still waiting for the owner). Nothing in `firmware/`
calls the store.

## 1. One persistence contract

Before Phase 25.1 three paths wrote the same record types (MSG, CONV, DRAFT, SET, QUICK, ALIAS):

| Path | API | Source |
|---|---|---|
| 18B application layer | `m17a@1.0` (`research/storage/integration/m17a.{h,c}`) | PR #14 |
| 19B messenger adapter | `m17m@0.1` directly (`tools/messenger-simulator/storage_adapter/m17l_m17m.{h,c}`) | PR #13 |
| 18B image store | type 0x60 whole images (`m17p_conv_store`) | PR #14, research |

The adapter already used the 18A/18B library and its record model, so it was **not** a parallel store. It disagreed
with m17a on two rules:

| Rule | m17a@1.0 | 19B adapter | Risk |
|---|---|---|---|
| Conversation flag 0x02 | MUTED | DIRECT | a direct conversation would read as muted, and m17a's `conv_set_flags` would clear DIRECT |
| Conversation ids | from max+1 above the deletion floor (META 4); 1 is the first station | 1 Everyone, 2 unknown, stations from 16, max+1 **without** the floor | a station could land on id 1 or 2; an id deleted by m17a could be reused by the adapter |

**Decision (Phase 25.1):** keep one contract and one library, and make the contract document the single source of
truth: [docs/phase18b/STORAGE_CONTRACT.md](../phase18b/STORAGE_CONTRACT.md), now `m17a@1.1`. Rewriting the adapter on
top of the `m17a_*` calls was not done: the adapter persists RAM state that m17a has no call for (filter, quick-reply
order, the 8 draft slots), and the change would have been a redesign in an integration phase. Instead:

- `m17a@1.1` adds flag **DIRECT = 0x04** and reserves conversation ids **1 Everyone ("ALL"), 2 unknown, 3–15**;
  m17a hands out station ids from 16 and returns id 1 for "ALL".
- The adapter uses 0x04 for DIRECT, honours the META 4 floor, and checks every shared number against `m17a.h` at
  compile time (`_Static_assert` in `m17l_m17m.c`).
- Type 0x60 is listed in the contract's type table so its number is never reused.
- `tests/messenger-ui/test_phase19b_store.c` `test_contract_m17a` proves interoperation: the adapter writes, m17a reads
  the flags (DIRECT, FAVORITE, not MUTED, nothing dropped); m17a creates and deletes a station, and the adapter's
  next new id is above it.

Remaining for a later phase (IR-25.1-S2): route the adapter's message and conversation writes through `m17a_*` so the
RAW originals (rule S5) and the contract stamp are kept for messenger writes too.

## 2. Combined scenarios (SIMULATION)

| # | Scenario | Where | Result |
|---|---|---|---|
| 1 | Receiving messages | `test_roundtrip`, `fill()` | PASS |
| 2 | Saving message history | `test_roundtrip` (text, direction, sender, read state, destination class) | PASS |
| 3 | Saving favorites (messages, conversations, Everyone) | `test_roundtrip` | PASS |
| 4 | Saving filters | `test_roundtrip` (tag 0x40) | PASS |
| 5 | Saving aliases (and deleting one) | `test_roundtrip`, `test_legacy_dst_and_many_stations` | PASS |
| 6 | Saving drafts (adapter's 8 slots; the UI's single draft is RAM only) | `test_roundtrip` | PASS (adapter model only) |
| 7 | Saving quick replies (text, order, favorites, selection) | `test_roundtrip` | PASS |
| 8 | Restarting | `restart()` in every case | PASS |
| 9 | Restoring state | `test_roundtrip`, `test_contract_m17a` | PASS |
| 10 | Storage full (retention keeps favorites) | `test_full` | PASS |
| 11 | Corrupt records | `test_corrupt`, `test_migration_and_partial` | PASS |
| 12 | Interrupted writes (a save cut at every write) | `test_interrupted` | PASS |
| 13 | Interrupted pending messages (HELD → FAILED "uncertain", never resent) | `test_held` | PASS, 0 sends |
| 14 | Old-format message migration (18A records, destination "not recorded") | `test_migration_and_partial`, `test_legacy_dst_and_many_stations` | PASS |
| 15 | Incoming broadcast after restart → Everyone, sender kept | `test_contract_m17a` | PASS |
| 16 | Hebrew search after restart (query typed without the final letter) | `test_contract_m17a` | PASS |

Counts: storage adapter 1402 / 1642 / 1402 checks (ASan, long store, -O2), 0 failed. Every case asserts that the fake
radio sent nothing.

**Persistence actually implemented and verified (SIMULATION):** message history (text, direction, sender, read state,
favorite, destination class, delivery state with HELD after restart), favorite conversations, filter, quick replies
(text, order, favorites, selection), adapter drafts, aliases. **Not persisted:** message route, status code, VD wire
id, RAM time stamps (stored as "time unknown"), the UI's single in-progress draft, hash-space peers.

## 3. Store changes in Phase 25.1

| Change | Why | Evidence |
|---|---|---|
| `m17s_put` single lookup | two full scans per put (PR #14 review S1) | ctest 15/15 ASan; storage pytest 40/40 |
| endurance harness: verify only live/model voice ids | quadratic verification (S2) | output byte-identical at 10k/20k/40k ops (review) |
| `m17b_campaign --progress N` | progress lines for the launcher | output only |
| CMake: GCC flags and libm only where available | MinGW/MSVC launcher builds | Linux unchanged; Windows NOT VERIFIED |

Open: the sequence-number wrap (S3, IR-25.1-S1), from 18A, not changed here because it touches the on-flash rules.

## 4. Endurance campaign

The Phase 18B 500,000-operation campaign was interrupted by an environment time limit and is recorded there as
**INCOMPLETE** (not passed, not a software failure). Phase 25.1 found the cause of its slowness (S2) and provides a
standalone launcher:

```
python tools/storage-analysis/run_endurance.py        (Linux/macOS: run_endurance.sh, Windows: RUN_ENDURANCE.bat)
```

- **Prerequisites:** Python 3.9+, CMake 3.16+, GCC/Clang (Linux, macOS, WSL) or MinGW-w64 GCC (Windows; MSVC NOT
  VERIFIED), about 100 MB RAM.
- **Runs:** `m17b_campaign endurance --ops 500000 --restarts 2000 --cuts 2000 --kib 64 --seed 1` (ENDURANCE.md §4) as
  ONE continuous seeded run; a progress line with an estimated finish every 10,000 ops.
- **Output:** `build/storage-endurance/<time>/endurance.log`, `endurance.json` (schema `m17b-endurance/1`),
  `summary.json` (PASS / FAIL / INCOMPLETE, command, commit, host).
- **Pass criteria:** the campaign's own (no lost, phantom or mismatched record; no favorite lost; no retention out of
  order; no unexpected error; no simulator rule violation) and the final line `endurance: PASS`. An interrupted run is
  INCOMPLETE. Shorter runs are never combined into a campaign result.

**Checkpoint/resume:** investigated, not implemented. The run is deterministic from its seed, and a checkpoint taken at
a scheduled restart (which rebuilds all store state from flash) would preserve the semantics if it saved the
simulator (64 KiB flash image, erase/program counters, its RNG, power/cut state) and the harness (RNG, counters and
the ~31 MB shadow model). With the S2 fix the full run takes about half an hour on a PC, so the complexity is not
justified now; a resumed run would also have to be proven identical to a straight run (N ops vs N/2 + resume + N/2).

### Phase 25.1 run of the full campaign (SIMULATION)

One continuous run of the full campaign with the launcher, on the integrated store (the S1 change included) and
the fixed harness (S2), Linux x86-64, Release build:

| Item | Value |
|---|---|
| Command | `m17b_campaign endurance --ops 500000 --restarts 2000 --cuts 2000 --kib 64 --seed 1 --progress 10000` |
| Result | **PASS** (`endurance: PASS`, exit code 0), 1,402 s (23.4 min) |
| Operations | 500,000 of 500,000 (rx 165,012, tx 44,792, delete 45,175, conversation delete 7,172, mark read 28,937, favorite 39,523, draft 25,213, prefs 9,979, voice record 38,845 / delete 17,297, 3,690 v0 records migrated in 1,269 runs) |
| Restarts | 2,000 |
| Power cuts | 2,000 scheduled, **1,000 landed** (a cut lands only when its random device-operation offset falls inside the operation), 8 more during recovery |
| Full verifications | 23,653 |
| Mismatches, phantoms, lost, favorites lost, errors | 0, 0, 0, 0, 0 |
| Retention | 19,537 messages and 21,475 clips retained, 0 out of order |
| Wear | erase count per sector 3,240–3,256 (mean 3,248), write amplification 1.913, at most 29 programs on a page, 0 bytes programmed twice, 0 simulator rule violations |

Files: [`research/storage/results/phase25-1/`](../../research/storage/results/phase25-1/) (`endurance_log.txt`,
`endurance.json`, `summary.json`). The run's `summary.json` names the local rehearsal commit `37f147b`; its tree is identical to `164edc6` on the integration branch, so the measured sources are the integrated ones. This is one seed on a synthetic NOR model in RAM; it says nothing about the
fitted flash part (hardware plan group F). The Phase 18B record stays as it was (INCOMPLETE in Phase 18B); this run
is a new, separate result with the Phase 25.1 harness, not a continuation of the 18B run.

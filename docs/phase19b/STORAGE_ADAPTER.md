<!-- SPDX-License-Identifier: MIT -->
# Phase 19B.4: storage adapter (contract)

Status: implemented for HOST and SIMULATION only: `tools/messenger-simulator/storage_adapter/m17l_m17m.{c,h}`.
Evidence: `tests/messenger-ui/test_phase19b_store.c` on synthetic NOR (`m17s_sim`): 1,366 checks (default sizes,
ASan+UBSan and -O2) and 1,606 (long store). **Nothing persists on a radio.** The adapter is not linked into any
firmware image, and no test writes a radio's flash. `research/storage/lib` (Phase 18A, Session 1) is used read only,
through its public `m17m_*` API; no file there was changed.

> **Phase 25.1:** the persistence contract is [`m17a@1.1`](../phase18b/STORAGE_CONTRACT.md) (single source of
> truth). This adapter now uses conversation flag 0x04 for DIRECT (0x02 is m17a's MUTED), honours the conversation
> id floor (META 4), stores a received message whose destination was not recorded without a conversation id, scans
> every stored conversation id, and loads received messages as DELIVERED. Evidence:
> [docs/phase25-1/STORAGE_INTEGRATION.md](../phase25-1/STORAGE_INTEGRATION.md).

## What it keeps

| Data | RAM owner | Phase 18A record | Key |
|---|---|---|---|
| Received and sent messages | `m17l_msgr_t` inbox / sent | `M17M_T_MSG` | stored id (grows, never reused) |
| Read state | `M17L_MSG_F_UNREAD` | message flag `M17M_F_UNREAD` | per message |
| Favorite messages | `m17l_conv_state_t.fav_msg` | message flag `M17M_F_FAVORITE` (also exempt from retention) | per message |
| Destination class | `m17l_msg_t.dst` | the message's conversation id: 1 = Everyone, a station id otherwise | per message |
| Conversations, favorite conversations | `fav_peer` | `M17M_T_CONV`: 1 Everyone ("ALL"), 2 unknown sender, 16+ a station | `m17la_conv_id()` |
| List filter | `filter` | settings group UI, tag 0x40 | u8 |
| Quick replies | `quick[]`, `quick_id[]` | `M17M_T_QUICK`, by stable id 1..99 | id |
| Quick reply order | slot order | settings group UI, tag 0x41 | ids in slot order |
| Favorite quick replies | `qfav` | settings group UI, tag 0x42 | ids |
| Selected quick reply | UI | settings group UI, tag 0x43 | id |
| Drafts | `m17la_model_t.drafts` (8) | `M17M_T_DRAFT`, slot 1..8 | slot |
| Contact aliases | `m17la_model_t.aliases` (8) | `M17M_T_ALIAS` (and a conversation record so load finds it) | callsign |

Tags 0x40–0x43 are outside the forbidden range 0x80–0x9F. They are a proposal to Session 1 (IR-19B-3); Phase 18A
keeps unknown tags across rewrites, so they are safe with the current model either way.

## Interface

```c
void m17la_init(m17la_t *a, m17m_t *m);                       /* m NULL: storage unavailable */
int  m17la_save(m17la_t *a, const m17la_model_t *x);           /* writes what changed; M17S_OK or the first error */
int  m17la_load(m17la_t *a, m17la_model_t *x, m17la_report_t *rep);  /* resets the model, then rebuilds it */
```

- **Save is incremental.** Messages the RAM model no longer holds are deleted first (to free room), then new ones are
  added oldest first, then state and flag changes are written, then the local state. A second save with no change
  writes no message record.
- **Load never invents data.** A record that fails its check is skipped and counted (`msgs_skipped_corrupt`), a
  message without a conversation id loads with the destination "not recorded" (`dst_not_recorded`), a quick reply
  longer than this build's slot is skipped rather than cut, an out-of-range filter loads as All, a selected reply that
  no longer exists loads as none, a draft to an invalid callsign is dropped.
- **Status.** `m17la_report_t.status` is `M17S_OK` or the error that left the model in RAM only.

## Pending messages after a restart (HELD)

| Before power-off | Stored as | Read back (m17m) | Loaded into RAM as | Shown as |
|---|---|---|---|---|
| QUEUED (voice route, waits for PTT) | PENDING | HELD | FAILED, no reason, no stamp | **Uncertain: after a restart** (`M17L_DSW_RESTART`) |
| SENDING (packet, no result yet) | PENDING | HELD | the same | the same |
| SENT / DELIVERED | SENT / DELIVERED | the same | the same | the same |
| FAILED | FAILED | FAILED | FAILED, reason "refused" | Failed |

A HELD message is never queued again: polling for 20 s after the restart sends nothing, and the next save stores it
as FAILED, so a second restart does not bring it back as waiting (`test_held`). Only the operator's **Resend** sends
it, which is the existing user action.

## Failure cases (all SIMULATION)

| Case | How it is made | Result | Test |
|---|---|---|---|
| Restart | mount and open again, new RAM model | everything above is equal after load | `test_roundtrip` |
| Migration | Phase 18A records without a conversation id, a time quality, an order naming a missing reply | loads; destination "not recorded"; missing reply skipped; unordered reply placed after the ordered ones | `test_migration_and_partial` |
| Partial | quick order lists id 42, which has no record | skipped; selection of 42 cleared | `test_migration_and_partial` |
| Corrupt | one bit flipped in a message record's payload | that record skipped and counted; the other messages load; no damaged text is shown | `test_corrupt` |
| Unavailable | no store (`m17la_init(NULL)`) | save and load return `M17S_ERR_IO`; the RAM model works; built-in replies | `test_unavailable` |
| Foreign data | the area holds someone else's bytes | `m17s_mount` refuses (`M17S_ERR_FOREIGN`); nothing is written; RAM only | `test_unavailable` |
| Quota full | message quota 900 B | m17m retention drops the oldest non-favorite records; the favorite survives; the newest is kept; a record retention removed is not written again | `test_full` |
| Store full | 3 sectors and repeated rewrites | save returns OK or `FULL`/`QUOTA`; the RAM model is unchanged | `test_full` |
| Interrupted | each save cut at its k-th flash operation, k = 0..59, prefix and scatter tears | every load succeeds; the old messages are there; each record is old or new, never half; the next save completes (34 of 60 saves were cut, all 60 recovered) | `test_interrupted` |

No case transmitted anything (the fake radio counts packets; every case checks the count).

## Phase 18B dependencies

| Needed | From | Why |
|---|---|---|
| An approved storage area on the radio, its driver and `m17s_dev_t` | Session 1, Phase 18B | the adapter runs on `m17s_t`; today only `m17s_sim` exists |
| Mount at start-up before the messenger loads; save on idle when `quick_gen`, `cs.gen` or the store changed | Session 1 + messenger owner | the adapter has no scheduler of its own |
| Wall-clock time for stored messages | radio core (GPS or host time) | the RAM stamps are uptime; the adapter stores `M17M_TIME_UNKNOWN` rather than a false date |
| A field for the route and status code (VD, SMS, voice+data; `code`) | Session 1 (`m17m_msg_t` TLV) | not in m17m; lost across a restart today |
| The tag numbers 0x40–0x43 in group UI | Session 1 | proposal, IR-19B-3 |
| A pager for history larger than the RAM inbox | messenger owner | the adapter mirrors RAM (12 + 8); older records are not shown |

## Limits

- Addresses in the hash space (`#xxxxxx`) are not persisted (m17m callsigns are base-40 text).
- The VD wire id is not stored, so the duplicate window starts empty after a restart.
- `M17M_ST_UNKNOWN` loads as SENT (the receipt wait ended); the view then says the wait is over.

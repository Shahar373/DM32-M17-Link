# Phase 18B.3: application storage contract `m17a@1.x` (1.1 since Phase 25.1)

> **Phase 25.1: this document is the single source of truth for the messenger's persistence contract.** The
> Phase 18B application layer (`research/storage/integration/m17a.{h,c}`) and the Phase 19B messenger storage adapter
> (`tools/messenger-simulator/storage_adapter/m17l_m17m.{h,c}`) both follow it; the adapter checks the shared numbers
> at compile time against `m17a.h`, and `tests/messenger-ui/test_phase19b_store.c` (`test_contract_m17a`) checks that
> each reads the other's store. Both are HOST / SIMULATION only: neither is connected to a radio's flash. Changes in
> 1.1 are listed in [section 8](#8-version-11-phase-251).

**Label: HOST / SIMULATION.**
- Code: `research/storage/integration/m17a.{h,c}`.
- Tests: `tests/storage/c/test_m17a.c` (312 checks) and `msgr_sim` part A.
- Runs only on synthetic flash. Nothing in `firmware/` calls it, and no region of a radio's flash is approved for it
  ([RESERVED_SPACE_AUDIT.md](RESERVED_SPACE_AUDIT.md)).
- This is a **proposal** for Session 2 (Messenger V2) to review (INTEGRATION_REQUESTS IR-18B-4).

## 1. Layers

```
messenger UI / voice recorder (Session 2, Session 3)
        |  m17a@1.0   (this contract: what an application may store and what it gets back after a restart)
m17m@0.1 data model   (Phase 18A, unchanged and still callable)
        |
m17s container M17P v1 (log-structured NOR records; commit/obsolete marks; GC; quotas)
        |  m17s_dev_t: read / prog / erase   (a driver over an approved range; none exists today)
```

## 2. What a 1.0 store holds

| Type | Number | Id | Added by | Content |
|---|---|---|---|---|
| META | 0x01 | 1 | m17m | message id floor (the highest id ever deleted) |
| META | 0x01 | 2 | m17a | voice clip id floor |
| META | 0x01 | 3 | m17a | contract stamp: major, minor (2 bytes) |
| META | 0x01 | 4 | m17a (18B) | conversation id floor |
| MSG | 0x10 | message id | m17m | text as UTF-8 (≤ 255 B), peer, time + quality, state, flags, conversation |
| DRAFT | 0x11 | slot | m17m | UTF-8 draft for a conversation |
| CONV | 0x12 | conversation id | m17m | callsign (upper case), flags, last read id |
| DLV | 0x13 | message id | m17m | delivery details of an outgoing message |
| RAW | 0x14 | message id | m17a | the original bytes of a received text when they differ from the stored UTF-8, with their encoding |
| SET | 0x20 | group | m17m | typed TLV preferences |
| QUICK, ALIAS | 0x30, 0x31 | slot | m17m | quick replies, callsign aliases |
| LOC | 0x40 | id | m17m | positions; consent is RAM only |
| VOICE | 0x50 | clip id | m17m | blob: Codec 2 frames, meta with codec, duration, time, peer, flags, message id |
| IMAGE | 0x60 | record number | m17p_conv_store (18B research) | a whole Phase 19A application image (research path only; registered in Phase 25.1 so the number is never reused; not part of the m17a API) |

Rules:
- **A type number is never reused.** New types get new numbers.
- An unknown type is kept and skipped.
- A store stamped with a **newer major** opens read-only, with `read_only` set in the recovery report.
- A store without a stamp is an `m17m@0.1` store. It opens normally and is stamped with the first change.

## 3. Safety rules (each one is tested)

| Rule | What | How it is enforced | Test |
|---|---|---|---|
| S1 | Location sharing is OFF after every open | consent lives in RAM; no record type holds it | test_m17a, msgr_sim A10 |
| S2 | No transmit authorization or key material is ever stored | settings tags 0x80–0x9F refused on write, ignored on read; there is no key record type | test_m17a, msgr_sim A10 |
| S3 | Nothing resumes after a restart | an outgoing message stored PENDING reads **HELD** after open; voice flags outside `M17A_VF_STORED` are dropped; no record holds a "do later" action; `actions_resumed` is always 0 | test_m17a, msgr_sim A10 (0 transmissions in 100 outbox ticks), part B step 3 |
| S4 | Missing time is explicit | `M17M_TIME_UNKNOWN` with quality `M17M_TQ_UNKNOWN`, never 0 or "now" | test_m17a, msgr_sim A2/A9 |
| S5 | Received text keeps its original bytes | RAW record when the bytes differ from the stored UTF-8 (invalid UTF-8, ISO-8859-8, M17 SMS) | test_m17a, msgr_sim A2/A13 |

**Not part of the contract, deliberately:**
- encryption;
- key storage;
- sending a voice clip;
- any scheduled transmission.

The store never transmits. `m17a_msg_tx` only records an outgoing message the application has already decided to
hand to the radio.

## 4. Identifiers never repeat (18B changes)

A screen, a reply or a later firmware may still remember an id. Reusing it would point that reference at different
data. Phase 18B found three ways an id could repeat, and closed all three. The fixes are in
[RECOVERY_TESTS.md](RECOVERY_TESTS.md) section 3.

| Id | Floor record | Order inside a delete | Limit, then |
|---|---|---|---|
| message | META 1 | the floor is written **before** the newest message is deleted | `M17M_ID_LAST` 0xFFFFFFFE; above it, adds return `FULL` and nothing is written; stored ids above it read HELD |
| voice clip | META 2 | floor first, then the blob | 2^24; `next_voice` saturates |
| conversation | META 4 (new in 18B) | floor first, then the conversation record | `M17A_CONV_ID_LAST` 0x00FFFFFF; then `FULL` |

A forged or corrupted floor of 0xFFFFFFFF makes the store refuse new messages. It never wraps to id 0. This is
tested in test_m17a `test_id_space_exhausted` and in the corruption campaign.

## 5. Interface summary

The full list is in `m17a.h`.

**Open and recovery**
- `m17a_open` reads only. It never writes.
- `m17a_recover` returns: held count, counts per type, `actions_resumed` = 0, `loc_sharing` = false, `read_only`,
  and the stored version. It also removes orphan RAW records left by a power cut.

**Conversations**
- `conv_for_peer` (callsigns case-insensitive), `conv_get`, `conv_set_flags` (favorite, muted).
- `conv_list`: favorites first, then newest activity.
- `conv_msgs` is paged: newest first, below an id.
- `conv_mark_read`.
- `conv_del` removes the messages, originals, delivery records and drafts, then the record.

**Messages**
- `msg_rx` (raw bytes plus encoding), `msg_tx` (PENDING in this session only), `msg_get`, `msg_raw`, `msg_state`,
  `msg_favorite`, `msg_mark_unread`, `msg_del`.

**Drafts**
- One per conversation: `draft_put`, `draft_get`, `draft_del`.

**Preferences**
- `prefs_load` and `prefs_save` cover twelve typed fields, each with a default and a range.
- A stored value out of range reads as the default and is counted. Saving refuses an out-of-range value. Only
  changed groups are written.

**Voice**
- Recording: `voice_begin`, `voice_append`, `voice_commit`, `voice_cancel`.
- Access and management: `voice_get`, `voice_read`, `voice_list` (newest first), `voice_del`, `voice_set_flags`.
- `voice_make_room` deletes the oldest clips that are not favorites, until the new clip fits.
- A clip becomes visible only at `voice_commit`. A cut or cancel before that leaves no clip and frees the space at
  the next GC.

**Quotas**
- `m17a_default_cats(area)`. Usable space is the area minus 2 sectors.
- Split: messages 45 %, voice 35 %, location 5 %, originals 4 %, drafts 3 %. The rest holds settings,
  conversations, quick replies and aliases, plus GC headroom.

## 6. Error codes the application must handle

| Code | Meaning | What the UI should do |
|---|---|---|
| `M17S_ERR_FULL` | the type's quota or the area is full, or the id space is exhausted | offer deletion (oldest first, keep favorites); never delete by itself except voice retention the user enabled |
| `M17S_ERR_RDONLY` | the area holds a newer contract or foreign data | show "storage from a newer firmware: read only" |
| `M17S_ERR_FOREIGN` | the area does not hold M17P (mount) | do not format without the user's explicit confirmation |
| `M17S_ERR_NOENT` | id not found | treat as deleted |
| `M17S_ERR_TOOBIG`, `M17S_ERR_INVAL` | caller error | programming error; log |
| `M17S_ERR_IO` | the driver reported a failure, or read-back did not match | stop writing in this session; report |

## 7. Versioning

| Version | Kind of change | What an older reader does |
|---|---|---|
| 1.x | New record types, new preference tags, new META ids | Skips them and keeps them |
| 2.0 | A change in meaning of an existing type | Opens read-only |

Phase 18B made no change in meaning after the first commit of 1.0, so it stays **1.0**:
- META 4 was added.
- The id rules were tightened (ids can no longer wrap).

## 8. Version 1.1 (Phase 25.1)

Phase 25.1 integrated the 18B store with the 19B messenger adapter and found two conflicts (PR #13/#14 review,
[docs/phase25-1/STORAGE_INTEGRATION.md](../phase25-1/STORAGE_INTEGRATION.md)). Both are resolved by additions only;
no existing record changes meaning, so this is a minor version (an older 1.0 reader drops the new flag bit, as §2
says for anything it does not know).

| Item | 1.0 | 1.1 |
|---|---|---|
| Conversation flag 0x02 | MUTED (m17a); the 19B adapter used 0x02 for DIRECT (conflict) | MUTED only |
| Conversation flag 0x04 | not defined (dropped) | **DIRECT** (`M17A_CF_DIRECT`): the station's messages were addressed to this radio |
| Conversation id 1 | first station | **Everyone** (stored peer `ALL`; `m17a_conv_for_peer("ALL")` returns 1) |
| Conversation id 2 | second station | **unknown sender** (stored peer empty) |
| Conversation ids 3–15 | stations | reserved |
| New station ids | above max and META 4 | from 16 up, above max and META 4; the 19B adapter now honours META 4 too |
| Type 0x60 | not listed | listed (§2) |

Stores written under 1.0 exist only in simulation (no radio has an approved flash area, IR-18A-2), so no migration
is defined. A 1.0 store whose station sits at id 1 or 2 would be read by the 19B adapter as Everyone/unknown: if a
1.0 store ever reaches a radio, a migration step must renumber those conversations first (IR-25.1-S3).

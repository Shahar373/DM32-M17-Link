# Phase 18A.4: persistent data model

**Label: SIMULATION.** Implemented in `research/storage/lib/m17s_model.{h,c}` on top of the `m17s` container and tested
on synthetic flash (`tests/storage/c/test_m17s_model.c`, 564 checks under ASan/UBSan). Not linked into firmware.

## 1. Record types

| Type | Code | Key (id) | Payload | Version | Quota category |
|---|---|---|---|---|---|
| META | 0x01 | 1 | id floor u32 (never reuse an id after deleting the newest message) | 1 | meta |
| MSG | 0x10 | message id (u32, grows, never reused) | see 2 | 1 (0 = legacy, read-only) | messages |
| DRAFT | 0x11 | slot 0..7 | peer, text | 1 | drafts |
| CONV | 0x12 | conversation id | peer, last-read message id, flags | 1 | conversations |
| DLV | 0x13 | message id | 1 byte: the current delivery state. A state change writes 33 flash bytes (36 with padding) instead of rewriting the message; it overrides the state stored in the message and is deleted with it | 1 | messages |
| SET | 0x20 | group (UI 1, LANG 2, AUDIO 3, CODEC 4, GENERAL 5, LOCATION 6) | TLV entries, ≤128 B | 1 | settings |
| QUICK | 0x30 | slot | UTF-8 ≤64 B | 1 | quick replies |
| ALIAS | 0x31 | hash of the normalised callsign | callsign, alias ≤32 B UTF-8 (favourite = alias flag) | 1 | aliases |
| LOC | 0x40 | fix id | lat/lon e7, altitude, fix type, time, time quality | 1 | location (only with consent) |
| VOICE | 0x50 | recording id | blob: Codec 2 frames in chunks; meta = codec, duration, time, peer, linked message | 1 | voice |

Messages cover incoming (state NONE), outgoing (PENDING → SENT → DELIVERED / FAILED / UNKNOWN), drafts (own type) and
pending. Favourites are a message flag (exempt from retention) and an alias flag for stations.

## 2. Message record v1

```
0  u8  flags     OUT, UNREAD, FAVORITE, ACKREQ, CUT, SANITIZED
1  u8  state     NONE, PENDING, SENT, DELIVERED, FAILED, UNKNOWN, HELD
2  u32 time      seconds since 2000-01-01 UTC, 0xFFFFFFFF = unknown
6  u8  time_q    UNKNOWN 0, GPS 1, HOST 2, MANUAL 3
7  u8  peer length (≤ 9), then the callsign (M17 charset, upper case)
.  u8  text length (≤ 255), then UTF-8 text
.  optional TLVs: 1 conversation id, 2 reply-to id, 3 voice recording id (tag, 4, u32)
```

A 48-character ASCII message is 69 payload bytes and 104 flash bytes with the record envelope; 48 Hebrew letters are
96 text bytes, 117 payload, 152 flash bytes ([CAPACITY_MODEL.md](CAPACITY_MODEL.md)).

## 3. Safety rules (enforced in code and tested)

| Rule | How | Test |
|---|---|---|
| Location sharing is OFF after every restart | `loc_sharing` lives only in `m17m_t` (RAM); tag LOCATION/1 is refused on write, ignored on read, dropped on rewrite | scenario `location_sharing_off_after_restart`; model tests |
| No automatic transmit after boot | a message whose state is PENDING from an earlier session reads back as **HELD** (also when the state is in a delivery record); nothing in the model queues or sends; open writes nothing; `m17m_held_count` counts them on demand | model tests; scenario `repeated_boot_writes_nothing` (1000 boots, 0 bytes written) |
| No persisted transmit authorisation | tags 0x80–0x9F of every settings group are "forbidden": refused on write, ignored and counted on read, dropped on rewrite | model tests |
| No cryptographic keys | no type or tag exists for them; forbidden range covers future misuse | review + tests |
| Location history only with consent | consent tag LOCATION/2; withdrawing consent deletes every fix; history is a ring under its quota | model tests |

## 4. Record design

- **Versioning:** each record carries a version byte. Readers decode the versions they know; a newer one is reported
  (`M17S_ERR_NEWER`, counted in `unknown_versions`) and **never rewritten**, so a downgrade does not destroy it.
  `m17m_msg_migrate_all` upgrades v0 records to v1 (scenario: 50 rounds).
- **Stable ids:** message ids come from max(id) + 1 and a META id floor written when the newest message is deleted, so
  an id is never reused (receipts and replies keep pointing at the right message).
- **Unknown time:** stored as 0xFFFFFFFF with quality 0; ordering falls back to the id, which only grows.
- **Optional fields:** TLVs after the fixed part; absent = 0. Settings are TLV per group; unknown tags are preserved.
- **UTF-8 and Hebrew:** text is validated strictly (`m17m_utf8_valid`); input that is not valid is refused, or the
  caller sanitises it (`m17m_utf8_sanitize`: U+FFFD, never splits a character, sets CUT/SANITIZED). Stored data that
  is not valid (old firmware, a cut Hebrew letter in a v0 record) is sanitised on decode, never returned raw. 127
  Hebrew letters (254 bytes) round-trip.
- **Integrity:** header CRC and payload CRC per record; one bad record is dropped alone (2000/2000 isolated in the
  corruption campaign).
- **Deletion:** obsolete unit; space returns at GC. Deleted text stays physically present until its sector is erased:
  this is **not** a secure erase ([KNOWN_ISSUES.md](KNOWN_ISSUES.md)).
- **Quotas and retention:** each category has a quota. When the message quota is reached, `m17m_msg_add` deletes the
  oldest non-favourite message (`retention_deleted`), up to 64 times per add; favourites are never removed
  automatically.
- **Migration:** see versioning. Container format changes use the sector header's format byte.

## 5. Phase 19A interface

See [MESSAGING_INTERFACE.md](MESSAGING_INTERFACE.md).

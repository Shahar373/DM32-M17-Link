# Phase 18A.3: storage architecture

**Labels:** design (this document); implementation tested in SIMULATION and as a cross-compiled BUILD. Nothing here
runs on a radio, and no physical range is chosen. See [FLASH_OWNERSHIP.md](FLASH_OWNERSHIP.md).

## 1. What the store must survive

| Constraint | Source | Consequence |
|---|---|---|
| NOR flash: erase 4 KB sectors to 0xFF, programming only clears bits | RF spi_nor.c, [FLASH_GEOMETRY.md](FLASH_GEOMETRY.md) | No in-place update; every change is a new copy |
| Writes split at 256-byte pages | RF spi_nor.c:138 | A record must not assume one program covers it |
| Power can fail at any byte, also during an erase | battery radio | Each state on flash must be readable, or recognisably torn |
| 100k erase cycles per sector (datasheet class, not measured) | EXTERNAL_FLASH.md 6.2 | Spread erases; avoid rewriting a sector per message |
| Partial-program limit (NOP) per page unknown | not documented | Count programs per page in the simulator; keep a mitigation ready |
| RAM: about 46 KB free in the lean profile, of which 8 KB is the reserve to keep | Phase 16.1 | Index in RAM must be small and bounded |
| Flash: about 258 KB code space free, of which 32 KB is the reserve to keep | Phase 16.1 | Library well under 16 KB |
| A 4 KB erase blocks the SPI bus for tens of milliseconds | datasheets class; HW 10 | Erases must be schedulable (idle-time GC step) |
| The area may be shared, foreign or from a newer firmware | ownership audit | Never erase what is not ours; read-only on newer formats |

## 2. Options compared

| Design | Power-cut safety | Wear | RAM | Code | Updates/deletes | Fit for M17Link |
|---|---|---|---|---|---|---|
| **A/B image** (today's `m17l_store`) | good: write the older copy, header last | poor: every save rewrites the whole image; 2 sectors take all erases | image size | tiny | whole image | settings only; too much wear for a message history |
| **Append-only ring log** (today's `m17l_log`) | good | even (ring) | small | small | only "latest image" semantics; no per-record delete | settings snapshots |
| **Circular message buffer** (fixed slots) | fair: slot commit word | even | slot table | small | overwrite oldest; deletes leave holes | one category only; wastes space on short messages; no voice |
| **Journal + in-place sectors** (like RadioFoundry's OJNL) | good | each update rewrites a 4 KB sector twice (journal + target) | 4 KB sector buffer | medium | yes | the 4 KB buffer and 2 erases per change are too costly per message |
| **Full filesystem** (LittleFS / SPIFFS class) | good (LittleFS) | good | 2–4 KB caches + per-file state | 15–25 KB | files | over the flash reserve with model code; a second allocator; licence and review cost; files are the wrong unit for 80-byte messages |
| **Log-structured key/record store** (this phase: `m17s`) | good: commit unit last, obsolete unit marks supersession; mount recovers | even: greedy GC + static levelling | 12 B per sector + work buffer | ~10 KB linked | per record, per category quotas | **recommended** |

Fixed vs variable records: fixed slots make indexing trivial but a 255-byte slot holds a 20-byte "73" with 90%
waste, and Hebrew doubles text size unpredictably. Variable records cost a 32-byte envelope (header + commit +
obsolete units at program unit 4) and a scan at mount. The capacity model shows the envelope is 20–45% of a short
message record ([CAPACITY_MODEL.md](CAPACITY_MODEL.md)); the alternative (fixed 288-byte slots) is worse for every
typical length.

## 3. Recommendation

A log-structured record store with a logical API, separated from physical access:

```
 Messaging UI (Session 2)        audio/voice (Session 3)
          |                              |
   m17m_* data model (m17s_model.c): messages, drafts, conversations, delivery state,
          settings TLV, quick replies, aliases, location history (consent), voice metadata
          |
   m17s_* container (m17s.c): records (type, id, version), blobs, quotas, GC, recovery
          |
   m17s_dev_t { read, prog, erase, sector_size, sector_count, prog_unit, page_size }
          |                                   |
   m17s_sim.c (synthetic NOR, tests)    a future RadioFoundry flash shim (NOT in this phase)
```

The container never sees an absolute flash address: the device callbacks receive offsets inside the area they were
given. Which physical area that is, is an integration decision ([INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md)).

### 3.1 Container format "M17P" v1

- **Sector header** (24 B, programmed right after the erase, padded to the program unit): magic `M17P`, format 1,
  log2 program unit, log2 sector size, erase count, sequence floor, CRC-32.
- **Record**: header 24 B (magic `5A C3`, type, version, id u32, sequence u32, length u16, flags, payload CRC, header
  CRC), payload padded to the program unit, a **commit unit** (programmed to 0x00 after header and payload) and an
  **obsolete unit** (programmed to 0x00 when a newer copy or a deletion replaces it). Record size =
  32 + payload rounded up to 4 (program unit 4).
- A record counts when header CRC, payload CRC and commit unit are good and the obsolete unit is erased.
- **Update** = write new copy, commit it, then mark the old copy obsolete. A cut between leaves two live copies:
  mount keeps the higher sequence number and marks the other obsolete.
- **Delete** = mark obsolete. The sequence floor in sector headers keeps sequence numbers monotonic across GC.
- **Blobs** (voice): chunk records (type 0xFE, id = blob id << 8 | n) then a meta record with `F_BLOB` that commits the
  whole. Mount drops chunks without a committed meta (an interrupted recording vanishes completely, never half).
- **Mount**: read sector headers; walk records, resynchronising past a damaged header to the next record magic;
  deduplicate by (type, id) with partitioned hashing in the caller's work buffer; erase torn/dirty sectors only when
  the area is ours; always restore one erased sector.
- **GC**: greedy victim with the least live data; static wear levelling moves cold data once the erase-count spread
  exceeds `wear_delta` (default 16); copies keep their sequence number and carry `F_COPY`.
- **Space**: limit = (good sectors − 2) × (sector − header). One sector is always erased (GC destination); one more
  is slack so GC always makes progress. Per-type quotas (`M17S_ERR_QUOTA`) keep categories independent: a full
  message history never blocks saving a setting.
- **Foreign or newer data**: an area with non-erased bytes and no valid `M17P` header is `M17S_ERR_FOREIGN` and
  nothing is written until an explicit `m17s_format`; a newer format mounts read-only (`M17S_ERR_NEWER`).
- Magic `M17P` differs from `M17S` (m17l_settings) and `M17G`/`M17R` (m17l_log), so the analyzer can tell them apart.

### 3.2 Why not RadioFoundry's existing stores for messages

The settings ring (`OSET`) is RadioFoundry's own layout; the RFKV area is one journaled sector shared with upstream
keys and every write rewrites the sector. Both are right for a few hundred bytes of M17Link settings, by upstream
agreement (candidate 1 in FLASH_OWNERSHIP), and wrong for a message history.

## 4. What is not decided here

The physical area, its size, the task that runs storage work, and time-sharing with audio. See
[INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md) and [HARDWARE_VALIDATION_PLAN.md](HARDWARE_VALIDATION_PLAN.md).

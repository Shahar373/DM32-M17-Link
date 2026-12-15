# Phase 18A.5: capacity model

**Labels:** CALCULATION from the container layout (`tools/storage-analysis/capacity_model.py`), cross-checked against
SIMULATION fills of the real C code (`m17s_campaign capacity`, `research/storage/results/capacity_measured.json`).
**Every size is HYPOTHETICAL**: no range of the data flash is free today ([FLASH_OWNERSHIP.md](FLASH_OWNERSHIP.md)).
16 MiB physical does not mean 16 MiB usable; today the usable amount is 0.

## 1. Assumptions

- 4 KB sectors, program unit 4. Record = 32 B envelope (24 B header, commit unit, obsolete unit) + payload rounded up to 4.
- Each sector loses its 24 B header. Two sectors are kept for the collector (limit = (sectors − 2) × 4072).
- Message payload = 9 fixed bytes + callsign (6 typical) + text + 6 B conversation TLV.
- Codec 2 1600 = 1600 bit/s = 200 bytes per second of speech. Voice chunks are at most 4040 B (one sector each).
- "Planned" columns reserve the small categories (settings 8 groups, quick replies 16, aliases 32, drafts 8,
  conversations 32; fewer below 64 KiB), keep 10% of the limit as headroom so the collector does not thrash, and give
  voice 25% of the rest from 128 KiB up (0 below).
- RAM: about 300 B + 12 B per sector for the index (`m17s_t`).

## 2. Record sizes

| Case | Text bytes | Payload | Flash bytes | Envelope share |
|---|---:|---:|---:|---:|
| 16 ASCII characters ('73, see you') | 16 | 37 | 72 | 78% |
| 48 ASCII characters | 48 | 69 | 104 | 54% |
| 48 Hebrew letters (2 bytes each in UTF-8) | 96 | 117 | 152 | 37% |
| 80 bytes: the Phase 16 limit (M17L_VD_TEXT_MAX) | 80 | 101 | 136 | 41% |
| 160 bytes: MSG_LONG | 160 | 181 | 216 | 26% |
| 255 bytes: the model's maximum (M17M_TEXT_MAX) | 255 | 276 | 308 | 17% |

Hebrew: each letter is 2 bytes in UTF-8, so 48 Hebrew letters store like 96 ASCII characters (152 vs 104 flash bytes:
about 1.5× the space, not 2×, because the envelope is fixed). A 255-byte limit is 127 Hebrew letters.

## 3. Messages if the whole allocation holds messages (no quotas)

| Allocation | Sectors | Limit (B) | 16 B | 48 B | 48 Hebrew letters | 80 B | 160 B | 255 B | text efficiency (48 B) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 16 KiB | 4 | 8144 | 113 | 78 | 53 | 59 | 37 | 26 | 23% |
| 32 KiB | 8 | 24432 | 339 | 234 | 160 | 179 | 113 | 79 | 34% |
| 64 KiB | 16 | 57008 | 791 | 548 | 375 | 419 | 263 | 185 | 40% |
| 128 KiB | 32 | 122160 | 1696 | 1174 | 803 | 898 | 558 | 396 | 43% |
| 256 KiB | 64 | 252464 | 3506 | 2427 | 1638 | 1827 | 1134 | 819 | 44% |
| 512 KiB | 128 | 513072 | 7112 | 4933 | 3302 | 3683 | 2286 | 1651 | 45% |
| 1 MiB | 256 | 1034288 | 14280 | 9945 | 6630 | 7395 | 4590 | 3315 | 46% |
| 2 MiB | 512 | 2076720 | 28616 | 19929 | 13286 | 14819 | 9198 | 6643 | 46% |
| 4 MiB | 1024 | 4161584 | 57288 | 39897 | 26598 | 29667 | 18414 | 13299 | 46% |

"Max" count = the 16-byte column; "typical" = 48 bytes; the 255-byte column is the fewest.

## 4. Codec 2 1600 voice recordings if the whole allocation holds voice

| Allocation | 5 s | 10 s | 15 s | 30 s | 60 s |
|---|---:|---:|---:|---:|---:|
| 16 KiB | 7 | 3 | 2 | 1 | 0 |
| 32 KiB | 21 | 7 | 7 | 3 | 2 |
| 64 KiB | 45 | 15 | 15 | 7 | 4 |
| 128 KiB | 93 | 31 | 31 | 15 | 10 |
| 256 KiB | 189 | 63 | 63 | 31 | 20 |
| 512 KiB | 381 | 127 | 127 | 63 | 42 |
| 1 MiB | 765 | 255 | 255 | 127 | 85 |
| 2 MiB | 1533 | 511 | 511 | 255 | 170 |
| 4 MiB | 3069 | 1023 | 1023 | 511 | 341 |

From 32 KiB up, 10 s and 15 s give the same count: a 2000 B recording and a 3000 B recording both take one sector with its meta record
(the log does not split a record across sectors, and a second recording's chunk does not fit beside the first).

## 5. Planned split (what a user would actually get)

| Allocation | Sector headers | Collector reserve | Small categories | Headroom | Messages (48 B) | Messages (48 Hebrew) | Voice share | 10 s recordings | 60 s recordings | Index RAM |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 16 KiB | 96 | 8144 | 2500 | 814 | 46 | 31 | 0% | 0 | 0 | 348 B |
| 32 KiB | 192 | 8144 | 2500 | 2443 | 187 | 128 | 0% | 0 | 0 | 396 B |
| 64 KiB | 384 | 8144 | 6692 | 5700 | 429 | 293 | 0% | 0 | 0 | 492 B |
| 128 KiB | 768 | 8144 | 6692 | 12216 | 744 | 509 | 25% | 7 | 2 | 684 B |
| 256 KiB | 1536 | 8144 | 6692 | 25246 | 1590 | 1088 | 25% | 14 | 4 | 1068 B |
| 512 KiB | 3072 | 8144 | 6692 | 51307 | 3281 | 2236 | 25% | 29 | 9 | 1836 B |
| 1 MiB | 6144 | 8144 | 6692 | 103428 | 6664 | 4472 | 25% | 58 | 19 | 3372 B |
| 2 MiB | 12288 | 8144 | 6692 | 207672 | 13430 | 8970 | 25% | 115 | 38 | 6444 B |
| 4 MiB | 24576 | 8144 | 6692 | 416158 | 26910 | 17940 | 25% | 230 | 76 | 12588 B |

## 6. Cross-check against the C code (SIMULATION)

90 cases (9 sizes × 5 message lengths and 5 voice lengths). 83 match exactly. The rest are 30-second voice
recordings, where the model is one recording short (for example 7 vs 8 at 64 KiB): when the store is full the
collector repacks the short last chunks and meta records, which a plain append model does not do. The model is a
lower bound; a test (`tests/storage/test_capacity_model.py`) fails if it is ever above the fill or more than one below.

## 7. Reading the numbers

- **16 KiB** (4 sectors) is the smallest the store mounts: half of it is collector reserve and headers. About 46
  typical messages after settings and quick replies. No voice.
- **64 KiB**: about 430 typical messages with all small categories; 15 ten-second recordings if voice took everything.
- **256 KiB**: about 1,590 messages plus 14 ten-second (or 4 one-minute) recordings with a 25% voice share.
- **1 MiB and up**: messages stop being the limit; voice is. The index RAM grows 12 B per sector: at 2 MiB it is
  6.4 KB and at 4 MiB 12.6 KB, which breaks the 8 KiB RAM reserve. For large areas use larger logical sectors (e.g.
  16 KB: four erases per logical sector) or a sector-table cache. Mount time grows with the area too
  ([STRESS_TESTS.md](STRESS_TESTS.md)).
- Physical endurance: with even wear, 64 KiB took 148 erases per sector for 100,000 operations; at a 100k-cycle
  rating that is about 67 million such operations. This is arithmetic on a SIMULATION, not an endurance result.

# Phase 18B.1: datasheets of the accepted data-flash parts

**Label: DOCUMENT REVIEW.** Facts read from datasheet PDFs (web research, December 2026). Nothing was measured, and
no radio or chip was touched. Which part a given radio carries is **not known** from documents. RadioFoundry's
`boards/dm32/board.toml` `[hil] flash_jedec` accepts C8 40 18, 85 20 18, EF 40 18 and 68 40 18. One M17-Link radio
reported 85 20 18 (Puya) in an earlier phase. That is an operator note and has not been re-checked.

## Sources

| Key | Document | Where it came from | Confidence |
|---|---|---|---|
| W-JV | Winbond W25Q128JV Rev M (2024-12-24), checked against Rev F (2018-03-27) | DigiKey copy; Rev F from winbond.com | HIGH |
| W-FV | Winbond W25Q128FV Rev M (2016-05-13) | winbond.com | HIGH |
| GD-E | GigaDevice GD25Q128E Rev 1.4 (2024-04) | LCSC/szlcsc copy (the gigadevice.com download failed) | MEDIUM |
| GD-C | GigaDevice GD25Q128C Rev 2.5 (2017-07-26) | pine64.org mirror | MEDIUM |
| PY | Puya PY25Q128HA Rev 2.0 (2024-05-07) | szlcsc copy | MEDIUM |
| BY-ES | Boya BY25Q128ES Rev 1.5 (2022-12) | LCSC copy | MEDIUM |
| BY-AS | Boya BY25Q128AS Rev 0.0 (2017-08) | LCSC copy | MEDIUM |

- **HIGH:** read in a manufacturer-hosted PDF.
- **MEDIUM:** read in the full datasheet text, but from a distributor or mirror copy.

URLs are in [OWNERSHIP_CONFIDENCE.md](OWNERSHIP_CONFIDENCE.md) section 3.

## 1. Erase geometry and times (typ / max, -40 to 85 °C)

| Part | 4 KB (20h) | 32 KB (52h) | 64 KB (D8h) | Chip |
|---|---|---|---|---|
| W-JV | 45 / 400 ms | 120 / 1600 ms | 150 / 2000 ms | 40 / 200 s |
| W-FV | 45 (100 for IG) / 400 ms | 120 / 1600 ms | 150 / 2000 ms | 40 / 200 s |
| GD-E | 45 / 300 ms | 150 / 1200 ms | 250 / 1600 ms | 50 / 100 s |
| GD-C | 50 / 400 ms | 200 / 1000 ms | 300 / 1200 ms | 60 / 120 s |
| PY | 50 / 240 ms | 160 / 800 ms | 300 / 1200 ms | 50 / 120 s |
| BY-ES | 35 / 300 ms | 120 / 1600 ms | 250 / 2000 ms | 70 / 150 s |
| BY-AS | 50 / 300 ms | 150 / 1600 ms | 250 / 2000 ms | 60 / 120 s |

**Resolved:**
- All parts erase in 4 KB sectors.
- The store's 4 KB sector is the smallest erase unit on every part.
- The **worst-case sector erase is 400 ms** (Winbond and GD-C). GD-E reaches 500 ms in its 105/125 °C tables.
- RadioFoundry's driver waits up to 600 ms, which covers every part.

**Caveat:** the BY-ES feature page lists times that contradict its own AC table. The AC table is used here.

## 2. Page program

| Part | Page | tPP typ / max | First byte / each extra byte |
|---|---|---|---|
| W-JV | 256 B | 0.4 / 3 ms | not listed |
| W-FV | 256 B | 0.7 / 3 ms | 30 / 50 µs; 2.5 / 12 µs |
| GD-E | 256 B | 0.5 / 2.4 ms (0.5 / 4 ms at 105/125 °C) | 40 / 70 µs; 2.5 / 12 µs |
| GD-C | 256 B | 0.6 / 2.4 ms | 30 / 50 µs; 2.5 / 12 µs |
| PY | 256 B | 0.5 / 2.4 ms | not listed |
| BY-ES | 256 B | 0.6 / 2.4 ms | 55 / 60 µs; 3.5 / 9 µs |
| BY-AS | 256 B | 0.6 / 2.4 ms | 30 / 50 µs; 2.5 / 12 µs |

**Resolved:**
- On every part, a program that runs past the end of a page **wraps to the start of the same page**.
- If more than 256 bytes are sent, only the last 256 are kept.
- RadioFoundry's driver splits writes at 256-byte pages (`spi_nor.c:138-141`). The store also splits at
  `page_size`, so neither layer depends on the wrap.

**Partial programs:** every datasheet says a program of fewer than 256 bytes leaves the other bytes of the page
unaffected. The record store depends on this for its separate header, commit-unit and obsolete-unit programs.

## 3. Partial-program count (NOP)

**None of the seven datasheets gives a number** for how many times a page may be programmed between erases.

- None says that a byte may be programmed again (1 → 0 on further bits) after its first program.
- Searched for: "NOP", "partial", "more than once", "reprogram".

**Puya (PY25Q128HA, section 10.30) is the only one with related wording:**
- "For the very best performance, programming should be done in full pages of 256 bytes aligned on 256-byte
  boundaries with each Page being programmed only once."
- "Please refer to the PY25Q serial flash application note for multiple byte program operation within one page."
- That application note was **not found**.

**What this means for M17P:**
- The store never programs a byte it knows it has programmed. The commit unit and obsolete unit are separate bytes
  that start erased.
  - Measured: 0 bytes programmed twice in every run without power cuts.
  - After a cut, a program can stop before it changes any bit. Its bytes still read erased, so the store writes
    there again: 292 bytes in 15 programs over 43,050 cuts (ENDURANCE 3).
- The store does program one page many times: up to 29 programs in Phase 18A, and up to 29 in this phase's endurance
  runs ([ENDURANCE.md](ENDURANCE.md)).
- "Many programs of one page, each byte once" is **undocumented** for all four vendors. Puya's wording is a
  recommendation, not a limit. It is the closest thing to a warning, and it concerns the part most likely fitted.

**Status:**
- **OPEN, confidence LOW.** It needs the Puya application note, or a bench test (HARDWARE_VALIDATION_PLAN H-18B-2).
- The single-program record mode (KNOWN_ISSUES K18B-1) is the fallback design. Its capacity cost is quantified in
  [PERFORMANCE.md](PERFORMANCE.md).

## 4. Endurance and retention

| Part | Endurance | Retention |
|---|---|---|
| W-JV | min 100k program/erase cycles per sector | > 20 years |
| W-FV | > 100k | > 20 years |
| GD-E | min 100k | 20 years (typ) |
| GD-C | min 100k (feature list only; the table was deleted in the revision history) | 20 years (typ) |
| PY | 100k | 20 years |
| BY-ES | **typical** 100k | 20 years (typ) |
| BY-AS | min 100k | 20 years at 125 °C |

**Resolved:** the 100k planning figure of Phase 18A holds for every part. Caveat: BY-ES states it only as a
*typical* value, so for that part 100k is not guaranteed.

The store's endurance results ([ENDURANCE.md](ENDURANCE.md)) are reported in erase cycles per sector against this
figure.

## 5. Power interruption

| Part | Write-inhibit VCC (VWI) | Write delay after power-up (tPUW) | VCC min to CS low (tVSL) |
|---|---|---|---|
| W-JV / W-FV | 1.0–2.0 V | 5 ms min | 20 µs |
| GD-E | 1.5–2.5 V | not given | 1.8 ms |
| GD-C | 1.5–2.5 V | not in the table | 5 ms |
| PY | 1.5–2.5 V | not given | 2.5 ms |
| BY-ES | 1.9–2.3 V | program and erase blocked during tVSL | 1 ms |
| BY-AS | not in the table | not given | 300 µs |

**What the datasheets say:**
- Winbond: "Unexpected power off during the Erase/Program suspend state ... the data within the page, sector or
  block that was being suspended may become corrupted."
- Every part says the same about a software reset (and, on Puya, Boya and W-FV, the RESET# pin) during a program or
  erase.
- Puya has an `EP_FAIL` status bit, set when a program or erase failed or "was interrupted by reset".

**What none of them says:** none describes the cell contents after **power loss in the middle of a program or
erase that was not suspended.**

**Consequences:**
- The store's torn-write models (PREFIX and SCATTER bits, scattered erase) are **assumptions, not datasheet
  behaviour**.
- The worst case a datasheet leaves open is "the sector being programmed or erased is undefined". The store's
  recovery already treats that sector as untrusted: header and payload CRCs, the commit unit, and erasing dirty
  sectors.
- Two cases are still untested against a real chip:
  - an interrupted erase that leaves bits that read as 1 but are weakly erased;
  - bytes that read differently on successive reads.

  The store has one read-back check (`verify_writes`: every program is read back and compared). It does **not**
  read twice at mount, so a byte that reads differently on two reads is caught only if the record CRC fails.
  Whether that is enough needs a bench test (H-18B-3).

**Suspend:** erase suspend is on every part. Program suspend is on all except BY-ES. **The store uses neither.**
An erase keeps the bus for up to 400 ms, so scheduling stays the answer (IR-18A-8).

## 6. Other differences that matter

| Topic | Finding | Effect on the store |
|---|---|---|
| Security registers | 3 × 256 B (Winbond, BY-AS), 3 × 512 B (GD-C), 3 × 1024 B (GD-E, PY, BY-ES); on Boya, register 0 holds SFDP | None: the store never uses them. Do not plan storage there |
| QE default | 0 on most; fixed 1 on W25Q128JV-IQ/JQ | None (single-SPI driver) |
| JEDEC ID | W25Q128JV-IM/JM reports EF **70** 18, which is not in `flash_jedec` | Such a radio would need the list changed upstream; not a store issue |
| Protection bits | Winbond/GD: CMP, SEC, TB, BP2–0 (Winbond also WPS); Puya: BP4–0 | The driver's job. The store assumes no area it uses is block-protected |
| Typical times | sector erase 35–100 ms; page program 0.4–0.7 ms | Simulator estimates (45 ms, 0.7 ms) are within the range |

## 7. Not confirmed

- **1.8 V variants:** BY25Q128AL and GD25LQ128E were not examined. The DM-32UV runs its flash at 3.3 V (RF
  `hardware-dm32.md`), so these variants are not expected in a radio.
- **No manufacturer-hosted copy** of the GigaDevice, Puya or Boya datasheets was obtained.
- **The Puya application note** on multiple programs within one page.
- **Missing figures:** tPUW for GD-E, PY and BY-AS; byte-program times for W-JV and PY.
- **Which part a given radio carries.** This needs that radio's JEDEC ID, which is shown by RadioFoundry's
  diagnostics. Reading it is the owner's choice, and **no write is needed to read it**.

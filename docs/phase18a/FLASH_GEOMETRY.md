# Phase 18A: DM-32UV data flash geometry

**Label: STATIC ANALYSIS** of the pinned RadioFoundry sources and documents. Nothing was measured on a chip.

| Property | Value | Source | Confidence |
|---|---|---|---|
| Size | 16 MiB (24-bit address), capacity code 0x18 | RF `platform/hrc7000/flash_spi0.c`; `drivers/flash/spi_nor/spi_nor.h` (SPI_NOR_MAX_SIZE) | HIGH |
| Accepted parts | GD25Q128 (C8 40 18), Puya PY25Q128HA (85 20 18), Winbond W25Q128 (EF 40 18), Boya (68 40 18) | RF `boards/dm32/board.toml` `[hil] flash_jedec` | HIGH |
| Erase unit used | 4 KB sector, command 0x20; 32/64 KB block erase never used | RF `spi_nor.c`; `core/storage/storage.h` STORAGE_SECTOR | HIGH |
| Program | command 0x02, up to 256 B within one page; the driver splits at page boundaries | RF `spi_nor.c:138-141` | HIGH |
| Program granularity | any byte; bits only go 1 → 0 | NOR behaviour, driver | HIGH |
| Write floor | writes and erases below 0x700000 are refused | RF `flash_spi0.c:98-118`, `boards/dm32/board.c:266` | HIGH |
| Program time | ≤ 3 ms per page (driver waits up to 10 ms) | RF `docs/spec/hardware-dm32.md` 10 | MEDIUM |
| Erase time | up to about 400 ms per 4 KB worst case (driver waits 600 ms) | same | MEDIUM |
| Endurance | 100k erase cycles per sector: a datasheet-class planning figure | `docs/memory/EXTERNAL_FLASH.md` 6.2 | MEDIUM (not measured) |
| Partial programs per page (NOP) | **not documented** | none | LOW |
| Security registers | three 256-byte registers (0x48); no DM-32 data known there | HW 10 | MEDIUM |

## Contradiction found

`hardware-dm32.md` section 16 item 11 says the driver accepts only JEDEC part 0x4018, so Puya radios fail flash init.
The pinned driver accepts any part whose capacity code it knows (`flash_spi0.c:71-79`). The trap table is stale; the
M17-Link radio reported 85 20 18 (Puya) in an earlier phase (operator note, not re-checked).

## What the store assumes

The simulator models: 4 KB sectors, 256-byte pages, program unit 4 (alignment kept by the store), AND programming,
torn programs and erases. Estimated device times in the results use 21 MHz SPI reads, 0.7 ms per page program and
45 ms per 4 KB erase (typical datasheet class, **not** the worst case above). With the worst case, a garbage
collection that erases one sector costs up to 400 ms more. See [HARDWARE_VALIDATION_PLAN.md](HARDWARE_VALIDATION_PLAN.md).

## The NOP question

The store programs a record's header and payload, then its commit unit, and later possibly its obsolete unit: up to
three programs per record, several records per 256-byte page. The 100k-operation runs saw up to **29 programs of one
page** between erases. GD25Q128-class parts allow unlimited partial programs in practice, but this is not documented
for the four fitted parts. If a part limits NOP, a "single-program record" mode (a record padded to a page; obsolete
state kept as a separate small record) removes the risk at a capacity cost. Open question in
[INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md).

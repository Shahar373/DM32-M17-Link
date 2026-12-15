# Phase 18A: hardware validation plan (NOT executed)

Nothing in this plan was done. Every step needs the owner's explicit approval at the time, and the steps that touch
a radio are only allowed after a physical area has been approved upstream (IR-18A-2). This phase's results are
SIMULATION, SYNTHETIC, STATIC ANALYSIS and BUILD only.

## Stage 0: no radio (can start any time)

| Check | How | Pass |
|---|---|---|
| NOP / partial programs per page for GD25Q128, PY25Q128HA, W25Q128, Boya 68 40 18 | datasheets | ≥ 32 programs per page, or "no limit"; otherwise enable a single-program record mode |
| Erase and program times, typical and maximum | datasheets | numbers for the dashboard's device estimate |
| Endurance and data retention | datasheets | ≥ 100k cycles, ≥ 20 years |
| Owner's ID database size | the offline analyzer on an existing backup (record count only) | tells how much of ID area 2 is in use |
| Stock firmware behaviour above 0x6DC000 | two existing stock backups, compared offline | which sectors stock writes |

## Stage 1: a spare SPI NOR chip on a bench board (not the radio)

Run the same campaigns (`m17s_campaign powercut`, `ops`) against a real chip through a host adapter, with real power
cuts from a relay. Compare torn-write behaviour to the simulator's PREFIX and SCATTER models. Measure latency
distributions. No radio involved.

## Stage 2: radio, read-only (owner present, after IR-18A-2)

Firmware build with the store compiled in, mounted **read-only** on the approved area. Check: mount time, that a
blank area is reported blank, that a foreign area is reported FOREIGN and nothing is written. Read-back via the
debug link only.

## Stage 3: radio, writes in the approved area only

Small campaign (hundreds of writes, tens of power-offs by the owner), then a backup compared offline with the analyzer:
only sectors inside the approved area may differ. Any change outside it stops the test.

## Never

Erase or write outside the approved area, touch calibration, codeplug or bootloader, transmit, or use real
credentials.

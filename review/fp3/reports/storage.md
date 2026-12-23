<!-- SPDX-License-Identifier: MIT -->
# Storage and flash safety, install kit

> **Status at the end of the review (fulldx 0ba6560): ST-01, ST-03, ST-06 and the software part of ST-02 are repaired in `m17link-fp3-full`. Older images keep them.** ST-04 and ST-05 are gone in the FP3 kit.
> ST-07 (P3): the first repair of ST-01 refused every write while one sector was worn. Repaired as well. See [RELEASE_READINESS.md](../RELEASE_READINESS.md). What follows describes the older commit.

Reviewed: `7261563` (integration/field-preview-2.1), the overlaid RadioFoundry tree (56417e3e plus overlays, as in
`firmware/_work/pr`), and overlay 2000 at `1333b33` for the memory move. Paths under `core/`, `platform/`, `boards/` are in the
overlaid tree. All results are HOST or SIMULATION on SYNTHETIC data. No radio, port or flashing tool was used.

Run from `review/fp3`: `FP3_WT=<worktrees> python -m pytest --rootdir=. --confcutdir=. tests/storage_safety`.
Result: 12 passed, 8 strict xfail (6 findings), about 55 s.

No P0 and no P1 was found in this area. One P2 (conditional), five P3.

## Findings

### ST-02 (P2, conditional): the sector buffer sits in the modem's SRAM and a change to it is written and reported as good

- Where: `core/storage/storage.c:33` (`buffer`, `RFOUNDRY_COLD_RAM`), `patch_sector` 176-205: read at 192, J1 programmed and
  "verified" at 193, target at 200. Already so in the reviewed base build (`.modem_bss` 0x18004F90, 4 KB); not caused by overlay 2000.
- Why: `same()` compares the flash with the same buffer it was programmed from. The CRC in the journal header covers the patch only,
  not the sector. Bytes changed after line 192 go into the user's codeplug and the write returns true.
- Reproduction: `power sector` flips one bit of the buffer once, when J1 has been erased (fault injection).
- Evidence: `sector buffer: hit 1, write reported 1, another channel's byte 0x43 -> 0x53`.
- Impact: silent damage of up to one codeplug sector, or a preference record that fails its CRC. **It needs something to write this
  RAM; no such writer was found.** The tree's evidence that nothing does (`docs/spec/hardware-dm32.md` 17.1) was measured with the 047
  codec. These radios run the NRF 049 codec, for which no measurement was found.
- Fix: repeat the 0x18003E38..0x18007EF0 pattern test with the 049 codec before FP3 puts more state there. In software: take a CRC of
  the merged sector right after 192 and check J1 and the target against it.

### ST-01 (P3, upstream): a sector left half done by a failed erase is lost at the next journaled write

- Where: `core/storage/storage.c:510` (`storage_sector_write` erases and reprograms J1 without looking for a pending entry in J0);
  197 (`patch_sector` replays a "staged" J1 with no check of J1's content).
- Reproduction: one erase of the channel sector fails during a channel write while the radio stays on; then the preference record
  is saved (3 s after a change).
- Evidence: `power stale1` (the failed erase damaged the sector, no power cut): a restart alone repairs it, but after the preference
  write the channels are lost, 1 of 1. `power stale` (the sector was intact, power cut inside the second write): lost in 586 of 600
  cut points; the replay copies the other sector's J1 over the channels.
- Impact: channels in one 4 KB sector lost. Needs a flash operation that fails with the power on, so it is rare; the codeplug
  backup restores it.
- Fix: before touching J1, finish the pending entry (`replay()`) and refuse the write if that fails; store J1's CRC with the staged mark.

### ST-03 (P3): Factory reset keeps the Gateway, reporting settings and role

- Where: `core/ui/ui_svc_storage.c:1547-1570` (`factory_reset_job`: settings and native area only); the question in
  `core/ui/ui_menus.c:9655` says "Reset all settings to factory defaults? Channels stay."
- Reproduction: `power reset` runs the job's storage calls, then a restart.
- Evidence: `factory reset: kept preferences still there (gateway and role)`.
- Impact: a radio handed on keeps the old Gateway address and role. Sharing is still Off, so nothing is sent by it.
- Fix: remove key 0x8D17 (and 0x7D17) in the job, or say in the question that they stay.

### ST-04 (P3): the kit accepts a merged image whose codec slot header was changed, or with bytes after the slot

- Where: `tools/fp2/kit/fp2_kit.py:239-247` (`merged_layout`), `tools/preflight/m17link_preflight.py:346-356` (`check_merged`: code and
  tables only). The manifest's `expected_merged_bytes` is not used by the kit. The firmware does not catch it either:
  `platform/hrc7000/codec_slot.h` `codec_slot_check` covers code, tables and relocations with its CRC, not the entry points.
- Reproduction: move the `decode` entry point by 2, or append 512 bytes, then `7A_CHECK_CONNECTED` for radio B.
- Evidence: `RESULT: CONNECTED GO` and the write command is printed; `codec_slot_check` returns true for the moved entry point.
- Impact: only for a file damaged after the merge in those 128 bytes (or edited). The voice codec would start at a wrong address. The
  bootloader is not touched, and the read-back compares with the same damaged file, so it passes too. A normal merge is correct.
- Fix: in `merged_ok`, merge again from the stock file into the work folder and compare the bytes; or use `parse_slot` with the
  profile's entry points, and compare the length with `expected_merged_bytes`.

### ST-05 (P3): the printed install command names fixed tool paths, not the ones that were checked

- Where: `tools/fp2/kit/fp2_kit.py:615-620` against 382-389.
- Reproduction: give `--trunking-kit` and `--install-upstream` other folders and run `connected`.
- Evidence: the checks pass on the given folders; the command says `C:\dm32\DM32-Trunking\tools\dm32-stubtool.py --upstream C:\dm32\RadioFoundry`.
- Impact: an unchecked copy of the write tool may be run. With the documented default folders there is no difference.
- Fix: print the absolute, quoted paths that were checked.

### ST-06 (P3): `make_readiness_kit.sh` packs any image under the current commit's name

- Where: `firmware/scripts/make_readiness_kit.sh`: "skip ... not built" goes on, `REVISIONS.txt` writes `HEAD` without looking at the image.
- Reproduction: a build folder with an image that says `0123abcd ... another/repo`, one profile missing.
- Evidence: exit 0 and a kit whose REVISIONS.txt says commit 7261563.
- Impact: only this older kit. The FP2.1 lab kit (`tools/fp2/make_lab_kit.py`) checks the build identity and is what should be used.
- Fix: compare the version string in each image with HEAD; fail on a missing profile that was asked for.

## slot_buf, region_slot, scan_blk (overlay 2000)

Line numbers are of the tree with overlay 2000.

| Buffer | Source of a flash write? | What catches a change |
|---|---|---|
| `settings.c:143 slot_buf` | **No.** `put_record` builds the record in its own `static r[SLOT_SIZE]` (348, main RAM), takes the CRC at 360 and writes `r` at 378. `slot_buf` is only the read-back (`back`, 377) and the scan buffer (151, 322) | The read-back at 379 checks magic, length, commit, CRC and sequence. A changed read-back makes a retry in the next slot: the saved set stays right (run: hit 3, next start reads the new value) |
| `storage.c:309 region_slot` | **Yes, once:** `mark()` builds the ownership record in it (319-323), CRC at 324, `wr(a, r, 16)` at 326. Only when the ring has no valid record of ours (start-up, or a claim). No user data | **Not read back.** The CRC rejects a bad mark at the next start (run: 1 bad slot, 0 valid; the next start is ready and settings save) |
| `codeplug.c:834 scan_blk` | **No.** Filled by `flash_read` at 889 and 1614, only read otherwise | nothing: a changed byte would show as a wrong name in a list until the next scan |

One window remains at start-up: `settings_init` checks a record in `slot_buf`, then copies it to `live` (206, 231). A change
between the two would be kept by the next save with a good CRC. Code reading only; it lasts microseconds and the modem is not running
yet. So overlay 2000 adds no unverified path for user data. The buffer that does have one is `storage.c:33` (ST-02), which was there before.

## Checked and sound

- **Settings saves**: cut at every programmed byte and erase for a plain save and three saves that erase, plus samples at 100 ring
  positions; the cut unit left undone, partly done, or done. 6,000 to 11,000 cuts: always the whole old or whole new set, and the
  next save works. Sequence numbers across 2^32: right.
- **Kept preferences** (key 0x8D17): 2,319 cuts, half with a second cut in the recovery: old or new record, other keys, channels and
  zones intact. A damaged record gives defaults and never falls back to the FP2 key 0x7D17.
- **FP2.1 to FP2 and back**: modelled by the same store without the key: settings, channel, key writes and a blank settings area from a
  CPS leave 0x8D17 in place.
- **Channel deletion** with a tag in the settings area: 2,571 cuts: whole or gone, others intact. In 1,837 the tag stays behind; a new
  plain channel of the same number and name is still plain.
- **Zone deletion**: 6,888 cuts: the saved zone index still names the zone in use.
- **Random sequences** of seven operations with cuts, also in the recovery: 4,500 rounds over three seeds, 3,069 of them cut: no failure.
- In all of these: no operation outside 0x700000-0x70FFFF, 0x711000-0x71AFFF, 0x720000-0xFFFFFF; no change under 0x700000 (the
  calibration page 0x0B3000 is there); no program over unerased bits.
- **Guards**: the driver refuses writes and erases under 0x700000 (`platform/hrc7000/flash_spi0.c:100,111`, floor in `boards/dm32/board.c:275`).
  The CPS protocol was tried at every sector of the chip and past its end: 2,320 refused, only the two codeplug images accepted.
  A damaged settings area sent by a PC does not replace a good one.
- No code that writes the program flash (bootloader, application, codec slot) was found in the firmware; the runtime stub entry is off
  in the profile; no path from KISS to flash other than the preference record. Code reading.
- **Transmission after a restart**: 300,000 records with a good CRC, many with never-kept tags, and a bit flip of each: sharing is
  always Off, values valid, the flipped ones refused. 180 of them ran a simulated hour with a fix and a free channel: nothing sent. The same
  configuration confirmed by hand sends 59, so the harness sees transmissions. The arm and the host's permission have no stored form (code reading).
- **Install kit**: a changed application, gap, codec code or a short file is refused and no command is printed. The tree's own
  `test_fp21_lab_kit.py` (14 tests) passes here: wrong radio, copied backup, backup not on the recorded stock firmware, unknown flash
  content, changed way back, other tools. Folder names with a space and Hebrew work. The kit opens no port.
- `git diff 144fffb 7261563 -- firmware core` is empty: the kit's approved commit and the reviewed one have the same firmware sources.

## Notes

- The tree's `sim_flash_cut_after(0)` turns the cut off, so the first step of the existing "every cut" tests tests no cut. This suite covers it.
- The debug link's CPKV command (`core/debuglink/debuglink_cpkv.c:54-84`) lets a host on the cable write or remove any settings key,
  0x8D17 too, without asking on the radio. The CPS protocol can do as much, and no key turns transmission on.
- A preference changed in the last 3 s before power off is lost (documented in FEATURE_MATRIX).

## Not checked

- Anything on hardware: real erase and program interruption, supply drop, flash wear, time-outs of the flash chip.
- The 049 codec's use of the modem's SRAM (ST-02).
- The maker's firmware on a radio after RadioFoundry: what it writes at 0x700000 and up, and so "stock and back" for the kept preferences.
- DM32-Trunking (`dm32-stubtool.py`, `Restore-Dm32Stock.ps1`) and the maker's file: not available; stand-ins were used.
- `cps_fast` was read, not run. The `.bat` launchers were read, not run (no Windows).
- Two tasks writing at once: the harness is single-threaded and its locks are empty.

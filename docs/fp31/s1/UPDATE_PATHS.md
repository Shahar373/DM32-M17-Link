<!-- SPDX-License-Identifier: MIT -->
# The four paths

## First installation (over the maker's firmware)
Not done by this updater. Use the FP3 kit ([fp3-kit](../../fp3-kit/README.md)). Its verified backup is then imported
once (`register --label A|B --kit-folder …`), which records flash chip IDs, calibration, bootloader sector CRCs, the
codec slot's hashes and the stock image. A radio that holds the maker's firmware is refused (`initial_install_required`).

## Routine update
Windows window or web page (web: radio B only).
1. Add a local package (`manifest.json` + `app.bin`); `build REF` makes one from an exact commit.
2. Approve: type the last 8 digits of the SHA-256, for one radio.
3. Start: type them again. The port is leased, the operator powers the radio on.
4. In **one power-on**: chip IDs and calibration identify the radio; bootloader CRCs must match; the current version is
   recognised by sector CRCs; codec slot checked; current application saved; changed sectors written; the whole 1 MiB
   read back and compared.
5. The operator restarts the radio and says whether it started. On Windows and the Pi, `GET_INFO` is then compared.

Only the application area (`0xC000`–`0xE7FFF`) is written. Bootloader, codec slot and data flash are not.
An older stored version is installed the same way. Cancel works until writing begins.

## Recovery
For a job that ended `failed` or `unknown` after writing. A routine update is refused until then. Writes a chosen
approved version, or the application saved before the failed job; identity, bootloader and codec are checked first.
"Back to the maker's firmware" (from this radio's own backup) is offered on Windows only.

## Configuration backup and restore
Backup: the whole data flash is read to the owner's computer. Optional, long, never part of a routine update.
**Restore: does not exist.** An artifact with another data format is refused for this reason. Channels can be saved
and written back only with the CPS, which is a separate tool and not a copy of the data flash.

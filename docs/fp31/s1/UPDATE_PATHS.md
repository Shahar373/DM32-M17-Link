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
3. Start: a separate screen shows the radio, the installed and the new version and the digest; the button names the
   radio. Nothing is typed again; the server still checks `device_id` and the digits. The port is leased (a managed
   gateway must report contracts 2). The operator confirms that the radio is **off**; only then is the port opened, and
   only then are they asked to switch the radio on (S8-41; this holds for identify and the data backup too).
4. In **one power-on**: chip IDs and calibration identify the radio; bootloader CRCs must match; the current version is
   recognised by sector CRCs; codec slot checked; current application saved; the lease is confirmed again; changed
   sectors written; the whole 1 MiB read back and compared.
5. The operator restarts the radio and says whether it started; then `GET_INFO` is asked on the held port. DONE needs
   that answer, with the radio's callsign. A "yes" alone, silence or a timeout is `boot_unconfirmed`.
6. The gateway gets the cable back only after DONE (or when nothing was written), and counts as restored only when it
   reports the radio connected with TX not armed.

Only the application area (`0xC000`–`0xE7FFF`) is written. Bootloader, codec slot and data flash are not.
An older stored version is installed the same way. Cancel works until writing begins.

## Check
For an installation that ended `unknown` although the flash was verified. Reads only: restart prompt, TX_DISARM,
GET_INFO. No further update starts until it, or a recovery, has settled the radio.

## Recovery
Writes a chosen approved version, the last version that worked on this radio, or what was there before the last write;
identity, bootloader and codec are checked first. It too ends with GET_INFO. "Back to the maker's firmware" (from this
radio's own backup) is offered on Windows only, and takes the operator's word for the start: stock has no host
interface.

## Configuration backup and restore
Backup: the whole data flash is read to the owner's computer. Optional, long, never part of a routine update.
**Restore: does not exist.** An artifact with another data format is refused for this reason. Channels can be saved
and written back only with the CPS, which is a separate tool and not a copy of the data flash.

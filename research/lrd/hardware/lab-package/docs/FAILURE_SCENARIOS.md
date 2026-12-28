<!-- SPDX-License-Identifier: MIT -->
# What can go wrong, and what then

**Tried** means on the flasher's own simulated radio (`tests/test_kit.py`). Nothing in this table has happened on a radio.

| Situation | What the kit does | Way on | Tried |
|---|---|---|---|
| A file of the package is changed, missing or added | every command refuses, before any port | unpack again | yes |
| Another image under the right name, all hashes rewritten to fit | refused: the laboratory's marks, the board name, the first word | | yes |
| Laboratory image offered as recovery, or a superseded FP3.1 candidate | refused | | yes |
| Gates open, approval for another image or radio | `install` refuses, before any port | the owner decides, a new package | yes |
| Port held by the gateway, Studio or the updater | refused by FP3.1's lease; nothing opened | release it there | yes |
| Radio A's kit, radio B on the cable | `WRONG_RADIO` by chips | | yes |
| Another radio with the same chips | `WRONG_RADIO` by calibration page | | yes |
| Radio changed after the backup (settings, firmware, codec) | `BACKUP_OUTDATED`, nothing written | new backups | yes |
| Bootloader differs | refused, installing **and** recovering | stop and ask | yes |
| Boot ROM does not answer | nothing written | cable, port, power | yes |
| Cable or power lost before writing | nothing written | again | yes |
| Cable or power lost while writing, at sector 1, 2, 40 or 75; the sector left erased or half written | "not known"; only `recover` is open | recover | yes, 16 cases |
| Recovery itself cut short, twice | the same | recover again | yes |
| A sector reads back wrong once, or never takes | written again; or stopped, "not known" | recover; if it never takes, the flash is worn: stop | yes |
| Whole application and codec area is garbage | | recover from the backup | yes |
| The kit or the computer dies while writing | the journal was written first: state "unknown" | recover | yes, with a process that was really ended |
| Up to three of the four backup copies lost or damaged | the one that is left is taken; without any, refused | `--copy DIR` names another | yes |
| Binding (`radio.json`) or the whole work folder lost after installing | refused with the way on | `--copy DIR`, with `--no-install-record` if the journal is gone too | yes |
| New backups made, but not bound or rehearsed | `install` refuses | bind with a new copy folder, rehearse | yes |
| Disk full at any line of the journal | before writing: nothing written; after: "not known" | recover | yes |
| Work folder's journal lost | `recover` must be told so (`--no-install-record`); the radio is still checked in full | | yes |
| Data memory other than the calibration page changed while the laboratory image ran | reported, never written; recovery goes on | CPS for channels | yes |
| **Calibration page changed** | recovery stops: another radio looks the same | the owner makes sure which radio it is, then `--calibration-changed`: only if chips, bootloader, codec and all other data memory are as in the backup. The page itself has no way back | yes |
| Ctrl+C while writing, or just before the result is on the disk | not taken | | yes |
| Laboratory image does not start, or shows no red strip | | recover: the boot ROM runs before any application | recovery yes, the start **no** |
| The image keys the transmitter | battery out | recover | **no**: see RX_ONLY_AUDIT |
| Boot ROM unreachable by any cable | | the maker's update mode, with the maker's file; not part of this kit | **no** |
| Bootloader or calibration damaged | never written by this kit | none by cable | **no** |

Not simulated: how real flash looks after a cut erase, USB adapters that come back under another number, a power cut of the computer with its real disk, Windows itself (the launcher ran in PowerShell 7 on Linux only), electrical behavior of the line that is also PTT.

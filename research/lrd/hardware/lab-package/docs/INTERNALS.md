<!-- SPDX-License-Identifier: MIT -->
# How the kit works

## Rules it keeps

1. **No choice of image.** There is no option that names a file. The one image is checked by hash, by the marks that only the laboratory image carries, by board name and by size.
2. **One radio.** `bind` ties the work folder to radio A or B by both flash chips, the place and contents of the calibration page, the bootloader, the codec and the hash of the installed firmware.
3. **Identify and write in one power-on.** The radio computes a CRC of each of its 256 + 4096 sectors. Installation needs all of them equal to the backup; recovery needs chips, calibration and bootloader. Another radio on the cable would need a power cycle, which ends the session.
4. **Only the application area.** Writing goes through the pinned tool's `write_image`, from 0xC000. Data memory and bootloader have no writing path here. The laboratory image takes 75 sectors; what lies behind them stays, so recovery has 75 to put back.
5. **Afterwards the same comparison:** all of program memory as planned, all of data memory as before.
6. **The journal comes first.** "Begin" is on the disk before the first erase. Whatever dies later, the next start knows.
7. **Nothing on launch.** Every port is opened by one command, after a typed phrase, once. For a write the phrase holds the radio's letter and the first eight digits of the image's hash; for a backup the letter; to talk to the running laboratory image it is `OPEN`.
8. **Gates are data in the package.** Open: independent review, cable lines, FP3.1's ST-02, the owner's approval. They guard against haste and mistakes, not against somebody who edits the kit.
9. **`LRD_NO_HARDWARE=1`** keeps every real port shut. The tests run with it.

Recovery is not gated by approvals. It asks only for proof that this is the radio of the backup, and stops for good when there is none: other chips, another bootloader, no whole backup left, or a calibration page **and** something else changed. Without an installation on record it refuses, unless told that the records were lost.

10. **The last line goes by the records.** A command that wrote nothing on a half-written radio says so, and ends with 3, not with "nothing was written".

Exit codes: 0 done, 1 refused and the radio as it was before the command, 2 wrong command line, 3 the radio's state is not known: recover, 4 written and compared, not right.

## Where a recovery goes

| Target | State | Content |
|---|---|---|
| `own` (default) | ready | 0xC000 to the end from this radio's own backup: the FP3 that is in it today, with its codec |
| `fp31` | `PENDING_FREEZE` | the frozen image, 0xFF up to 0xE8000, then the radio's own codec |

**`fp31` stays closed.** S7 (2026-12-28): FP3.1 is put on a radio by its updater alone, and no hash will be named. The way is built and tested on simulated radios in case that changes: S7 names commit, profile, hash and size; they go into `manifests/RECOVERY_MANIFEST.json` with `"status": "FROZEN"`; the package is built with `--fp31-image`. The builder refuses unless the commit contains `27d6167d` (S8-74) and the image has the hash. Hashes of candidates 1 to 3 are refused by name.

## Kept apart from FP3.1's production

Its own folder on a research branch, its own names, no entry in the profile lists, the updater, CI or a release. The updater does not know the image and would refuse it. The builder does not write a package into the repository.

## Pieces of others

| | License |
|---|---|
| RadioFoundry flasher at `a8941a69`, 27 files, the pin of FP3.1's updater | MIT |
| pyserial 3.5 | BSD-3-Clause |
| `m17link` port lease of FP3.1 | MIT |

`simradio.py` follows `updater/m17link_updater/sim.py`, `LRD.ps1` follows the FP3 kit's launcher.

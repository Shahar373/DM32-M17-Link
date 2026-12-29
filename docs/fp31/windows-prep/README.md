<!-- SPDX-License-Identifier: MIT -->
# The Windows preparation package of candidate 4

S7, 2026-12-29. One ZIP for the owner: `M17Link-FP31-C4-Windows-Prep.zip`. Start page: `START_HERE_HE.html` (Hebrew). For Windows 10 and 11, 64 bit. **It writes nothing to a radio, opens no serial port and holds no firmware.**

| In it | |
|---|---|
| `1_STUDIO_DEMO.bat` | the frozen Studio, demonstration mode |
| `2_…`, `2b_UPDATER_DEMO…` | the frozen updater's window on a simulated radio; no serial library is packed |
| `3_CHECK_PACKAGE.bat` | every file against `MANIFEST.json` and `SHA256SUMS.txt` |
| `4_CHECK_THIS_COMPUTER.bat` | Windows, space, sleep, the CH340 driver's presence. Opens no port |
| `5_FIND_RECOVERY_FILE.bat` | looks for the FP3 image by its digest. Reads only |
| `6_CHECK_OLD_BACKUP.bat` | is an FP3 kit backup complete and unchanged |
| `installer/` | Studio's setup program, unsigned |
| `guides/` | two copies of the recovery file, going back, equipment, radio A |

**Not in it:** firmware images (public repository; the hashes are in the manifest), the command-line and SDR package `M17Link-0.2.0-windows-x64` (needs Python, and holds programs that use COM ports and Telegram), and the [draft bench programs](../bench-drafts/README.md).

`build_package.py` refuses a Studio other than the pinned one of run 52393888367, and any file with the size of a firmware image. `workflow.yml` is the CI job; it runs on `validation/composite-c4-windows-prep` only. The release and its digest: [RESULT.md](RESULT.md).

## The recovery image

**The program in both radios, by the installation's records:** source `5ea1b0df090e7ae4c049b717ee045ec7cbd926d8`, profile `m17link-fp3-full`, 764,152 bytes, SHA-256

`b880de69ad9a9b1eb62cf09afdf853687028c8a23c3b2dd1771023605e0962be`

- **Rebuilt on 2026-12-29:** two fresh trees, both the whole recorded digest. Session 8 built the same bytes on its own; so did the CI run 51682509151 earlier. BUILD.
- **Not known:** whether the owner's PC still has the file, and whether radio A really holds it. The first is answered by `5_FIND_RECOVERY_FILE.bat`, the second only by reading the radio.
- The rebuilt image is not published. If the owner's file is not found, it can be handed over privately, on the owner's decision.
- A `MERGED-RADIO-A` or `-B` file holds the same program and that radio's codec and data. It is private, and only for that radio.

## A fault of the candidate found here

**S8-82 (first S7-C4-1), P3, S1's code.** On Windows the firmware updater (`python -m m17link_updater`) stops at its start with `ValueError: Paths don't have the same drive` when it lies on another drive than its data folder (`%LOCALAPPDATA%`). `os.path.commonpath` in `service.py`, `Controller.__init__`; `build.py` has the same call. It opens no port and writes nothing. Way round: keep it on `C:`. The package's demonstration is not affected any more. Studio does not use this code. To be corrected after candidate 4.

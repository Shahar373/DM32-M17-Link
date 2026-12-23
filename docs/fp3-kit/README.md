<!-- SPDX-License-Identifier: MIT -->
# FP3 RC1 installation and acceptance kit

**There is no FP3 RC1 firmware yet, of either kind.** The kit supports two: `rx-only` (transmitter locked) and `bidirectional`. The tooling is ready and tested on made-up radios (SIMULATION), with made-up images in CI and once with private builds of the work in progress ([HANDOFF.md](HANDOFF.md)). The backup kit was run by the owner on radio B: read, backed up and identified (HARDWARE, read only; [HANDOFF.md](HANDOFF.md)). Nothing was written to a radio.

| File | For |
|---|---|
| [BACKUP_RADIO_B_HE.md](BACKUP_RADIO_B_HE.md) | operator, **usable now**: read, back up and identify radio B, with a kit that holds no firmware (Hebrew) |
| [INSTALL_HE.md](INSTALL_HE.md) | operator: identify, prepare, install, read back (Hebrew) |
| [ROLLBACK_HE.md](ROLLBACK_HE.md) | operator: back to stock or to FP2 (Hebrew) |
| [ACCEPTANCE_WORKBOOK_EXTENDED_HE.xlsx](ACCEPTANCE_WORKBOOK_EXTENDED_HE.xlsx) | operator, in the kit: the 98 tests below, unchanged, and 58 more. Procedures F (FW-01, FW-02) and R (GW-13, FW-09, INT-03, INT-01, ST-02) cover the review's findings and come before anything else that a computer transmits. Procedure U covers HD LIVE over USB. They wait for a final firmware |
| [ACCEPTANCE_WORKBOOK_HE.xlsx](ACCEPTANCE_WORKBOOK_HE.xlsx) | the first workbook, 98 tests, kept as it was: eight separate procedures (general, standard M17, HD LIVE, HD DATA, GPS, messaging, Gateway, RSP1B), each split into offline, receive-only and separately approved transmit rows, for both firmware kinds (Hebrew). Made by `tools/fp3-kit/make_workbook.py` |
| [PACKAGING.md](PACKAGING.md) | maintainer: from the final commit to the kit |
| [HANDOFF.md](HANDOFF.md) | what is done, what is missing and who has it |

## What the kit refuses

| Situation | Answer |
|---|---|
| Fixture or unverified build | every check runs, the verdict stays `NOT INSTALLATION-READY`, no merged image and no install command on a real radio's folder |
| No complete release manifest: Gateway, host interface, integration commit or kit not pinned, or a finding still open | the same |
| Image that is not the firmware kind on the kit: transmit code in an `rx-only` image, or a missing guard or feature in a `bidirectional` one | `APP FAIL` |
| Backup of the other radio, or one folder for both | stop: the calibration pages must differ |
| Two reads that differ, one read copied, a half or blank dump | stop |
| No calibration page, two of them, or one that is damaged | stop |
| Unknown flash chip, stock version or codec | stop. Nothing is guessed |
| Known stock version that FP3 is not approved for (now `DM32.NRFB.01.050`) | identified and backed up, never `GO` |
| Another radio on the cable than the one named | stop, with its name if it is known |
| Radio holds something unknown, or radio A not exactly its FP2 file | stop |
| Any byte of the program flash wrong after the write, or the data flash changed | `READBACK FAIL` |
| Changed kit, tool, backup or FP2 file | stop |

The kit never writes a radio. It can start one tool, RadioFoundry's `stubtool.py` at a pinned hash, together with the files that it loads, with read options only and after a typed confirmation.
The FP2 and FP2.1 kits are not changed (`tests/fp3_kit/test_packer.py` compares their hashes); FP3's runner uses the FP2 one as a library.

## Try it without a radio

```bash
python tools/fp3-kit/make_backup_kit.py --rf-repo firmware/_work/pr --out /tmp/backup.zip
python tools/fp3-kit/simulate.py /tmp/backup.zip /tmp/world-b --rf-repo firmware/_work/pr --radio-b nrfb-050
python tools/fp3-kit/make_fp3_kit.py rx-only --fixture --rf-repo firmware/_work/pr --out /tmp/rx.zip
python tools/fp3-kit/make_fp3_kit.py bidirectional --fixture --rf-repo firmware/_work/pr --out /tmp/trx.zip
python tools/fp3-kit/simulate.py /tmp/rx.zip /tmp/world --second /tmp/trx.zip --rf-repo firmware/_work/pr
python -m pytest -q tests/fp3_kit
```

`firmware/_work/pr` comes from `firmware/scripts/fetch_radiofoundry.sh`; commit `a8941a69` must be in it as well (`git -C firmware/_work/pr fetch origin a8941a69a2bf0f6846bae4a0739b6e55ff9772f4`).

<!-- SPDX-License-Identifier: MIT -->
# Hand-off: FP3 installation and acceptance kit

23 December 2026. Branch `release/fp3-rc1-preparation`, from `integration/field-preview-2.1` @ `7261563`. **No approved firmware, no installation approval. Every candidate is PENDING.** No radio, port or SDR was used.

| | |
|---|---|
| **Usable now** | the radio backup kit: `make_backup_kit.py` and [BACKUP_RADIO_B_HE.md](BACKUP_RADIO_B_HE.md). It reads, backs up and identifies radio B without any FP3 firmware (SIMULATION, with both known kinds of radio B). The FP3 kit accepts its result later |
| Done (HOST, SIMULATION, SYNTHETIC) | identification, two reads, prepare, rehearse, connected preflight, install, read-back, return to stock, to FP2 and between the two FP3 kinds, for `rx-only` and `bidirectional`; packer; common release manifest; workbooks; Hebrew instructions |
| Tried once, privately (BUILD, SIMULATION) | `m17link-fp3-full` at `722ce9c` and `m17link-fp3-hd-lab` at `36e44c3`, each built twice with one result and taken through the simulated procedure. The images were not kept. This was before the release manifest; later commits were not tried |
| Not done | anything with a real radio or the real DM32-Trunking front end (private; the simulation uses a stand-in, the owner's own `rehearse` uses the real one) |
| Files | only `tools/fp3-kit/`, `docs/fp3-kit/`, `tests/fp3_kit/`, `.github/workflows/fp3-kit-ci.yml` |
| Contracts changed | none. `tools/fp2`, `tools/fp21` and their documents, and the workbook with 98 tests, are unchanged and compared by hash |

## What the kit waits for

| # | Missing | Who |
|---|---|---|
| 1 | `integration/field-preview-3`, with both firmware kinds. It does not exist yet | integration |
| 2 | FW-01 and FW-02 closed, with a commit and evidence | firmware session |
| 3 | HD LIVE over USB. The gateway session's proposal A (`3ecf12e`) waits for the firmware session's answer. Needed: a contract revision, then its switch and functions in `fp3_profiles.json` | firmware session |
| 4 | A final Gateway commit with GW-01, HD-02 and CT-02 closed. **At `3ecf12e` it carries another `hddata/m17link_hd` than the full firmware at `97c6836`**: `release_pins.py --compatible` says NOT COMPATIBLE | gateway session |
| 5 | Final regression results, then the owner's approval of each kind | firmware session, owner |
| 6 | `clean_build.sh` runs the shared preflight, which rightly stops at a locked image. An `RF_LOCK` mode in `tools/preflight`, or another build script | HD laboratory |
| 7 | IMBE licence decision; permission and emission decision for HD transmission; the rule for HD receipts | owner |
| 8 | What radio B is. If it is `DM32.NRFB.01.050`, the firmware must first be reviewed for its RF section B | owner, then HD laboratory |
| 9 | A signal generator for the cabled HD reception tests | owner |

The findings are from `review/fp3-release-readiness` @ `4c25fee`. The workbook follows revision 2 of the host contract; a new revision needs a look at its rows, above all procedure U.
The firmware session's own plan (`docs/fp3/TWO_RADIO_PLAN.md` there) has separate approvals T-A to T-E; the workbook has two, stage 3 and HD. Where they differ, the stricter one holds.

Next step when 1 to 4 exist: [PACKAGING.md](PACKAGING.md), "Steps".

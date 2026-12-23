<!-- SPDX-License-Identifier: MIT -->
# Hand-off: FP3 installation and acceptance kit

23 December 2026. Branch `release/fp3-rc1-preparation`, from `integration/field-preview-2.1` @ `7261563`. **No approved firmware, no installation approval. Every candidate is PENDING.** No radio, port or SDR was used.

| | |
|---|---|
| **Usable now** | the radio backup kit: `make_backup_kit.py` and [BACKUP_RADIO_B_HE.md](BACKUP_RADIO_B_HE.md). It reads, backs up and identifies radio B without any FP3 firmware (SIMULATION, with both known kinds of radio B). The FP3 kit accepts its result later |
| Done (HOST, SIMULATION, SYNTHETIC) | identification, two reads, prepare, rehearse, connected preflight, install, read-back, return to stock, to FP2 and between the two FP3 kinds, for `rx-only` and `bidirectional`; packer; common release manifest; workbooks; Hebrew instructions |
| Tried privately (BUILD, SIMULATION) | both kinds at `f87f9d1`: `m17link-fp3-full` (762,608 B) and `m17link-fp3-hd-lab` (737,288 B), each built twice with one result, packed as UNVERIFIED past the record and the pins, and taken through the simulated procedure: bidirectional on A and B, rx-only to bidirectional and back on B. The images were deleted and their hashes are not recorded |
| Not done | anything with a real radio or the real DM32-Trunking front end (private; the simulation uses a stand-in, the owner's own `rehearse` uses the real one) |
| Files | only `tools/fp3-kit/`, `docs/fp3-kit/`, `tests/fp3_kit/`, `.github/workflows/fp3-kit-ci.yml` |
| Contracts changed | none. `tools/fp2`, `tools/fp21` and their documents, and the workbook with 98 tests, are unchanged and compared by hash |

## What the kit waits for

| # | Missing | Who |
|---|---|---|
| 1 | `integration/field-preview-3`, with both firmware kinds. It does not exist yet | integration |
| 2 | FW-01 and FW-02 confirmed closed. The firmware session says so for `f5e7ef3`; the review has not confirmed it, so `release_manifest.json` keeps them open. **A gap stays by design:** a program that never sends GET_INFO still inherits the permission for up to 30 s | firmware session, review |
| 3 | HD LIVE over USB is in contract revision 3 and in the bidirectional image (`f87f9d1`), SIMULATION only. The DM32's data line is also its PTT line, and both directions at once were never tried on one: procedure U begins on a dummy load for that reason | firmware session, then the operator |
| 4 | A final Gateway commit with the firmware's interface library. The gateway session says that GW-01, HD-02 and CT-02 are repaired in `fcaf8ac` (not confirmed here). **At `1847905` its `hddata/m17link_hd` is the one of `97c6836`, not of `f87f9d1`**: `release_pins.py --compatible` says NOT COMPATIBLE | gateway session |
| 5 | Final regression results, then the owner's approval of each kind | firmware session, owner |
| 6 | The new shared preflight and `tools/fp3/clean_build.sh` (`f87f9d1`) on the integration branch: `build_candidate.sh` needs them | integration |
| 7 | IMBE licence decision; permission and emission decision for HD transmission; the rule for HD receipts | owner |
| 8 | What radio B is. If it is `DM32.NRFB.01.050`, the firmware must first be reviewed for its RF section B | owner, then HD laboratory |
| 9 | A signal generator for the cabled HD reception tests | owner |

The findings are from `review/fp3-release-readiness` @ `4c25fee`. The workbook follows revision 3 of the host contract; a new revision needs a look at its rows, above all procedures F and U.
The firmware session's own plan (`docs/fp3/TWO_RADIO_PLAN.md` there) has separate approvals T-A to T-E; the workbook has two, stage 3 and HD. Where they differ, the stricter one holds.

Next step when 1 to 4 exist: [PACKAGING.md](PACKAGING.md), "Steps".

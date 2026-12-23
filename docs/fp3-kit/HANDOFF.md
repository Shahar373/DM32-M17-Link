<!-- SPDX-License-Identifier: MIT -->
# Hand-off: FP3 installation and acceptance kit

23 December 2026. Branch `release/fp3-rc1-preparation`, from `integration/field-preview-2.1` @ `7261563`. **No firmware, no installation approval.** No radio, port or SDR was used.

| | |
|---|---|
| Done (HOST, SIMULATION, SYNTHETIC) | identification, two reads, prepare, rehearse, connected preflight, install, read-back, return to stock, to FP2 and between the two FP3 kinds, for `rx-only` and `bidirectional`; packer; workbook; Hebrew instructions |
| Tried once, privately (BUILD, SIMULATION) | `m17link-fp3-full` at `722ce9c` (758,156 B) and `m17link-fp3-hd-lab` at `36e44c3` (737,028 B), each built twice with one result, packed as UNVERIFIED with a throw-away record, and taken through the whole simulated procedure on A and B; RX to TRX and back on B. The images were not kept and their hashes are not recorded: work in progress |
| Not done | anything with a real radio or the real DM32-Trunking front end (private; the simulation uses a stand-in, the owner's own `rehearse` uses the real one) |
| Files | only new ones: `tools/fp3-kit/`, `docs/fp3-kit/`, `tests/fp3_kit/`, `.github/workflows/fp3-kit-ci.yml` |
| Contracts changed | none. `tools/fp2`, `tools/fp21` and their documents are unchanged and compared by hash |

## What the kit waits for

| # | Missing | Who |
|---|---|---|
| 1 | Confirmation that `36e44c3` stays the `rx-only` commit (`m17link-fp3-hd-lab`), and its image hash | HD laboratory |
| 2 | Final commit of `m17link-fp3-full`, its regression results and the owner's approval of that commit. The code exists (`722ce9c`, in progress) and its switches and functions are in `fp3_profiles.json`. The firmware session asked for no hash before the approval | bidirectional firmware session, then owner |
| 3 | `integration/fp3-gateway`: seen at `dfb0b87`, in progress. Its final commit for `must_contain`; neither firmware commit contains it yet | gateway session |
| 4 | `clean_build.sh` runs the shared preflight, which rightly stops at a locked image. An `RF_LOCK` mode in `tools/preflight`, or another build script | HD laboratory |
| 5 | IMBE licence decision; permission and emission decision for HD transmission; the rule for HD receipts | owner |
| 6 | What radio B is. The kit can read and identify it now. If it is `DM32.NRFB.01.050`, the firmware must first be reviewed for its RF section B | owner, then HD laboratory |
| 7 | A signal generator for the cabled HD reception tests of `rx-only` | owner |

The workbook follows revision 2 of the host contract (`docs/fp3/HOST_CONTRACT.md` on that branch); a new revision needs a look at its rows. The firmware session's own plan (`docs/fp3/TWO_RADIO_PLAN.md` there) has separate approvals T-A to T-E; the workbook has two, stage 3 and HD. Where they differ, the stricter one holds.

Next step when 1 to 3 exist: [PACKAGING.md](PACKAGING.md), "Steps".

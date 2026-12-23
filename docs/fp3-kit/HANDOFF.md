<!-- SPDX-License-Identifier: MIT -->
# Hand-off: FP3 installation and acceptance kit

23 December 2026. Branch `release/fp3-rc1-preparation`, from `integration/field-preview-2.1` @ `7261563`. **No firmware, no installation approval.** No radio, port or SDR was used.

| | |
|---|---|
| Done (HOST, SIMULATION, SYNTHETIC) | identification, two reads, prepare, rehearse, connected preflight, install, read-back, return to stock, to FP2 and between the two FP3 kinds, for `rx-only` and `bidirectional`; packer; workbook; Hebrew instructions |
| Not done | anything with a real image, a real radio or the real DM32-Trunking front end (private; the simulation uses a stand-in, the owner's own `rehearse` uses the real one) |
| Files | only new ones: `tools/fp3-kit/`, `docs/fp3-kit/`, `tests/fp3_kit/`, `.github/workflows/fp3-kit-ci.yml` |
| Contracts changed | none. `tools/fp2`, `tools/fp21` and their documents are unchanged and compared by hash |

## What the kit waits for

| # | Missing | Who |
|---|---|---|
| 1 | Final `rx-only` commit (`m17link-fp3-hd-lab`), image hash, stack floors | HD laboratory |
| 2 | `integration/fp3-full-duplex-features`: at `bcc06bb` it holds the host contract, revision 1, and no transmit code. Still needed: the final commit of `m17link-fp3-full`, and the switches and functions of HD transmission, receipts, time-out and refusals, to replace `undefined` in `fp3_profiles.json` | bidirectional firmware session |
| 3 | `integration/fp3-gateway`: seen at `dfb0b87`, in progress. Its final commit for `must_contain` | gateway session |
| 4 | `clean_build.sh` runs the shared preflight, which rightly stops at a locked image. An `RF_LOCK` mode in `tools/preflight`, or another build script | HD laboratory |
| 5 | IMBE licence decision; permission and emission decision for HD transmission; the rule for HD receipts | owner |
| 6 | What radio B is. The kit can read and identify it now. If it is `DM32.NRFB.01.050`, the firmware must first be reviewed for its RF section B | owner, then HD laboratory |
| 7 | A signal generator for the cabled HD reception tests of `rx-only` | owner |

The workbook follows revision 1 of the host contract (`docs/fp3/HOST_CONTRACT.md` on that branch); a new revision needs a look at its rows.

Next step when 1 to 3 exist: [PACKAGING.md](PACKAGING.md), "Steps".

<!-- SPDX-License-Identifier: MIT -->
# From the final FP3 commit to the kit

`tools/fp3-kit/candidate.json` names one build of each firmware kind, `rx-only` and `bidirectional`, that may become FP3 RC1. Both are `PENDING`, so the packer refuses to make a candidate kit. Each kind has its own commit, checks and approval.

## Three states of a kit

| State | How | Folder and file names | Can reach `GO` |
|---|---|---|---|
| FIXTURE | `--fixture` | `…-FIXTURE…`; the image starts with `SYNTHETIC` | no |
| UNVERIFIED | state `BUILT` | `…-UNVERIFIED…` | no |
| APPROVED | state `APPROVED` | `M17Link-FP3-RX-Kit`, `M17Link-FP3-TRX-Kit` | yes |

A kit contains the application only: no vendor code, no codec, no flashing tool. It is private. Do not attach it to a release or a CI run (the IMBE review is open).

## candidate.json

| Field | Meaning |
|---|---|
| `state` | `PENDING`, `BUILT` or `APPROVED` |
| `source_branch`, `source_commit` | the integration commit, 40 digits |
| `profile` | exactly the one that `fp3_profiles.json` names for the kind: `m17link-fp3-hd-lab` or `m17link-fp3-full` (host contract, revision 2) |
| `image_sha256`, `image_bytes` | of `rfoundry_dm32.bin` from `build_candidate.sh`. Hashes of older releases are refused |
| `must_contain` | the final commits of FP2.1, the HD laboratory and the gateway; for `bidirectional` also of `integration/fp3-full-duplex-features`. `source_commit` must contain all of them |
| `install_on_stock` | stock versions that FP3 was approved for: `dm32-nrf-049`, later perhaps `dm32-nrfb-050` |
| `verification` | six results, nine for `bidirectional`, each `PASS` with `evidence` (a document or a CI run) |
| `approved_by_operator` | the date of the owner's approval. Only the owner's word fills this in |

`python tools/fp3-kit/make_fp3_kit.py KIND --state` lists what is missing.

## Steps

1. Merge the lines of work. Fill in `source_*`, `profile` and `must_contain`; commit.
2. `tools/fp3-kit/build_candidate.sh KIND OUTPUT_DIR` on the owner's Linux computer or WSL: two fresh trees, equal images, preflight, stack gate. The first run prints the SHA-256 and size and stops. Enter them, set `BUILT`, commit.
3. Run it again with a new folder. It builds again, compares with the record and packs the UNVERIFIED kit.
4. Run `simulate.py` with that kit. Fill in `verification`.
5. Owner approves: set `approved_by_operator` and `APPROVED`, commit, run step 3 once more.

## The intended firmware kind

`tools/fp3-kit/kit/fp3_profiles.json` says what each kind must have, must not have, and what nobody has defined yet. `fp3_preflight.py` runs every check of `m17link_preflight.py` and then proves the kind on the flags and the linker map. The packer, `app`, `ready` and `connected` all use it.

- **No failed check is tolerated.** The shared preflight has one map check for images that can transmit. For `rx-only` that is the wrong question, and it says NO-GO. It is replaced by a stricter one: the board's transmit entry is the 4-byte stub, `RF_LOCK` is on, and none of eleven transmit starts, feeds and drives is linked. These are the laboratory's own build rules.
- An image of the other kind fails, in both directions (`tests/fp3_kit/test_profile.py`).
- The one accepted list, the network services Lean leaves out, is the rule of FP2.1, unchanged.
- **DATA ONLY** (the older transfer over standard M17) is left out of FP2.1 and of `rx-only`, and is part of `bidirectional`. The rule follows the kind; the FP2.1 packer itself is not changed.
- **`by_test`** lists behaviour that no linker map shows, such as silence after a start. The preflight says so openly, and `candidate.json` needs the test results: `transmit_refusals_and_time_limits` and `silent_after_start_and_receipts_off`.
- **`undefined`** lists what no branch has yet. It is empty since `722ce9c`. While it is not empty the packer refuses, even with everything else approved.

If the laboratory adds an `RF_LOCK` mode to `tools/preflight`, use that and drop the replacement here.

## To check against the final commits

- `fp3_profiles.json` against the final map files. The names were proven on real builds of `36e44c3` and `722ce9c`, both ways round. The firmware still changes.
- `firmware/stack_floors.json` has an entry for both profiles. `clean_build.sh` runs the shared preflight, which stops at an `rx-only` image: the laboratory has to settle this in its own tool, or name another build script.
- **`DM32.NRFB.01.050`** has RF section B, another data flash chip and its calibration page at `0xB1000`. Identification and the codec from its own dump work in simulation. Add it to `install_on_stock` only when the firmware was reviewed for that hardware, for each kind separately.

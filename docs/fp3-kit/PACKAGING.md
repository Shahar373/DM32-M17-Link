<!-- SPDX-License-Identifier: MIT -->
# From the final FP3 commit to the kit

`tools/fp3-kit/candidate.json` names the one build that may become FP3 RC1. It is `PENDING`, so the packer refuses to make a candidate kit.

## Three kinds of kit

| Kind | How | Folder and file names | Can reach `GO` |
|---|---|---|---|
| FIXTURE | `--fixture` | `…-FIXTURE…`; the image starts with `SYNTHETIC` | no |
| UNVERIFIED | state `BUILT` | `…-UNVERIFIED…` | no |
| APPROVED | state `APPROVED` | `M17Link-FP3-Kit` | yes |

A kit contains the application only: no vendor code, no codec, no flashing tool. It is private. Do not attach it to a release or a CI run (the IMBE review is open).

## candidate.json

| Field | Meaning |
|---|---|
| `state` | `PENDING`, `BUILT` or `APPROVED` |
| `source_branch`, `source_commit` | the integration commit, 40 digits |
| `profile` | the release profile. Laboratory profiles and those of older releases are refused |
| `image_sha256`, `image_bytes` | of `rfoundry_dm32.bin` from `build_candidate.sh`. Hashes of older releases are refused |
| `must_contain` | the final commits of FP2.1, the HD laboratory and the gateway. `source_commit` must contain all of them |
| `install_on_stock` | stock versions that FP3 was approved for: `dm32-nrf-049`, later perhaps `dm32-nrfb-050` |
| `verification` | six results, each `PASS` with `evidence` (a document or a CI run) |
| `approved_by_operator` | the date of the owner's approval. Only the owner's word fills this in |

`python tools/fp3-kit/make_fp3_kit.py --state` lists what is missing.

## Steps

1. Merge the lines of work. Fill in `source_*`, `profile` and `must_contain`; commit.
2. `tools/fp3-kit/build_candidate.sh OUTPUT_DIR` on the owner's Linux computer or WSL: two fresh trees, equal images, preflight, stack gate. The first run prints the SHA-256 and size and stops. Enter them, set `BUILT`, commit.
3. Run it again with a new folder. It builds again, compares with the record and packs the UNVERIFIED kit.
4. Run `simulate.py` with that kit. Fill in `verification`.
5. Owner approves: set `approved_by_operator` and `APPROVED`, commit, run step 3 once more.

## What the packer will not accept from FP3 as it stands

- **Transmitter lock.** The packer and `tools/preflight` were written for images with a real, guarded transmit entry. The HD laboratory image is receive only and gets NO-GO. The laboratory owns `tools/preflight` and has to add a mode that *proves* the lock; then the packer's feature list here follows. Do not bypass it.
- **Feature list.** `FP3_FEATURES` in `make_fp3_kit.py` names options and symbols as they are on `integration/fp3-hd-lab` `36e44c3`. Check it against the final map file.
- **Stack floors.** `firmware/stack_floors.json` at `source_commit` needs an entry for the release profile.
- **`DM32.NRFB.01.050`.** It has RF section B, another data flash chip and its calibration page at `0xB1000`. Identification and the codec from its own dump work in simulation. Add it to `install_on_stock` only when the firmware was reviewed for that hardware.

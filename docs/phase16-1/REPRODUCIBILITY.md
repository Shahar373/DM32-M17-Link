<!-- SPDX-License-Identifier: MIT -->
# Reproducibility (Phase 16.1F)

**Kind: BUILD.** Five profiles were built from two separate clean clones of commit `97df1ee`, in two different
directories. Each clone fetched its own RadioFoundry tree (main `606f3fe`, PR 1593 `56417e3e`) and its own toolchain
(digest-checked against `firmware/upstream.lock`). Each profile was built twice in each clone (`firmware/lean/build_lean.sh
--twice`, which wipes the build tree between the two builds). That makes four builds per profile.

## 1. Result

**All 20 builds (four per profile, five profiles) were reproducible: every profile gave one image, the same in all four builds.**

| Profile | SHA-256 of `rfoundry_dm32.bin` (commit `97df1ee`) | Flash (B) | RAM (B) | Same twice in A | Same twice in B | A = B image | A = B symbols (`nm -S`) | A = B section sizes | A = B linker map | Warnings A / B |
|---|---|---:|---:|---|---|---|---|---|---|---:|
| m17link-lean | `d505a49d15f45fa0952b0c6be6269e877eabbaeca923cf904a02747f2df78388` | 643304 | 164584 | yes | yes | identical | identical | identical | identical after the checkout path | 0 / 0 |
| m17link-lean-net | `89e3d141c02df9230b623ec48182771f9d73497f6dca1ee755f3682ad585a6fe` | 670864 | 172648 | yes | yes | identical | identical | identical | identical after the checkout path | 0 / 0 |
| m17link-integration | `13c16a3c9e531a2b47e7e1903f0515e12a390a2c22478d3e41cb953a9bae34d3` | 759500 | 184448 | yes | yes | identical | identical | identical | identical after the checkout path | 0 / 0 |
| m17link-daily | `3a77f438355efc160640642dd8c67adabc438d51667cf7e522dc5135a563f665` | 684104 | 183640 | yes | yes | identical | identical | identical | identical after the checkout path | 0 / 0 |
| daily-rx-only-novoice | `ecb43580aef021a8e8e15ace543219a24e16327b1a6349f6c89d3766d2da6a63` | 549220 | 164384 | yes | yes | identical | identical | identical | identical after the checkout path | 0 / 0 |

The ELF files differ only in their debug information. With `objcopy --strip-debug`, the two clones' ELFs are byte
identical. The debug sections hold the absolute source paths of the checkout, and so does the linker map: with the
checkout path replaced by a placeholder, the maps are identical too. The binary image that would be flashed has no
debug information. Static stack figures are derived from the identical code, so they are the same in both clones.

These SHA-256 figures are recorded in `tools/firmware-validation/data/build_records.json`. `fwval.py verify-image`
(`VERIFY_BUILD.bat`) checks an image against them. An image built in clone B matched the record written by clone A.

## 2. What the build identity depends on

| Input | Effect |
|---|---|
| Commit time of `HEAD` (`RFOUNDRY_GIT_TIME`) | Embedded in the image. **A different commit gives a different SHA, even with the same sources.** So a record always names its commit |
| Modified tracked files | `build_lean.sh` warns and records the count. A record with a count above 0 is not a candidate |
| RadioFoundry commit, overlays | Pinned (`firmware/upstream.lock`); overlays are in the repository |
| Toolchain | csky-elf-gcc 14.2.0 from the pinned container layer, digest-checked |
| Checkout directory | Only in debug information and the map, not in the image |
| `BUILD_SOURCE_REPO` | Fixed in `build_profiles.sh` (`Shahar373/DM32-M17-Link`), not taken from the git remote |

## 3. How to reproduce

Linux (Ubuntu 24.04) or WSL 2 with Ubuntu 24.04:

```bash
sudo apt-get install -y build-essential git python3 curl xz-utils
```

```bash
git clone https://github.com/Shahar373/DM32-M17-Link.git && cd DM32-M17-Link && git checkout 97df1ee
```

```bash
sh firmware/scripts/fetch_toolchain.sh && sh firmware/scripts/fetch_radiofoundry.sh
```

```bash
sh firmware/lean/build_lean.sh --twice m17link-lean m17link-lean-net m17link-integration m17link-daily daily-rx-only-novoice
```

Each profile's record is written to `firmware/_work/memory/candidates/<profile>.txt`. It must say `reproducible: yes`
and `modified tracked files: 0`, and its `sha256` must match the table above. In WSL, keep the clone in the Linux file
system (`~/`), not under `/mnt/c`, where builds are much slower.

Do not commit while a build runs: the identity is read from `HEAD` at the start.

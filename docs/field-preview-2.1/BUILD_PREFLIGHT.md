<!-- SPDX-License-Identifier: MIT -->
# FP2.1 firmware: clean build and preflight

Builds and checks files on a Linux computer. Nothing here connects to a radio. Firmware images are not published.

## Once

```bash
firmware/scripts/fetch_radiofoundry.sh
```
```bash
firmware/scripts/fetch_toolchain.sh
```

The RadioFoundry commit is pinned in `firmware/upstream.lock`. Do not change it for a build.

## Build

Commit everything first: the image carries the commit's time, so another commit gives another hash. Do not commit while it runs.

```bash
tools/fp21/clean_build.sh ../fp21-out
```

The folder must not exist. For FP2, or any other profile, add its name:

```bash
tools/fp21/clean_build.sh ../fp2-out m17link-preview-rc2-fp2
```

| Step | Stops when |
|---|---|
| Two fresh trees, each with Lean and the profile | an overlay does not apply, or changes a file that `firmware/rf_tree` owns; a feature in the profile's list is not linked |
| Compare the two images | they differ in one byte |
| Offline preflight, compared with Lean | any finding beyond the network services that Lean-based images leave out on purpose |
| Stack gate | a task is below `firmware/stack_floors.json` |

The last lines give flash, RAM, the commit and the SHA-256. CI builds the same profile with the same script and feature lists
(`build_profiles.sh`); it runs that script twice on one tree, which is how the `m17l_set_encode not linked` fault was found.

## Recorded result

See [RELEASE_NOTES.md](RELEASE_NOTES.md#build). To compare with it, check out that commit first.

The image that is on the operator's radio is FP2 at `4720bd3`. To get that one, build that commit; FP2 built from FP2.1's sources behaves the same but
is not byte-identical ([why](FIRMWARE.md#build-build_verified)).

## Lab kit

The image has no DMR codec. The operator adds it from their own copy of the maker's firmware, and an offline kit checks the result. The kit is built and kept on
the operator's own computer. It holds the image, so it is as private as the image ([why](KNOWN_ISSUES.md)).

On Linux or WSL, in a clean clone of `integration/field-preview-2.1`. The first two commands are needed once:

```bash
firmware/scripts/fetch_radiofoundry.sh && firmware/scripts/fetch_toolchain.sh
```
```bash
tools/fp21/make_kit.sh ~/fp21-kit
```

The script checks out the approved firmware commit `144fffb` beside the kit's own tools, runs `clean_build.sh` there, and packs `M17Link-FP2.1-Lab-Kit.zip`. The
packer refuses any other commit, two builds that differ, a wrong pin, flag or linked feature, a flash or stack result outside its limit, and static RAM above
85 %. Compare with the record of the reference build, [lab_kit_manifest.json](lab_kit_manifest.json): `image.sha256` must be equal. The kit's ZIP is equal too when it
is packed from the same commit with the same Python zlib.

Copy the ZIP to the Windows computer and follow [INSTALL_HE](INSTALL_HE.md); the way back is [ROLLBACK_HE](ROLLBACK_HE.md) and the result sheet
[ACCEPTANCE_HE](ACCEPTANCE_HE.md). To rehearse the whole procedure for both radios without any private file:

```bash
python tests/preview/fp21_kit_world.py KIT.zip NEW_FOLDER --upstream RF_56417e3e --install-upstream RF_a8941a69 --trunking DM32-Trunking
```

The FP2 kit and its rollback image stay as they are. The FP2 kit refuses the FP2.1 image, and the other way round.

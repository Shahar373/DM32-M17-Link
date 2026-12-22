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

## From image to radio: not covered yet

The image has no DMR codec. The operator adds it from their own copy of the maker's firmware and checks the result with an offline kit. That kit
(`tools/fp2/`) accepts FP2 only. **An FP2.1 kit must be made and rehearsed before anyone installs FP2.1.** Do not get around the FP2 kit's check.

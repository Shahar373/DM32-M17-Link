# Combined candidate image: tracked profile and reproducible build recipe

Label: HOST (cross-compiled; nothing flashed, nothing run on a radio). This branch, `integration/rc2-candidate`, is an
**integration branch**: it is not merged into `develop`, it does not merge the boot draft (#42) into `develop`, and no image is
published.

## What the profile is

`m17link-preview-combined` = `m17link-preview-reliable-roles` + `CONFIG_M17LINK_DATAONLY=y`
(`firmware/scripts/build_profiles.sh`; a test pins that definition: `tests/preview/test_preview_profile.py`). With the code of
this branch it contains: the boot splash and start-up melody (#42), reliable messaging, the DATA ONLY receiver, device roles,
GET_DEVICE v1 with the ownership block (#50, #51) and the host message identity block (#53). Its stack floors in
`firmware/stack_floors.json` are the DATA ONLY profile's floors; none was lowered.

## How the branch is built from the pieces

```sh
git checkout -b integration/rc2-candidate origin/develop
git merge origin/feature/device-roles          # #50
git merge origin/feature/gateway-session-v1    # #51
git merge origin/feature/gateway-hostid        # #53
git merge origin/feature/rc2-boot              # #42 (draft, stays open)
# docs/INDEX.md conflicts: keep both sides' links
# then the profile, its floors and the build script of this commit
```

Once #50, #51 and #53 are on `develop`, the first three merges are no-ops and only the boot branch remains.

## Reproducible build

1. A RadioFoundry tree at the pin of `firmware/upstream.lock` and the toolchain
   (`firmware/scripts/fetch_radiofoundry.sh`, `firmware/scripts/fetch_toolchain.sh`), twice, in two separate directories.
2. `tools/fwmatrix/build_combined.sh TREE_A TREE_B` (set `M17LINK_FW_WORK` when the toolchain is not under this checkout's
   `firmware/_work`). It builds the profile in each tree, fails on any compiler warning, runs the stack check and
   `tools/fwmatrix/stack_gate.py` against the floors, prints FLASH/RAM and the SHA-256, and fails unless the two hashes are
   identical.
3. The image hash depends on the commit being built (the build identity uses the commit time of `HEAD`): compare hashes only for
   the same commit, and do not commit while a build runs.

Expected on the commit that carries this recipe: FLASH 714,564 B (79.30 % of 901,120), RAM 178,456 B (84.39 % of 211,456, heap
reservations included), 0 warnings, stack gate ok, identical hashes in two trees.

## Not done

Hardware validation; flashing; publishing. `develop` does not get this profile until the pieces it needs are on it and the owner
asks for it.

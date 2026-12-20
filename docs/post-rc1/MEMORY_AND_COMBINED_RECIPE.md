# RC1 and RC2-candidate memory accounting, the `radio_sm_init` experiment and the combined-image recipe

Round 7, Part 6. Label: HOST (cross-compiled images and static stack analysis). Nothing was flashed or run on a radio.
No threshold, stack floor or resource gate was changed.

## 1. Comparable accounting (RC1 versus the combined RC2 candidate)

Same toolchain, same RadioFoundry pin (`56417e3e`), same measurement script and the same gates for both.

| Item | RC1 `m17link-preview` | Combined candidate `m17link-preview-combined` | Change |
|---|---:|---:|---:|
| Flash image (bytes) | 697,412 | 714,564 | +17,152 (+2.5 %) |
| Flash budget used (of 901,120) | 77.4 % | 79.30 % | +1.9 points |
| data + bss (bytes) | n/a in this table | 174,300 (data 1,036 + bss 173,264) | |
| Heap reservations (bytes) | n/a in this table | 4,156 (RAM figure minus data+bss) | |
| RAM as the build reports it, heap included (of 211,456) | 175,888 | 178,456 (84.39 %) | +2,568 |
| Compiler warnings | 0 | 0 | |
| Stack gate | ok | ok (floors copied from the DATAONLY profile, not lowered) | |
| Two-tree build identity | n/a | identical SHA-256 in two clean trees (the hash depends on the commit built; the value for the integration commit is in section 3) | |

The combined candidate is boot melody and splash (PR #42) + reliable messaging + DATA ONLY + device roles + GET_DEVICE
with the ownership and identity blocks (PRs #50, #51, #53). It is a measurement build: it is not a release and the
image is not published.

The figures are of the integration tree after the Round 7 review fixes (`packet_any`, volatile receipt fields) and the round 8 merges (develop with #50, #51, #53 and the boot draft). Against the first combined measurement flash moved by −36 bytes and RAM by 0 bytes; stack margins did not change.

### Per-task free stack in the combined candidate (bytes; floor in brackets where it is the narrowest)

| radio | start | ui | dmr | dmrrf | input | host | audio | gps | timer | idle | start-up | irq |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 716 (704) | 676 (664) | 640 | 708 | 436 | 396 | 1,228 | 1,620 | 988 | 532 | 120 | 1,544 | 1,496 |

The narrow ones are `radio` and `start`: 12 bytes above their floors.

## 2. The `radio_sm_init` stack-frame experiment

Question: is the 584-byte `radio_sm_init` frame (412 bytes of it the local `settings_t`) what limits the `radio` and
`start` margins? Experiment (private tree, not committed): make that local `static`, since the function runs once, at
boot, from `radio_core_start`. Same combined profile, same gate.

| Result | Before | After |
|---|---:|---:|
| `start` free stack | 676 | 984 (+308) |
| `radio` free stack | 716 | 716 (no change) |
| Flash (bytes) | 714,600 | 714,336 (−264) |
| RAM, heap included (bytes) | 178,456 | 178,864 (+408) |
| Stack gate | ok | ok |

Conclusion: the experiment helps `start` but not `radio`. The deepest `radio` chain now runs
`radio_task > radio_sm_request > scan_start > … > enter_vfo > tune > air_begin > m17_configure_loaded > radio_m17_poll >
m17VoicePoll > … > codeplug_kv_get > … > crash_commit`, which does not pass through `radio_sm_init`. The change costs
408 bytes of RAM and edits the upstream radio state machine for no gain on the narrowest task, so it is **not adopted**.
The next candidates, if the owner wants more `radio` margin, are the `tune`/`air_begin` frames and the crash-capture
tail of the chain; each needs its own measurement. Lowering a stack floor, or a task's stack size, was not tried and
needs separate approval.

## 3. Recipe to rebuild `m17link-preview-combined` outside the scratch worktree

Round 8: the profile, its stack floors, a test that pins its definition and the build script are tracked on the **integration
branch** `integration/rc2-candidate` (develop plus #50, #51, #53 and the boot draft #42 merged; the boot draft is *not* merged
into `develop`): `firmware/scripts/build_profiles.sh`, `firmware/stack_floors.json`, `tests/preview/test_preview_profile.py`,
`tools/fwmatrix/build_combined.sh` and `docs/post-rc1/COMBINED_BUILD_RECIPE.md` on that branch.

```sh
git checkout integration/rc2-candidate
tools/fwmatrix/build_combined.sh TREE_A TREE_B      # two clean RadioFoundry trees at the pin
```

Result at commit `32644db`: FLASH 714,564 B (79.30 %), RAM 178,456 B (84.39 %, heap reservations included), 0 warnings, stack
gate ok with unchanged floors, image SHA-256 `b94e2746a43e44b46fb464806fb0d72079ff2950463d961ab818dd5e212dc332` identical in both
trees. The hash is a property of that commit (the build identity uses the commit time of `HEAD`), not of the profile alone.

## 4. Not verified

Behaviour on a radio (HARDWARE); the image has not been flashed. The RC1 data+bss and heap split was not re-measured
here.

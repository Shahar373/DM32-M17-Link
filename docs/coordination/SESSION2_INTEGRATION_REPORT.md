<!-- SPDX-License-Identifier: MIT -->
# Session 2 + Session 3: combined firmware integration report

Status: BUILD_VERIFIED and HOST_VERIFIED in a temporary integration worktree. Nothing merged into either branch.
Nothing flashed, nothing transmitted.

## 1. What was combined

| Side | Branch | Commit |
|---|---|---|
| Session 2 | `claude/gracious-curie-y7kgt7` | `19f4c10` (plus the overlay 0102 move, section 3) |
| Session 3 | `claude/radio-ui-hebrew` | `4b0c048` |
| Common base | `codex/c1a-timing` | `8d7c583` |
| RadioFoundry tree | PR 1593 | `56417e3e` |

Method: a detached git worktree of Session 2's head, `git merge --no-ff origin/claude/radio-ui-hebrew` (local only,
never pushed), a separate RadioFoundry worktree (`tools/worktree.sh add`, `RFOUNDRY_THIRD_PARTY` from the pinned
checkout) and `M17LINK_FW_WORK` pointing at it, so the primary `firmware/_work/pr` was not touched.

## 2. Repository-level merge

Clean: no file is changed on both sides except `firmware/scripts/build_profiles.sh`, and those hunks do not overlap.
Shared source `firmware/rf_tree/core/m17link/m17link_ui.c` is changed only by Session 3; `m17link_rf.c` only by
Session 2. No duplicate declarations; the combined tree compiles with zero new warnings.

## 3. Overlays

Order: 0001-0008 (shared), 0100-0102 (Session 2), 0200-0203 (Session 3).

| Finding | Kind | Resolution |
|---|---|---|
| 0200 did not apply after 0102: both added their `CONFIG_` switch at the same place, the end of the M17Link block in `config/features.mk` and `core/config.h` | adjacency conflict, no semantic overlap | **Session 2 moved its own block** (0102 now inserts after `CONFIG_M17LINK_C2_1600`). With that, 0200, 0201, 0202, 0203 apply unchanged. Session 3's overlays were not edited |
| `tests/host/Makefile` touched by 0100 and by 0200-0203 | different lines | applies |
| `core/ui/*` (0200-0203) vs `core/m17/*`, `core/app/task_cpu.*`, `core/debuglink/*`, `core/mbe/*`, `core/radio/radio_m17.*` (0100-0102) | disjoint files | applies |

The moved 0102 produces the same code (same functions in `.ramfunc`; only the position of the switch in two
configuration files changed). Rule for both sessions from now on: add a `CONFIG_` switch next to the feature it belongs
to, not at the shared end of the block.

## 4. Profiles

Session 3's `build_profiles.sh` defines `m17link-c1a` as `m17link-daily` + `CONFIG_TASK_CPU`, and adds Hebrew and menus
(`UI3`) to daily. So in the combined tree, **C1a and the FFT-in-RAM A/B also carry the Hebrew UI**. That changes
what the A/B measures only through the UI task (priority 1, below audio), but it changes the image. The hardware
package therefore stays on Session 2's commit `fef59f1` (no UI changes), as the cycle 2 instructions require. After a
real merge, decide whether `m17link-c1a` keeps `UI3` or pins `M17LINK_UI=`.

## 5. Sizes

| Profile | Session 2 alone | Session 3 alone | Combined | Combined − S3 |
|---|---|---|---|---|
| m17link-daily flash | 660,784 | 671,088 | **672,296 (74.61 %)** | +1,208 |
| m17link-daily RAM | 181,640 | 182,256 | **182,280 (86.20 %)** | +24 |
| m17link-experimental flash | 660,788 | 671,976 | 673,184 (74.71 %) | +1,208 |
| m17link-experimental RAM | 181,640 | 182,264 | 182,288 (86.21 %) | +24 |
| m17link-c1a flash | 664,244 | 673,084 | 675,756 (74.99 %) | +2,672 |
| m17link-c1a RAM | 182,136 | 182,456 | 182,776 (86.44 %) | +320 |
| m17link-c1a-ramfft flash | 664,240 | n/a | 675,752 | |
| m17link-c1a-ramfft RAM | 86.68 % | n/a | 183,936 (86.99 %) | |
| daily-rx-only flash | 585,476 | 584,352 | 585,476 (64.97 %) | +1,124 |
| daily-rx-only RAM | 172,808 | 172,784 | 172,808 (81.72 %) | +24 |

Costs are additive to the byte: combined daily RAM = base 181,616 + Session 2 24 + Session 3 640. Remaining RAM in
combined daily: 211,456 − 182,280 = **29,176 bytes** (13.8 %), of which the heap and stacks are already reserved; free
static room is what the linker leaves, not more. RX-only images do not carry Session 3's UI (`UI3` is not in that
profile).

Session 3's new RAM in daily (map diff): `w` 434 B (Hebrew visual-order work area), `vis` 160 B, `was_local` 32 B,
small state bytes. No heap use.

## 6. Static stack margins (bytes free, `make stack-check`)

| Task | S2 daily | S3 daily | Combined daily | Combined experimental | Combined c1a | Combined ramfft | Combined rx-only |
|---|---|---|---|---|---|---|---|
| audio (6,144) | 1,620 | 1,620 | 1,620 | 1,620 | 1,620 | 1,620 | 1,620 |
| ui (2,064) | 428 | **400** | **400** | 400 | 400 | 400 | 428 |
| radio (3,104) | 680 | 680 | 680 | 680 | 680 | 680 | 680 |
| host (3,008) | 968 | 968 | 968 | 968 | 968 | 968 | 1,016 |
| idle (576) | 120 | 120 | 120 | 120 | 120 | 120 | 120 |

Every task fits in every combined profile. The Hebrew text path costs the UI task 28 bytes of depth. Heap
reservation (`ucHeap`) is 33,152 B in every profile; the largest static objects are unchanged (frame buffer 34,100,
codec 7,896, vocoder 7,168, apps 5,496, KISS port 5,176).

## 7. Tests on the combined tree

| Suite | Result |
|---|---|
| repo `ctest` (includes Session 3's `test_m17h_text`) | 8/8 pass |
| repo `pytest tests` (includes `test_bidi`, `test_m17h_diff`) | 198 passed, 43 skipped |
| RadioFoundry host suite with all 15 overlays (`make -C tests/host run`) | pass, 0 warnings |
| firmware builds, five profiles | pass; only the known `m17l_rf_glue.c:306` warning (fixed on Session 2's branch in cycle 2) |

## 8. Combined image hashes (integration only, not for hardware)

Built from the local merge commit, so they are not reproducible from a pushed commit; listed only to show the build
completed: daily `73fd3864…`, experimental `d6766b7c…`, c1a `dee24181…`, c1a-ramfft `7f45e9ee…`, rx-only `327cec08…`.

## 9. To the sessions (first pass; see section 10 for the current state)

- Session 3: no change needed for the 0102 conflict. Please keep new switches next to their feature in `features.mk`
  and `config.h`.
- Session 1: nothing in this integration changes the host protocol.

## 10. Second pass (cycle 2, after Session 2's backend work)

| Side | Commit |
|---|---|
| Session 2 | `c56dbef` (cycle 2: reliability, host status, msg-long, quick replies, link quality) |
| Session 3 | `337af06` (adds overlays 0204 keypad input, 0205 messages extras, 0206 Hebrew menus) |

Same method (local merge, never pushed; separate RadioFoundry worktree). Overlay order 0001-0008, 0100-0104,
0200-0206: **all 21 apply** with no fuzz error.

### 10.1 Conflicts (resolved in the integration copy only; neither branch was changed by this)

| File | What | Resolution in the integration copy | Owner action |
|---|---|---|---|
| `firmware/apps/m17l_msgr.[ch]` | both sessions added `m17l_msgr_quick_defaults` (same name, signature and meaning) | kept Session 2's: it also sets the quick ids and never reads past the 8 built-in replies when `M17L_MSGR_QUICK` is 12 (Session 3's loop would, with msg-long) | Session 3: drop its copy when rebasing (request S3-C2-2) |
| `tests/unit/CMakeLists.txt` | adjacent additions (TNC fixtures vs Hebrew text/input tests) | kept both | none |
| `firmware/overlays/0101-m17link-host-stream-status.patch` | Session 3 carries a copy of Session 2's overlay | identical: no conflict | keep identical; Session 2 owns it |

### 10.2 Interfaces that met

- Session 3's `ui_svc_m17_linkq` (0205, weak stub "not reported") is now backed by Session 2's collector
  (`m17l_rf_glue.c`, built where `CONFIG_M17LINK_LINKQ` is on: the experimental profile). Mapping: `rssi_dbm` = last
  frame, `rssi_avg_dbm` = the station's average over transmissions, `bits` = 272 × decoded frames, `bits_corrected`
  from the Viterbi decoder, `frames_lost` = frame-number gaps, `age_ms` since last heard. Note: a stream frame holds 368 bits after
  the sync word (96 LICH + 272 payload); `bits` counts only the 272 payload bits the convolutional decoder corrects. The screens
  must not call the ratio BER.
- `radio_m17_host_stream_busy/queued` (0101) are used by Session 3's notifications (0205).

### 10.3 Sizes (combined)

| Profile | FLASH | RAM | Δ RAM vs Session 2 alone |
|---|---:|---:|---:|
| m17link-daily | 675,068 | 182,816 (86.46%) | +680 |
| m17link-experimental | 717,332 | 183,320 (86.69%) | |
| m17link-c1a | 678,528 | 183,312 (86.69%) | +680 |
| m17link-c1a-ramfft | 678,524 | 184,472 (87.24%) | |
| daily-rx-only | 585,764 | 172,808 (81.72%) | 0 |
| m17link-msg-long | 675,232 | 184,952 (87.47%) | +680 |

### 10.4 Static stack margins (bytes free)

| Profile | audio | ui | radio | host | dmr | idle |
|---|---:|---:|---:|---:|---:|---:|
| daily, experimental, c1a | 1,620 | 400 | 680 | 948 | 708 | 120 |
| **msg-long** | 1,620 | **340** | 680 | 948 | 708 | 120 |
| rx-only | 1,620 | 428 | 680 | 1,016 | 708 | 120 |

With Session 3's UI the long store costs the UI task 60 B of margin (28 B with Session 2 alone): one more reason it
stays out of daily until hardware stack readings exist.

### 10.5 Tests on the combined tree

| Suite | Result |
|---|---|
| repository `ctest` | 11/11 |
| repository `pytest` | 225 passed, 43 skipped (hardware/optional) |
| firmware builds, six profiles | pass, **zero warnings** (the old `m17l_rf_glue.c` warning is fixed) |
| RadioFoundry host suite | see SESSION2_STATUS.md (run after this report was written) |

### 10.6 To the sessions

- Session 3: drop the duplicate `m17l_msgr_quick_defaults`; read link quality only through `ui_svc_m17_linkq`; for
  msg-long, the compose limit and toast must follow `M17L_MSGR_TEXT`, and messages flagged `M17L_MSG_F_CUT` /
  `M17L_MSG_F_LONG` need a mark ("cut", "no receipt").
- Session 1: nothing here changes the host protocol. TNC status fixtures for the decoder:
  `tests/fixtures/tnc_status_fixtures.json`.

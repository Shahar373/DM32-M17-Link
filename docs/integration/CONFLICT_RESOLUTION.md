<!-- SPDX-License-Identifier: MIT -->
# Conflict resolution

Every conflict was resolved by reading both sides. No global `ours`/`theirs` strategy was used.

## Textual conflicts

| Merge | File | Resolution |
|---|---|---|
| `46a0c6f` (Session 3) | `firmware/apps/m17l_msgr.c`, `m17l_msgr.h` | Both sessions added `m17l_msgr_quick_defaults`. Session 2's implementation is kept: it bounds the copy by both `M17L_MSGR_QUICK` and the 8 built-in replies and assigns the stable ids. Session 3's copy indexed `default_quick[i]` for every slot, which reads past the 8-entry array when `M17L_MSGR_QUICK` is 12 (`m17link-msg-long`). One declaration is kept |
| `46a0c6f` | `tests/unit/CMakeLists.txt` | Both additions kept: Session 3's Hebrew text and input tests, Session 2's TNC status fixtures and tests |
| `b6a2fdb` (Session 1) | `docs/architecture/RADIO_UI_REDESIGN.md` (add/add) | Session 1 carried a byte-identical copy of an older Session 3 version. Session 3 owns the file and its `c081445` version is newer, so it is kept |

## Critical known conflicts (brief section 7)

| # | Issue | Finding | Result |
|---|---|---|---|
| 1 | Duplicate `m17l_msgr_quick_defaults` | Session 3's copy over-reads with 12 slots (above) | Bounded version kept. Regression `test_phase9_quick` (tests/unit/test_m17l_apps.c) covers 8 and 12 slots, fewer defaults than slots, empty entries, restore defaults, delete, reorder, invalid indices and the maximum UTF-8 length ending on 2-, 3- and 4-byte characters. It runs in both the standard and the long build (`test_m17l_apps`, `test_m17l_apps_long`) and under ASan/UBSan. It also found a real bug: the UI's own swap/delete did not move the stable ids, so a deleted slot kept its id and the saved image failed to load. Fixed in `279cdc3` (`m17l_msgr_quick_move`/`_delete`) |
| 2 | Overlay 0101 in Sessions 2 and 3 | Byte-identical on both branches | One file, applied once; all 22 overlays apply in order to a fresh `56417e3e` tree, and the build script's stamp refuses a second application |
| 3 | Hebrew files copied between Sessions 1 and 3 | `bidi.py`, `test_bidi.py`, `HEBREW_SUPPORT.md`, `hebrew_proto.py`, the Hebrew screenshots and `glyph_cost.json` are byte-identical | No conflict; the N0 bracket handling and long-word wrapping are the corrected versions (S3-B), and `tests/sdk/test_bidi.py` and the C differential test `test_m17h_diff` pass |
| 4 | CMake test registration | Both sessions added targets | All 11 CTest targets registered and passing (REGRESSION_REPORT.md) |
| 5 | Message size assumptions | The UI toast said "80 bytes" | The UI now reads the build's limit (`M17L_MSGR_TEXT`: 80, or 160 in `m17link-msg-long`). The editor shows a byte counter (8/80 or 8/160, see the review package) |
| 6 | `m17l_rf_glue.c:306` warning | Fixed on Session 2's branch | Absent: every profile builds with zero warnings |

## Semantic conflicts found after the merges

| Conflict | Effect | Resolution |
|---|---|---|
| Two test modules named `test_quick_replies.py` (Session 1 SDK, Session 2 tools) | pytest refused to collect the merged tree | Session 1's renamed to `test_quick_replies_sdk.py` (`07bd7bf`) |
| S2-B: one shared `last_result`/`result_seq` for streams and packets | A packet result or refusal, or a queue-full stream frame, could be read as the stream's own result | Status extension v3 with per-transaction ownership (`cf80e4e`); see API_COMPATIBILITY.md |
| Session 1's simulator vs the firmware on abort during drain | The simulator reported a different result | The simulator now reports ABORTED, as `m17_tnc.c` does (`cf80e4e`) |
| Quick reply ids (Session 2 backend) vs the UI's swap/delete (Session 3) | Ids left behind; the saved image refused at load | `279cdc3` |
| Session 3's link quality screens vs Session 2's `m17l_lq` | Session 3 drew from a stub | The radio's `ui_svc_m17_linkq` comes from `m17l_rf_glue.c` (Session 2's metrics); the simulator fixture stays in `tests/host/sim` only, and the build refuses an image whose map contains simulator code |
| A receipt request on a text over 80 bytes | The long route has no VD receipt | Refused unless the caller passes `M17L_SEND_NO_RECEIPT_OK`; the radio asks for a second press and says that there is no receipt |

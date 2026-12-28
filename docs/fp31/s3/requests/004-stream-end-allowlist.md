<!-- SPDX-License-Identifier: MIT -->
# Request 004 (S3 → S7): the closed list of what FP3 Full has beyond FP3's base

| | |
|---|---|
| File | `tests/preview/test_preview_profile.py`, S7's |
| Change | [004-stream-end-allowlist.patch](004-stream-end-allowlist.patch), one name added |
| Until it is applied | one test fails: `test_fp3_full_is_fp3_base_plus_hd_and_the_data_only_receiver` |

**Why.** By the owner's decision of 2026-12-28 `m17link-fp3-full` has `CONFIG_M17LINK_STREAM_END` ([STREAM_END](../STREAM_END.md)). The list is exact on purpose, so it
has to name it. No check is removed.

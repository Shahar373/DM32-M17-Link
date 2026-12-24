# Request 001 (S3 → S7): let the closed lists know the FP3.1 profiles

| | |
|---|---|
| Files | `tests/preview/test_preview_profile.py`, `tests/hddata/test_boundaries.py`, `tests/audio-lab/test_phase22c_atest.py` |
| Change | [001-profile-allowlists.patch](001-profile-allowlists.patch), 3 files |
| Contract affected | none |
| Until it is applied | 13 tests fail on `feature/fp31-firmware-experience`: 11, 1 and 1. No other cause |

**Why.** These tests list by name which profiles and files may have a feature, so that nothing gets it by accident. S3 added two profiles
(`m17link-engineering`, `m17link-dedicated`), derived from `m17link-fp3-full`, and three overlays (3100, 3200, 3300). The files belong to S7, so
S3 did not touch them.

**What the patch does.** It adds the two names beside `m17link-fp3-full`, the three overlays to the files that may mention HD DATA, and allows the
one line in `build_profiles.sh` that turns the Audio Test **off** for the dedicated image. No check is removed. The new profiles
have their own tests in `tests/fp31_firmware/test_dedicated.py`.

**Test that shows it.** In a scratch copy with the patch: `tests/preview` 192 passed, `tests/hddata/test_boundaries.py` 7 passed,
`tests/audio-lab/test_phase22c_atest.py` 8 passed, 14 skipped (they need the fetched codec sources).

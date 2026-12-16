<!-- SPDX-License-Identifier: MIT -->
# Phase 25B: M17Link Preview 1, executive summary

Session 1 of three (radio user interface and Preview profile). Branch `feature/preview-ui` from `develop` 3112850.
Evidence: BUILD, HOST and SIMULATION. **Nothing was checked on a radio; every hardware result is NOT VERIFIED.**

## Delivered

| Item | Result | Document |
|---|---|---|
| `m17link-preview` profile | Lean + E.3 home + Messenger V2 + M17 screen + boot screen A. Other profiles unchanged. | [PREVIEW_PROFILE.md](PREVIEW_PROFILE.md) |
| Home E.3 final | KI-25.1-1 fixed: Last heard takes the newest of streams, packets, texts and reports; "Receiving X" during a call; averages only fresh and labelled | [HOME_E3_FINAL.md](HOME_E3_FINAL.md) |
| M17 mode | Audit; mode visible and 3 presses away (was 6); no air protocol change | [MODE_SELECTION.md](MODE_SELECTION.md) |
| Menu | New M17 screen (Menu > 8) with 7 rows; Link quality 3 presses (was 10); rows reserved for Sessions 2 and 3 | [MENU_STRUCTURE.md](MENU_STRUCTURE.md) |
| Messenger V2 | KI-25.1-4 and KI-25.1-5 fixed; explicit send kept; no storage change | [MESSENGER_REVIEW.md](MESSENGER_REVIEW.md) |
| Hebrew | All Preview screens audited; KI-25.1-2 fixed; no new translation key | [HEBREW_AUDIT.md](HEBREW_AUDIT.md) |
| Boot screen | Concepts A (default), B, C and owner art; A is 348 B smaller than the screen it replaces; no RAM, no delay | [BOOT_SCREEN.md](BOOT_SCREEN.md) |
| Tests | `tests/preview` 71 tests; 40,000 stress actions under ASan/UBSan, 0 failures | [TEST_RESULTS.md](TEST_RESULTS.md) |
| Visuals | 174 simulator images (EN/HE, dark/light, native/x3), before/after, PDF, selector, navigation map | [gallery](../development/ui-previews/phase25b/index.html), [DASHBOARD.html](DASHBOARD.html) |

## Numbers (BUILD)

| | Lean | Phase 25.1 D | **Preview** | Limit |
|---|---:|---:|---:|---|
| Flash | 643,784 (71.44 %) | 670,764 (74.44 %) | **670,992 (74.46 %)** | ≤ 82 %, ≥ 32 KiB free |
| RAM | 164,584 (77.83 %) | 165,320 (78.18 %) | **165,320 (78.18 %)** | ≤ 85 %, ≥ 8 KiB free |
| UI stack free | 640 | 640 | **640** | ≥ 384 |
| Stack gate, warnings | PASS, 0 | PASS, 0 | **PASS, 0** | PASS, 0 |

Reproducible: two clean worktrees gave the same image (SHA-256 `e0fe5ed7…3129`).

## Defects found and fixed

Two simulator defects (a long script cut short without a message; a divide by zero in an empty zone) and one case of
undefined behavior in `m17l_vd.c`. See [KNOWN_ISSUES.md](KNOWN_ISSUES.md).

## Needs the owner or the integration session

CI build and stack floors for Preview, the `tests/preview` job, the Audio test and Diagnostics rows
([INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md)), and the hardware plan
([HARDWARE_VALIDATION_PLAN.md](HARDWARE_VALIDATION_PLAN.md)).

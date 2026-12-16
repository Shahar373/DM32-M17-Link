<!-- SPDX-License-Identifier: MIT -->
# Phase 25B: the m17link-preview profile

Evidence: **BUILD** (images built and measured, nothing flashed) and **HOST** (`--vars` tests). Nothing here was
checked on a radio.

## Definition

`m17link-preview` is `m17link-lean` with four changes, defined in `firmware/scripts/build_profiles.sh`:

| Switch | Lean | Preview | What it gives |
|---|---|---|---|
| `CONFIG_M17LINK_HOME` | 4 | **6** | Home design E.3 (Phase 25A) with the Phase 25B Last heard fix |
| `CONFIG_M17LINK_MSG_V2` | off | **y** | Messenger V2: Chats, conversations, search, quick replies |
| `CONFIG_M17LINK_PREVIEW_MENU` | off | **y** | The M17 screen (Menu > 8), overlay 1200 |
| `CONFIG_M17LINK_BOOT` | 0 | **1** | The Preview start-up screen, concept A (wordmark), overlay 1200 |

`tests/preview/test_preview_profile.py::test_preview_is_lean_plus_four_switches` checks that the difference is exactly
this. Every other switch is Lean's.

### Kept from Lean (checked by `test_preview_keeps_mandatory`)

M17 voice and packet, Codec 2 3200 and 1600, analog FM, DMR voice, the GPS, Hebrew and English (`CONFIG_LANG_HE`,
`CONFIG_M17LINK_HEBREW`), the TX guard, KISS host link, M17 Apps, crash reporting. Lean turns off the DMR data
services (SMS, GPS reports, LRRP, ARS), APRS, P25, NXDN, satellite tracking and the network services. Preview keeps
those off.

### Variables

| Variable | Effect |
|---|---|
| `M17LINK_PREVIEW_BOOT=` (empty) | Preview without the boot screen: the minimal start-up screen of Lean, as before |
| `M17LINK_PREVIEW_BOOT=CONFIG_M17LINK_BOOT=2` or `=3` | Boot concept B or C |
| `M17LINK_PREVIEW_EXTRA="..."` | Extra switches appended (for the integration session) |

## Other profiles

No other profile changes. `test_other_profiles_unchanged` runs `--vars` on every profile in `build_profiles.sh` and
checks that none gains `CONFIG_M17LINK_PREVIEW_MENU` or `CONFIG_M17LINK_BOOT`. The overlay's switches default to off.

Measured (BUILD, [MEMORY_REPORT.md](MEMORY_REPORT.md)):

| Profile | Flash, Phase 25.1 | Flash, Phase 25B | RAM, both | Note |
|---|---:|---:|---:|---|
| m17link-lean | 643,784 | 643,784 | 164,584 | unchanged |
| m17link-lean-net | 671,344 | 671,344 | 172,648 | unchanged |
| m17link-integration | 759,968 | 759,968 | 184,448 | unchanged |
| m17link-daily | 684,224 | 684,224 | 183,640 | unchanged |
| m17link-experimental | 782,932 | 782,952 | 185,184 | +20 B: the KI-25.1-4 and KI-25.1-5 fixes are in shared Messenger V2 code |

Byte identity of the unchanged profiles is not claimed: each image carries a build identity made from the commit
time. Every section size is the same.

## Compared with Phase 25.1 configuration D

Configuration D was Lean + E.3 + Messenger V2: Preview without the M17 screen and the boot screen.

| | Flash | RAM | UI stack free |
|---|---:|---:|---:|
| D as recorded in Phase 25.1 | 669,864 | 165,320 | 640 |
| D rebuilt with the Phase 25B sources | 670,764 | 165,320 | 640 |
| **m17link-preview** | **670,992** (74.46 %) | **165,320** (78.18 %) | **640** |

D grew 900 B with the Last heard logic and the Hebrew fixes. Preview adds 228 B to that: the M17 screen (572 B)
minus the boot screen's saving (348 B, see [BOOT_SCREEN.md](BOOT_SCREEN.md)).

## What the integration session must turn on

The profile is defined but not built by CI. Proposals are in [INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md):

1. Add `m17link-preview` to the CI firmware build list and to the stack-check loop.
2. Add a `m17link-preview` entry to `firmware/stack_floors.json`. Until then the stack gate is run against Lean's
   floors, which Preview meets in every task.
3. Run `tests/preview` in the messenger-ui job (it needs the prepared tree, like `tests/home-e3`).
4. Add the Audio Test (Session 2) and Diagnostics (Session 3) rows to the M17 screen
   ([MENU_STRUCTURE.md](MENU_STRUCTURE.md#reserved-integration-points)).

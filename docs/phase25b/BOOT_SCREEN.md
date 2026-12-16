<!-- SPDX-License-Identifier: MIT -->
# Phase 25B: boot screen

Evidence: **BUILD** (flash and RAM measured from the images) and **SIMULATION** (drawn by uiSimPreview). The start-up
time on a radio is **NOT VERIFIED**.

Source: `firmware/rf_tree/core/ui/m17l_boot.c`, selected by `CONFIG_M17LINK_BOOT` (overlay 1200).
`m17l_splash.c` calls it in place of the minimal start-up screen when the switch is on.

## Concepts

| Switch | Concept | Drawn | Status |
|---|---|---|---|
| `CONFIG_M17LINK_BOOT=1` | **A, wordmark**: "M17" in blue and "LINK", a rule, "Preview 1", and "RadioFoundry <version>" small | text and one filled rectangle | **Preview default** |
| `=2` | **B, radio symbol**: a mast with three wave arcs above the wordmark | midpoint-circle arcs, 56 px | option |
| `=3` | **C, technical**: Firmware, Base, Build (E.3, Chats, HE), Codec 2 (3200, 1600), Radio | key/value rows | option, English only |
| `CONFIG_M17LINK_BOOT_ART=y` | **Owner art**: a PNG converted by `tools/radio_ui/boot_logo.py -o firmware/rf_tree/core/ui/m17l_boot_art.inc`, in place of the mark | 4 colors, run-length encoded, drawn from flash | option; the build stops with a clear error if the file is missing |
| `=0` | the minimal start-up screen (Phase 11), byte for byte as before | – | every other profile |

All designs are original. No third-party logo is used.

## Rules met

| Rule | How |
|---|---|
| No full-screen image in RAM | Nothing is buffered: the screen is drawn with text and shapes straight to the display. Owner art is decoded run by run from flash. RAM is the same with and without the boot screen (165,320 B). |
| No added delay | No wait in the code (`tests/preview` checks for `hal_delay` and `vTaskDelay`). The screen stays as long as the start-up does, as before. |
| No private information | No callsign, radio ID, serial number, codeplug or setting is read (`test_boot_screen_has_no_private_data`). |
| Version shown | The base firmware's version, the same string the About screen shows |
| Build-time switch | `CONFIG_M17LINK_BOOT=0` (or `M17LINK_PREVIEW_BOOT=` for the profile) |
| Other profiles unchanged | The switch defaults to 0. No other profile sets it. |

## Cost (BUILD, m17link-preview)

| Variant | Flash | Against no boot screen | RAM |
|---|---:|---:|---:|
| No boot screen (minimal start-up screen with its logo badge) | 671,340 | – | 165,320 |
| **A (default)** | **670,992** | **−348** | 165,320 |
| B | 671,296 | −44 | 165,320 |
| C | 671,076 | −264 | 165,320 |
| Owner art | not built as firmware; the placeholder art is 708 B of runs and palette (96x96, `boot_logo.py`) plus the drawing code | – | – |

Concept A is smaller than the screen it replaces: it draws no bitmap, and the minimal screen's logo badge
(`m17l_logo_rle`) leaves the image. `m17l_boot_draw` is 442 B of code (A), 508 B (B, C).

## Pictures

Gallery group Boot: `boot-a`, `boot-b`, `boot-c`, `boot-art` in English and Hebrew. The before/after page shows the
minimal start-up screen of Phase 25.1 beside concept A.

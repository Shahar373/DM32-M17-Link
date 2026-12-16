<!-- SPDX-License-Identifier: MIT -->
# Phase 25A gallery: home design E.3

SIMULATION. Every picture is drawn by the radio's own UI code in uiSim, 240x320, DM32 key map. All values are
synthetic simulator fixtures. Nothing was measured on a radio.

| Path | Content |
|---|---|
| `HOME_E3_GALLERY.html` | Offline gallery, every picture with its build and script |
| `HOME_E3_SELECTOR.html` | Offline selector: design x language x theme x state (arrow keys step through states) |
| `HOME_E3_GALLERY.pdf` | Every sheet |
| `png/` | Native 240x320 originals: `<design>_<lang>_<theme>_<state>.png` |
| `x3/` | The same, 3x nearest neighbor |
| `sheets/` | D vs E vs E.3 side by side (`compare_*`), the 25 states in English and Hebrew, signal, transition, light theme |
| `manifest.json` | Every picture: design, language, theme, state, script, build, SHA-256 |

Regenerate: `firmware/scripts/build_profiles.sh --prepare`, then `tools/home-e3/render_gallery.py`.
States: [docs/phase25a/DYNAMIC_STATES.md](../../../phase25a/DYNAMIC_STATES.md).

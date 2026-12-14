<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The DM32-M17-Link Authors -->
# Phase 11.1: minimal boot splash

Status: IMPLEMENTED, BUILD_VERIFIED, SIMULATION_VERIFIED. Not HARDWARE_VERIFIED: nothing was flashed.

## What it looks like

The approved reference is a black screen with the blue rounded-square antenna badge in the middle and the
lowercase word "shahar", small and light gray, near the bottom edge. Nothing else.

| Element | Reference (scaled to 240x320) | Final (alternative A) |
|---|---|---|
| Background | black | black, `RGB565(0, 0, 0)` |
| Badge | about 84.4 px wide, center at y 159 | 84x84, x 78..161, y 118..201, center (119.5, 159.5) |
| Signature | "shahar", light gray, letters end about 13 px above the bottom | "shahar", `ui_layout.tiny` (6x12 anti-aliased on 240x320), `RGB565(176, 176, 176)`, letters end 13 px above the bottom |
| Other text | none | none |

Removed from the screen: the M17LINK title, the divider line, the owner's two boot lines, the radio name, the
"Digital Voice & Data" tagline, the version and the "RadioFoundry <version>" footer.

The owner's boot lines are not changed. They stay in the codeplug and the old screen still shows them when the
switch is off. RadioFoundry's credits, license line and the version stay on Settings > About (core/ui/ui_menus.c).
RadioFoundry is MIT licensed (docs/LICENSES.md). The license asks for the copyright notice in copies of the
software, not on the start-up screen, so removing the footer is allowed.

## Alternatives

All three alternatives draw the same artwork: tools/radio_ui/boot_logo.py's placeholder badge, cropped to the badge
with no transparent margin (`--badge N`). The difference is the badge's side.

| Alternative | Badge | Flash (runs + palette) | Pixels written | Mean pixel difference to the reference |
|---|---|---|---|---|
| Existing (Phase 10) | 96x96 bitmap, badge about 84 px | 708 B | 6881 + title, lines and footer text | 22.15 |
| **A (final)** | 84x84 | **590 B** | 6751 | **1.47** |
| B | 96x96 | 639 B | 8827 | 4.80 |
| C | 112x112 | 815 B | 12007 | 10.43 |

The difference column is the mean absolute RGB difference per channel (0 to 255) between each 240x320 render and the
reference scaled to 240x320. A is the closest, and the reference's own badge measures 84 px, so A is the final
choice. `CONFIG_M17LINK_SPLASH_LOGO=96` or `=112` builds B or C instead. Only one bitmap is linked into an image.

## Switches and profiles

| Switch | Default | Effect |
|---|---|---|
| `CONFIG_M17LINK_SPLASH` | n | The M17LINK start-up screen (Session 3, overlay 0203) |
| `CONFIG_M17LINK_SPLASH_MIN` | n | Needs `CONFIG_M17LINK_SPLASH`. The minimal screen (overlay 0303). Off gives the overlay 0203 screen back |
| `CONFIG_M17LINK_SPLASH_LOGO` | 84 | The badge side for the minimal screen: 84, 96 or 112 |

| Profile | Start-up screen |
|---|---|
| m17link-daily | RadioFoundry's own (unchanged, the image sha256 is identical to the baseline) |
| m17link-integration | minimal, badge A |
| m17link-experimental | minimal, badge A |
| c1a, c1a-ramfft, msg-long, daily-rx-only | unchanged |

## Cost

Measured with `firmware/scripts/build_profiles.sh` before and after the change:

| Profile | Flash before | Flash after | RAM |
|---|---|---|---|
| m17link-daily | 678,636 B | 678,636 B (sha256 `9dad63f7...e4c5`, identical) | unchanged |
| m17link-integration | 722,348 B | 721,568 B (-780 B) | unchanged (184,032 B) |
| m17link-experimental | 721,872 B | 721,092 B (-780 B) | unchanged (184,040 B) |

The minimal screen is smaller than the one it replaces: a smaller bitmap, no title, no footer formatting.

No dynamic allocation, no full-screen bitmap, no animation, no new task, no delay. The screen writes 6751 badge
pixels and one short string. The old screen wrote 6881 badge pixels plus four lines of text, so the boot is not
slower. The bootloader and the recovery screens are not touched.

Small panels: the badge is drawn only if it fits above the signature. On a 160x128 panel it is moved up to stay
clear of the signature. On 128x64 the signature is drawn alone. A 1 bpp panel draws the badge in the foreground color.

## Files

| File | Change |
|---|---|
| firmware/rf_tree/core/ui/m17l_splash.c | the minimal draw function, under `CONFIG_M17LINK_SPLASH_MIN` |
| firmware/rf_tree/core/ui/m17l_logo_badge84.inc, _badge96.inc, _badge112.inc | generated badges |
| firmware/overlays/0303-m17link-splash-minimal.patch | features.mk, config.h, tests/host/Makefile (switches, sim flags, test) |
| firmware/scripts/build_profiles.sh | `CONFIG_M17LINK_SPLASH_MIN=y` in the integration and experimental UI set |
| tools/radio_ui/boot_logo.py | `--badge N` |

Overlay 0303 patches only RadioFoundry's own files. It does not touch any file sync_tree.sh copies from
firmware/rf_tree or firmware/apps.

## Tests

`make -C firmware/_work/pr/tests/host run-m17l-splash`:

- 240x320: the minimal screen shows "shahar" and none of "LINK", "RadioFoundry" or the version.
- 128x64: the signature still shows.
- With the switch off (uiSimM17L), the old screen still shows "LINK" and "RadioFoundry".

The expectations were checked to fail on the wrong build: `uiSimM17L ... expect:shows=shahar` exits 1.

## Reproduce

```
python3 tools/radio_ui/boot_logo.py --placeholder /tmp/b84.png --badge 84
python3 tools/radio_ui/boot_logo.py /tmp/b84.png --max 84 -o firmware/rf_tree/core/ui/m17l_logo_badge84.inc
firmware/scripts/build_profiles.sh m17link-daily m17link-integration m17link-experimental
make -C firmware/_work/pr/tests/host uiSimDM32 M17L_HOME=4 M17L_SPLASH_MIN=1 M17L_SPLASH_LOGO=84
firmware/_work/pr/tests/host/uiSimDM32 --geom 240x320 --map D --scale 1 --script splash --out splash.png
```

## Screenshots

docs/development/ui-previews/phase11/boot/: `splash_existing.png`, `splash_alt_a_84.png`, `splash_alt_b_96.png`,
`splash_alt_c_112.png`, `splash_final.png`, `splash_final_160x128.png`, `splash_final_128x64.png`,
`reference_240x320.png`, the side-by-side `splash_comparison.png`, and 4x nearest-neighbor copies in `4x/`.

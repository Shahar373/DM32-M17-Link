<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The DM32-M17-Link Authors -->
# Start-up screen and boot logo (Session 3, UI-10)

The radio shows a start-up screen while the application starts. DM32-M17-Link can draw its own (overlay 0203,
`CONFIG_M17LINK_SPLASH`) in place of RadioFoundry's.

## What changes and what does not

| Part | Changed? |
|---|---|
| The application's start-up screen (`ui_draw_splash`, start-up task and UI task) | Yes, with `CONFIG_M17LINK_SPLASH=y` |
| The owner's two boot lines from the codeplug (Settings > My radio > Boot 1, Boot 2) | No. They are still shown, as before |
| The footer: firmware name and version | Now reads "RadioFoundry <version>", which keeps the credit. The About page keeps the full credits |
| Bootloader, boot ROM loader (IAP), recovery procedures | **No.** They are not part of the application image and are not touched |
| The flashing tools' "PC Loader Connected" screen (`CONFIG_STUB_ENTRY`) | Not built in any M17Link profile (`CONFIG_STUB_ENTRY=n`). With the stub built, it would show the same M17LINK layout with its own two lines, so its text and meaning stay the same |

## Layout

From the top: the logo (96x96, drawn at 2x when the screen has room, so 1x on 240x320), the name "M17LINK" ("M17" in
blue), a short rule, then the owner's two lines. When both lines are empty, the screen shows the radio's name and
"Digital Voice & Data" instead. The footer is along the bottom. On a 1 bpp panel the logo's main color becomes ink.

| RadioFoundry (before) | M17LINK (after) |
|---|---|
| ![before](../development/ui-previews/session3/before_splash.png) | ![after](../development/ui-previews/session3/after_splash.png) |

## The logo

The logo is a **placeholder**: a blue rounded badge with a mast and signal arcs. It is drawn from shapes by
`tools/radio_ui/boot_logo.py --placeholder` and contains no text, fonts or third-party art. Shahar decides the final
logo.

To replace it:

```bash
python3 tools/radio_ui/boot_logo.py my_logo.png --max 96
```

```bash
python3 tools/radio_ui/boot_logo.py --preview /tmp/check.png firmware/rf_tree/core/ui/m17l_logo_data.inc
```

The converter:

- scales the image to at most `--max` pixels on its longest side (at most 160)
- makes pixels with less than 50 % alpha transparent
- keeps the three most frequent clearly different colors (RGB565) and maps every other pixel to the nearest one
- run-length encodes at 2 bits a pixel. Each byte is a color index in bits 7-6 (0 = transparent) and a run of 1-64
  in bits 5-0
- checks that decoding gives back the same pixels, and prints the flash cost

Design rules for a real logo: flat colors (three plus transparency), no thin lines under 2 px, no small text (the
firmware draws the name in its own font), square or close to it, legible at 96 px.

## Cost (m17link-daily, measured)

| Build | Flash | RAM |
|---|---|---|
| Hebrew + menus, RadioFoundry splash | 670,840 B | 182,208 B |
| Same with `CONFIG_M17LINK_SPLASH=y` | 670,584 B (−256 B) | 182,208 B |

The placeholder logo is 708 B (700 B of runs and an 8-byte palette). The image gets smaller because RadioFoundry's
mark, drawn in code, is no longer linked. A 160x160 logo with more detail would cost roughly 2-4 KB. Stack check:
the start-up and UI tasks keep the same margins (640 B and 416 B free).

## Where it is on

`m17link-experimental` only (`UI3_EXP` in `firmware/scripts/build_profiles.sh`), for review. Turning it on in daily is
a decision for Shahar, together with the final logo.

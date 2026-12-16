<!-- SPDX-License-Identifier: MIT -->
# Phase 22B.7: radio screens for the Audio Test menu (240 × 320, English and Hebrew)

Evidence: **SIMULATION** (rendered on the host with the radio's own bitmap fonts; never shown on a radio).
Gallery: [docs/development/ui-previews/phase22b/index.html](../development/ui-previews/phase22b/index.html)
(19 screens × 2 languages). Renderer: `tools/audio-lab/audiolab/radioscreen.py`.

## 1. Rules followed

| Rule | How |
|---|---|
| Existing bitmap fonts | RadioFoundry's `jbmono_6x12`, `8x16`, `12x24` (2-bit anti-aliased, the same `.inc` data the firmware links) and the project's Hebrew face `m17h_font_data.inc` (overlay 0200). No new font. |
| Existing look | Measured from the Phase 19A captures: status bar (y 0–16, grey, black "TEST" tab), centred title (17–33), rule at 34, 22-pixel rows, blue selection (32, 97, 205), dim text (172, 170, 172), soft-key bar (304–319, dark). |
| High contrast | white / grey text on black; red only for errors and clipping, amber for warnings, green for level bars below −6 dBFS. Colour is never the only signal: every warning is also text. |
| Keypad navigation | ▲/▼ move the selection, OK selects / records / stops, Back cancels or returns. Soft-key labels on every screen. |
| Accurate units | dBFS with one decimal, seconds with one decimal, bytes with a thousands separator, sample counts as integers. Every number comes from the engine's status (no estimate, no invented value). |
| Hebrew | right-to-left rows (label right, value left), mirrored soft keys and progress bars; numbers, units and Latin words keep left-to-right order inside the line (simplified bidi). The level meter stays left-to-right in both languages, like the figures on it. |
| Always visible safety | the status bar reads "NO TX" / "ללא שידור" on every screen of the menu; the menu's first line says "Local only. Never transmits." |

## 2. Screens

| Screen | Shows | Soft keys |
|---|---|---|
| Menu | the seven items, "local only" line | OK Select / Back |
| Test microphone | current peak (large), meter −60…0 dBFS with peak-hold tick, RMS, hold, raw-mic peak, clipping warning, "speaker off while mic is on" | OK Record / Back |
| Recording | REC dot, elapsed seconds, progress against the pool, remaining time, peak and meter, clipping warning | OK Stop / Cancel |
| Processing (compare only) | "Encoding NN %", progress | Cancel |
| Ready | take length, take peak and RMS, warnings (clipping, silence, limit reached), "Play: …" rows, "Record again" | OK Select / Back |
| Playing | what is playing, progress and time, current and output peak, output-clipping warning, "mic off while playing" | OK Stop / Back |
| Error | memory unavailable / codec unavailable / empty recording, with a one-line reason and what to do | OK Retry / Back |
| Audio levels | take length, peak, RMS, clipped samples (count and %), raw clipped, two meters | Back |
| Audio diagnostics | pool bytes, state bytes, capacity per test, engine, completed tests, last error | Back |

Text fits the 240-pixel width at the chosen sizes in both languages (checked visually on every gallery screen; a
label is shortened to leave room for its value rather than overlapping it).

## 3. Integration notes for the firmware UI session

- The screens are a specification, not firmware code: the radio's UI must draw them with RadioFoundry's UI
  primitives (IR-22B-1). The strings are in `radioscreen.py` `T["en"]` / `T["he"]` (same keys in both, tested).
- Refresh the level meter at most every 100 ms (5 audio blocks); read `m17l_adiag_status` from the UI task, which
  copies 56 B.
- The playback goes through the existing speaker path at the user's volume; the screen does not change the volume.

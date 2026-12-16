<!-- SPDX-License-Identifier: MIT -->
# Phase 22C: the Audio Test (on-device audio self-test)

A local test of the radio's microphone, recording, codecs and speaker. It is built in only with
`CONFIG_M17LINK_AUDIO_TEST` 1 to 3 (default 0). Nothing is transmitted, nothing is saved, and every action starts from
a key press.

Where: **Tools > M17 Apps & Link > Audio Test** (fifth row), on an M17 channel. Screens: 240x320, the radio's fonts
and colors, English and Hebrew, dark and light themes. See the [gallery](../development/ui-previews/phase22c/GALLERY.html)
(SIMULATION).

## Menu

| Row | Level | What it does |
|---|---|---|
| Microphone level | 1+ | Live meter: peak, RMS and raw peak in dBFS, a 30-segment bar (2 dB steps, -60 to 0 dBFS) with a hold mark, clipped-sample count, samples and seconds measured, and a warning at -1 dBFS or on any clipped sample |
| Original recording | 2+ | Records the encoder's input uncoded: 16-bit PCM when the pool holds 1 s of it, A-law otherwise (the row and the screen say which) |
| Codec 2 3200 | 3 | Records through the 3200 encoder (live) |
| Codec 2 1600 | 3 | Records through the 1600 encoder (live) |
| Playback | 2+ | Plays the take through its own decoder; grayed out without a take |
| Audio statistics | 1+ | Mode, length, memory used, codec time (last, longest, average), clipped input and output samples, late and dropped audio blocks, blocks, cycles, errors |
| Clear recording | 2+ | Wipes the pool |
| Input | 1+ | Microphone or the built-in test signal (two synthetic vowels at -20 dBFS RMS, peaks at -6 dBFS at most) |
| 1600 start-up click fix | 3 | Off (as received) or on: plays 1600 frame 0 as the encoder's silence frame ([STARTUP_CLICK.md](STARTUP_CLICK.md)) |
| Exit | 1+ | Leaves the test and wipes the pool |

## Run screen

Mode, input and state lines. While recording it shows "Recorded X s of Y s", a progress bar and
"Memory: used / pool bytes". While playing it shows the elapsed and total time and the output peak. Errors appear on the
screen in orange and word-wrap. The key hints are "OK stop / Back cancel" while running and "OK or Back for the menu"
when finished.

## Safety

| Rule | How it is met |
|---|---|
| No RF, no packets | The diagnostic branch of the voice block feeds the speaker only (test on the overlay). The glue has no radio symbol (`nm` test). |
| No automatic action | Every action is a function the UI calls on a key press. `enter` starts nothing. |
| No persistent audio | RAM pool only, wiped at leave, clear and every new recording. No flash, settings or link write. |
| Recording and playback never overlap | One action at a time, and the speaker is silent unless PLAYING (fuzz invariant). |
| Fail safe without exclusive ownership | Codec lock, audio stream and mic route are granted together or the action is refused (BUSY, NO_SESSION, NO_MIC). |
| PTT always wins | `m17VoiceTxStart` preempts the test before the TX starts. |
| Production codec and limiter unchanged | The test uses the production gain and ceiling. Golden vectors and the on-air codec path are untouched. |

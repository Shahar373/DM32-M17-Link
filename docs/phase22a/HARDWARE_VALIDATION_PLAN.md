<!-- SPDX-License-Identifier: MIT -->
# Phase 22A hardware validation plan (for the owner; NOT run in this phase)

Nothing here was executed. The steps are for the owner, with the one DM-32UV, at a time of their choosing. **None of
the steps transmits.** Where a step would need a firmware change (IR-22A-2/3), it waits for that change to be built,
reviewed and released through the project's normal process. No step writes external flash.

## H-22A-1 Listening test on the PC (no radio)

1. Run `START_AUDIO_LAB.bat` (Windows) or `./start_audio_lab.sh`.
2. Record or import 3–5 phrases from [RECORDING_SCRIPT_HE.md](RECORDING_SCRIPT_HE.md) (and EN), with the consent box
   ticked. Recordings stay in `tools/audio-lab/recordings/` (ignored by git).
3. In the Compare tab, play Original, 3200 and 1600, switching at the same position (track buttons, or keys 1–5 in track order; Space plays/pauses). Use headphones.
4. Note for each phrase: understandable (yes/no), which words were hard, 3200 vs 1600 preference, artefacts
   (buzzy, robotic, hiss in pauses, clipping).
5. Repeat with backend `radio-fx` if available (Linux/WSL), to hear the radio's own fixed-point codec.

Pass: the owner can understand all phrases at 3200; result for 1600 decides whether 1600 is acceptable for voice
messages (VOICE_RECORDING_FEASIBILITY §3).

## H-22A-2 Codec timing already exposed on the radio (receive only, existing diagnostics)

Use only existing, released diagnostics (`m17link.c1600_dec_us_avg/peak`, `c1600_late`, the DebugLink codec benchmark)
as in `docs/phase11/OPERATOR_HARDWARE_VALIDATION.md`. Read values; do not change settings. Record the 1600 decode figures to help
resolve K1 and note the counter frequency if it can be read from documentation (the 84 MHz assumption is unverified).
This step needs no transmission and is the owner's decision; Phase 22A did not connect to the radio.

## H-22A-3 Microphone level and codec headroom (needs IR-22A-2)

Only after the self-listen mode (IR-22A-2) exists and has passed simulator tests:

1. Enter the self-listen mode; confirm the screen says no transmission; confirm PTT is ignored.
2. Speak at normal level 10–15 cm from the mic; then loudly; then quietly.
3. Read the mode's peak/clipping indicator. Note whether loud speech reaches full scale and whether the fixed-point
   decoder output distorts (KI-22A-7).
4. Compare by ear with the PC lab results of H-22A-1.

Pass: normal speech peaks between −12 and −3 dBFS with no clipping indication.

## H-22A-4 Listening procedure (for any step that compares sound)

- Same headphones, same volume for every track. The lab does not re-level tracks; codec output follows the input's level, so
  compare loudness only roughly.
- Blind order where possible (a second person switches tracks).
- Write down impressions before looking at any metric.
- At least three phrases per condition; include one noisy recording.

## What would be measured that this phase could not

| Item | Category | Phase 22A status |
|---|---|---|
| 1600 decode/encode time on the radio | HARDWARE | NOT VERIFIED (K1) |
| Mic level / headroom into the encoder | HARDWARE | NOT VERIFIED |
| Codec sound through the radio speaker | HARDWARE | NOT VERIFIED |
| Over-the-air quality | – | out of scope (no TX) |

<!-- SPDX-License-Identifier: MIT -->
# Phase 22B.2: audio diagnostics and the desktop simulator

Evidence: **HOST / SIMULATION**. Inputs are **SYNTHETIC** unless the user chose a recording they made themselves.

## 1. What the diagnostic measures (all integer, on the radio as on the desktop)

| Figure | Definition | Unit / resolution |
|---|---|---|
| Peak | max \|pcm\| of the last 20 ms block of the encoder input | dBFS, 0.1 dB (`db10`: integer log2 + 256-entry Q8 table; error ≤ 0.1 dB, tested) |
| RMS | mean energy of the last block | dBFS, 0.1 dB |
| Peak hold | highest peak since the test started | dBFS |
| Raw peak | max \|raw mic\| before the HPF/limiter (shows the ADC's own headroom and DC offset) | dBFS |
| Take peak / RMS | over the whole recording (RMS = mean of block energies, no 64-bit maths) | dBFS |
| Clipped samples | encoder-input samples with \|x\| ≥ 32000 (−0.21 dBFS); also raw and decoder-output counts | samples |
| Output peak | max \|decoded\| while playing | dBFS |
| Remaining time | (capacity − recorded) / 8000 | ms |
| Progress | processed or played samples / total | samples |

Warnings (bit flags in the status): `clipping` (input reached 32000), `silence` (take RMS < −50 dBFS),
`full` (recording stopped at the pool or time limit), `output_clipping` (a decoded block hit ±32767).
Errors: `NO_MEMORY` (no pool, or under 1 s for the chosen test), `CODEC` (codec memory not lent / init failure, or a
codec failure while processing), `EMPTY` (stopped before 0.3 s).

No figure is estimated or invented: the screen shows only what the status struct holds.

## 2. The desktop simulator

`START_AUDIO_TEST_SIM.bat` (Windows) or `python -m audiolab serve --page selflisten`, then
<http://127.0.0.1:8765/selflisten>. Local only; the server answers 127.0.0.1 and refuses cross-site requests.

- **Engine**: the C module itself (`libadiag_native`, built by `build_native.sh`, radio fixed-point codecs) when
  built, else the Python model (reference libcodec2). The page shows which one ran.
- **Microphone**: synthetic speech (male / female / silence) at a raw-mic level (quiet −68, normal −58, loud −48,
  shout −42 dBFS active RMS) with the DM-32UV's standing DC offset (2750) and a −84 dBFS floor, through a bit-exact
  port of the radio's chain at a chosen gain step (0–10; 5 = default = +33 dB) and a chosen limiter chain. Or the last
  recording loaded in the lab (a WAV file, or a recording made with the lab's own consent dialog), used as the
  encoder input as it is. The simulator never opens a microphone.
- **Keypad**: OK / Back / ▲ / ▼ and the menu items, like the radio; keyboard Enter / Esc / arrows too.
- **Timing**: the page advances the engine 5 blocks (100 ms of audio) every 100 ms, so recording and playback run in
  real time; processing runs 10 blocks per tick.
- **Speaker**: playback PCM is sent to the page, which plays it on the computer only if "play on this computer's
  speakers" is ticked (default on; volume slider).
- **Failure injection**: pool "none" (memory unavailable), 6,144 B with "Original" (memory unavailable), codec memory
  unticked (codec initialisation failure), silence voice (silence warning; stopping early gives `EMPTY`).

Covered by `tests/audio-lab/test_phase22b_lab.py` (module and HTTP API) and by a headless-Chromium run during this
phase (key presses are queued, so a key press is never lost behind a tick; checked for memory, codec, silence,
cancel). The screens rendered by the simulator are the same renderer as the gallery.

## 3. Offline gallery

`tools/audio-lab/scripts/make_phase22b_gallery.py` → `docs/development/ui-previews/phase22b/index.html`:
19 screens × English and Hebrew, each produced by driving the engine through a scripted scenario (no hand-typed
numbers; the scenario list is in `screens.json`), plus before/after audio examples.

## 4. Command line

| Command | What |
|---|---|
| `python research/audio-lab/phase22b/run_22b.py memory\|limiter\|codec1600\|all` | the studies; JSON + Markdown in `research/audio-lab/phase22b/results/` |
| `python research/audio-lab/phase22b/licence_check.py` | primary-source facts for the licence review |
| `bash research/audio-lab/phase22b/csky_adiag.sh` | C-SKY size and stack of the module (needs the toolchain from `firmware/scripts/fetch_toolchain.sh`) |
| `python tools/audio-lab/scripts/make_phase22b_gallery.py` | the gallery and the audio examples (needs `fetch_rf_reference.sh` for the fonts) |
| `python tools/audio-lab/scripts/make_listening_test.py --demo \| --in <folder>` | the blinded listening test |

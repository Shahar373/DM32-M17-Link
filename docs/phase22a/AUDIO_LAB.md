# The offline audio lab (Phase 22A.2 / 22A.9)

Location: `tools/audio-lab/`. Evidence: **HOST**. Gallery of genuine screenshots and codec-output examples:
[../development/ui-previews/phase22a/index.html](../development/ui-previews/phase22a/index.html).

## Start

| Windows 11 x64 | Linux |
|---|---|
| `INSTALL_AUDIO_LAB.bat` (once) | `./install_audio_lab.sh` |
| `START_AUDIO_LAB.bat` | `./start_audio_lab.sh` |
| `TEST_AUDIO_LAB.bat` | `./test_audio_lab.sh` |
| `OPEN_AUDIO_RESULTS.bat` | `./open_audio_results.sh` |

The installer makes `tools/audio-lab/.venv`, installs `numpy` and `pycodec2==4.1.1` (binary wheels: no compiler),
optionally `sounddevice`, then runs `doctor` and `selftest`. Offline PCs: run `prepare_wheelhouse.sh` on a connected
computer and copy the `wheelhouse/` folder next to the .bat file. Hebrew guide: [WINDOWS_GUIDE_HE.md](WINDOWS_GUIDE_HE.md).

The UI opens at `http://127.0.0.1:8765/` in the default browser (Edge/Chrome recommended; Firefox works for analysis
but its live monitor may refuse the 8 kHz capture context).

## What the user can do (brief §6 → where)

| # | Capability | Where |
|---|---|---|
| 1 | Import a WAV | "Import WAV…" or drag and drop; paths/names with spaces and Hebrew work |
| 2 | Demonstration recording | "Demonstration recording" list (14 synthetic items + local Codec 2 samples when fetched) |
| 3 | Record microphone | consent checkbox, then ● Record / ■ Stop (browser asks for permission); optional "keep a copy" |
| 4 | Play the original | ▶, track button "Original" or key 1 |
| 5–6 | Codec 2 3200 / 1600 | "Process" (both by default) |
| 7 | Play each output | track buttons / keys 1–5 |
| 8 | Compare | comparison table, chips, warnings, waveforms, spectrograms |
| 9 | Switch at the same position | A/B buttons or keys: the playhead stays; outputs are delay-aligned |
| 10 | Export WAVs | "Export" → `results/<time>_<name>/original.wav, codec2_3200.wav, codec2_1600.wav, …` |
| 11 | Export a report | same folder: `report.html`, `report.md`, `report.json` |

Also: backend selector (reference float / radio fixed-point / pinned reference), optional pre-processing presets and
stages, volume, spectrogram toggle, Hebrew/English with right-to-left layout, dark theme, Diagnostics tab.

## Command line

```
python -m audiolab serve [--port 8765] [--no-browser] [--results DIR]
python -m audiolab process "C:\הקלטות\קובץ עם רווח.wav" --modes 3200 1600 --stages dc,hpf --backend radio-fx
python -m audiolab demo | corpus | selftest | doctor | bench
python -m audiolab play file.wav --volume 0.5           # optional sounddevice
python -m audiolab record --seconds 10 --i-consent       # optional sounddevice, explicit consent flag
```

## Optional: the radio's own fixed-point codec

`tools/audio-lab/build_native.sh` (Linux/WSL, CMake + C compiler) fetches the pinned c2fx `d0b42dc` and Codec 2
`c7d739e` with the existing `research/codec2/fetch.sh` and builds `build/native/libaudiolab_native.so` (c2fx 3200 +
c2x1600 + pinned reference) and the native benchmark `al_bench`. The UI then offers "Radio fixed-point". It is never
committed or distributed (c2fx table licence question, see [CODEC_AUDIT.md §7](CODEC_AUDIT.md#7-licensing)). On
Windows the same CMake project builds with Visual Studio Build Tools (`cmake -S native -B build/native`), not tested
in this session (NOT VERIFIED).

## Design limits

- Codec processing happens on whole files; up to 15 minutes, 512 MB.
- The live monitor runs the codec only; pre-processing stages are whole-signal implementations (see
  [LOOPBACK.md](LOOPBACK.md)).
- Nothing in the lab can reach a radio, serial port or SDR: it has no such code.

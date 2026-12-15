<!-- SPDX-License-Identifier: MIT -->
# Phase 22A test results

Evidence: **HOST** (Linux x86-64 cloud container, Intel Xeon 2.3 GHz, 4 cores). Date: 2026-12-15. Nothing touched a
microphone, speaker, serial port, SDR or radio: the test session sets `AUDIOLAB_NO_DEVICES=1` and `AUDIOLAB_NO_GUI=1`,
and `tests/audio-lab/conftest.py` refuses any socket that is not to 127.0.0.1.

## Runs

| Run | Command | Result |
|---|---|---|
| Suite, Python 3.13.18, NumPy 2.5.5 | `python -m pytest -q tests/audio-lab` | **133 passed** in 22.6 s |
| Suite, Python 3.12.3, NumPy 2.5.5 | same, fresh venv | **133 passed** in 23.3 s |
| Linux installer, Python 3.12 | `PYTHON=python3.12 tools/audio-lab/install_audio_lab.sh` | doctor OK, selftest 13/13, exit 0 |
| Linux test launcher | `tools/audio-lab/test_audio_lab.sh` | 133 passed |
| Self-test | `python -m audiolab selftest` | **13/13 passed** in 2.5–2.8 s |
| Golden vectors | part of selftest and `test_audiolab_codecs.py` | all 4 backends × 2 modes + c2fx first frame match |
| Windows 11 launchers (.bat) | – | **NOT VERIFIED** (no Windows host in this session) |

The UI test needs Node and Playwright (here Node 22.23.5 with the pre-installed Chromium); it is skipped, not failed,
where they are missing.

## Tests per file (133)

| File | Tests | Covers |
|---|---|---|
| `test_audiolab_wav.py` | 38 | PCM 8/16/24/32 and float 32/64 WAV, EXTENSIBLE, stereo → mono, extra chunks, refused files (empty, too short, not a WAV, RIFX, RF64, ADPCM, A-law, µ-law, MP3, missing chunks), truncated data, NaN, too long, Hebrew path with spaces, failed write leaves no temp file, resampling from 11.025–96 kHz |
| `test_audiolab_codecs.py` | 54 | every backend × mode: frame geometry, partial-frame padding (1–8003 samples), silence, empty input, round trip and alignment, the three reference paths bit-identical, repeated runs (exact for radio-fx; see KI-22A-1), init and constructor failures, fallback without pycodec2, decode failures, lost-frame concealment, golden vectors, c2fx first frame, long recording |
| `test_audiolab_processing.py` | 21 | each stage keeps shape and stays finite, unknown stage, peak limiter prevents clipping, AGC, NR, DC/HPF, gate, metric properties, clipping/silence detection, corpus determinism, pipeline warnings, resampling + export, safe file names |
| `test_audiolab_server.py` | 13 | status and page, static assets need no Internet, foreign Host/Origin refused, path traversal, upload → analyse → audio → export, error responses, codec unavailable (503), recording upload needs consent, session limit, open-results only for the results folder, live monitor = batch result (3200/1600), monitor limits and clean-up |
| `test_audiolab_devices.py` | 6 | devices disabled in tests, playback and cancel (fake backend), missing output device, recording needs consent and has bounds, missing mic / permission denied, sounddevice not installed |
| `test_audiolab_ui.py` (+ `ui_test.js`) | 1 | browser: load, demo, switch tracks at the same position, Hebrew UI direction, consent gates, mic refused (getUserMedia stubbed to reject), no console errors |

## Brief's test list → where

| Required test | Where |
|---|---|
| WAV import / invalid files / sample-rate conversion | `test_audiolab_wav.py` |
| Codec 3200 and 1600 encode/decode, frame counts | `test_audiolab_codecs.py` |
| Deterministic results / regression vectors | `test_audiolab_codecs.py`, `golden.py` |
| Same-position switching | `ui_test.js` |
| Export, Hebrew and spaces in paths | `test_audiolab_wav.py`, selftest |
| Clipping / silence / short / long input | `test_audiolab_codecs.py`, `test_audiolab_processing.py` |
| Microphone disabled by default and consent-gated | `test_audiolab_devices.py`, `test_audiolab_server.py`, `ui_test.js` |
| No network beyond localhost | `conftest.py` socket guard, `test_audiolab_server.py` |
| Processing does not create clipping / NaN | `test_audiolab_processing.py` |
| Lost frames, decoder errors, missing codec | `test_audiolab_codecs.py`, `test_audiolab_server.py` |

## Other checks

- Gallery screenshots taken from the running lab with Playwright (`scripts/capture_gallery.js`), no console errors.
- Native bench `al_bench` built with GCC and run (BENCHMARKS.md).
- Not run: Windows, macOS, ARM hosts, C-SKY cross-build, anything on the radio.

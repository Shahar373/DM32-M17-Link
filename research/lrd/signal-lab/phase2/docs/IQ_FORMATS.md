<!-- SPDX-License-Identifier: MIT -->
# SDR recordings (RSP1B and others)

The laboratory opens files only. It never talks to an SDR.

| File | Read | How sure |
|---|---|---|
| WAV, RIFF, 2 channels, 8/16/24/32 bit integer or 32 bit float | yes | HOST: files written by the tests |
| Center frequency in the `auxi` chunk | yes | layout as printed in the [SpectraVue manual, 5.1](http://www.moetronix.com/files/spectravue.pdf); other programs copy it ([ka9q-radio](https://github.com/ka9q/ka9q-radio/pull/50)) |
| RF64 (WAV over 4 GB) | yes | HOST: files written by the tests |
| **SDRconnect** (SDRplay) | **probably, not verified** | it records RF64 ([sdr-radio.com](https://www.sdr-radio.com/pluto-temperature-sdrconnect-files)); where it puts the center frequency was not found in any document and no real file was at hand. If the page says "center unknown", give it by hand |
| SDR Console, HDSDR, SDR# | probably | WAV or RF64 with `auxi`; no real file tried |
| SigMF (`.sigmf-meta` with `.sigmf-data`), `ci16`, `cf32`, `ci8`, `cu8`, both byte orders | yes | HOST; also what this project's own `sdr/m17link_sdr` recorder writes |
| Raw cs16, cf32, cs8, cu8, both byte orders | yes, **with a sidecar** | HOST |
| Any other or proprietary format | no | |

Sidecar for `name.iq` (or `.cs16`, `.cf32`, `.raw`): `name.json` or `name.iq.json`

```json
{"sample_format": "cs16le", "sample_rate_hz": 250000, "center_frequency_hz": 433500000, "iq_order": "IQ",
 "sample_count": 5000000, "rf_gain_db": null, "if_gain_db": null}
```

`sample_format` and `sample_rate_hz` are needed. A raw file without a sidecar is refused: rate and format are never guessed.

## Checks

| Code | What |
|---|---|
| `truncated`, `size`, `sample-count`, `hash` | the file is shorter than it says, was never closed, or does not fit its sidecar |
| `header`, `center`, `iq-order` | something is not said. A frequency in the file's name is shown as a hint and **not** used |
| `retuned` | the center frequency changes inside the file: refused |
| `not-a-number`, `byte-order` | wrong format or swapped bytes |
| `one-channel`, `imbalance` | an audio recording, or I and Q at different level |
| `scale`, `long` | float samples whose full scale nobody states; more than 120 million samples, of which the first part is read |
| `clipping`, `level`, `dc` | gain too high, too low, or the signal sits on the SDR's own line at zero |

A mirrored spectrum (Q before I) cannot be seen in one file. In a pair the laboratory notices it and says so.

**Levels are dBFS, of the file's own scale. Never dBm:** nothing is calibrated. Gain settings found in the file are listed beside the picture and never applied to the samples.

## Recording with the RSP1B on Windows

Receiving only. The RSP1B on **its own antenna**, never on a cable from a radio that can transmit.

1. SDRconnect (or SDR Console). Sample rate 250 kHz to 2 MHz; a low rate keeps files small: 1 MB/s at 250 kHz, 16 bit.
2. Tune 20 to 50 kHz **beside** the channel, so that the SDR's own line at zero does not sit on the signal. Note the center frequency.
3. AGC off. Raise the gain until the noise rises, stop before the overload warning. Write the gain down.
4. Record **IQ**, not audio, as WAV. Start some seconds before the DM32 capture and stop after it.
5. Look at it first:

```bat
_work\venv\Scripts\python.exe -m lrdlab sdr "C:\path\recording.wav" --offset 25000
```

`--offset` is the channel's distance from the center in Hz. The last line says whether a carrier there is steady enough to test a DM32 with.

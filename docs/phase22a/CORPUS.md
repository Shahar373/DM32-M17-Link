<!-- SPDX-License-Identifier: MIT -->
# Phase 22A audio corpus: items, provenance and licences

Generate locally: `python -m audiolab corpus --out <folder>` (WAVs are **not** committed; they are regenerated
bit-exactly from `audiolab/corpus.py`).

## Committed / generated items (SYNTHETIC, MIT like the code)

The "speech" is a source-filter synthesiser (Rosenberg glottal pulses, formant filters, noise for fricatives). It
imitates no person and is not real speech; it is useful for repeatable tests and for comparing codecs, not for judging
how real voices sound.

| ID | What | Tests |
|---|---|---|
| demo_male | synthetic voice, male-range pitch | baseline, gallery and audio examples |
| female | synthetic voice, female-range pitch | pitch range |
| slow / fast | 2.5 and 7 syllables per second | timing |
| low_volume / high_volume | −42 dBFS / −6 dBFS active level | level handling |
| clipped | hard-clipped at full scale | clipping warning, saturation |
| office_10db | speech + synthetic office noise at 10 dB SNR | noise |
| outdoor_5db | speech + synthetic wind/traffic noise at 5 dB SNR | noise |
| silence | digital silence | codec idle noise (KI-22A-8) |
| noise_floor | −60 dBFS pink noise only | gate/NR behaviour |
| short | 1.2 s phrase | short input |
| long | 30 s | duration, memory, bench |
| sweep | 100 Hz–3.5 kHz sine sweep (not speech) | band limits |

## Local-only sources (not committed, not redistributed)

| Source | Licence | Use |
|---|---|---|
| Codec 2 `raw/` samples hts1a, hts2a, kristoff, ve9qrp_10s, fetched at the pinned commit by `research/codec2/fetch.sh` | LGPL-2.1 test vectors of the Codec 2 project | real-speech comparison (LOCAL-REFERENCE-SAMPLE) |
| Owner recordings in `tools/audio-lab/recordings/` | owner's own; consented; local only | listening tests (RECORDING_SCRIPT_HE.md / _EN.md) |

No Hebrew speech is in the corpus (no licensed, consented Hebrew sample was available). The Hebrew recording script
fills that gap with the owner's own recordings. No voice cloning or text-to-speech of real people is used.

## Committed audio examples

`docs/development/ui-previews/phase22a/audio/`: `original.wav` (demo_male), `codec2_3200.wav`, `codec2_1600.wav`
(reference backend), `codec2_3200_radio_fixed_point.wav`, `codec2_1600_radio_fixed_point.wav` (radio-fx). They were
produced by the lab's real pipeline (`scripts/make_gallery.py`) from the synthetic item; none is substituted audio.

# FP2.1: audio quality research and HD voice feasibility

Base: `integration/field-preview-2` at `dba1767`. Research only: no firmware, modem, gateway or frontend change, no
new RF mode, nothing flashed, transmitted or deployed. Labels: **HOST** (computed on an x86 computer),
**SIMULATION** (the DM32 transmit chain reproduced in software), **HARDWARE** (only the operator's earlier calls;
nothing was measured on a radio or a Pi in this work).

## Summary

- The main cause of the metallic sound that can be reproduced offline is **Codec2 3200 itself**. Gain, limiter and
  mic filter cost much less, and no post-processing on the Pi wins the loss back.
- The DM32's fixed-point pitch estimator is a **smaller, second cause**: it disagrees grossly with the float encoder
  on 4.5 % (Hebrew) and 8.2 % (English) of voiced frames.
- Within the 3200 bit/s payload no tested alternative is better than Codec2 3200.
- IMBE 4400 scored best of the low-rate codecs on clean speech, but it does not fit an M17 voice frame: it needs a
  private, non-interoperable mode.
- **Nobody has listened to these samples under blind conditions yet.** All quality figures below come from STOI and a
  speech recogniser.

## 1. Where the metallic sound can come from

The three RSP1B calls (463/463 frames) used only the DM32's **transmit** side; the decoding was libcodec2 on the Pi.
So DM32 playback and receive buffering cannot explain what was heard there.

| Suspect | Evidence | Verdict |
|---|---|---|
| Codec2 3200 model | Same speech, no codec vs codec: STOI 0.896 → 0.750, Hebrew CER 15 → 28 % | Primary (SIMULATION) |
| Fixed-point pitch | Float encoder: Hebrew CER −4.9 points (95 % interval −7.7 to −1.8), English −0.2 (no difference) | Secondary, modest |
| Mic filter, gain, limiter | `tx_no_codec` already loses against the source; no full-scale samples at normal simulated level | Not the timbre. Real mic level **not measured** |
| Microphone and acoustics | No clean or raw capture from the radio exists | **Unknown** |
| Decoder post filter | Off: STOI +0.019, CER unchanged. Strong: worse | Not a fix by these metrics |
| TX buffer underrun | The radio then sends a fixed silence frame, which the receiver counts as good | Not excluded by 463/463. The tool reports `silence_frames_mid_call` for a `.c2` file |
| TX encoder drops | A 20 ms skip leaves no mark in the bits | Only visible in `m17v.tx_dropped` / `tx_underruns` |

Earlier work this agrees with: `docs/development/VOICE_QUALITY.md`, `docs/phase22a/`,
`docs/phase22c/LIMITER_STUDY.md` (shouting can still cause decoder overshoot).

## 2. Run it on your own recordings (oldsdr)

In a clone of this branch on the Pi. The first run needs network, `git`, `cmake`, a C compiler, `python3-venv`, and
`ffmpeg` for `.ogg`. Later runs are offline. **Not yet run on a Pi or on real operator recordings** (tried on x86
with a public clip).

The gateway's files are owner-only, so copy the calls first (`.c2` only; the `.ogg` next to it is the same call):

```bash
mkdir -p ~/fp21-calls && sudo sh -c 'cp /var/lib/m17link-gateway/vehicle/voice/*.c2 "$1"/ && chown "$2" "$1"/*.c2' sh ~/fp21-calls "$(id -un)"
```

```bash
tools/audio-lab/fp21/fp21_oldsdr.sh ~/fp21-calls
```

For a clean phone or PC recording (8 to 48 kHz WAV), which simulates the whole chain and computes STOI:

```bash
tools/audio-lab/fp21/fp21_oldsdr.sh --kind source ~/fp21-clean
```

The output is a new folder `fp21-results/<time>/`: `index.html` (blind, level-matched, rate 1 to 5, then Reveal) and
`report.json`. Originals are opened read-only and their SHA-256 is checked. Nothing is uploaded. A `.c2` from the
gateway also contains the receiver's concealment for lost frames.

## 3. Results

16 clips (8 Hebrew, all male; 8 English, 4 female and 4 male), Whisper large-v3-turbo as a machine listener.
All conditions: [`results/tables.md`](results/tables.md). Paired differences with intervals:
[`results/compare.md`](results/compare.md).

| Condition | STOI | CER he | CER en |
|---|---:|---:|---:|
| source | – | 12.0 | 2.1 |
| DM32 chain without codec | 0.896 | 15.3 | 3.1 |
| **current** (fixed encoder, Pi decoder) | 0.750 | 28.2 | 4.3 |
| float encoder | 0.753 | 23.4 | 4.1 |
| IMBE 4400 | 0.758 | 22.6 | 5.0 |
| MBE 2400 | 0.742 | 34.2 | 5.4 |
| Codec2 1600 | 0.713 | 56.1 | 12.6 |
| Opus 6k / 12k (file) | 0.761 / 0.873 | 32.3 / 16.8 | 4.3 / 3.5 |

How much to trust this: the recogniser already makes 32 % word errors on the **clean** Hebrew source, and 8 clips per
language are few. Read a difference as real only when `compare.md` shows an interval that excludes 0. STOI is weak
for comparing vocoders, which do not keep the waveform. PESQ and ViSQOL were not used.

### Speech enhancement on the Pi

CPU is x86 HOST time per second of audio, **not Pi time**.

| Candidate | Added latency | CPU ms/s | Result on decoded speech |
|---|---|---:|---|
| EQ (warm, presence) | 0 | ~5 | No measurable change. Taste only |
| Gated AGC + soft limit | 0 | 1.4 | STOI slightly lower. Useful for loudness, not clarity |
| Normalize | whole file | 2.3 | Level only |
| Limiter −3 dBFS | 2 ms | 2.1 | Protection only |
| Spectral denoise | 32 ms | 1.7 | No gain |
| RNNoise | 20 ms | 261 (mostly Python overhead) | **Harmful**: CER +10 (he), +11 (en) points |

Before the encoder (this would have to run on the radio): presence EQ showed a hint of a Hebrew gain (−3.6 points,
interval includes 0). Denoisers gave no dependable gain, also in 10 dB babble, and RNNoise there destroyed some
clips (the recogniser invented text). IMBE was not tested in noise.

## 4. Codecs, and ways to get better voice

| Option | Fits 128 bit / 40 ms? | Interoperable with M17? | RF bandwidth | Latency | Note |
|---|---|---|---|---|---|
| Codec2 3200, better fixed-point pitch | yes | **yes** | same | same | Modest gain at best |
| Codec2 1600 + data | yes | yes (standard mode) | same | same | Clearly worse speech |
| MBE 2400 | 96 bit used, 32 spare for FEC | no | same | same | Not better than Codec2 3200 |
| IMBE 4400 | **no** (176 bit). Yes only without LICH | no | same | same | See below |
| Other bitrates of Opus, live | no | no | far wider | — | Not an M17 voice option |
| Opus store and forward, Pi or phone | packet mode | app level only | same per burst, longer airtime | whole message plus airtime | 10 s of speech: at least 12 s airtime at 6 kbit/s, 24 s at 12 kbit/s (rough) |

**IMBE 4400 frame (paper design, not built):** 176 voice + 16 FN + 4 flush = 196 bits, convolutional code → 392,
punctured to the 368 bits left when the 96-bit LICH is dropped. Code rate 0.533 (today 0.544) and the same 4800
sym/s, so the same bandwidth. Costs: no late entry, no embedded callsigns after the start, no other M17 radio or
reflector can decode it, and the bit-error behaviour is untested.

**Store and forward** can sound much better, but only between Pi or phone endpoints. It conflicts with the current
product decision of no stored voice on the handheld.

**Not evaluated:** AMBE+2 (the radio's proprietary vendor blob), LPCNet (neural, floating point, about 1.6 kbit/s)
and Lyra V2 (TensorFlow Lite, 3.2 kbit/s). The two neural codecs are not plausible on the C-SKY core.

## 5. Resources on the DM32

Standalone C-SKY `ck803s` links and ARM soft-float instruction counts from qemu ([`results/cost.tsv`](results/cost.tsv),
`cost/measure.sh`). The time column scales third-party hardware timings of c2fx by instruction ratio: an order of
magnitude, **not** a C-SKY measurement.

| Codec | Encode / decode flash | Static RAM (bss) | Stack | Instructions per 20 ms enc / dec | Time per 20 ms enc / dec |
|---|---|---|---|---|---|
| c2fx 3200 (today) | 16.1 / 12.9 KB | 6.5 / 5.8 KB | 924 / 800 B | 384k / 773k | 5.7 / 14.7 ms (third party, hardware) |
| MBE 2400 | 13.2 / 14.5 KB | 2.9 / 3.4 KB | 1036 / 748 B | 198k / 144k | ~2.9 / ~2.7 ms |
| IMBE 4400 | 11.3 / 14.1 KB | 2.9 / 3.4 KB | 908 / 920 B | 169k / 142k | ~2.5 / ~2.7 ms |

- CPU and stack look feasible for MBE and IMBE. Flash and RAM were **not** checked by adding them to the firmware
  image, and Codec2 must stay for normal M17, so they come on top. The audio task had 1,620 B of free stack.
- A float Codec2 encoder is not proposed for the radio. Only the fixed-point estimator would be improved.
- A transmit EQ is a few biquads, estimated near 3k instructions per 20 ms (not measured).

## 6. Listening set

Open [`listening/index.html`](listening/index.html) from the clone (offline): 4 sentences, Hebrew and English, 8
versions each, all level matched to the same speech level. Rate first, then press Reveal; do not open `key.json`
before. Speech is from [FLEURS](https://huggingface.co/datasets/google/fleurs) (CC BY 4.0), see
`listening/ATTRIBUTION.md`.

## 7. Candidates for supervised hardware evaluation

**First, a measurement that needs no new firmware.** The FP2 Preview image has the Audio Test. With the operator
present: note its raw peak and limiter count at normal and loud speech, record a few calls on the Pi, run the tool on
the `.c2` files and check `silence_frames_mid_call`. Where the debug link is available, also read `m17v.tx_underruns`,
`tx_dropped` and the mic level counters. This decides whether level or buffering add to the codec sound.

1. **Better fixed-point pitch estimation in c2fx.** The only option that keeps full M17 interoperability and is
   backed by a measured difference (Hebrew only). Gain is at most the float-encoder gap.
2. **IMBE 4400 as a private experimental mode**, DM32 to DM32 or to a matching decoder. Best chance of a different
   sound and cheap in CPU, but its measured lead over Codec2 3200 is within the noise here. Run the listening set
   first, and continue only if people clearly prefer it.
3. **Presence EQ before the encoder.** Interoperable and nearly free, with weak evidence. Worth one blind A/B.

Not recommended: RNNoise or other denoising on the Pi, Codec2 1600 for quality, post filter changes.

## 8. Proposed plan

| Step | Work | Continue only if |
|---|---|---|
| 0 | Operator: run the tool on existing calls, blind-rate `listening/index.html`, do the measurement above | — |
| 1 | HOST: compare c2fx and float pitch per frame on the operator's clean recordings; fix offline, with tests, as an upstream c2fx change | Gross pitch errors fall clearly and no clip gets worse |
| 2 | HOST: presence EQ variants on operator recordings | Listeners prefer it blind |
| 3 | Decide on IMBE: patent and licence review, frame spec, bit-error simulation against today's mode | Listeners prefer IMBE and the review allows it |
| 4 | Supervised hardware A/B under the usual RF rules, in a separate task and branch | Owner approval |

Open before anything ships: MBE/IMBE patent and licence review (not assessed here; the RadioFoundry code is MIT with
ISC tables from mbelib), and the c2fx table licence question (IR-22A-6).

## 9. Reproduce

```bash
tools/audio-lab/fp21/build.sh
```

```bash
python research/fp21-audio-quality/fetch_corpus.py
```

```bash
python research/fp21-audio-quality/evaluate.py
```

```bash
python research/fp21-audio-quality/compare.py
```

```bash
research/codec2/fetch.sh && firmware/scripts/fetch_toolchain.sh && research/fp21-audio-quality/cost/measure.sh
```

```bash
python -m pytest -q tests/audio-lab/test_fp21.py
```

```bash
python -m pytest -q research/fp21-audio-quality/test_native.py
```

`evaluate.py` additionally needs `faster-whisper` and `pycodec2` and downloads the model once; `--no-asr` skips it.
`cost/measure.sh` needs `gcc-arm-linux-gnueabi` and `qemu-user`. Third-party sources are fetched into ignored folders
and are not committed.

# Pre-codec processing candidates (Phase 22A.6)

Implemented only in the lab (`tools/audio-lab/audiolab/processing.py`); nothing reaches firmware. Study:
`research/audio-lab/results/processing_study.md` (`run_studies.py processing`), backend reference float, inputs
**SYNTHETIC**, STOI against the clean speech for noisy/clipped items. Evidence: **HOST/SYNTHETIC**; every
conclusion below needs **human listening** before it informs firmware.

## Results summary (mean over 8 items × 2 modes; ΔSTOI vs unprocessed codec output)

| Candidate | mean ΔSTOI | worst case | Latency | State (C est.) | ops/sample | Radio suitability |
|---|---|---|---|---|---|---|
| DC removal | +0.002 | −0.012 (high_volume 3200) | 0 | 8 B | 3 | Trivial; harmless. Upstream `hpf1` already covers it |
| High-pass 120 Hz | −0.004 | **−0.105 (clipped 1600)** | 0 | 16 B | 5 | Good on noise (+0.015 office); **harmful after clipping without headroom** (filter overshoot re-clips) |
| Low-pass 3.4 kHz | +0.002 | −0.017 | 0.25 ms | 32 B | 10 | Little effect: Codec 2 models ≤ 4 kHz anyway. Not worth the cycles |
| Normalisation (whole file) | +0.050 | −0.040 (noise_floor) | needs whole file | 0 | 1 | Only for stored recordings; gains come mainly from the clipped item (+0.27) |
| AGC | +0.039 | −0.035 (noise_floor) | 0 | 24 B | 3 | Helps hot/clipped input (+0.19); neutral on normal speech; on near-silence it raises noise. Needs a gate (it has one) |
| Noise reduction (spectral) | +0.006 | −0.017 (low_volume 3200) | 32 ms | ~4.2 KB | ~60 + FFT | SNR estimate +3–4 dB on office noise but **no STOI gain**; slightly harms quiet speech; musical-noise risk; RAM cost high. **Not recommended** for the radio now |
| Silence gate | −0.005 | −0.056 (noise_floor 1600) | 0 | 8 B | 2 | Cuts soft word endings; Codec 2 already quiets pauses. Not recommended |
| Soft limiter | +0.003 | −0.009 | 0 | 0 | 4 | Cheap safety net |
| Look-ahead peak limiter | 0.000 | −0.023 | 2 ms | 80 B | 20 | Prevents full-scale input; pairs with HPF/AGC |
| Preset "conservative" (DC, HPF, peak limiter) | +0.015 | −0.009 | 2 ms | ~100 B | ~28 | **Recommended baseline**: never clearly worse, helps noise |
| Preset "voice" (DC, HPF, AGC, soft limiter) | +0.043 | −0.012 | 0 | ~50 B | ~15 | Recommended for stored voice messages and hot microphones, listening required |
| Preset "noisy" (+ NR) | +0.043 | −0.017 | 34 ms | ~4.3 KB | ~90 | Not better than "voice"; costs RAM and latency |

Python time per audio second is reported per stage in the study (0.03–15 ms/s on x86; ranks cost only).

## Where processing made things worse

1. **High-pass after clipping** (clipped item, ΔSTOI −0.10): a flat-topped waveform through a high-pass filter
   overshoots past full scale and clips again at the int16 conversion. Any filter placed after a gain stage needs a
   limiter after it — the "conservative" preset orders DC → HPF → peak limiter for this reason.
2. **Noise reduction on quiet speech** (low_volume, −0.017): the minimum-statistics estimate partly follows the speech.
3. **Gate and AGC on near-silence** (noise_floor, −0.035 to −0.056): they shape noise that the codec would otherwise
   hide; STOI on noise is not meaningful anyway, but this is the case where "processing" adds audible pumping.
4. **LSD rises with normalisation and AGC** (+2.4 to +6.7 dB) purely because the level changed: a metric artefact,
   not degradation (see QUALITY_METRICS.md).

## Fixed-point output saturation (related finding)

With hot input the radio's c2fx/c2x1600 decoder output reaches 0 dBFS (0.05–0.06 % of samples clipped on the clipped
item; 0.005 % on Codec 2's `kristoff` sample) while the float reference stays ≈ −1 dBFS. A target active level around
−20 dBFS with a −1 dBFS peak ceiling before encoding (AGC + limiter) avoids this in the lab. Whether the radio's
upstream `miclimit` already gives enough headroom is **NOT VERIFIED**: it needs the on-radio measurement in
HARDWARE_VALIDATION_PLAN.md (H-22A-3).

## Recommendation

- Firmware (future, after listening and hardware checks): keep the upstream mic HPF/limiter; consider adding only a
  look-ahead or soft limiter so codec input never reaches full scale. **Do not** add spectral noise reduction or a
  gate now.
- Stored voice messages: normalise + soft limit before encoding is cheap and helps quiet or hot recordings.
- Everything here is lab-only until a firmware session takes up IR-22A-3.

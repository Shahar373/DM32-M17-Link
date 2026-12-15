# Audio architecture: firmware (read-only) and the Phase 22A lab

Evidence labels: HOST, SIMULATION, SYNTHETIC, HARDWARE. Facts about the firmware come from the audit
([CODEC_AUDIT.md](CODEC_AUDIT.md)); nothing in `firmware/` was changed in this phase.

## 1. The radio's audio path (as built today, read-only)

```
 mic ─► RadioFoundry mic_gain / hpf1 / miclimit (upstream) ─► 8 kHz int16, 20 ms blocks (audio task, 6,144 B stack)
     ─► c2fx_encode (3200, 160 samples)  or  c2x1600_encode_half x2 (1600, 2 x 160 samples)
     ─► 8 B per codec frame ─► M17 stream frame (40 ms, 16 B: 2 x 3200, or 1600 + 8 B data) ─► modem ─► RF

 RF ─► demod ─► M17 frame ─► c2fx_decode / c2x1600_decode_half (lost frame: concealment) ─► speaker path (upstream)
```

- All codec memory is static (`radio_m17_static_codec_t`, ~7.9 KB `.bss`), no heap.
- No resampler or AGC in this repository's firmware code; gain and limiting are RadioFoundry's.
- On-radio diagnostics: golden CRCs, DebugLink codec bench keys, C1a views (overlay 0005/0007/0008/0100).

## 2. The lab (new, host only)

```
 WAV file / demo corpus / browser microphone (explicit consent)
     │  wavio.read_wav: PCM 8/16/24/32, float 32/64, EXTENSIBLE; stereo → mono; clear errors
     ▼
 resample.resample → 8 kHz (Kaiser-windowed sinc, cut-off 0.9 x 4 kHz, ~80 dB stop band)
     │
     ├─► [optional] processing.apply: DC, HPF, LPF, NR, gate, normalise, AGC, soft/peak limiter
     ▼
 codecs.run_codec (3200 and/or 1600), backend:
     reference   libcodec2 1.2 float (pycodec2 wheel; Windows x64 + Linux, no compiler)
     system      a system libcodec2 via ctypes (fallback)
     radio-fx    c2fx 1.0.0 + c2x1600: the firmware's own fixed-point code, built locally (build_native.sh)
     ref-pinned  reference Codec 2 at the pinned commit c7d739e (same native build)
     │   frame padding, 2 tail frames, flush, decode-failure count, per-frame timing
     │   alignment by the nominal codec delay (below)
     ▼
 metrics.describe / compare / spectrogram ──► report JSON ──► browser UI (A/B, waveform, spectrogram)
                                                         └─► export: WAVs + report.{html,md,json}
```

Server: Python standard library only (`http.server`), bound to 127.0.0.1, Host and Origin checks, CSP `default-src
'self'`, no outbound connection, sessions in memory (at most 8), files written only on Export or on an explicit
"keep recording" choice.

## 3. Delays used for alignment (HOST, measured on isolated synthetic voiced bursts)

| Backend | 3200 | 1600 | Basis |
|---|---|---|---|
| reference (float) | 160 samples (20 ms) | 160 samples (20 ms) | median of 10 burst centroids: 157 / 150 |
| radio-fx (c2fx / c2x1600) | 320 samples (40 ms) | 480 samples (60 ms) | c2fx.h documents 320 for 3200; median 324 / 471 |

These are the decoder-output lags behind the encoder input when each frame is decoded as soon as it is encoded. They
exclude framing (collecting 20/40 ms before encoding) and any transport. The lab reports "algorithmic latency" = frame
length + this lag (3200 ref 40 ms, 1600 ref 60 ms, 3200 fx 60 ms, 1600 fx 100 ms).

## 4. Findings about the implementations (HOST)

1. **Reference decoder noise is process-global.** libcodec2's `codec2_rand()` keeps one `static unsigned long next`
   (`src/sine.c:652`) for every instance in the process, so reference decoder output depends on what ran before.
   Encoder output is deterministic. c2fx keeps the noise generator in each decoder object. The lab's tests compare
   reference runs by bit stream and fixed-point runs by bit stream and PCM.
2. **The three reference paths agree bit-for-bit** (pycodec2's libcodec2 1.2, the system libcodec2 1.2 and the pinned
   `c7d739e` build) on every corpus item tested, for both modes.
3. **c2fx known answer reproduced**: the first 3200 frame after init is `00 00 09 43 9c e4 21 08`, as `c2fx.h` states.
4. **Hot input saturates the fixed-point decoder output.** On the clipped item and on Codec 2's `kristoff` sample the
   radio-fx output reaches 0 dBFS (0.005–0.06 % of samples at full scale) where the reference output peaks at
   −0.8 to −1 dBFS. See [AUDIO_PROCESSING.md](AUDIO_PROCESSING.md) on headroom.
5. **1600 emits low-level noise for digital silence** (peak −42 dBFS radio-fx, −49 dBFS reference; 3200: −62/−57 dBFS):
   the decoders' background-noise synthesis. Expected behaviour, worth knowing when judging "silence".

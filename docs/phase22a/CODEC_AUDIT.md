# Phase 22A.1: Codec 2 audit

Read-only audit of what the repository holds at `develop` @ `237bc1c` (2026-12-15). Nothing in firmware, SDK or
protocol code was changed. Every number below is labelled with the category it was obtained in. **Categories are not
mixed**: an x86 time says nothing about the radio, an ARM instruction count is not a time, a C-SKY build size is not a
run.

Labels: **HOST-x86**, **ARM-PROXY** (qemu-arm, ARMv7-A Thumb-2 soft-float, instruction counts), **CSKY-BUILD**
(csky-elf-gcc 14.2, built, never run), **HARDWARE** (DM-32UV, operator or third party), **SYNTHETIC** (simulation,
estimate or generated signal).

## 1. Codecs and versions

| Codec | Version / pin | Licence | Arithmetic | Where it runs | Pinned in |
|---|---|---|---|---|---|
| Reference Codec 2 (drowe67) | commit `c7d739e5d3b1f3dd90a5324c20e016715c204865` | LGPL-2.1 | float, kiss_fft, `malloc` at create | host only (SDK, gateway, SDR, recordings, research) | `research/codec2/fetch.sh:11`, `tools/scripts/build_codec2.sh:8`, `THIRD_PARTY_NOTICES.md:12` |
| Reference Codec 2 as shipped by distributions / pycodec2 | libcodec2 **1.2** (Debian `1.2.0-2build1`; pycodec2 4.1.1 bundles `libcodec2.so.1.2`) | LGPL-2.1 | float | host | not pinned; used by the Python SDK through `ctypes.util.find_library` |
| c2fx (pskillen) | 1.0.0, commit `d0b42dc98ce030b88d37a3b0f25862b6daa6e848` (the commit RadioFoundry `56417e3e` pins) | MIT, **plus the open 3200 table question (§7)** | fixed point, no libm, no heap | **the radio's 3200 codec** | RadioFoundry submodule; `research/codec2/fetch.sh:9` |
| c2x1600 (this project) | in-tree `research/codec2/c2x1600/` | MIT | fixed point on c2fx 1.0.0 kernels | **the radio's 1600 codec**, behind `CONFIG_M17LINK_C2_1600` (overlay `0005`) | copied by `firmware/scripts/sync_tree.sh` |

Firmware base (`firmware/upstream.lock`): RadioFoundry main `606f3fe3…`, M17 branch PR 1593 `feat/m17` @ `56417e3e…`,
C-SKY toolchain GCC 14.2.0. The firmware is RadioFoundry, not OpenRTX.

Bit compatibility: the reference 3200 encoder output is byte-identical to c2fx's own vectors (CODEC2_NATIVE_RESEARCH §4).
c2fx/c2x1600 decoders are **not** bit-identical to the reference decoder (different arithmetic and synthesis); they
are compatible at the bit-stream level. Correction (Phase 25.1, IR-22B-6): Phase 22A did not re-check encoder
equality on its own corpus. On the lab corpus c2fx's encoder frames equal the reference encoder's on 61.4 % (3200) and
about 50 % (1600) of frames, one frame later, and almost never unshifted
([phase25-1/AUDIO_REVIEW.md](../phase25-1/AUDIO_REVIEW.md) §4).

## 2. Modes, frames, PCM

| | 3200 | 1600 |
|---|---|---|
| Sample rate | 8,000 Hz | 8,000 Hz |
| PCM | signed 16-bit, mono | signed 16-bit, mono |
| Samples per codec frame | 160 (20 ms) | 320 (40 ms) |
| Bits per codec frame | 64 (8 B) | 64 (8 B) |
| Codec frames per M17 stream frame (40 ms, 16 B payload) | 2 | 1, plus 8 B of data (M17 type 3 voice+data) |
| Firmware processing block | 160 samples | 2 × 160-sample halves (`c2x1600_*_half`, bit-exact with whole-frame calls) |
| Encoder look-ahead / delay | 1 frame (20 ms) | 1 frame (40 ms) |
| Decoder overlap-add tail | 80 samples (10 ms), `c2fx_dec_flush` | same kernel |

No other Codec 2 modes are used anywhere in the project (`core/include/m17link/voice.h:5-6`,
`core/src/m17_voice.c:116,124`).

## 3. Audio path in the firmware (read-only)

- **Audio task**: 20 ms blocks, stack 6,144 B, priority 5, time-sliced with the `dmr` task
  (`docs/development/RTOS_TIMING_AUDIT.md:20,32`).
- **Buffers**: all static. `radio_m17_static_codec_t` = scratch (4,504 B decode-only, 5,392 B with encoder) +
  `c2x1600_dec_t` 512 B + union(3200 encoder 1,064 B, 1600 encoder 1,400 B) + a 512 B voice queue. RX+TX 7,816 B
  (NATIVE_RESEARCH §7). Measured `.bss` of `static_codec`: 7,896 B (`docs/memory/BASELINE.md:58`).
- **FFT**: firmware builds c2fx with `-DC2FX_EXTERNAL_DSP` and uses RadioFoundry's `mbe_rfft`/`mbe_irfft`; standalone
  c2fx uses its own 512-point `cfft`. No CMSIS.
- **Gain / limiting (TX)**: upstream RadioFoundry `dsp/miclimit.h`, `hpf1.h`, `mic_gain.c` (referenced by overlay 0005,
  source not in this repository). **No AGC and no resampler** exist in this repository's firmware code; the codec runs
  at the radio's native 8 kHz.
- **Clipping**: c2fx output is bounded to ±32767 by contract (`c2fx.h`); the mic limiter is upstream.
- **Lost frames**: c2fx: repeat 4 × at −3.125 dB per 20 ms, then tail and silence. c2x1600: repeat twice with falling
  energy, then tail and silence.
- **Modem ring** (512 samples / 64 ms) is the demodulator's buffer, not the audio buffer.

## 4. On-radio codec diagnostics (exist in overlays; read-only here)

- Golden CRCs: 3200 PCM `0xa64ba7a2` (`m17BenchTest`, overlay 0005), 1600 first half `0xdf13a4ab`.
- DebugLink keys: `c2.c1600_dec_cycles/mean/crc`, `c2.c1600_enc_cycles/mean`; live `m17link.c1600_dec_us_avg/peak`,
  `enc_us_*`, `c1600_late`.
- C1a views: overlays 0007, 0008 (`c2.dq40/env40/syn40`), 0100 (`m17_c16`), 0102 (RAM FFT profile);
  report tool `tools/diagnostics/c1a_report.py`.

## 5. Historical measurements, by category

### HOST-x86
| What | Value | Source |
|---|---|---|
| Reference 1.2 via Python, 3 s audio, 3200 enc/dec | 5.4 / 3.3 ms | `docs/phase10/VOICE_MESSAGES.md:46-53` |
| same, 1600 enc/dec | 5.1 / 3.1 ms | same |
| 60 s audio, 3200 enc/dec | 106.0 / 66.2 ms | same |
| 60 s audio, 1600 enc/dec | 101.4 / 62.5 ms | same |
| Reference heap per instance (64-bit) | 9,444 B | NATIVE_RESEARCH §5 |
| Instruction shares of 1600 decode | FFT ≈46 %, envelope ≈38 %, rest ≈16 % | `CODEC2_PERFORMANCE_AUDIT.md:31-35` |

### ARM-PROXY (instructions per frame, not time)
| Operation | c2fx / c2x1600 | Reference |
|---|---|---|
| Decode 3200 (20 ms) | 782,184 | 4,453,740 |
| Encode 3200 (20 ms) | 390,809 | 5,205,772 |
| Decode 1600 (40 ms) | 1,570,687 | 9,037,141 |
| Encode 1600 (40 ms) | 780,711 | 10,389,478 |

1600 decode per 20 ms half after the envelope change: 689,522 avg / 724,572 peak (−12.4 %). Reference heap 9,368 B
(32-bit). Source: `research/codec2/results/arm_counts.tsv`, `results/arm_profile/`.

### CSKY-BUILD (text / data / bss, bytes)
| Configuration | -O2 | -Os text |
|---|---|---|
| fx3200 decode only | 15,408 / 20 / 6,072 | 12,112 |
| fx3200 full | 30,866 / 20 / 8,024 | 22,356 |
| fx1600 decode only | 21,024 / 20 / 6,584 | 17,136 |
| fx1600 full | 38,858 / 20 / 10,012 | 29,446 |
| reference full | 47,558 / 116 / 1,180 + 18,736 B heap | – |

Static stack: `c2fx_decode` 800 B, `c2fx_encode` 924 B, `c2x1600_decode_half` 776 B, `c2x1600_encode_half` 1,036 B;
reference `decode_1600` 17,524 B + VLAs (`results/csky_stack.txt`). Firmware image: Codec2 group 34,715 B flash /
7,937 B RAM (`docs/memory/BASELINE.md:58`); static audio-task stack free 1,620 B (`docs/phase16/STACK_REPORT.md:17`).

### HARDWARE
| What | Value | Who / source |
|---|---|---|
| c2fx 3200 decode (20 ms frame) | 14.7 ms avg / 18.7 ms peak; 11.4 ms with IRQs masked | **third party** (c2fx authors, `docs/integration.md` of c2fx), cited in CODEC2_FIRMWARE_STUDY.md:31-42 |
| c2fx 3200 encode | 5.7 / 6.0 ms | third party, same |
| c2x1600 decode, operator C1a | peaks 2,019,202 and 1,543,421 ticks, mean ≈1.21 M ticks | operator, `CODEC2_PERFORMANCE_AUDIT.md:19-25` |
| same, 2026-12-14 report | peak 1,612,464 / mean 1,165,525 ticks; both golden CRCs pass; heap free 6,776 B | operator, `docs/phase11/OPERATOR_HARDWARE_VALIDATION.md:16-29` |

The tick → ms conversion assumes an **unmeasured** 84 MHz counter (24.0 / 18.4 ms peak). The 1600 decode timing on the
radio is **unresolved** (`docs/integration/KNOWN_ISSUES.md` K1; deadline 20 ms per half, target 16 ms). **1600 encode
timing on the radio has never been measured.**

### SYNTHETIC / estimates
- 1600 decode scaled from the ARM proxy: ≈25.7 ms per 40 ms, 16.5 ms peak per half, 32.9 ms worst case (estimate).
- Quality (`research/codec2/results/quality.json`): STOI 3200 ref→ref 0.864, fx→fx 0.868; 1600 ref→ref 0.822,
  c2x1600 0.827. LSD (`VOICE_QUALITY_TABLES.md`) ref→ref 5.86 dB, c2fx 6.00 dB.

## 6. Existing quality tooling and vectors

- Codec golden CRCs: `research/codec2/bench/c2x1600_golden.c:145-150`, `test_c2x1600.c:169`.
- `research/codec2/bench/quality.py` (STOI, log-mel), `pitch_test.py` (Rosenberg glottal pulses).
- `tools/voice_quality/voice_quality.py` + `c2fx_tool.c` (LSD, pitch errors, AWGN air path).
- `tools/recordings/make_recordings.py` (SigMF captures, synthetic vowels).
- `tests/golden/` holds UI screenshots only; `tests/vectors/m17l_vd_vectors.json` is VD framing, not audio.

Phase 22A does not replace these: its lab adds an interactive, listening-oriented layer and its own regression
vectors (`tests/audio-lab/golden/`).

## 7. Licensing

- Reference Codec 2: LGPL-2.1. Used on the host, loaded dynamically (`docs/LICENSES.md:10`). The lab uses it through
  **pycodec2** (BSD-3 wrapper; its wheels bundle `libcodec2.so.1.2` / `codec2.dll`, LGPL-2.1, dynamically loaded,
  replaceable) or through a system `libcodec2`.
- c2fx: MIT, but `src/tables/c2_3200_tab.c` holds values derived from Codec 2's LGPL `dlsp*.txt`; the MIT grant
  requested upstream (drowe67/codec2 issue 81) is unanswered. Paths A–D in `CODEC2_LICENCE_PATHS.md §3`.
  **Consequence for this phase**: the lab's optional fixed-point backend is built locally from the pinned sources
  fetched by `research/codec2/fetch.sh`; no binary of it is committed or distributed.
- c2x1600: MIT (grids written as formulas; `CODEC2_LICENCE_PATHS.md §2` notes this does not by itself settle the
  question).

## 8. Voice message store (prior work)

`firmware/apps/m17l_vmsg.{h,c}`: host-verified prototype, 6,144 B RAM pool, ≤ 8 messages, 15 s at 3200 / 30 s at 1600;
no profile links it (a build check refuses `m17l_vmsg_` symbols). Host container VMSG v1
(`host/sdk/python/m17link/voice_msg.py:10-21`). Phase 22A.8 builds on this:
[VOICE_RECORDING_FEASIBILITY.md](VOICE_RECORDING_FEASIBILITY.md).

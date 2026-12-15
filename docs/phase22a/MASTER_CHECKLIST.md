<!-- SPDX-License-Identifier: MIT -->
# Phase 22A master checklist

Branch `feature/offline-audio-lab`, PR [#7](https://github.com/Shahar373/DM32-M17-Link/pull/7) → `develop` (open,
not merged). Labels: HOST, SYNTHETIC, NOT VERIFIED. Nothing in this phase ran on or connected to a radio or SDR.

## Git and scope

- [x] Branched from up-to-date `develop` (237bc1c); Phase 16.1 integration status read (STATUS.md, HANDOFF)
- [x] Wrote only in `research/audio-lab/`, `tools/audio-lab/`, `tests/audio-lab/`, `docs/phase22a/`,
      `docs/development/ui-previews/phase22a/`
- [x] No firmware, SDK, messaging, storage, protocol, SDR, CI or root-doc change; `firmware/upstream.lock` untouched
- [x] Checkpoints committed and pushed; no force-push; PR opened to `develop`, left open

## 22A.1 Codec audit — [CODEC_AUDIT.md](CODEC_AUDIT.md), [AUDIO_ARCHITECTURE.md](AUDIO_ARCHITECTURE.md)
- [x] Versions, licences, modes, frame sizes, firmware audio path (read-only)
- [x] Historical measurements kept apart: HOST-x86 / ARM-PROXY / CSKY-BUILD / HARDWARE / SYNTHETIC

## 22A.2 Offline audio lab — [AUDIO_LAB.md](AUDIO_LAB.md)
- [x] WAV import (PCM 8–32 bit, float, EXTENSIBLE, any rate → 8 kHz), demo corpus, consented mic recording
- [x] Original / 3200 / 1600 playback, same-position switching, compare, export WAVs + report (JSON/MD/HTML)
- [x] Codec libraries from the repo's pins (radio fixed-point c2fx/c2x1600, reference c7d739e) + pycodec2 for Windows
- [x] No Internet, no cloud; server bound to 127.0.0.1
- [ ] Windows 11 run — **NOT VERIFIED** (no Windows host; Linux with Python 3.12 verified)

## 22A.3 Loopback — [LOOPBACK.md](LOOPBACK.md)
- [x] Record-then-play; optional live monitor gated by headphones + consent; howl guard; mic never automatic
- [x] No audio to the radio; no RF-fidelity claim; on-radio self-listen mode designed (IR-22A-2), not built

## 22A.4 Corpus — [CORPUS.md](CORPUS.md), [RECORDING_SCRIPT_HE.md](RECORDING_SCRIPT_HE.md), [RECORDING_SCRIPT_EN.md](RECORDING_SCRIPT_EN.md)
- [x] 14 synthetic items with provenance; Codec 2 samples used locally only; no voice cloning; no private recordings
- [x] Hebrew recording script (no Hebrew samples available)

## 22A.5 Metrics — [QUALITY_METRICS.md](QUALITY_METRICS.md), [CODEC_COMPARISON.md](CODEC_COMPARISON.md)
- [x] STOI, SI-SDR, LSD, envelope correlation, level/clipping; limitations; no MOS claims

## 22A.6 Processing — [AUDIO_PROCESSING.md](AUDIO_PROCESSING.md)
- [x] 9 stages + 3 presets with quality / cost / memory / latency / artefacts / suitability; where it hurts

## 22A.7 Benchmarks — [BENCHMARKS.md](BENCHMARKS.md), [MEMORY_BUDGET.md](MEMORY_BUDGET.md)
- [x] mean / median / p95 / p99 / max, environment, repeated runs; native C and Python; heap and stack
- [x] No radio-performance claim from desktop numbers

## 22A.8 Voice messages — [VOICE_RECORDING_FEASIBILITY.md](VOICE_RECORDING_FEASIBILITY.md), [STORAGE_INTERFACE.md](STORAGE_INTERFACE.md)
- [x] 5/10/15/20/30/60 s, PCM vs 3200 vs 1600; Phase 18 interface proposal; no TX

## 22A.9 Dashboard and gallery
- [x] Lab UI: waveforms, spectrograms, progress, codec, duration, peaks, clipping, latency, metrics, A/B, export,
      Hebrew/English, dark theme, Windows paths with spaces and Hebrew
- [x] [Gallery](../development/ui-previews/phase22a/index.html): 15 genuine screenshots + codec-output WAVs
- [x] [RESEARCH_DASHBOARD.html](RESEARCH_DASHBOARD.html): self-contained offline research dashboard

## Windows / Linux entry points
- [x] INSTALL / START / TEST / OPEN_AUDIO_RESULTS `.bat` (CRLF) + Linux `.sh`; offline wheelhouse; doctor; selftest
- [x] Hebrew getting-started guide [WINDOWS_GUIDE_HE.md](WINDOWS_GUIDE_HE.md)

## Tests — [TEST_RESULTS.md](TEST_RESULTS.md)
- [x] 133 automated tests pass (Python 3.12 and 3.13); selftest 13/13; no live devices in tests

## Required documents
- [x] MASTER_CHECKLIST, AUDIO_ARCHITECTURE, CODEC_AUDIT, CODEC_COMPARISON, AUDIO_LAB, LOOPBACK, QUALITY_METRICS,
      AUDIO_PROCESSING, BENCHMARKS, MEMORY_BUDGET, VOICE_RECORDING_FEASIBILITY, STORAGE_INTERFACE, TEST_RESULTS,
      WINDOWS_GUIDE_HE, HARDWARE_VALIDATION_PLAN, INTEGRATION_REQUESTS, KNOWN_ISSUES, HANDOFF, REPORT_HE

## Open (needs others or hardware)
- [ ] Owner listening test (H-22A-1); on-radio checks (H-22A-2/3)
- [ ] Root docs entry (IR-22A-1), CI job (IR-22A-5), Phase 18 decision on the storage proposal (IR-22A-4)

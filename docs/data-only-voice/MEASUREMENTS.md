<!-- SPDX-License-Identifier: MIT -->
# Measurements (V2, V3, V4, V6, V11)

Every number comes from `docs/data-only-voice/data/*.json`, produced by
`python -m m17link_dv --out DIR` (voice, ~11 s) and `datavoice/tools/*` on a 4-core x86-64 Xeon 2.1 GHz container.
**HOST / SIMULATION / SYNTHETIC only.** No radio, SDR, Pi or Telegram was involved. Pi 5 timings are not measured.

**Bit-exact is not audio quality.** "Bit-exact" means the received Codec 2 bytes equal the sent bytes (framing, FEC,
modem). Audio columns are objective distances. The stimulus is a deterministic synthetic speech-like signal
(`voice_msg.synthetic_speech`), not human speech. **No MOS and no intelligibility score is computed or implied.**
`lsd_db` is the mean log-spectral distance (100-3400 Hz); 0 = identical spectra. libcodec2's decoder is not
deterministic between instances, so two decodes of identical bits already differ by about 1.7 dB; that is the floor.

## Voice paths (`data/voice_full/report.json`)

| Path | Result |
|---|---|
| A PCM -> Codec 2 -> PCM | 3200 and 1600 produce 400 and 200 B/s exactly. Encode 450x / 485x real time, decode 666x / 625x. LSD vs source ~10.6 dB (a vocoder does not preserve the waveform; waveform correlation is not meaningful) |
| B framing + loss (5 s, 125 payloads) | clean, duplicate, swap: duration 5.00 s, LSD 1.7 dB. Two missing frames: 2 lost, 2 concealed, 5.00 s, 2.8 dB. Burst of 6 missing (240 ms): 5.00 s, 2.3 dB. Interrupted at half: 2.48 s. Encoder bits equal the one-shot `Codec2.encode`: yes |
| C PCM -> M17 -> synthetic IQ -> receiver (75 frames) | 75/75 bit-exact at clean, CNR 20, 14, 10 and **8 dB** (AWGN only, fixed offset: optimistic, not a field channel). Receiver 20-26x real time |
| D OGG/Opus -> M17 -> IQ -> OGG/Opus (5 s) | 125/125 bit-exact, duration error 0 ms, output decodes; LSD vs source 10.8 dB. Latency: OGG decode + plan 109 ms, IQ receive 259 ms, PCM -> OGG 148 ms |
| E golden vectors through IQ | `ref-3200` 151/151, `ref-1600` 152/152, `fx-3200` 151/151, `fx-1600` 152/152 frames bit-exact; vector SHA-256 verified |
| F payloads -> radio fixed-point decoder (c2fx, c2x1600; built on PC) | decodes both modes at 311x / 378x real time, level plausible, LSD vs reference decoder 3.8 / 4.1 dB. Encoders differ byte-wise (0% identical frames): expected for a fixed-point port; both emit valid Codec 2 |

## Recording lengths (Gateway-side conversion, no RF)

| Clip | OGG bytes | M17 payloads | Air time (incl. preamble, LSF, EOT) | Output duration | Error | to_radio | to_telegram |
|---|---|---|---|---|---|---|---|
| 1 s | 3,841 | 25 | 1.12 s | 1.00 s | 0 ms | 66 ms | 90 ms |
| 5 s | 10,975 | 125 | 5.12 s | 5.00 s | 0 ms | 119 ms | 142 ms |
| 10 s | 20,798 | 250 | 10.12 s | 10.00 s | 0 ms | 149 ms | 259 ms |
| 15 s | 30,737 | 375 | 15.12 s | 15.00 s | 0 ms | 186 ms | 350 ms |
| 30 s | 62,123 | 750 | 30.12 s | 30.00 s | 0 ms | 281 ms | 691 ms |

CPU: conversion is dominated by ffmpeg Opus; Python process RSS about 131 MB with numpy and the receiver loaded.
Playout model RAM: 96 B (3 frames x 16 B x 2); a 13-minute synthetic call keeps at most 4 frames held (`test_playout_bounded_for_long_call`).
Missing/duplicate/reordered frame statistics are reported per call by `bridge.to_telegram(...).stats`.

## DATA ONLY (`data/dataonly_throughput_sim.json`, `data/bearer_crossover_model.json`)

The sender and receiver are the C layer intended for the handheld, driven by a virtual clock (60 runs per cell).
At 0 % loss it equals the existing closed-form model (2.53 s for 1000 B on packets, 1.26 s for 400 B).

| Payload | 0 % loss | 2 % frame loss (mean / p95) | 5 % frame loss (mean / p95) |
|---|---|---|---|
| 20 B | 258 bit/s (stream) | 174 bit/s (0.92 s / 3.6 s) | 143 bit/s (1.1 s / 3.5 s) |
| 100 B | 1,026 bit/s | 665 bit/s (1.2 s / 3.7 s) | 383 bit/s (2.1 s / 11.6 s) |
| 400 B | 2,540 bit/s | 1,205 bit/s (2.7 s / 8.9 s) | 596 bit/s (5.4 s / 11.7 s) |
| 1000 B | 3,162 bit/s | 1,364 bit/s (5.9 s / 11.9 s) | 736 bit/s (10.9 s / 26.5 s) |
| 3000 B | 3,803 bit/s | 1,499 bit/s (16.0 s / 29.3 s) | 706 bit/s (34.0 s / 73.5 s) |

**3200 bit/s is the gross DATA ONLY payload capacity, not the useful throughput.** After the 80 ms lead-in, the 4-byte
datagram overhead, APL headers, turnarounds, the acknowledgement and (at 2 % frame loss) retransmissions, a 1000 B
message is delivered at about 1.4 kbit/s. Small messages are dominated by fixed per-transmission cost: 20 B is 0.6 s.

**Finding (model, `bearer_crossover_model.json`): the M17 packet bearer is faster than the DATA ONLY stream bearer for
every payload of 400 B and up at every loss rate tested (0-5 %); the stream ties only at 100 B and 0 % loss.** DATA ONLY
is therefore not a throughput feature. Its remaining advantages: one transmission up to 3836 B without per-fragment
turnaround, and compatibility with stream-only receivers. The router sends everything small to packets.

## C layer resources (`data/c_layer_resources.json`, HOST ESTIMATE, gcc -Os x86-64)

| `APLM_MAX_MSG` | code | RAM: APL RX | APL TX | DATA ONLY RX | worst stack |
|---|---|---|---|---|---|
| 256 B | 2.8 KB | 464 B | 48 B | 288 B | 112 B |
| 512 B | 2.8 KB | 724 B | 56 B | 544 B | 112 B |
| **1024 B (default)** | **2.8 KB** | **1,236 B** | **56 B** | **1,056 B** | **112 B** |
| 2048 B | 2.8 KB | 2,260 B | 56 B | 2,080 B | 112 B |

The two receive buffers need not both exist (one incoming transfer at a time): sharing one buffer gives about
1.3 KB RAM at the default. The RC2 baseline is flash 703,808 B, RAM 176,032 B, UI stack free 640 B
(`docs/post-rc1/HANDHELD_GPS_REPORTING.md` on PR #37). **Nothing in this branch is linked into any firmware image,
so the build baseline is unchanged; the C-SKY flash cost and stack impact of integrating the layer are NOT measured**
(they need the pinned tree and toolchain). The voice features need no new firmware code at all: the handheld plays a
received 3200 stream through the existing upstream c2fx path, and the playout buffer in this branch is a host model.

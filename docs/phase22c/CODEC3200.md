<!-- SPDX-License-Identifier: MIT -->
# Phase 22C: Codec 2 3200 in the Audio Test

- Codec: c2fx 1.0.0 (d0b42dc), the radio's own fixed-point build, called as the voice path calls it (one 20 ms frame
  per block). The test borrows the voice path's codec workspace under the `CODEC_DIAG` lock.
- Take: frames are encoded live during the recording (no PCM kept), 400 B/s, 10 s cap (4,008 B).
- Playback: decoder, plus the encoder's two-frame look-ahead flushed at the stop (PROCESSING).
- Start-up: no click. Frame 0 is the encoder's normal silence frame (000009439ce42108), and decoding it from cold
  peaks at -51.8 dBFS on the worst input (HOST, SYNTHETIC; [STARTUP_CLICK.md](STARTUP_CLICK.md)).
- Level: the decoder overshoots full scale on loud low-pitched speech even though the limiter holds the input at
  -1.4 dBFS (male normal voice: 93 clipped samples in 2.5 s, SYNTHETIC; [LIMITER_STUDY.md](LIMITER_STUDY.md)). The
  statistics screen counts these as "Clipped output samples", and the run screen warns "The playback clipped".
- Bit-exactness: the native engine's 3200 output equals the lab's radio-fx run on the same PCM
  (`test_native_direct_equals_lab_radio_fx`). On-air compatibility is unchanged: the test adds no codec code.

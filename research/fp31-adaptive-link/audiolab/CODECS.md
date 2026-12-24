<!-- SPDX-License-Identifier: MIT -->
# Codecs in the Audio Lab: what they are

Four classes: **radio** = the source files the M17Link firmware compiles; **host** = compatible implementation that no M17Link image runs; **approximation**; **unavailable**.

| Codec | Class | Source | On the DM-32UV today | In the lab |
|---|---|---|---|---|
| IMBE 4400 | radio | RadioFoundry `core/mbe/imbe_*.c` at `56417e3ea166` | HD voice of FP3 | encoder, decoder, concealment |
| Codec2 3200 | radio | c2fx 1.0.0 at `d0b42dc98ce0` | standard M17 voice | encoder, decoder, concealment |
| Codec2 1600 | radio | `research/codec2/c2x1600` + c2fx, byte for byte the files of firmware overlay 0005 | M17 voice + data | encoder, decoder, concealment |
| MBE 2400 | host | RadioFoundry `core/mbe/mbe2400*.c` at `56417e3ea166` | **no M17Link image contains it**; time on the CPU never measured | encoder, decoder, concealment |

Nothing here is an approximation. A codec that does not build, or whose self-test differs from the stored fingerprint, is shown as unavailable and cannot be chosen.

**The same as the radio:** integer C code from the pinned commits, checked by SHA-256 per file. GCC and the compiler used on Windows give the same bits and samples (self-test with losses). IMBE's lost frames are passed as
`core/m17hd/m17hd_voice.c` passes them. One 40 ms radio frame lost = 40 ms of speech lost in every codec.

**Not the same as the radio:** no microphone, microphone gain or filters, limiter, loudspeaker, RF, modem or real-time load. The code runs on a PC, and no output was compared with samples taken from a radio. The machine scores in
`research/fp21-audio-quality` decoded Codec2 with the floating-point reference; the lab uses the radio's fixed-point decoder, so those tables and this lab are not the same measurement.

**Level.** Speech enters every codec at -26 dB active level. Each codec then gets one fixed gain per clip, taken from its loss-free output, and its lossy versions get the same gain. Nothing is compressed, filtered or repaired.
If a version would clip, all versions of that clip get quieter together.

**Losses.** `isolated`: exactly the stated share, never two in a row. `burst`: runs of 5 frames (200 ms) nearest to 10 %. `random` (open comparison only): the stated share anywhere. The pattern is the same for all codecs.

**Licences.** Nothing fetched or built is in this repository or passed on. RadioFoundry: MIT, tables from mbelib under ISC. c2fx: MIT, with an open question on table values from Codec 2 (LGPL-2.1). The patent review of the MBE family
is open; see `docs/PRIOR_EVIDENCE.md`. The built-in clips are FLEURS, CC BY 4.0, already in `research/*/listening` with their attribution.

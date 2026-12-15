# Memory (Phase 22A.7)

## Measured in this phase (HOST x86-64, `al_bench` with a malloc counter and a painted thread stack)

| Impl | Mode | Heap (create) | Heap peak (run) | Static state if placed statically | Stack: baseline / encode / enc+dec |
|---|---|---|---|---|---|
| c2fx | 3200 | 7,408 B = the lab's handle (`calloc` of the state struct) | 7,408 B | encoder 1,064 + decoder 412 + scratch 5,392 B | 6,312 / 6,312 / 6,312 B |
| c2x1600 | 1600 | 7,408 B (same handle, union) | 7,408 B | encoder 1,476 + decoder 512 + scratch 5,392 B | 6,312 / 6,312 / 6,312 B |
| reference c7d739e | 3200 | 30,748 B (+7,408 handle) | same | heap only | 14,456 / 20,072 / 20,360 B |
| reference c7d739e | 1600 | 30,748 B (+7,408 handle) | same | heap only | 14,456 / 20,104 / 23,128 B |

Reading the stack column: the baseline is a thread that opens and closes the codec without coding a frame; on
x86-64/glibc it already touches 6.3 KB, more than c2fx needs, so **the host method cannot resolve c2fx's stack** (the
C-SKY static analysis — 776–1,036 B per call — remains the figure that matters). The reference needs ≈ 5.6 KB (encode)
to ≈ 8.7 KB (1600 decode) above its baseline, and `codec2_create` itself ≈ 8 KB.

The reference heap measured here (30,748 B per instance on x86-64 at `c7d739e`) is larger than the repository's
earlier figure (9,444 B per mode, NATIVE_RESEARCH §5). The method differs (this counter sees every `malloc` during
`codec2_create`, including FFT configs and buffers for both analysis and synthesis); the discrepancy is recorded in
KNOWN_ISSUES (KI-22A-6), not resolved. It does not affect the radio, which does not use the reference.

## Buffers per frame (exact)

| | 3200 | 1600 |
|---|---|---|
| Input PCM | 160 × 2 = 320 B | 320 × 2 = 640 B (firmware: 2 halves of 320 B) |
| Output PCM | 320 B | 640 B (2 × 320 B) |
| Bits | 8 B | 8 B |

## Radio budget context (from the audit; not re-measured)

Firmware `static_codec` 7,896 B `.bss`; codec group 34,715 B flash / 7,937 B RAM; audio-task stack 6,144 B with
1,620 B static free; runtime heap free 6,776 B (HARDWARE, operator). Any on-radio feature from this phase (voice
recording, self-listen) must reuse these buffers: see VOICE_RECORDING_FEASIBILITY.md and LOOPBACK.md.

## The lab itself

Measured: peak RSS 119 MB for a full analysis (both codecs, metrics, spectrograms) of the 30 s item, which took 2.9 s.
Sessions are capped at 8 in memory; codec working memory is negligible beside NumPy's.

<!-- SPDX-License-Identifier: MIT -->
# Phase 22C: buffer ownership

| Buffer | Size | Where | Owner | Lifetime |
|---|---|---|---|---|
| Recording pool `at_pool` | `CONFIG_M17LINK_AUDIO_TEST_POOL` (8192 B) | `.bss`, `m17l_atest.c` | audio task in READY..PLAYING, UI task otherwise | Wiped at enter, clear, every new recording and leave. Never written to flash. |
| Engine context `m17l_adiag_t` | 408 B (CK803S) | inside `m17l_atest_t` (static) | as the pool | |
| Glue context `m17l_atest_t` | static, in `m17link_atest_ui.c` | `.bss` | UI task (fields the audio task writes are behind the seqlock) | |
| Codec workspace | existing `static_codec` in `radio_m17.c` | `.bss` | lent while the test holds `CODEC_DIAG` | Shared with calls; the lock makes the use exclusive. No new codec RAM. |
| `cb_diag_pcm[160]` | 320 B | `.bss`, `m17Voice.c` | audio task | The encoder input after HPF and limiter, one block |
| Run screen text | 64 B + 64 B | UI task stack | UI task | per draw |

No heap is used anywhere (the object files have no `malloc` or `free`: `test_glue_reaches_no_radio_heap_file_or_network`).
No audio is written to flash, the settings store, the codeplug, the debug link or the host link. The telemetry
(`m17l_atest_tlm_t`) carries counters and levels only, never samples.

## Why there is no permanent PCM buffer

10 s of 16-bit PCM is 160,000 B, about 76 % of the radio's RAM. The pool therefore holds compressed takes: Codec 2
frames (3200: 4,008 B for 10 s; 1600: 2,008 B) or A-law (8 KB/s). PCM16 is offered only when the pool holds at least
1 s of it (16 KB). With the default 8 KB pool, "Original recording" uses A-law and says so on the screen and in the
menu ("A-law 1.0 s"). Nothing switches format silently.

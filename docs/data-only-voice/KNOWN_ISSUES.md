<!-- SPDX-License-Identifier: MIT -->
# Known issues and remaining blockers

1. **No hardware evidence for any voice claim.** M17 voice DM32 <-> Gateway is not established; do not claim it.
2. **Synthetic stimulus.** The fixtures are a synthetic speech-like signal, not human speech; objective figures only.
   Perceptual quality, intelligibility and noisy-room behaviour are unmeasured.
3. **AWGN-only channel.** 0 % frame loss at CNR 8 dB says nothing about multipath, fading, frequency drift or a real
   DM32 modulator (deviation, filtering). Real recordings are needed (Session 3 requirement doc).
4. **libcodec2 decoder is non-deterministic** between instances: identical bits give PCM differing by ~1.7 dB LSD. Tests
   compare bits for exactness and spectra for audio.
5. **Opus encoder:** `ffmpeg` with `libopus` is preferred; the native experimental `opus` encoder works (`-strict -2`)
   but is lower quality. `pi_check.py` reports which one the Pi has.
6. **c2fx vs reference encoders differ byte-wise** (0 % identical frames); both decode each other's frames. Which one the
   DM32 uses to encode (c2fx 3200) matters for the Gateway's decoder expectations only in quality, not in validity.
7. **DATA ONLY is not faster than packets** in the model; it is not a throughput feature.
8. **C layer limits:** one reassembly slot; fragment before fragment 0 is dropped; a new message evicts the old partial;
   <= 64 fragments; uniform fragments only (what `Endpoint` sends; a different fragmenter would be rejected as malformed).
9. **Reliability policy is Session 1's:** retries, TTL and immediate ACK (F7) are open there.
10. **Cable path:** the DM32 data line is also the PTT line; one direction at a time and no host writes during a call.
    Unverified on the DM32. Stream TX through the cable ends at 10.5 s; 30 s voice goes by IQ (Gateway radio backend).
11. **Firmware resource costs of the C layer: cross-compiled ARM proxies only** (Cortex-M4 Thumb-2: ~2.2 KB code, <=104 B
    stack, 788-4380 B RAM depending on `APLM_MAX_MSG`; `data/c_layer_resources.json`). The real C-SKY GCC 14.2.0 build and
    the firmware link are NOT measured (firmware session owns `firmware/_work`; IR-S4-3). UI stack margin 640 B must be
    re-measured with `m17_stack` after any integration.
12. **PR #23 (Gateway) is still open**, so the Gateway integration could only be specified, not exercised.
13. `tools/audio-lab/build_native.sh` downloads the pinned Codec 2 sources (network); path F is skipped without it.
14. **Multipath 200 us at 0.7 amplitude (SYNTHETIC) decodes no stream** (100 us at 0.5 and flat fading 5-100 Hz are fine).
    Asserted as a limitation in `tests/datavoice/test_e2e.py`. A dropout of 1 s splits a call into two partial streams; an
    interrupted transmission (no EOT) still yields the part that was on the air (48/100 frames in the sweep).
15. **F7 is a proposal.** `dataonly/f7.py` models it (SIMULATION); no firmware implements it and Session 1's own reliable
    messaging implementation was not found in any branch. Re-validate when F7 lands.
16. **Gateway voice service was not exercised** (PR #23 open); the end-to-end chains use `bridge.to_radio/to_telegram`,
    the functions the Gateway is meant to call.

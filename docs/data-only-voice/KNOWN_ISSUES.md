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
11. **Firmware resource costs of the C layer are unmeasured** (host estimates only). UI stack margin 640 B must be
    re-measured with `m17_stack` after any integration.
12. **PR #23 (Gateway) is still open**, so the Gateway integration could only be specified, not exercised.
13. `tools/audio-lab/build_native.sh` downloads the pinned Codec 2 sources (network); path F is skipped without it.

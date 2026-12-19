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
9. **Reliability policy:** PR #40 (`docs/protocol/RELIABLE_MESSAGING.md`, contract 1.0, `CONFIG_M17LINK_RELIABLE`, off by default,
   in no shipped profile) now defines it for VD text; `dataonly/f7.py` models that contract. APL (large transfers) keeps its own
   selective ACK; one message has exactly one owner.
10. **Cable path:** the DM32 data line is also the PTT line; one direction at a time and no host writes during a call.
    Unverified on the DM32. Stream TX through the cable ends at 10.5 s; 30 s voice goes by IQ (Gateway radio backend).
11. **C layer cost on the firmware's own CPU and toolchain** (csky-elf-gcc 14.2.0, `-mcpu=ck803s -Os`, fetched with the
    pinned `fetch_toolchain.sh`): **2,376 B code, 88 B worst stack, 2,332 B RAM at `APLM_MAX_MSG=1024`** (788 B at 256).
    **Compiled object only: not linked into any firmware image, not run on a radio.** The integrated stack/flash impact
    (UI task margin 640 B in `m17link-preview-next`; `m17_stack` / stack gate) is the firmware session's measurement (IR-S4-3).
12. **The Gateway (PR #23) is still open;** this PR is validated against its tree in an isolated worktree (CI job `integration`),
    not against develop.
13. `tools/audio-lab/build_native.sh` downloads the pinned Codec 2 sources (network); path F is skipped without it.
14. **Multipath (SYNTHETIC), diagnosed:** a 2-ray channel with delay near one symbol (208 us at 4800 sym/s) and echo amplitude
    0.7 is inter-symbol interference the receiver has no equaliser for. It depends on the echo phase (200 us / 0.7: perfect at
    135 deg, nothing decoded at 0 deg) and not on noise (45 dB CNR does not help). 0.3 keeps >= 88 % of frames at every delay
    tried, 0.5 >= 64 %. 200 us is a 60 km path difference: not a vehicle-gateway scenario. A decision-feedback or
    sync-word-trained equaliser would be the SDR session's work (IR-S4-7); `data/multipath_map.json` (96 cells) is the evidence.
    **One wrong frame was delivered in 96 cells x 50 frames** (300 us / 0.7 / 180 deg): an M17 stream frame has no CRC, so FEC can
    mis-correct under extreme ISI. For voice that is one 40 ms click; for any use that needs integrity, use packet/APL (CRC).
15. **The reliable-messaging firmware (PR #40) is host-tested only** (86 + 19 checks, ASan/UBSan; 706,120 B flash / 176,688 B RAM
    for `m17link-preview-reliable`, measured by that PR). Nothing was transmitted. The model in `f7.py` follows its document and its
    header constants (test against the real header in CI); it is not the firmware code.
16. **Gateway defects found by running its real adapter (not fixed here; the Gateway tree is not ours):**
    **G-1** in codec mode 1600 `core/voice_engine.py` hands 16-byte payloads to a modulator that wants 8-byte codec frames:
    a 2 s message goes on air as 100 frames (4 s), every other frame zero (patch: `patches/gateway-voice-engine-1600.patch`;
    mode 3200, the default, is correct). **G-2** (inbound VD dedup key without CRC: a restarted handheld reusing an id lost the new text) was found against PR #23 at
    `212ec`... and is **fixed in `feature/gateway` 824dc91** (key now includes the CRC; the test is a normal test). G-1 remains and is `xfail(strict)`.
    The same head implements the contract's Gateway roles (`core/reliable.py`: 6 s linear window, <= 3 copies, 0.4 s ack delay, one retry owner,
    receiver role, off by default, simulator only); its defaults equal the model's constants (tested).
17. **Digital-zero gaps (no noise at all) between two calls defeat the passband floor estimator of PR #34** at some gap lengths
    (0.3 s, 0.6 s): the second call arrives untrusted. A real channel always has noise; the tests use a noisy gap. SDR session to confirm.
18. **A received voice call is never "played on the handheld" as far as the Gateway can know**, and the radio->Telegram direction
    keeps only what the receiver trusted: untrusted frames are concealed.

<!-- SPDX-License-Identifier: MIT -->
# Voice messages (store and forward)

A voice message is recorded or imported on the gateway (or in the Studio), encoded with **Codec 2**, wrapped in a
small **VMSG** container and sent as an APL file transfer. The far end checks the container's CRC-32 and decodes it.
This is a host-side feature: it does not touch the radio's own real-time voice path. Code:
`host/sdk/python/m17link/voice_msg.py` (shared), `gateway/m17link_gateway/voice.py`,
`studio/m17link_studio/voice_view.py`.

Decision 3.3: **Codec 2 3200 is the default**; 1600 is selectable. (The radio's 1600 timing issue is a hardware
question and does not affect these host-encoded messages.)

## Codec and container

- Codec 2 via the reference `libcodec2` (LGPL-2.1), loaded at run time with ctypes (not linked, not shipped). The
  gateway reports voice as unavailable when the library is missing.
- 3200: 160 samples (20 ms) -> 8 bytes per frame. 1600: 320 samples (40 ms) -> 8 bytes per frame.
- Input: any PCM WAV, 8/16/24/32-bit, mono or stereo, 8-48 kHz, 0.2 s to 60 s; converted to 8 kHz mono 16-bit.
- VMSG v1 (big-endian, 24-byte header): `magic "VMSG"`, version, codec (libcodec2 mode), flags (bit 0: synthetic),
  frame bytes, duration (ms), frames, payload length, CRC-32 over header bytes 0-19 plus the payload.
- Test audio is a small formant synthesizer (`synthetic_speech`), never a recording of a person, and such messages
  carry the synthetic flag.

## Sizes and air time

Computed by `voice_msg.estimate()` (exact container sizes; air time is the packet air time of each fragment, without
acknowledgements, retries or gaps, so the real time on air is longer):

| Length | 3200 bit/s: bytes / fragments / air s | 1600 bit/s: bytes / fragments / air s | PCM (8 kHz 16-bit) |
|---|---|---|---|
| 3 s | 1 224 / 2 / 2.2 | 624 / 1 / 1.2 | 48 000 |
| 5 s | 2 024 / 3 / 3.7 | 1 024 / 2 / 1.9 | 80 000 |
| 10 s | 4 024 / 5 / 7.2 | 2 024 / 3 / 3.7 | 160 000 |
| 15 s | 6 024 / 8 / 10.8 | 3 024 / 4 / 5.4 | 240 000 |
| 30 s | 12 024 / 15 / 21.3 | 6 024 / 8 / 10.8 | 480 000 |
| 60 s | 24 024 / 30 / 42.6 | 12 024 / 15 / 21.3 | 960 000 |

Compression: about 40:1 at 3200 and 80:1 at 1600 against 8 kHz 16-bit PCM.

### Encode and decode time

Measured on the **x86_64 development container** (4 CPUs, Python 3.13, system libcodec2 1.2). These are **not
Raspberry Pi numbers**: measure on the Pi 5 before relying on them. Each value is the median of 5 runs on synthetic
speech; times are in milliseconds, encode / decode.

| Length | Codec2 3200 (enc / dec ms) | Codec2 1600 (enc / dec ms) |
|---|---|---|
| 3 s | 5.4 / 3.3 | 5.1 / 3.1 |
| 5 s | 8.9 / 5.5 | 8.3 / 5.2 |
| 10 s | 17.6 / 11.1 | 16.6 / 10.4 |
| 15 s | 26.4 / 16.7 | 25.0 / 15.6 |
| 30 s | 53.0 / 33.2 | 50.4 / 30.9 |
| 60 s | 106.0 / 66.2 | 101.4 / 62.5 |

Both scale linearly, at about 1.8 ms of encode per second of audio on this machine. Even if the Pi 5 is several
times slower, encoding stays far below the air time of the result, so codec CPU is not the bottleneck: the radio
link is.

## Transfer

The container is an APL file (kind voice): fragments, a bitmap of what arrived, selective resend, resume on retry.
Like every transmission it needs the gateway's authorization and Host TX on the radio. The ACKs a receiving gateway
sends are transmissions too: without Host TX they wait (409 `not_armed`). In simulation (`demo-check`, tests) the
container arrives byte-equal, including over a 25 % per-packet loss channel with one resume.

On receipt: the CRC-32 is checked; a damaged container is kept as a file, marked rejected with the reason, and never
decoded or played.

## Where

- Dashboard: Voice page (list, play decoded audio, upload a WAV, synthetic test message, size and air time estimate).
- API: `/api/v1/voice`, `/voice/estimate`, `/voice/synthetic`, `/voice/{id}/wav`, `/voice/{id}/vmsg`.
- Studio: the "Voice messages" tab (3200 or 1600, import a WAV or make a synthetic message, size and air time,
  CRC and decode check, export the VMSG or the decoded WAV, open a received VMSG, hand it to the Files tab).
  Offline only.

## Not done

- Recording from a microphone in the browser (upload a WAV instead).
- Any measurement over a real radio link.
- Quality scores (no PESQ/POLQA here); listen and judge.

# Voice messages: record, send as data, play (Phase 14)

> **SUPERSEDED for RC2 (2026-12-18).** The operator decided that the DM32 stores **no** voice messages: no recording,
> inbox, history, stored playback or flash allocation. Voice reaches the handheld as an ordinary live M17 transmission and
> persistent voice lives on the Gateway and in Telegram. See [data-only-voice/ARCHITECTURE.md](../data-only-voice/ARCHITECTURE.md).
> The study below is kept as history; its sizes remain correct, its proposal is not a requirement.

Status: **feasibility study.** Nothing implemented.

## 1. Idea

Record a short clip on the radio (or in Studio), encode it with Codec2, send the encoded bytes as a DATA ONLY
datagram or an APL file transfer, store it at the receiver and play it on demand. Unlike live voice, a voice message
survives a busy or absent receiver and can be retransmitted.

## 2. Sizes (exact, from the codec bit rates)

| Length | Codec2 3200 (400 B/s) | Codec2 1600 (200 B/s) | DATA ONLY frames (1600) | Air time, one datagram (1600) |
|---|---|---|---|---|
| 3 s | 1200 B | 600 B | 38 | 1.6 s |
| 5 s | 2000 B | 1000 B | 63 | 2.6 s |
| 10 s | 4000 B | 2000 B | 126 | 5.1 s |
| 15 s | 6000 B | 3000 B | 188 | 7.6 s |
| 30 s | 12000 B | 6000 B | — (> 3836 B, needs APL) | ≈ 15.4 s + ACKs |

Frames = ceil((n+4)/16), air ≈ 0.08 s + frames × 0.04 s (DATA ONLY framing in docs/development/DATA_ONLY_STUDIO.md).
A single datagram holds 3836 B: **1600 up to 19.1 s, 3200 up to 9.5 s.** DATA ONLY carries 400 B/s of payload, so a
3200 message airs in about its own length and a 1600 message in half of it. 1600 is the sensible choice.

## 3. Constraints on the radio

- RAM: the c1a profile leaves ≈ 29.6 KB; a 10 s 1600 clip is 2 KB, 30 s is 6 KB. A fixed 6 KB clip buffer is
  possible only after measurement on the target profile (no dynamic allocation).
- Storage: the app flash storage backend is disabled (docs/architecture/STORAGE.md), so clips are RAM-only and lost
  on power-off until a storage region is allocated and verified.
- CPU: encoding 1600 costs ≈ 6.1 ms per 40 ms frame (511,526 cycles at 84 MHz); recording does not overlap TX, so
  it fits. Playback decode ≈ 14.4 ms mean per frame, also fits.
- Codec2 licensing (docs/development/CODEC2_LICENCE_PATHS.md) applies exactly as for live voice.

## 4. Proposed format

`VMSG v1`: magic `VM`, version, codec id (1600/3200), frame count, then raw Codec2 frames. Sent as DATA ONLY data
type `voice-message` (application id inside the payload, since the stream type stays 1). Receipt via the existing
Messenger receipt path. Studio first: record from the PC mic, encode with the M17Link Core's Codec2, send over the
DATA ONLY tab, play at the other side. Then the radio, after CR-001/CR-005 and a RAM measurement.

## 5. Open questions

Push-to-record UX on the keypad; maximum length (proposal 15 s = 3000 B, one datagram); whether received clips play
automatically (proposal: no, play on demand).

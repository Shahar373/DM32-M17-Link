<!-- SPDX-License-Identifier: MIT -->
# Architecture: voice bridge, DATA ONLY and routing (Session 4)

## 1. Product decision (RC2): no stored voice on the handheld

The operator decided that **the DM32 stores no voice messages**. The handheld must not get: persistent voice storage,
a voice inbox or history, stored-audio playback, recording files, external-SPI-flash allocation for voice, or a buffer
holding a complete recording. Voice is streamed through bounded temporary buffers. Persistent voice, playback history
and audio files belong to the Raspberry Pi Gateway and Telegram. Unchanged: text messaging (including Hebrew) and
normal live M17 voice.

Consequences recorded in the repository:
- `docs/architecture/VOICE_MESSAGES.md` (Phase 14 study), the `m17l_vmsg` prototype, overlay 0306 and the stored-voice
  parts of the Phase 18B storage work are **no longer RC2 requirements**. Nothing was deleted; they carry a
  superseded banner. Integration-request rows M06 and S05 are annotated, not edited.
- Voice from Telegram reaches the handheld as an **ordinary live M17 voice transmission** (Codec 2 3200). The operator
  presses nothing: the radio plays any received stream through its existing path.

## 2. Voice, both directions

```
DM32 -> Telegram
 mic -> Codec 2 3200 -> M17 stream (RF) -> Gateway receiver (Pluto/SDR, or the DM32 cable's KISS port 2)
   -> frames (frame number, 16 B)           [m17link_sdr ModemReceiver + VoiceAssembler: order, EOS, loss]
   -> PlayoutBuffer (depth 3: dup, late, reorder, lost slot)     [datavoice playout.py]
   -> StreamDecoder (Codec 2, conceal 2 x 40 ms then mute)       [streamcodec.py]
   -> PCM 8 kHz mono -> OGG/Opus (ffmpeg) -> Telegram sendVoice  [bridge.to_telegram, audio.py]

Telegram -> DM32
 Telegram voice (OGG/Opus) -> ffmpeg -> PCM 8 kHz mono          [audio.decode_to_pcm]
   -> trim silence, remove DC, normalise (cap +12 dB), clipping/length checks   [bridge.to_radio]
   -> StreamEncoder (one codec state, <= 40 ms buffered) -> 16 B payloads
   -> Gateway radio backend (M17Modulator.voice_iq, scheduler, TxGate)   [Session 2/3, unchanged]
   -> RF -> DM32 speaker (existing upstream c2fx playback)
```

Rules the code enforces: limit 30 s (Gateway-configurable, `max_seconds`), `too_long`/`silent`/`empty`/`undecodable`/
`too_short` are refused with a machine reason, over-limit can optionally truncate; the decoder never waits for a lost frame
(a slot is declared lost when `depth` newer frames are waiting); no speech-to-text or text-to-speech anywhere.

**Modes.** Telegram -> radio uses 3200 (mode A, standard M17 voice, plays on every M17 radio). 1600+data is used only for
the operator's own PTT transmissions that carry VD reports; the bridge supports it (`mode=1600`) because the Gateway may
receive it.

## 3. Delivery semantics (never overclaimed)

`reliability.Delivery`: `GATEWAY_RECEIVED` < `SUBMITTED_TO_RADIO` < `TRANSMITTED` < `APP_DELIVERED` (data only) <
`PLAYED_ON_HANDHELD`. The last is **never produced for voice**: the handheld sends no playback receipt and the system
cannot observe it. Voice is not retransmitted after an uncertain delivery (the Gateway's `DELIVERY_UNKNOWN` state stays
terminal); the operator asks Telegram to send again.

## 4. Five channels kept apart (router)

| Channel | Carries | Standard M17? |
|---|---|---|
| M17 packet | short text (SMS 0x05), VD packets (position, battery, status, telemetry, receipts), APL fragments up to 822 B | yes (SMS), M17Link (VD, APL) |
| M17 voice | live voice, Telegram voice | yes |
| M17 voice + data | VD slots riding the operator's own 1600 PTT | M17 voice frames with M17Link data |
| M17 DATA ONLY | APL fragments or a single datagram up to 3836 B in a type-1 stream | M17 stream, M17Link payload |
| M17Link application protocols | VD, APL, the `0xA1` application envelope | no |

`router.route(kind, size, confirm, ...)` is conservative: **short text, position, battery, status and telemetry never go
through DATA ONLY**; data over one packet uses `transport_model.choose`, which (see MEASUREMENTS.md) prefers packet+APL at
every loss rate tested. The wire formats are untouched: APL v1, VD v1, DATA ONLY datagram (`u16 len | data | CRC-16`).

## 5. Half-duplex and PTT (nothing bypassed)

Single frequency, half-duplex; no full duplex work. This branch **sends nothing**: it produces payloads and consumes
frames. Transmission stays behind the Gateway's `TxGate` (admin arming, budgets, device readiness), `RadioScheduler`
(channel verdict blocks TX when unknown or stale) and the DM32 line rules (`docs/post-rc1/GATEWAY_VOICE_HANDOFF.md`:
one direction at a time on the cable; the data line is the PTT line; no host writes during a received call). Voice has
priority over data and GPS in the scheduler contract below; an interrupted data transfer resumes through APL
`QUERY`/`resume()` (partials are kept 600 s) and an interrupted voice call simply ends (EOS or 1 s silence).
The handheld's PTT is the operator's: no function in this branch can key a radio.

## 6. Standalone DATA ONLY: what stands in the way and what is built

See [DATA_ONLY_STANDALONE.md](DATA_ONLY_STANDALONE.md).

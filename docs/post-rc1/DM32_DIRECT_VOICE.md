<!-- SPDX-License-Identifier: MIT -->
# DM32 direct digital voice over the host cable (host side)

Status: **SIMULATION and SYNTHETIC audio only. HARDWARE_UNVERIFIED.** Both directions are **off by default** (`radio.dm32.voice_rx`,
`radio.dm32.voice_tx`). Nothing here changes firmware, touches a radio, keys RF or reaches the real Telegram.
Background: [VOICE_OVER_CABLE.md](VOICE_OVER_CABLE.md), [GATEWAY_VOICE_HANDOFF.md](GATEWAY_VOICE_HANDOFF.md), [SESSION_HOLD_AND_PTT_LINE.md](SESSION_HOLD_AND_PTT_LINE.md).

## 1. Audit: what existed, what was missing

| Piece | Before | Now |
|---|---|---|
| Voice engine (`core/voice.py`, `voice_engine.py`): Codec 2 3200/1600, OGG, loss records, dedup by `raw_id`, Telegram forward | done | reused unchanged |
| SDK client: parses port 2 into `RxLsf` / `RxStream` / `RxLoss`; `send_stream` pacing | done | reused |
| SDK `Messenger`: only read the VD data half of a stream | partial | `stream_event` hook (raw events) and `process_rx()` (read, never write) |
| `Dm32SerialBackend` RX voice | **missing** (`rx_voice=False`, events dropped) | `voice_rx.py`: stream -> one `RxFrame("voice")` |
| `Dm32SerialBackend` TX voice | **missing** (refused) | `voice_tx.py` + `_transmit_voice`: segments, gates, result check |
| Line discipline, session tracker, arming, TX gate, half-duplex | done | untouched; voice obeys them |
| Firmware | RX forward on port 2, host stream TX, `SESSION_HOLD` (overlay 1630) exist | **no change needed or proposed** |

## 2. Capability matrix

| Capability | Gate | Default | Offline result | Hardware |
|---|---|---|---|---|
| Path A: field voice -> Telegram (3200, 1600) | `dm32.voice_rx` and firmware bit `RX_STREAM` | off | pass: 1/5/15/30/60 s, both modes, exact duration, 0 loss, tail known | unverified (H2) |
| Loss: measured (frame numbers), inferred (decoder), lead (lower bound), tail unknown | always reported | n/a | pass | n/a |
| Missing / duplicate / late / bad-CRC frames | | n/a | pass: slot kept, counted once, untrusted never played | n/a |
| Missing EOS, loss frame, new LSF, cable disconnect | close once, `tail_unknown` true | n/a | pass | unverified |
| Length bound 125 s, memory | 3125 frames x 16 B = 50 kB per stream | n/a | pass (peak 175 kB at 60 s incl. bookkeeping) | n/a |
| No duplicate Telegram voice | unique `raw_id` per stream and boot + service dedup | n/a | pass | n/a |
| Text and GPS during/after a call | line discipline unchanged | n/a | pass | unverified (H7, H8) |
| Unsupported firmware (no `RX_STREAM`) | `voice_rx_ready()` says why | n/a | pass: ignored, counted, visible in `/health` | n/a |
| Call over 30 s without `SESSION_HOLD` | `session_limit_suspected` flag | n/a | pass | unverified |
| Path B: Telegram voice -> radio, any length | `dm32.voice_tx`, `tx_enabled`, TX gate, armed radio, firmware `TX_STREAM` + `VOICE_3200`/`VOICE_1600` | off | pass: 2 s (1 segment), 12 s (2 segments), bit-exact at the simulated field receiver | unverified (H4) |
| 1600 voice on the air | needs `VOICE_1600` bit; the documented firmware never advertises it | refused | planner tested | firmware item |
| Persistent audio on the DM32 | none: the Gateway's own files only | n/a | n/a | n/a |

## 3. How the host-side path works

**Path A.** The radio forwards a received stream on port 2: LSF, then 26-byte frames (frame number, EOS bit, 16 B), then EOS or a
0-byte loss frame. `Dm32VoiceRx` places frames by number (reusing the SDR `VoiceStream` and its span rules), repeats a lost frame once then mutes
(timing kept), and delivers one `RxFrame` per stream with the receiver's own `frames_missing`, `duplicates`, `out_of_order`, `frames_untrusted`, `frames_lead_missing`,
`tail_unknown`, `end_reason`. `VoiceService` already turns that into measured/inferred loss and OGG. A stream ends at: EOS (tail known), loss frame,
1.0 s idle (`voice_idle_close_s`), a new LSF, cable loss, or 125 s (bounded; the rest is counted, not stored). Every end except EOS means the tail is unknown and the record says so.

**The read problem found on the way.** While the radio sends, the line rule forbids any write, and the pump skipped `process()` altogether, so
received frames sat unread in the SDK queue until the call ended (then arrived as one burst, after the idle timer had fired). The pump now calls `Messenger.process_rx()` in that state **only when
`voice_rx` is on**: it drains events and writes nothing (`_on_event` only queues what it owes). With `voice_rx` off the behaviour is byte-for-byte as before.

**Path B.** `VoiceService` already produces Codec 2 frames and queues a `TxFrame("voice")` behind the scheduler and TX gate. The backend plans segments of at most
`max_tx_seconds` minus margin (about 9.9 s), each with its own LSF and EOS, and sends each with the SDK pacer (40 ms deadlines, 3 frames lead). Before every segment it checks the strict
arming rule (no call in progress, rights not lapsed, a current armed status). After every segment it waits for the radio's own result (`sent` / `sent with zero-filled frames`; anything else fails). A failure
ends the message: **nothing is resent automatically**, and the report says how many segments aired.

## 4. The 30-second session limit

The radio closes the session 30 s after the host's last frame and lapses host-TX rights then. Polling during a call to hold the session is unsafe on the shared PTT/data line, so:

* **Firmware with `SESSION_HOLD` (bit 11):** the radio holds a quiet host's session while it forwards a call (to 300 s past the 30 s). The host reads, writes nothing, sends one keepalive about 100 ms after the call ends. The 60 s case needs no host action. Host TX needs a fresh operator arm afterwards (already enforced by `SessionTracker`).
* **Firmware without it:** the radio stops forwarding at 30 s. The host sees silence, closes the stream at 1.0 s idle and records `session_limit_suspected` with `tail_unknown`. The audio up to the cut is delivered, never extended. Nothing is polled. Remedy: use firmware with bit 11.
* **No host session timer is added and the host timeout is not bypassed.**

## 5. Firmware contract (nothing to build; what the host relies on, to verify on hardware)

1. Port 2 receive: LSF (30 B), frames of 26 B with correct frame number and EOS bit, 0-byte frame when the signal is lost; only trusted frames forwarded.
2. Capability bits `RX_STREAM`, `TX_STREAM`, `VOICE_3200` (and `VOICE_1600` only when really supported), `SESSION_HOLD`.
3. Host stream: LSF then paced frames; the radio ends it at `max_tx_seconds` or an 80 ms underrun; GET_STATUS v3 reports `stream_result` for the last stream, stays `none` while it drains.
4. After a stream, the radio's armed state: **unknown whether one confirmation covers several segments.** The host re-checks `armed` before each segment and stops if it is lost, so a 12 s message may stop after segment 1 and the operator must confirm again. If that is the firmware rule, the proposal is a 10 s TX limit per confirmation raised to the message length (a constant, no RAM, tens of bytes of flash); not proposed unless H4 shows it matters.
5. Resource impact of this change on firmware: **none** (no firmware change). Host: Pi RAM about 50 kB per stream plus ffmpeg during conversion; CPU in the table below.

## 6. Offline validation (synthetic, real Codec 2 and ffmpeg)

```bash
python gateway/scripts/validate_dm32_direct_voice.py --pytest      # table + 3 test files (needs build/core/libm17link.so, ffmpeg, pytest-asyncio)
```

| Mode | Call | Audio out | Missing | Tail unknown | Assembly | End-to-end (frames in -> OGG stored) | Peak memory |
|---|---|---|---|---|---|---|---|
| 3200 | 1 s | 1.0 s | 0 | no | 0.5 ms | 129 ms | 6 kB |
| 3200 | 5 s | 5.0 s | 0 | no | 0.6 ms | 184 ms | 12 kB |
| 3200 | 15 s | 15.0 s | 0 | no | 2.5 ms | 539 ms | 39 kB |
| 3200 | 30 s | 30.0 s | 0 | no | 12.5 ms | 665 ms | 84 kB |
| 3200 | 60 s | 60.0 s | 0 | no | 21 ms | 1167 ms | 175 kB |
| 1600 | 1 / 5 / 15 / 30 / 60 s | exact | 0 | no | 0.4-16 ms | 95-990 ms | 5-151 kB |

Raw numbers: `docs/post-rc1/data/dm32_direct_voice_validation.json`. These are CPU times on the build host, not radio or cable latency (estimate for the cable: 150-250 ms, VOICE_OVER_CABLE section 3).
Tests: `gateway/tests/unit/test_dm32_voice_rx.py` (22), `test_dm32_voice_link.py` (5, real backend + virtual radio), `test_dm32_voice_tx.py` (20).

## 7. Remaining hardware validation (operator, dummy load, in this order; stop at the first PTT or latch)

| # | Step | Pass |
|---|---|---|
| V1 | H1/H2 of VOICE_OVER_CABLE section 10 with `voice_rx` still off | no PTT, no latch |
| V2 | `voice_rx = true`; field handheld speaks 5 s, then 30 s, then 60 s | one Telegram voice each, duration within 0.2 s, `frames_missing` plausible, no host write during the call (`writes_while_radio_sending` 0) |
| V3 | Same on firmware with and without bit 11 | with: 60 s complete; without: `session_limit_suspected` at about 30 s |
| V4 | Text and GPS from the handheld during and just after a call | all delivered; reliable messaging unchanged |
| V5 | Cable pulled mid-call, then reconnected | incomplete voice delivered once; next call fine |
| V6 | `voice_tx = true`, `tx_enabled`, TX gate armed, operator confirms: 3 s Telegram voice to the field radio | SENT, audible, no underrun |
| V7 | 12 s message | does one confirmation cover both segments? Record. If not, decide about the firmware constant in section 5.4 |
| V8 | Measure cable latency each way with an SDR timestamp | record |

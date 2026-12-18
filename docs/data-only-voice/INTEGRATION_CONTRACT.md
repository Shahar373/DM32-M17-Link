<!-- SPDX-License-Identifier: MIT -->
# Integration contract for Sessions 1-3 (V8)

Session 4 touched **no file owned by another session**: everything is new under `datavoice/`, `tests/datavoice/`,
`docs/data-only-voice/`. What follows are interfaces, requests and *proposed* patches (text only, not applied).
Imports are read-only: `m17link.voice_msg`, `m17link.apl`, `m17link.bearer`, `m17link.transport_model`,
`m17link_sdr.{voice,modem_rx,channel,synth}`. Run with `PYTHONPATH=host/sdk/python:sdr:datavoice`.

## Session 2 (Gateway, PR #23, open): voice and Telegram

| Gateway today (`gateway/vgw/m17link_vgw`) | Session 4 module | Contract |
|---|---|---|
| `audio.Converter.to_pcm` (ffmpeg) | `m17link_dv.audio.decode_to_pcm(data, max_seconds)` | same PCM: s16le, mono, 8000 Hz. Passing `max_seconds` truncates inside ffmpeg so an oversized note is never fully decoded |
| `audio.Converter.to_ogg_opus`, `Codec`, `normalize` | `audio.pcm_to_ogg_opus`, `streamcodec`, `audio.normalize` | `normalize`: DC removal, peak -3 dBFS, gain cap +12 dB, quiet clips untouched, clipping counted in `VoicePlan.clipped_input` |
| `core.voice.VoiceService.create` (outbound) | `bridge.to_radio(ogg, mode=3200, max_seconds=cfg.voice.max_seconds)` -> `VoicePlan.payloads` | raises `VoiceRejected(reason)`, reasons `too_long, silent, empty, undecodable`; map to the existing FAILED state with that reason |
| `core.voice.VoiceService.inbound(RxFrame)` | `bridge.to_telegram([(frame_number, payload16), ...], mode)` -> `CallResult.ogg, .seconds, .stats` | feed the assembler's `VoiceStream.frames` (number -> payload); `too_short` (< 0.3 s) means a key click: do not send. `stats` has duplicates/late/reordered/lost/concealed for the evidence column |
| `voice` DB row `evidence` | `CallResult.stats`, `VoicePlan.report()` | store them verbatim (JSON) |
| delivery states CONVERTING, QUEUED, TRANSMITTING, TRANSMITTED, DELIVERY_UNKNOWN | `reliability.Delivery` | same ladder; **never show "played"**; do not auto-resend voice |
| Config `[voice] max_seconds=30, codec_mode=3200` | `max_seconds`, `mode` | already matches the brief (30 s, configurable) |

Proposed patch (Gateway session decides; not applied):
```python
# core/voice.py, outbound conversion (sketch)
from m17link_dv import bridge
plan = bridge.to_radio(ogg_bytes, mode=self.cfg.codec_mode, max_seconds=self.cfg.max_seconds)
frame = TxFrame(kind="voice", voice_frames=plan.payloads, voice_mode=plan.mode, airtime_s=plan.air_seconds)
```
Requests to Session 2: (1) keep TX behind `TxGate`/`RadioScheduler`; this branch never transmits. (2) Give voice the
highest scheduler priority and let a received call pre-empt queued data and GPS. (3) Record the evidence fields above.
(4) Surface `max_voice_tx_seconds` in the UI; the DM32 cable path ends a stream at 10.5 s, the IQ path does not.

## Session 1 (firmware, reliable messaging): `ReliabilityPort`

This session defines **no new acknowledgement scheme**; it consumes what exists (APL v1 ACK bitmap, QUERY, CANCEL, VD
type-6 ack with `acked_id`/`result`) and states what DATA ONLY needs from the shared layer (`dataonly/reliability.py`):

| Need | Existing mechanism used | Open question for Session 1 |
|---|---|---|
| message identity | APL `id:u16` per (source, id); VD `id:u16` | one id space per sender; wrap handling |
| acknowledgement request | APL `ACK_MODE` + `ACK_REQ` on the last fragment of a round; VD `ACKREQ` | VD ack today leaves with the next 1600 voice transmission (not immediate): Gateway request F7 |
| delivery states | `MsgState` -> `reliability.State` (queued, sending, waiting_ack, delivered, sent_unconfirmed, failed, rejected, cancelled, expired) | add `expired` to APL if the shared layer owns TTL |
| duplicate suppression | receiver window: 256 (Python), **8 in `m17l_aplmin`** | agree a minimum for the handheld |
| fragment acknowledgement | selective bitmap, <= 64 fragments in C | none |
| retry limit | `max_retries` (default 4) + QUERY every `ack_timeout` | policy ownership: transport proposes, Session 1 decides |
| expiration | not in APL; Python partial TTL 600 s, C `partial_ttl_ms` | message TTL belongs to the shared layer |
| cancellation | APL `CANCEL`, operator cancel in `TransferScreen` | none |

`m17l_aplmin` exposes only: `aplm_rx_packet` (returns the ACK to send), `aplm_tx_missing`, `aplm_tx_fragment`,
`aplm_tx_on_ack`, `aplm_tx_query_packet`, `aplm_tx_cancel_packet`. All timing, retry counting and expiry stay with the
caller. Proposed firmware hook: see DATA_ONLY_STANDALONE.md section 5 (nothing applied; hot file
`firmware/scripts/build_profiles.sh` would get one new switch). Voice stays real-time: no retransmission of calls.

## Reconciled with PR #40 (reliable messaging, contract 1.0) - retry ownership

| Message | Owner of ack + retries | Everyone else |
|---|---|---|
| Handheld -> station, VD text <= 80 B, ACKREQ, DST | the **sending handheld** (PR #40: 3 copies, same bytes, 6/12/18 s, then UNKNOWN) | a relaying Gateway acknowledges and forwards **once** (dedup key src+id+type+CRC); it never retries the first hop for the handheld |
| Gateway/Telegram -> handheld, VD text | the **Gateway** (`core/delivery.py`: <= `max_attempts` (3), same id, full TX gate each time) | the handheld only acknowledges; firmware never retries a message it received |
| Plain SMS (type 0x05), broadcast, text > 80 B, non-ack-capable station | nobody: sent once, label "sent, no receipt" | no retry anywhere |
| DATA ONLY / large transfer | **APL** selective ACK (`reliability.AplReliability`) | VD acks are not used for it: `f7.Owner` refuses a second owner for the same (originator, id) |
| Voice | nobody (real time; no automatic resend) | Gateway shows "submitted/transmitted"; never "played on handheld" |

Attempts count **on-air copies only**. A busy channel, a busy packet slot or a refusal by the radio is a *deferral* (2 s, <= 30), and the
Gateway's existing radio-failure retry (`messaging.max_attempts`, for a message that never left) must not be added to the ack retries:
use one counter. Delivered = an ack from that station for that id (result 0 or 1); a Bot API acceptance or a transmission is not.
Status of the Gateway tree at `feature/gateway` 824dc91: window 6 s x n, <= 3 copies, 0.4 s ack delay, single retry owner (`reliable_owner`), receiver role
and CRC-keyed dedup are implemented and agree with the contract (simulator only, off by default). Still different: `acknowledged()` accepts
only TRANSMITTING/TRANSMITTED, so a late ack after DELIVERY_UNKNOWN is ignored (PR #40 turns UNKNOWN into DELIVERED).

## Session 3 (SDR): read-only dependency

Used as is: `ModemReceiver` events -> `VoiceAssembler` (`VoiceStream.frames`, `.stats()`), `stream_iq`, `channel`.
Requests: (1) keep `VoiceStream.frames` (frame number -> 16 B payload) a stable public attribute. (2) Add a **voice**
case to `sdr/docs/DM32_IQ_RECORDING_REQUIREMENTS.md`: a recording of a real DM32 PTT call (3200) is the single missing
input for HARDWARE verification of path C/D; `harness._iq_roundtrip` can then replay it instead of synthetic IQ.
(3) The AWGN-only synthetic channel gave 0 % frame loss down to CNR 8 dB; real-channel loss statistics must come from
recordings, not from this branch. (4) PR #34 (noise floor) is unrelated to voice and not required.

## Shared files touched by this session (hot-file list)

`STATUS.md` (one section), `docs/INDEX.md` (one link), `docs/development/INTEGRATION_REQUESTS.md` (appended rows),
`docs/architecture/VOICE_MESSAGES.md` (superseded banner). No `ROADMAP.md`, CI, firmware or gateway change.

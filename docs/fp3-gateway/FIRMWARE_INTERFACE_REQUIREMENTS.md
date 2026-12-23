<!-- SPDX-License-Identifier: MIT -->
# What the gateway needs from the firmware and from HDRAW

For the FP3 firmware session. The gateway (branch `integration/fp3-gateway`) is written against **HDRAW version 1 exactly as documented** in
[RAW_FRAME_INTERFACE.md](../hd-data/RAW_FRAME_INTERFACE.md) and against the KISS control extension in [KISS_INTERFACE.md](../protocol/KISS_INTERFACE.md).
Nothing here was changed in `firmware/`, `host/kiss/` or `hddata/`. Everything below was exercised in SIMULATION only.

## Answer of the firmware session: host contract, revision 2 (23 December 2026)

`docs/fp3/HOST_CONTRACT.md` on `integration/fp3-full-duplex-features` (read at `705eac8`). That branch is not merged here. Its transmit half exists in simulation only.

| Request | Now |
|---|---|
| R1 | specified, and written in the image `m17link-fp3-full`; not run on a radio |
| R2 | offered as `radio_tx=True`, to be taken from the operator's setting. **The gateway does not pass it**: real sending stays locked until the owner decides |
| R3 | declined: HD LIVE voice does not cross the cable. The proposal below is history, and its flag 8 and operations 07 and 93 now mean STATUS_GET and STATUS |
| R4 | STATUS: armed, inhibited, mode, busy, waiting, on air, last burst. The gateway does not ask for it yet |
| R5 | agreed: bit 16 HDRAW, bit 17 HDRAW_TX |
| R7 | open: STATUS has no channel or frequency |

The gateway's HD DATA tests pass with this checkout's `hddata/` and with that branch's. `gateway/tests/integration/test_hd_host_contract.py` holds what is new (a radio that takes
64 frames, a radio's own D1 position) and is skipped until the new `hddata/` is merged. **After the merge, still to do:** ask STATUS_GET before a burst and after a missing
final state; show "HD DATA mode is off on the radio" (reason 10) and the other new reasons in words; the operator's setting for `radio_tx`, if the owner wants it.

## Summary

| # | Request | To | Blocks | Until then the gateway |
|---|---|---|---|---|
| R1 | HDRAW transmit half in the radio (`CAP_TX`), with the existing Host TX arming | firmware | HD DATA from the gateway, and receipts for what it receives | says "receive only firmware", refuses to send |
| R2 | A supervised way to open `HOST_RADIO_TX_ENABLED` | `hddata/` owner | the same, on a real radio | refuses with `host_tx_locked`; no setting can open it |
| R3 | HDRAW kinds and operations for HD LIVE voice (proposal below) | firmware + `hddata/` | HD LIVE through the DM32, both ways | HD LIVE is received by the RSP1B only |
| R4 | `GET_STATUS` during an HD burst: `on_air`, and who keyed | firmware | telling the operator's PTT from our own burst | uses TX_STATE for its own bursts and `on_air` for the rest |
| R5 | Capability bit 16 (`M17L_CAP_HDRAW`) agreed and final | firmware | nothing | does not rely on it; HELLO decides |
| R6 | A HELLO_REPLY whenever TX or arming flags change | firmware | quicker display | sees a change within 10 s (its next HELLO) |
| R7 | The selected channel in `GET_STATUS`: RX and TX frequency in Hz, CAN | firmware | noticing that somebody changed the channel, and refusing to transmit then | shows the configured frequency and says that the radio does not report its own |

## R1: the transmit half, as the gateway uses it

The computer side is `hddata/m17link_hd/rawif.RawHost`, unchanged. The gateway adds these rules, all tested against `rawif.SimRadio`:

1. It sends nothing before a HELLO_REPLY with version 1, 4 soft bits, `CAP_TX` **and** `CAP_ARMED`.
2. It asks its own transmit gate first (enabled in the file, armed by a person, not inhibited, hourly budgets), then takes the channel from the M17 queue.
3. It writes a burst as one block: BEGIN, DATA..., COMMIT, when the serial line rules allow a write.
4. It believes **only TX_STATE**: 1 = accepted by the radio, 2 = on air, 3 = transmitted. Bytes written to the cable count for nothing.
5. DELIVERED needs the other station's COMPLETE answer. Transmitted is not delivered.
6. No final TX_STATE within the burst's airtime + 6 s: the burst may have been on air. The transfer ends UNKNOWN and is never repeated by itself.
7. The cable is pulled or the radio restarts: a transfer in progress becomes INTERRUPTED or UNKNOWN, waiting ones become HELD. Reconnecting sends nothing.
8. PTT on the radio (state 5, reason 7): the burst is over; the gateway stays quiet for 10 s and then asks its gate again, which needs the radio to be armed

**What the radio must therefore guarantee** (already in the contract; these are the ones the gateway depends on): exactly one final state for each accepted
burst; the reason always filled in for *refused* and *aborted*; nothing is keyed after `valid for ms`; a restart forgets the buffer.

**Timing.** After a reception the gateway stays silent until the line has been quiet for 0.4 s. An answer therefore leaves about 0.45 s after RX_END. The present ARQ waits
`0.15 + air(2 frames) + 0.25 + 0.5 s`, so it fits, but with little to spare. Please keep the time from COMMIT to keying below 0.2 s, or tell us the real value.

## R3: HD LIVE is not representable in HDRAW version 1 (declined, kept for the record)

Version 1 knows frame kinds **1 header** and **2 data**, only whole bursts of at most 90 frames, and frames that are complete before COMMIT. An HD LIVE call has
voice frames with another sync word (`0xF7F5`), end words that carry meaning, no known length, and must start before it is finished. The gateway **does not** squeeze voice
into kind 2: a receiver that knows only version 1 would read voice as damaged data.

Proposal, HDRAW **version 1 plus capability flag 8 (`CAP_VOICE`)**. A radio without the flag never sends or accepts any of it:

| Item | Value | Meaning |
|---|---|---|
| HELLO_REPLY flag 8 | `CAP_VOICE` | understands the following |
| Frame kind 3 | voice | 46 coded bytes (or 184 bytes of soft values), sync word `voice` |
| Frame kind 4 | end | the end words were heard; no soft values |
| Op 07 VOICE_BEGIN | burst id u16, prebuffer frames u8, most frames u16, valid for ms u16, two coded header frames | the radio checks arming and channel, keys after `prebuffer` voice frames have arrived |
| Op 08 VOICE_DATA | burst id, first index u16, n × 46 coded bytes, n ≤ 5 | paced by the computer, 40 ms a frame |
| Op 09 VOICE_END | burst id, frames u16 | the radio sends the end words after this frame |
| Op 93 VOICE_LEVEL | burst id, frames waiting u8, frames lost u16 | every 200 ms, so the computer can keep pace |
| Reason 8 | underrun | the next frame was not there in time: the radio ends the call cleanly |

A receiving radio already sends kind 1 for a voice header. It would add kinds 3 and 4 only after RX_ENABLE with body `2` (= data and voice). TX_ABORT, TX_STATE and all other
rules stay. One voice frame each 40 ms is 200 B at the receiver and 50 B at the sender, which the cable carries.

**Alternative that needs less:** forward decoded codec frames instead of soft values: `src, dst, sequence, 2 × 11 bytes IMBE, corrected bits`. The radio decodes the voice frame anyway to play it.

## R2 and other ownership requests

| File | Owner | Asked change | Why not done here |
|---|---|---|---|
| `hddata/m17link_hd/rawif.py` | HD DATA / firmware session | replace the constant by a per-session permission object that only a supervised test can create | a safety lock; not this session's to open |
| `hddata/m17link_hd/session.py` | same | a session class with both halves over a real transport | done as an adapter in the gateway: `radio/dm32/hdtrx.py`; move it if Studio needs it |
| `sdr/m17link_sdr/hd.py` | SDR | `HdMonitor` drops the voice frames | the gateway feeds `HdReceiver` itself and leaves the monitor alone |

## What the gateway shows for each firmware

| Radio says | Page shows |
|---|---|
| no answer to HELLO | "no answer: this firmware may not have the raw-frame interface" |
| flags 0 | "receive only firmware": sending controls off, no receipts |
| `CAP_TX` without `CAP_ARMED` | "waiting for Host TX on the radio's keypad" |
| `CAP_TX` and `CAP_ARMED`, real radio | "transmission through a real radio is locked in this software" (R2) |
| other version or soft bits | "unsupported raw-frame interface", no frames taken |

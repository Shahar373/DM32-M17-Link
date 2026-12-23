<!-- SPDX-License-Identifier: MIT -->
# FP3 host interface contract

For the Gateway, Studio and kit sessions. **Contract revision 4, 2026-12-23.** Owner: the firmware session (`integration/fp3-full-duplex-features`).
A change to anything on this page gets a new revision in the table at the end and is pushed before the firmware uses it.

All of it is in the firmware image and tested with the real firmware code on a computer (`tests/fp3/test_two_radios.py`). **Nothing here has run on a radio.**

## The two images

| Image | HD reception | Any transmission | Use |
|---|---|---|---|
| `m17link-fp3-hd-lab` (commit 36e44c3) | yes | refused by the image itself | regression, recovery |
| `m17link-fp3-full` | yes | yes, by the rules below | RC1 evaluation candidate |

Never decide by the image name. Decide by capabilities.

## What a computer looks at, in this order

1. **GET_INFO capabilities** (KISS, [KISS_INTERFACE](../protocol/KISS_INTERFACE.md)):

| Bit | Name | Meaning |
|---|---|---|
| existing | `TX_PACKET`, `TX_STREAM` | the image can send standard M17 for a computer. Both clear in the lab image |
| 16 | `HDRAW` | KISS port 3 is there |
| 17 | `HDRAW_TX` | port 3 also takes bursts to send. Clear in the lab image |
| 18, 19 | `HDVOICE_RX`, `HDVOICE_TX` (revision 3) | HD LIVE as IMBE frames: [HD_VOICE_SERIAL](HD_VOICE_SERIAL.md). Clear in the lab image |

2. **HDRAW HELLO** ([format](../hd-data/RAW_FRAME_INTERFACE.md)). Version stays **1**. Flags: 1 simulated, 2 can transmit, 4 armed, 8 STATUS_GET is answered, **16 (revision 4) RX_ENABLE 2 is understood**.
   **`max frames` is 64, not 90**, header frames included. Read it, never assume it. A longer burst is refused with reason 5.
3. **STATUS_GET** (new, below) before every burst and about once a second while something is waiting.

Unknown capability bits, flags, operations, states and reasons must be ignored or shown as "unknown", never treated as success.

## Permission to transmit

There is one permission for all host transmissions, the existing one: the computer sends the KISS TX_ARM request, **the operator accepts it on the radio's own keys**, and it lapses 30 s after the
last valid host frame, when the channel changes, when the operator takes it back, or when the radio restarts. HDRAW adds no second way in.

On top of it every burst passes the radio's own checks: TX inhibit, receive-only channel, band, busy channel (CSMA), battery, temperature, time-out timer. HD bursts also need the
operator to have chosen **HD DATA** on the radio. That choice is not stored: after every start the radio is in standard M17.

A computer cannot switch the mode, clear the inhibit or arm itself. It can only ask, and show the operator what to press.

**What ends the permission ends what was handed over** (revision 3): ABORT and TX_DISARM on port 0, the operator's cancel or withdrawal on the radio, a change of the radio's role and the end of the session
take back a standard packet that still waits for a clear channel, a raw burst and an HD call. ABORT leaves the permission. Its result reads ABORTED (GET_STATUS, same packet id).

**The permission needs signs of life** (revision 4). A control request whose number continues the sequence is one. The time since the last one decides what is still sent:

| Sent by the computer | Allowed until | After that |
|---|---|---|
| standard packet, start of a standard stream | 4 s | refused, reason "not armed", and the radio **is** disarmed |
| HD burst (TX_BEGIN), HD call (V_BEGIN) | 12 s | the same |

- After more than 4 s of silence only the **very next** number (+1) counts as the same program. Up to 4 s, +1 to +8 does.
- Stream frames of a running stream, and any HDRAW message within the 12 s, keep the permission alive. They never bring it back.
- The time in which the radio hands over a call, when a computer must be silent, does not count.
- So: one GET_STATUS or PING before a packet after a pause, and one at least every 10 s otherwise. The SDK's messenger and DATA ONLY sender read the status before they send, and its client sends a PING
  after 10 s without a write. A packet written straight to the port after a pause is refused.
- On opening the port send **TX_DISARM, then GET_INFO**. That ends what an earlier program was allowed, whatever the numbers say.

**A new program on the port has no permission** (revision 3). The cable does not tell the radio who is writing. So every control request carries a sequence number that counts up by one, and a **GET_INFO whose
number is not 1 to 8 above the last request's** disarms and drops what waits. Therefore: count the sequence over all control requests, send GET_INFO first after opening the port, and do not send it with a fixed
number as a heartbeat (use PING or GET_STATUS). What this cannot see: a program that is there within 4 s of the last one and writes without
GET_INFO, or one whose first number happens to be exactly the next. The radio cannot tell those from the first program; TX_DISARM on opening is what closes that gap.

**Standard packets are counted when they go on air** (revision 4). Before, a packet counted as sent as soon as it was queued, also when the channel never cleared.

| Event | GET_STATUS |
|---|---|
| taken, waits for a clear channel | packet result 8 (queued), new packet id. No counter moves |
| goes on air | `tx_bursts` + 1 |
| completely sent | result 1 (sent) |
| ended on air | result 7 (the radio ended it), or 3 (aborted) if the computer took it back. Treat both as sent |
| never went on air | `tx_refused` + 1, result 6 with refusal 3 (busy channel; the radio waits 5 s), its inhibit reason, or 10 (another radio reason); result 3 if the computer took it back |

The packet id stays the same through all of that. A second packet offered while one waits is refused with an id of its own, and says nothing about the first. "Sent" is never "received".

**Repeats.** The radio never repeats a computer's packet, burst or call. A computer that repeats a reliable message by itself: at most 3 transmissions in all, the same message id, none after the receipt, none after
an unknown result, and none after ABORT, disarm, a channel change, TX inhibit or a new session. ABORT, disarm and the end of a session also end the automatic repeats of the radio's **own** messages.

## STATUS_GET and STATUS (new in HDRAW 1)

`07 STATUS_GET`, no body. Answer `93 STATUS`, 12 bytes. Later revisions may append bytes; accept a longer body.

| Byte | Field |
|---|---|
| 0 | flags: 1 armed, 2 TX inhibit or receive-only channel, 4 HD DATA mode running, 8 channel busy, 16 a burst is loaded or waits, 32 a burst is on air |
| 1 | radio mode: 0 standard M17, 1 HD LIVE, 2 HD DATA |
| 2 | bursts that can be taken now (0 or 1) |
| 3 | spare, 0 |
| 4–5 | id of the last burst that ended (0 with state 0: none since the session began) |
| 6, 7 | its final state and reason |
| 8–11 | radio milliseconds |

## A burst's life

`TX_BEGIN → TX_DATA… → TX_COMMIT`, then `TX_STATE` accepted (1), on air (2) and **exactly one** final state:

| Final state | Was any of it on air? | What a sender may do |
|---|---|---|
| 3 done | yes, all of it | wait for the other station's answer |
| 4 refused | no | may offer it again later |
| 5 aborted | **perhaps** | treat it as sent: ask the other station (QUERY), do not repeat data |
| 6 expired | no | may offer it again later |
| none arrived, connection lost, radio restarted | **unknown** | ask STATUS_GET; if that does not name the burst: as *aborted* |

"Done" is never "delivered". Delivery exists only as the other station's COMPLETE answer.

Reasons: 0 none, 1 radio busy, 2 channel busy, 3 not armed, 4 burst damaged, 5 too long, 6 no transmitter in this image, 7 the operator took over, **8 host session lost, 9 TX inhibit or a radio
check refused, 10 HD DATA mode is off or no M17 channel, 11 time-out timer, 12 the transmitter failed** (8–12 are new).

- **Cancel:** TX_ABORT with the burst id, at any moment. Before keying nothing is sent; on air the radio stops.
- **Same id and same content again:** not sent. The radio repeats that burst's final TX_STATE. So a computer that repeats a request cannot cause a second transmission. The same id with other content is a new burst.
  A refused or expired burst in between changes nothing about that (revision 4): the radio remembers the last burst that ended **and** the last one of which anything was sent. The same holds for HD calls.
  Start each session with a **random** id, so that a restarted program does not meet its old one.
- **Time limit:** `valid for ms` counts from TX_BEGIN, 10 s at most. Past it: expired.
- **Disconnect:** when the host session ends, a waiting burst is dropped and one on air is stopped (reason 8). After a reconnect the radio is disarmed, nothing continues by itself.
- **PTT:** the operator's key wins over a waiting burst (reason 7). A press **during** a computer's transmission is not seen on the DM32, whose PTT shares the data line ([why, and what ends it](HD_VOICE_SERIAL.md#sending)).
- **One direction at a time:** do not write while the radio hands over a reception, and wait for each answer before the next request ([rules](HD_VOICE_SERIAL.md#one-direction-at-a-time)).
- **TX inhibit** switched on: a waiting burst is dropped and one on air is stopped (reason 9). From revision 4 it also ends a call whose PTT is held.
- **Channel change:** a waiting burst is dropped. The radio changes the channel only after a burst that is on air, so that one ends "done".

## What does not cross this link

| | |
|---|---|
| HD LIVE as audio | Never. As IMBE frames, both ways, from revision 3: [HD_VOICE_SERIAL](HD_VOICE_SERIAL.md) |
| Messages of the handheld's own HD DATA | They appear in the radio's messenger. The computer still gets the raw frames of everything received |
| Two answers to one sender | A computer that answers HD DATA says so: **RX_ENABLE 2** (revision 4; 1 = I only listen). While it said that, is armed and gave a sign of life in the last 12 s, **it** answers and the radio's own receiver stays silent. In every other case the radio answers, if its operator allowed receipts for HD DATA. That is a setting of its own ("Send HD receipts"), **off** at every start |

### Who acknowledges standard messages

A computer that declared the Gateway role acknowledges in the radio's place while it is there. **After 12 s without a valid frame from it the radio acknowledges again** (revision 4; it was 30 s), and the computer
takes over with its next frame. `ack_owner` in GET_DEVICE says who it is now. The role itself still ends with the session, after 30 s.

## Objects

A handheld accepts text up to 80 bytes, a position and telemetry; anything else gets the answer "rejected". A position (kind 2) has 11 or 16 bytes (location versions 1 and 2) or **12: a D1 body, which is what a handheld itself
sends**. Decode it with `objects.position_d1()`. Telemetry (kind 3) is a DT1 body.

## Python

`m17link_hd.rawif.RawHost` follows this page. It refuses to send through a real radio unless it is made with `radio_tx=True`, a literal that the program must take from its operator's setting; the default is `False`. `RawHost.status()`
asks STATUS_GET. `RawHost.answers(on)` says whether the program answers HD DATA now; it sends RX_ENABLE 2 only to a radio with flag 16. With `radio_tx=True` it starts as "yes". **A program that may not send for a
while (its own inhibit, no permission wanted) must say `answers(False)`**, or nobody answers. `station.Station(..., radio_tx=True)` waits for answers as long as a real radio needs.

## DATA ONLY (APL) is something else

Legacy DATA ONLY is a **standard M17** stream or packet with the M17Link application layer. It uses KISS ports 0 and 2 as before, no HDRAW, and no HD mode. A handheld with `m17link-fp3-full`
reads the **packet** form only (raw type 0x00) and answers with a receipt if its operator allows that. The stream form is from computer to computer. Do not name the two alike in a user interface: "DATA ONLY
(M17)" and "HD DATA".

## Revisions

| Revision | Change |
|---|---|
| 4 | Signs of life for the permission (4 s, 12 s). Standard packets are counted on air; results 1, 6 and 7 follow the queued one. RX_ENABLE 2 and HELLO flag 16: who answers HD DATA. The radio takes receipts back after 12 s. The same-id rule holds across refused bursts. TX inhibit ends a call with the PTT held. A host written for revision 3 keeps working if it polls the status at least every 4 s; its HD DATA answers then come **twice** if the operator switched the radio's on, until it says RX_ENABLE 2 |
| 3 | HD LIVE as IMBE frames (new operations 10–15 and A0–A5, bits 18 and 19, reasons 13–15). What ABORT, disarm and the end of a session take back. GET_INFO out of sequence disarms. Rule for repeats. HD receipts are their own setting |
| 2 | nothing changes on the wire. Said clearly: same id *and content*; random first id; TX inhibit and channel change during a burst; D1 positions; DATA ONLY packets and streams; `radio_tx` |
| 1 | first: bit 17, HELLO flag 8, 64 frames, STATUS_GET/STATUS, reasons 8–12, same-id rule |

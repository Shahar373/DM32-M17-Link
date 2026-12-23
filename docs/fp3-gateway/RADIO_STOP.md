<!-- SPDX-License-Identifier: MIT -->
# Stopping the radio

What Disarm, TX inhibit, Cancel and a stop of the service do at the DM32, and what the Gateway may say about it. Finding GW-13 of the independent review.
**SIMULATION. No radio has been stopped this way yet**; hardware steps F1 to F9 are in [HARDWARE_ACCEPTANCE.md](HARDWARE_ACCEPTANCE.md).

## What is sent

| Event | To the radio |
|---|---|
| Disarm, TX inhibit, emergency stop, end of an autonomous session, arming that ran out, stuck-transmitter watchdog | TX_DISARM |
| The service stops, or its connection is closed for "Reconnect" | TX_DISARM, before the port closes; it waits up to 4 s for the answer |
| A new connection of a Gateway that is not armed, or that still owes a stop | TX_DISARM, before anything but GET_INFO and GET_STATUS. This also ends a permission left by a Gateway that crashed |
| Cancel on one message or recording that the radio already has | ABORT; the permission stays |

At the same moment, without waiting for the radio: texts and HD DATA bursts that are still in the Gateway are dropped, a Codec 2 stream ends at its next frame, an HD LIVE call ends.
After a stop the radio's operator has to allow Host TX again.

## When it is "confirmed"

Only when the radio answered the request **and** GET_STATUS, read after it, shows it neither armed nor waiting for permission. In every other case the Gateway says so and repeats the
request every 0.5 to 5 s until it is confirmed. A new arming does not cancel a request that is still owed.

| State | Meaning |
|---|---|
| `confirmed` | as above. For Cancel: the radio answered |
| `pending` | not sent yet. Reason `receiving`: the radio is handing a reception over |
| `unconfirmed` | sent. Reason: `no_answer`, `radio_refused` or `still_armed` |
| `not_connected` | no connection when it was asked. It is sent first when the connection is back; the answer then says that the radio may have transmitted until then |

It is on the page **Radio**, in the answer of `/disarm`, `/inhibit` and `/autonomy stop` in Telegram (which reports a late confirmation too), in the log, as the alert `radio_stop`, and as
`radio_stop` / `radio.stop` in the answers of `POST /api/v1/radio/disarm`, `/radio/inhibit`, `GET /radio` and `/status`.

## What a confirmed stop does not promise

- **Older firmware does not take a packet back** (every image without the capability bits 18 and 19: FP2.1, `m17link-fp3-base`). The radio is disarmed, but a text that it already had can still
  leave within about 6 s. The Gateway shows that as a warning. TX inhibit on the radio itself stops it.
- **A stop during a reception waits for its end**, plus about 0.4 s. The cable's data line is also the PTT line. Writing while the radio is sending latched that line on a similar radio
  until it was switched off, and a latched line is a held PTT ([R17](../fp3/RISKS.md)). A stop that may key the transmitter is not a stop, so this rule was **not** relaxed. A packet that already
  waits in the radio could leave in that gap. Firmware of contract revision 4 waits 1 s after a reception, so the stop comes first ([S3](FIRMWARE_INTERFACE_REQUIREMENTS.md)).
  With older firmware: TX inhibit on the radio.
- **A Gateway that dies** (power, `kill -9`) cannot send anything. The radio's permission ends 30 s after the last word it heard, or when the Gateway is back.

## The message's own state

| What happened | State |
|---|---|
| Still in the Gateway | Disarm: back in the queue, no attempt used. Cancel: CANCELLED |
| In the radio, taken back, revision 4 says that it was never on air | as above |
| In the radio, taken back, older firmware | DELIVERY_UNKNOWN, "the radio took it back": a part may have been on air, and the radio does not say |
| In the radio when the cable went away | DELIVERY_UNKNOWN |

Nothing is sent again by itself.

## "Transmitted" (INT-03)

Up to contract revision 3 the radio counts a packet when it takes it over. It may then wait 5 s for a clear channel and drop it, and says nothing. The Gateway therefore no longer calls this
"reported by the radio":

| The radio says | Shown as |
|---|---|
| taken over, channel clear | TRANSMITTED with the note "the radio has it; this firmware does not report whether it was transmitted" |
| taken over, channel busy | DELIVERY_UNKNOWN |
| final result, revision 4: sent | TRANSMITTED, reported by the radio |
| final result: never got a clear channel | back in the queue, no attempt used |

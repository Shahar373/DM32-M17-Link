<!-- SPDX-License-Identifier: MIT -->
# HD LIVE between the radio and a computer (contract revision 3)

IMBE 4400 frames, not audio, both ways over the programming cable. The computer encodes and decodes. This page belongs to the [host contract](HOST_CONTRACT.md); the operations are those of the Gateway
session's proposal A, with the radio's answers to its questions. **Implemented in `m17link-fp3-full`, SIMULATION and HOST only. Nothing here has run on a radio.**

IMBE's licence is not settled ([RISKS](RISKS.md)). A computer that encodes or decodes IMBE has the same question as the radio.

## One direction at a time

**The DM32's data line is also its PTT line** ([hardware profile](../hardware/HARDWARE_PROFILE.md)). On another radio with the same jack, both directions at once latched the line until a power cycle, and a latched line
reads as a held PTT (RadioFoundry `gotchas.md` 16.5). This has never been tested on a DM32. So these rules are part of the contract:

1. **While a call is received, the computer writes nothing**: from V_RX_START to V_RX_END, on any port. The radio keeps the session open for up to 330 s of that. Permission to transmit lapses after 30 s of silence as always.
   After V_RX_END wait 100 ms, then send V_HELLO and V_RX_ENABLE within 2 s.
2. **While a call is sent, the two take turns**: the radio answers every V_BEGIN, V_DATA and V_END with one V_TX_LEVEL or the final state. The computer sends the next message after that answer, or after 100 ms without
   one. Two units in a message, every 80 ms, leave the line quiet for most of the time. The radio says nothing on its own unless the computer has been quiet for 200 ms.
3. GET_STATUS and other heartbeats rest during both. V_DATA keeps the session open.

## Transport

KISS data frames on **port 3**, as HDRAW: `op, body, CRC-16`, big-endian. HDRAW stays version 1 and all its operations keep their meaning.

| GET_INFO bit | Name | Meaning |
|---|---|---|
| 18 | `HDVOICE_RX` | received HD calls can be handed over |
| 19 | `HDVOICE_TX` | calls from a computer can be sent |

An image without the bits does not answer these operations.

| Op | Direction | Body |
|---|---|---|
| 10 V_HELLO | → radio | version (1) |
| A0 V_INFO | ← | version, flags, codec (1 = IMBE 4400), bytes per unit (22), most units per message (8), units before the radio asks for the channel (4), units it can hold (32), longest call in s (30) |
| 11 V_RX_ENABLE | → | 0 or 1. Lapses 30 s after the last V_HELLO or V_RX_ENABLE |
| 12 V_BEGIN | → | call id u16, destination 6, source 6 (zero: the radio's own), codec u8 |
| 13 V_DATA | → | call id u16, first unit u16, n × 22 bytes, n ≤ 8 |
| 14 V_END | → | call id u16, units in all u16 |
| 15 V_ABORT | → | call id u16 |
| A1 V_RX_START | ← | reception id u16, source 6, destination 6, codec u8, flags u8 (1 late entry, 2 the computer began to listen during the call), radio ms u32 |
| A2 V_RX_DATA | ← | reception id u16, unit u16, flags u8 (1 lost), corrected channel bits u8, 22 bytes (zero when lost) |
| A3 V_RX_END | ← | reception id u16, units in all u16, why u8 (0 last frame, 1 end words, 2 signal lost, 3 reset, 4 no identity), radio ms u32 |
| A4 V_TX_STATE | ← | call id u16, state u8, reason u8, units on air u16, units filled with silence u8, radio ms u32 |
| A5 V_TX_LEVEL | ← | call id u16, next unit wanted u16, units waiting u8. The answer to V_BEGIN, V_DATA and V_END while the call runs |

A unit is 40 ms: two IMBE frames of 11 bytes, the bit order of the air frame. V_INFO flags: 1 simulated, 2 can transmit, 4 armed, 8 HD LIVE is the running mode, 16 TX inhibit or a receive-only channel.
Accept longer bodies: later revisions append. Addresses are M17's 48-bit callsigns.

## Receiving

- In **both** HD LIVE and HD DATA mode: the radio hears HD calls in either. In standard M17 mode there are none.
- The radio's speaker plays the call as always. Handing it over changes nothing there.
- Units come two at a time, every 80 ms.
- A lost unit arrives with flag 1 and its number. A number that is missing was lost on the way to the computer. A new V_RX_START ends the call before it.

## Sending

`V_BEGIN → V_DATA… → V_END`. States as in HDRAW (1 accepted, 2 on air, 3 done, 4 refused, 5 aborted, 6 expired), exactly one final state. Reasons 0–12 as in the contract, and

| Reason | Meaning |
|---|---|
| 13 | the audio came too late |
| 14 | the source is not this radio's callsign |
| 15 | another codec |
| 16 | no control request with the next number in the 0.8 s before ([contract](HOST_CONTRACT.md#permission-to-transmit)) |

1. **The permission is the existing one**: armed on the radio's own keys, no TX inhibit, a channel that may transmit. HD LIVE must be the radio's mode, chosen by its operator, else reason 10.
2. After 4 units the radio asks for the channel, with the same listen-before-talk as a message. Not clear within **0.9 s**: refused, reason 2. Speech is never kept and sent later.
3. No first 4 units (or V_END) within 2 s of V_BEGIN: expired.
4. A gap on air is filled with silence. **10 units (400 ms) in a row**: the radio ends the call with its end words: aborted, reason 13.
5. **30 s** is the longest call: then aborted, reason 11. The channel's time-out timer holds too. Every end sends the end words.
6. V_DATA may repeat units: those already taken are ignored. Units that do not fit in the 32 are not taken; V_TX_LEVEL names the next one wanted. A number that is skipped is filled with silence.
7. V_ABORT, ABORT, disarm, the end of a permission, a new program on the port and a lost session end the call at the next 40 ms frame, with its end words. TX inhibit cuts at once. Before the first frame: nothing is sent.
   A V_END with 0 units is a V_ABORT.
8. **The same call id as the last call: never sent again**, its final state is repeated. From contract revision 4 also with refused calls in between: the last call of which anything was sent is remembered too. Begin a session with a random id.
9. One call or one HDRAW burst at a time. The other is refused, reason 1.

**The operator's PTT during a computer's call.** The radio does not read a new press on this line while it transmits (its own transmission can look like one). But a held PTT grounds the line, so no V_DATA
arrives, and the call ends when the units the radio holds are used up and 400 ms more: **about 0.9 s** if 7 to 8 units are held, up to 1.8 s with a full buffer, with the modem's queue ([PTT_TIMING](../fp31/PTT_TIMING.md)). Therefore do not run far ahead, and
after reason 13 do not begin again by yourself. The operator can also end it at once in the menu (Disarm, TX inhibit). The same is true for raw bursts (2.6 s at most) and M17 host streams (10 s).

In FP3.1's two images a call that ends with reason 13 also ends the computer's permission ([ROLE](../fp31/s3/ROLE.md)).

**The operator's PTT while a call is handed over.** A press that falls within 20 ms after the radio's own writing is not taken until the key is released and pressed again. That is about one press in four during a received call, none after it.

The radio writes its own callsign on air. Send zero, or the radio's callsign; anything else is refused with reason 14.

## What it costs

| | |
|---|---|
| Cable, receiving | V_RX_DATA is 31 bytes and 3 to 5 of framing, more when bytes are escaped (at most 65): **0.86 kB/s measured in the simulation, at most 1.6** |
| Cable, sending | measured in the simulation: 0.81 kB/s towards the radio, 0.05 to 0.15 kB/s back |
| The cable carries | 11.5 kB/s each way (115,200 baud, 8N1). The same units as 8 kHz PCM would be 16 kB/s: too much |
| Delay in the radio | sending: 160 ms before it asks for the channel, then the channel access; receiving: 40 to 80 ms |
| Radio, `m17link-fp3-full` | 3,188 B of flash and 112 B of RAM (image when it was added: 762,608 B and 177,232 B; [now](FULL.md#two-images)); task stacks unchanged. No buffer of its own: received units are read from the speaker's queue, units to send wait in the message slot |

## Code and tests

| | |
|---|---|
| Radio | `firmware/rf_tree/core/m17hd/m17hd_live.inc`, `m17hd_voice.c` (tap), `m17hd_tx.c` (source of a call). Switch `CONFIG_M17LINK_HD_SERIAL`, only in `m17link-fp3-full` |
| Computer, reference | `hddata/m17link_hd/liveif.py` (`LiveHost`): framing, turns, flow, no codec. It refuses a real radio unless it is made with `radio_tx=True` |
| Tests | `tests/fp3/test_two_radios.py`, last section: whole radios with the image's C code. Speech from a microphone, over the air, out of a serial line; back in at a serial line, over the air, into the other radio's speaker and serial line, bit-exact |

**To be measured on the radios, before any use:** both directions on the line without a latch or a false PTT (rules above, dummy load); whether every byte arrives while the radio transmits (its RF on the cable); PTT during a
received call; the end of a call when PTT is held.

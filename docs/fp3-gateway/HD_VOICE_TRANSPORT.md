<!-- SPDX-License-Identifier: MIT -->
# HD LIVE over the DM32's cable: what the gateway needs, and a proposal

Status: **PROPOSAL A, 23 December 2026, from the gateway session.** The firmware session owns the contract (`docs/fp3/HOST_CONTRACT.md`, revision 3). Where that page differs, that page
is right and the gateway follows it. The gateway's code for this format is one file, `gateway/vgw/m17link_vgw/radio/dm32/hdvoice.py`, so that following is cheap.
Nothing here has run on a radio.

## What the gateway needs, whatever the format

1. **Compressed frames, both ways.** IMBE 4400: 11 bytes for 20 ms, 22 bytes for one 40 ms unit. No PCM, no soft values. The Raspberry Pi encodes and decodes.
2. **Reception from the beginning, with source and destination.** A unit that was lost is told as lost, with its place in the call. It is not left out and not concealed by the radio.
3. **Capabilities, asked and not guessed:** receive, transmit, codec, the longest call, how many units the radio can hold, how many it wants before it keys.
4. **The same permission as every host transmission.** The operator accepts on the radio's keys. TX inhibit, receive-only channel, CSMA, time-out timer and the PTT key hold as always.
5. **HD LIVE must be the radio's mode** for sending. A computer cannot switch it. A refusal says so.
6. **Live, or not at all.** A gap in the audio ends the call; nothing is kept and sent later. The radio sends the end words, so the other side hears a proper end.
7. **Exactly one final state** for each call, with a reason and the number of units that were on air. A lost cable or a restarted radio ends the call at the radio by itself.
8. **The speaker stays the operator's.** Taking frames for the computer does not mute or change what the radio plays.
9. **An old image stays silent or refuses.** The gateway then says "this firmware has no HD voice over USB" and offers nothing else in its place. It never sends Codec 2 instead.

## Proposal A

KISS data frames on **port 3**, framed as HDRAW: `op, body, CRC-16`, big-endian. New operations only; 01–07, 81 and 90–93 keep their meaning. Suggested GET_INFO bits:
**18 `HDVOICE_RX`, 19 `HDVOICE_TX`**.

| Op | Direction | Body |
|---|---|---|
| 10 V_HELLO | → radio | version (1) |
| A0 V_INFO | ← | version, flags, codec (1 = IMBE 4400), bytes per unit (22), most units per message, units the radio wants before it keys, units it can hold, longest call in s |
| 11 V_RX_ENABLE | → | 0 or 1. Lapses 30 s after the last V_HELLO or V_RX_ENABLE, as RX_ENABLE does |
| 12 V_BEGIN | → | call id u16, destination 6 bytes, source 6 bytes, codec u8 |
| 13 V_DATA | → | call id u16, first unit u16, n × 22 bytes |
| 14 V_END | → | call id u16, units in all u16 |
| 15 V_ABORT | → | call id u16 |
| A1 V_RX_START | ← | reception id u16, source 6, destination 6, codec u8, flags u8 (1 late entry), radio ms u32 |
| A2 V_RX_DATA | ← | reception id u16, unit u16, flags u8 (1 lost), corrected channel bits u8, 22 bytes (zero when lost) |
| A3 V_RX_END | ← | reception id u16, units in all u16, why u8 (0 last frame, 1 end words, 2 signal lost, 3 reset, 4 no identity), radio ms u32 |
| A4 V_TX_STATE | ← | call id u16, state u8, reason u8, units on air u16, underruns u8, radio ms u32 |
| A5 V_TX_LEVEL | ← | call id u16, next unit wanted u16, units waiting u8. Every 200 ms on air |

V_INFO flags: 1 simulated, 2 can transmit, 4 armed, 8 HD LIVE is the running mode, 16 TX inhibit or receive-only channel. Longer bodies are accepted, for later fields.
Addresses are M17's 48-bit callsigns. States as in HDRAW: 1 accepted, 2 on air, 3 done, 4 refused, 5 aborted, 6 expired. Reasons 0–12 as in the contract, 13 = the audio came too late,
14 = the source is not this radio's callsign, if the radio insists on that.

**A call.** V_BEGIN → *accepted* or *refused*. V_DATA as the audio is spoken. After the wanted number of units the radio checks everything again, keys and says *on air*. V_END → the
rest is sent, the end words, *done*. V_ABORT → the end words at once, *aborted*. No unit for 400 ms while on air → end words, *aborted*, reason 13. Two units of silence inside that
time are filled by the radio and counted as underruns. The same call id again: the last final state again, no transmission.

**Load.** Received: 38 bytes per 40 ms before escaping, about 1 kB/s. Sent: one message per 40 ms unit, about 34 bytes, or two units per 80 ms. The line carries 11.5 kB/s.

**Delay.** Four units before keying give 160 ms. With the browser's and the codec's part, about 0.4 s from mouth to air.

## Questions for the firmware session

1. Can the host write to the radio **during** its own transmission? Port 2 streams do, so we assume yes. The data line is shared with PTT.
2. Does the radio take the source callsign from the host, or use its own? The gateway sends its own callsign and will show a refusal.
3. Is HD LIVE reception for the computer possible while the radio is in HD DATA mode? The gateway shows the mode it is told.
4. Which reference module will there be in `hddata/`? If there is one, the gateway uses it and drops its own.

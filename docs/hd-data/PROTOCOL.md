<!-- SPDX-License-Identifier: MIT -->
# HD DATA protocol, wire version 1

Evidence: HOST and SIMULATION. The format is the [research proposal's](../../research/m17link-hd-voice-data/HD_DATA_PROTOCOL.md) (reason codes in refusals are an addition).
The code was written independently and both give the same symbols (`tests/hddata/test_wire.py`). Golden vectors: `hddata/vectors/hddata_v1.json`.
All integers are big-endian.

## On air

4,800 symbols/s 4FSK. A burst is: preamble 192 symbols, header frame twice, data frames, end words, padded to 30 ms.
Every frame is 16 sync bits + 368 coded bits = 40 ms.

| Frame | Information bits | Coding |
|---|---|---|
| Header | 224 + CRC-16 | K = 7 (171, 133 octal), punctured to 368, interleaved, whitened; the receiver adds both copies |
| Data, rate 1 / 2 / 3 | block 8, index 8, payload **18 / 26 / 34 bytes**, CRC-16 (rate 1: 2 spare bits) | same |

Sync words: header `57DF`, data `DFF7`, end `7D55`. The CRC-16 (polynomial 0x5935, start 0xFFFF) of a data frame is XORed with the session number, so a frame of another
transfer does not fit.

### Header, 28 bytes

| Bytes | Field |
|---|---|
| 0–5, 6–11 | destination, source (M17 48-bit addresses) |
| 12 | version (4 bits) = 1, kind (4 bits): 1 data, 2 answer, 3 control (0 is reserved for voice) |
| 13 | rate or control operation (4 bits), flags (4 bits) |
| 14–15 | session |
| 16–27 | by kind, below |

| Kind | Bytes 16–27 |
|---|---|
| Data (flag 2: answer wanted) | block, frames in block, object size u32, **object CRC-32**, frames in this burst, 0 |
| Answer, flags 0 | block, bitmap of 88 bits, frame 0 = highest bit |
| Answer, COMPLETE = 1 | block, object CRC-32, 0… |
| Answer, NOT_SEEN = 2 | block, seconds this receiver remembers (u32), 0… |
| Answer, REFUSED = 4 | block, reason: 1 too large, 2 busy, 3 object check failed, 4 not accepted |
| Control 1 QUERY, 2 CANCEL | block, 7 × 0, object CRC-32 |

A block has at most 88 frames, an object at most 256 blocks; the computer's receiver takes at most 65,536 bytes. A header whose block count contradicts its size is ignored.

## Objects

10 bytes of envelope: `D1`, kind, object id u32, creation time u32 (0 = unknown). Then the body:

| Kind | Body |
|---|---|
| 1 text | UTF-8, 1 to 4,000 bytes, no NUL |
| 2 position | an existing location body: v1, format B with fix time and source, or D1 (12 bytes: age, accuracy, speed), which a radio sends of itself. The laboratory image does not take D1 and refuses it |
| 3 telemetry | the existing DT1 record |
| 4 file | name length, name, 8 bytes of SHA-256, content |
| 5 voice | 8-byte header (codec, frames, CRC, a *synthetic* mark), codec frames: IMBE 4400, Opus 6/8/12/16 kbit/s |

Three checks: CRC-16 per frame, CRC-32 per object, and the object's own rules (files also SHA-256). **Nothing is confirmed before all three hold and the object is stored.** There is no
encryption and no proof of who sent it: a CRC protects against damage, not against people.

## Selective repeat

1. The sender sends the missing frames of a block, at most 88 (3.6 s), then listens.
2. The receiver answers with a bitmap, COMPLETE, NOT_SEEN or REFUSED.
3. **Data is repeated only if the receiver said that it is missing.** Silence is followed by a question, never by data.
4. After 3 questions without an answer (extra silence 0.5, 1.5, 4 s) the transfer ends: UNKNOWN if the whole object was on air at least once, else INTERRUPTED.
5. Eight bursts in a row that bring nothing new, or 40 for one block, end it as well.

**Starting over** from frame 0 happens only if the object cannot have been delivered: either not every frame was ever sent, or the receiver has not seen it *and* its memory reaches back
beyond the start of the transfer. A receiver that has just been switched on cannot prove that, so the result is UNKNOWN. That is deliberate.

## Once and only once

| Case | Rule |
|---|---|
| The answer was lost | The receiver remembers (source, session, CRC-32) and says COMPLETE again; it stores nothing twice. |
| The operator sends the object again | New session, **same object id**: shown once, the copy counted. |
| The receiver's operator deleted it | The note that it was delivered stays. |
| Memory | Computer: 1,024 transfers. Beyond that a very old repeat could appear twice. |

## After an interruption

- Each station has one SQLite file. A transfer is written before its burst leaves. Storing an object, noting it as finished and deleting the partial is one transaction, and COMPLETE
  follows only after it.
- After a restart nothing is sent by itself: waiting objects are HELD, running ones INTERRUPTED or UNKNOWN. *Resume* starts with a question.
- A partial object is kept for 24 hours on a computer, and so also over a restart.
- Memory spans are the station's summed running time, never the wall clock, so a wrong clock cannot fake a proof.

## On the channel

Answers go first, then cancels, then one active transfer. A station that hears others waits, plus a random pause. Every burst, answers included, first asks a
permission function; in the Gateway that is the transmit gate with its hourly limits. A 20 kB file needs about 30 s of air: with the default budget of 360 s
an hour, about ten fit. A blocked transfer waits and shows why.

## Not in version 1

Automatic choice of the rate, broadcast or group transfers, routing over a third station, more than one active transfer, encryption, authentication.

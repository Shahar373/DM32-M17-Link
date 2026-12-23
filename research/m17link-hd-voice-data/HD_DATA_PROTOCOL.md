<!-- SPDX-License-Identifier: MIT -->
# HD DATA: confirmed transfer of text, positions, voice messages and files

**EXPERIMENTAL, version 1. SIMULATION only.** Code: `hdlab/hdproto.py` (frames), `hdlab/arq.py` (state machines), `hdlab/airlink.py` (both joined), `tests/test_link.py`.

## 1. Idea

M17 packets lose a whole fragment for one bad 40 ms frame. HD DATA gives **every frame its own CRC** and repeats only the frames a bitmap reports missing.
Same symbols, same bandwidth, same frame length as HD LIVE.

## 2. Data frame

`block 8 | index 8 | payload | CRC-16`, K=7 code, 40 ms. The CRC is masked with the session number: a frame of another transfer fails.

| Rate | Payload | Gross payload rate | Code rate | C/N0 for 10 % loss (DM32 model) |
|---|---:|---:|---:|---:|
| MCS 1 | 18 B | 3,600 bit/s | 0.50 | 45.8 dB-Hz |
| MCS 2 | 26 B | 5,200 bit/s | 0.67 | 47.2 |
| MCS 3 | 34 B | 6,800 bit/s | 0.84 | 48.0 |
| M17 packet, for comparison | 25 B | 5,000 bit/s | 0.57 (K=5) | 47.0 |

## 3. Header metadata (12 bytes) by kind

| Kind | Content |
|---|---|
| 1 data | block number 1, frames in block 1, object bytes 4, CRC-32 of the object 4, frames in this burst 1, reserved 1 |
| 2 ack | block number 1, bitmap 11 (88 frames, first frame in the top bit); flags: 1 complete, 2 not seen, 4 refused |
| 3 control | operation in the codec field: 1 query, 2 cancel, 3 capabilities ([ADAPTIVE_LINK_PROTOCOL](ADAPTIVE_LINK_PROTOCOL.md)) |

With `complete` the bitmap field holds the object's CRC-32 (4 bytes, then zeros); with `not seen`, the seconds the receiver's memory reaches back.
A query carries the object's CRC-32 in bytes 8 to 11 after the block number and zeros. A block is at most 88 frames (3.52 s), an object at most
256 blocks. The answer burst is 150 ms. `hdlab/airlink.py` maps the state machines to these bits, and one test runs a whole transfer over synthetic IQ.

## 4. Rules

1. Data frames are repeated only if a bitmap names them, or if the receiver says "not seen" **and** its memory reaches back before the first burst.
2. Silence is answered by a query without data, at most three. Then the result is final.
3. A receiver delivers an object once, after length and CRC-32 match. It remembers 16 finished objects by source, session and CRC-32.
4. One transfer at a time. A second one is refused; the first is never dropped before its 120 s limit.
5. Objects larger than the receiver's buffer are refused at the first header, before any memory is used.
6. A new session number for every object. The sender stores it with the object, so a restarted *sender* can resume.

| Result | Meaning | Automatic repeat |
|---|---|---|
| DELIVERED | the receiver checked the whole object and said so | – |
| UNKNOWN | everything was sent, no confirmation came | **never** |
| INTERRUPTED | part was never confirmed: the object did not arrive whole | never; the operator may resume, which asks first |
| REJECTED | refused: too large, busy, or damaged | never |
| CANCELLED | operator | never |

A lost completion report between a computer and its own radio is outside this protocol and stays as today: unknown, not sent again.

**Answering is transmitting.** A receiver answers only if its operator switched receipts on. With receipts off the sender ends in UNKNOWN; that is correct, not an error.

## 5. Half duplex

Sender and receiver alternate; each change of direction is assumed to take 150 ms (as in `transport_model.py`; **the DM32's real value is unknown**). A long object is a chain of
bursts of at most 3.7 s, so the channel opens at every answer, and time-out timers are not reached. A station should leave the channel after a few blocks; the pause is
policy and not in the numbers.

## 6. Architectures

| | A. Gateway or Studio, radio as modem | B. Standalone handheld |
|---|---|---|
| Codec, files, history | computer | – |
| Possible content | everything in this document | text, position, telemetry up to 1 KB in RAM |
| Voice messages | IMBE, AMR or Opus files | **no**: no confirmed flash, and a product decision |
| Works with today's firmware | no: the TNC accepts only M17 frames | no |
| Needs | a raw-frame transmit and receive mode in the firmware, same TX gate | the same, plus about 2.4 KB receiver and about 1 KB sender code (APL figures) and a screen |
| Without new firmware | M17 packets + APL, as now | – |
| Verdict | **GO for the next research stage** | text and position: **conditional**; voice: **NO-GO** |

The RSP1B can only listen. In architecture A the DM32 does every transmission.

### Can standard M17 carry this scheme?

Yes: index, 13 bytes and CRC-16 fit the 16-byte payload of a type-1 stream. `bench/standard_m17_arq.py` compares it with packets + APL.

| 1 kB | no loss | 48 dB-Hz | 47 dB-Hz |
|---|---:|---:|---:|
| packets + APL (model) | 2.5 s | 6.4 s | 20 s |
| type-1 stream with frame CRCs | 3.7 s | 4.2 s | 8.1 s |

Slower on a good link, better on a weak one, and no modem change. It is the cheapest step toward this design. The table is a simulation with loss taken from the voice frame's curve.

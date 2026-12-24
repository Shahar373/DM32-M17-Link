<!-- SPDX-License-Identifier: MIT -->
# Design: frames, recognition, controllers

Proposals for research. No radio uses any of this; names in brackets are the reserved ones of contract C10.

## Limits of the radio

* At most 4,800 symbols/s, two or four levels, 12.5 kHz filter; the receiver sees 8 kHz discriminator audio. A lower bit rate cannot narrow the signal,
  so it **helps only through more redundancy** in the same 184 symbols.
* The framer holds eight sync words and FP3 uses all eight. A new voice format must share the HD voice sync and be told apart by its content.
* Half-duplex, and the controller may not key the radio (AR-11). News about our direction arrives only when the peer talks.

## Frames (40 ms, 8 sync + 184 symbols)

| Key | Voice bits | Code | Levels | 90 % right at |
|---|---|---|---|---|
| `c16x2` | 64, Codec2 1600 | K = 7, rate 1/2 | outer two | 43.3 dB-Hz |
| **`mbe24r3`** | 96, MBE 2400 | K = 7, rate 1/3 | four | 44.5 |
| `mbe24x2` | 96, MBE 2400 | K = 7, rate 0.67 | outer two | 44.6 |
| `c32k7` | 128, Codec2 3200 | K = 7, rate 0.42 | four | 45.5 |
| `hd` (exists) | 176, IMBE 4400 | unequal, K = 7 | four | 46.3 |
| `std` (exists) | 128, Codec2 3200 | M17's K = 5 | four | 47.0 |

New frames carry 16 metadata bits (4 place in the record + 12 of the record, as HD), the voice bits, CRC-6 (0x27) and 6 tail bits. `mbe24r3`: generators
171, 165, 133; 372 coded bits, 4 punctured; M17's interleaver; the HD whitening. The robust receivers follow a call on *decodes*: 25 missed syncs or 12 bad
frames end it, instead of FP3's 5 missed syncs. At 44 dB-Hz a sync is seen on only half the frames; following gains Codec2 1600 0.7 to 0.9 dB.

**Robust data**: 1 byte index, 7 bytes payload, CRC-16 masked with the session, outer symbols, rate 1/2. Copies are added as soft values.

Golden vectors: [`vectors/alink.json`](../vectors/alink.json). The C in `native/lr.c` is held to them.

## Recognition

```
IDLE --header CRC-16 good--> OPEN(mode = codec field)
IDLE --voice sync--> TRY: decode as HD and as long range
TRY  --frame accepted (long range: CRC-6; HD: at most 40 channel bits off)--> remember (mode, place, time)
TRY  --second accepted frame within 12 frames, same mode, place advanced as the clock did--> OPEN(mode)
OPEN --one decoder only--> end word, or 12 bad frames in a row --> IDLE
```

| Rule, no header heard | wrong mode, of 30,000 calls | false calls on M17 traffic, of 10,000 | right within 1 s |
|---|---|---|---|
| one accepted frame | 40 | 216 | 99.8 % |
| two that agree on the mode | 1 | 24 | 99.9 % |
| **two that agree on mode and place** | **0** (bound 1.0e-4) | **0** (bound 3.0e-4) | 99.9 % |
| three | 0 | 0 | 99.7 % |

**Phase B:** this rule opens falsely on two-level signals. Opening needs tighter limits on repaired bits, see service A in [PHASE_B.md](PHASE_B.md).

FP3 opens an HD call on *one* frame and stays muted until the identity is complete, so its first row is not heard by the user.

## Controllers

A receiver judges a turn by its **channel** errors. The re-encoded frame gives the number of wrong channel bits; a small table turns it into the chance that
an HD frame would have been lost there. This works in either mode, since symbols and sync are the same, so no probing is needed.

```
want = LONG RANGE (also after reboot, or 45 s without the peer)
LONG RANGE --2 turns in a row with predicted HD loss <= 3 % and no hole, and 10 s since the last move--> HD
HD --predicted loss > 10 %, or 200 ms without a frame, or header or end missed--> LONG RANGE, at once
```

| | My mode at PTT |
|---|---|
| A symmetric | the more robust of what the peer asks for and what I want from the peer |
| B directional | what the peer asked for, if its evidence is at most 45 s old; else long range |
| C hybrid | as A, until the two have differed for 2 turns; then as B |

**Report**, 12 bits: wanted mode 2, versions understood 3, number 2, age of the evidence 2 (steps of 15 s), CRC-3. It goes out in the header's 96 spare bits at no
airtime. If it also rides in the voice record it takes one place in 11, and identity on late entry comes 40 ms later (400 to 440 ms). HD frames have no
CRC, so there it needs two equal copies.

**An unheard turn leaves no evidence.** Silence and total loss look alike to the receiver; it must report nothing rather than "fine".

**Unknown peer.** A header with an older version bars long range for that contact. Before the first header we do not know, and an FP3 radio hears nothing of
a long-range call. That is one more reason for a manual switch per contact.

**Phase B** replaces the next sentence: see service D in [PHASE_B.md](PHASE_B.md).

**No speech** (AR-10): two turns in long range with more than 50 % predicted loss, or no answer, should *offer* text and position. Not simulated as a policy.

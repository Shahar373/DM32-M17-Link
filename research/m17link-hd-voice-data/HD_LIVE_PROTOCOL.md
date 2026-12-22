<!-- SPDX-License-Identifier: MIT -->
# HD LIVE: a 4400 bit/s voice frame inside M17's RF waveform

**EXPERIMENTAL, version 1. SIMULATION only; never transmitted.** This is not M17 and must not be called M17 on air. Code: `hdlab/hdproto.py`,
`hdlab/voiceframe.py`, `hdlab/hdrx.py`. Vectors: `vectors/hd_v1.json`.

## Answer

IMBE at 4400 bit/s fits M17's 4800 symbols/s without a wider signal, and at the same or slightly better sensitivity than today's voice.
The FP2.1 paper design said this costs late entry and callsigns. **That conclusion was wrong**: 16 bits per frame of metadata are enough for a complete
identity every 400 ms.

## Where every bit goes (40 ms, 384 bits, 192 symbols)

| | M17 voice | FP2.1 paper | **HD LIVE, IMBE** | HD LIVE, AMR 4.75 | HD, MBE 2400 | P25-style blocks |
|---|---:|---:|---:|---:|---:|---:|
| Sync | 16 | 16 | 16 | 16 | 16 | 16 |
| Metadata | 96 (LICH) + 16 number | 16 | 16 | 16 | 16 | 36 as 72 |
| Voice, protected | 128 | 176 | 162 | 150 | 96 | 162 |
| Voice, uncoded | 0 | 0 | 14 | 40 | 0 | 14 |
| Flush bits | 4 | 4 | 6 | 6 | 6 | – |
| Coded, after puncturing | 272 | 368 | 354 | 328 | 368 | 274 + 8 spare |
| Code | K=5, 0.544 | K=5, 0.533 | K=7, 0.520 | K=7, 0.524 | K=7, 0.321 | Golay, Hamming |
| **Total** | 384 | 384 | 384 | 384 | 384 | 384 |

### Results (SIMULATION, DM32 receiver model, ideal timing, 1,000 frames a point)

C/N0 in dB-Hz where 10 % of 40 ms frames have a wrong protected bit; lower is better.

| M17 voice | FP2.1 paper | IMBE, K=5 | **IMBE, K=7** | IMBE, P25 blocks | AMR 4.75, K=7 | AMR 5.90, K=7 | MBE 2400 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 46.5 | 46.7 | 46.5 | **45.9** | 47.1 | 46.0 | 46.9 | 44.1 |

Differences under about 0.2 dB are within the simulation's noise. ![Curves](docs/hd_live_fer.png)

- Reallocating the LICH works: with M17's own code the result equals M17's; the stronger code gains 0.6 dB.
- P25's block codes keep 36 metadata bits a frame but lose 0.6 dB to M17. Not recommended.
- Speech score through the channel at 46 dB-Hz: M17 0.63, IMBE 0.69, AMR 4.75 0.72 (STOI, 16 clips).
- In 4 Hz Rayleigh fading the framings are within a few points of each other. Only longer interleaving would change that, and it costs latency.
- MBE 2400 with a rate 1/3 code reaches **2.4 dB** further than M17 voice. That is the long-range option.

**Unequal protection.** The seven uncoded IMBE bits are 79 to 84 and 87. P25 leaves 81 to 87 uncoded, but in the per-bit test bits 85 and 86 (low pitch bits)
hurt about four times more than their neighbours, so they are protected here.

## Transmission

```
preamble 40 ms | HEADER | HEADER (same) | VOICE x n | end words, padded to the transmitter's 30 ms slot
```

| Frame | Sync word | Content |
|---|---|---|
| HEADER | `57DF` | 224 bits + CRC-16, K=7 |
| VOICE | `F7F5` | position 4, record part 12, two codec frames |
| DATA | `DFF7` | see HD_DATA_PROTOCOL |
| end | `7D55` | the word repeated |

**Header (240 bits):** destination 48, source 48, version 4, kind 4, codec 4, flags 4, session 16, metadata 96, CRC-16. Callsigns use M17's 48-bit coding. The second copy
is added softly to the first, which lowers the header's threshold from 47.2 to 45.6 dB-Hz: below the voice frames.

**Codec numbers:** 1 IMBE 4400, 2 AMR-NB 4.75, 3 MBE 2400. Other numbers are reported, never played.

**Late entry.** Voice frames 0 to 9 of each cycle carry a 120-bit record, 12 bits each: destination, source, version, codec, CRC-16. A receiver joining a call knows who
is talking after ten good frames in any order: 400 ms on a clean channel (M17: 240 ms). It stays **silent** until then.

**End.** Position 15 marks the last frame; its 12 bits hold the number of frames, so a cut-off call is recognised. If it is lost, the end words close the call; if those are
lost too, the receiver gives up after 8 missing frames (320 ms).

**Missing frames** are found by the frame clock, not by a counter: the sync position keeps running through a fade. A frame whose decoder corrected more than 40 of its 354
coded bits is treated as lost and concealed by the codec.

## Coexistence

A standard receiver must never play this as Codec2. M17 receivers keep decoding inside a call even when a LICH fails, so reusing M17's sync word
with new contents would produce noise in their loudspeaker. Hence new sync words, new whitening and no M17 LSF.

First choice `DD7F` for voice was at least three symbols from every M17 word, yet M17's receiver locked onto it: shifted by one symbol it **is** the packet sync. The coexistence test
found this. The words above were chosen for zero extra locks.

| 15 s of | M17 sync locks (chance) | M17 headers accepted | M17 voice frames trusted | M17 packets accepted |
|---|---:|---:|---:|---:|
| random 4FSK (reference) | 15 | 0 | 0 | 0 |
| HD voice, IMBE / AMR | 16 / 10 | 0 | 0 | 0 |
| HD data, MCS 1 / 3 | 20 / 11 | 0 | 0 | 0 |
| M17 voice (control) | 1 | 1 | 375 | – |

The HD receiver reports nothing for M17 voice, M17 packets, noise or random 4FSK. Tested against this repository's M17 receiver only; **other
makers' radios are not verified**. An M17 radio still sees a busy channel, which is correct: its carrier check works on level.

## Unchanged protections

The mode adds no transmission of its own. PTT, the TX gate, time-out timer, busy-channel check and the "host may transmit" switch stay in front of it. The callsign is always in the clear,
at the start and every 400 ms. There is no encryption, and this document is the public description amateur rules expect.

## Open

Real transmitter pulse and its inter-symbol errors, sync under a real fade, AFC, concealment by ear, and CPU time on the radio: all **not verified**.

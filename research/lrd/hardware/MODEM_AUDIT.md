<!-- SPDX-License-Identifier: MIT -->
# Audit of the existing receiver

Read in the pinned tree with this project's overlays; run unchanged on a computer by `tools/exp_production.py` (HOST code, SYNTHETIC signal: `results/production.json`).

## Data flow

```
copy interrupt, 256 x int16 every 32 ms       hrc7000_air.c   take_half 184, rx_samples 571
  -> minus slow average, level tracking       air_softmodem.c air_softmodem_rx 909
  -> resample to 5 per symbol (12 x 8 taps)   interp[] table, same loop
  -> sum of 3 or 5 samples                    same loop (box); 31-tap filter for NXDN only, 103
  -> int8 line, 28 symbols                    filtered 873
  -> sync: gate, then least squares fit       gate 789, search 694, fit_pattern 666, commit 613
  -> int8 soft symbols                        emit 526, flush 487
  -> framer: sync again, levels, slicing      air_framer.c    rx_sym 449, sync_match 167, sync_fit 113
  -> M17: bits only                           m17_air.c       rx_head, packet_head; m17_frame.c conv_decode 367
  -> HD: soft values                          m17hd_code.c    m17hd_llr 80, viterbi 177
```

## What is there and what is not

| Question | Answer | Where |
|---|---|---|
| Matched or RRC filter | **no** for M17 and HD: a sum over 3 of 5 samples. Its comment says "it only smooths". A true filter exists for NXDN alone | `air_softmodem_rx_open` 348; `nxdn_rx` |
| Symbol correlation | only the sync fit; data symbols are single samples of the line | `search` 694 |
| Soft symbols | yes, int8, outer symbol at 96 | `emit` 526 |
| Soft Viterbi, HD | yes | `m17hd_code.c` 80, 177 |
| **Soft Viterbi, standard M17 (voice, text, position)** | **no.** The decoder takes soft values but is fed ±32 made from sliced bits | `unpuncture_soft` 89, `conv_decode` 367 |
| Carrier frequency correction | an offset, taken from each sync; until lock a slow average. No loop, no feedback to the synthesizer | `commit` 613, `air_softmodem_rx` 909 |
| Symbol timing | from each sync, a parabola between samples. No tracking between syncs | `commit` 613 |
| Sample-rate compensation | none; not needed (under 3 ppm between radios) | |
| Preamble | not used for detection as such; the 24-symbol start pattern includes 16 of it | `m17_air.c` profile |
| Sync | 8 symbols (1 error allowed) or 24 (2 allowed) | same |
| Channel confidence | fit error at the sync, corrected bits. No noise estimate, no weighting of a symbol by its reliability | `fit_pattern` 666 |
| Low signal | the lock is dropped on a level step of 2 to 1, or when syncs stop for two periods | `air_softmodem_rx` 909, `emit` 526 |
| Lost frames | up to 5 in a row are placed by counting | `M17_LOST_FRAMES`, `m17_air.c` |
| Combining of repeats | none in the product. S5 has a simulated design | |
| Lowest rate accepted | **800 symbols/s.** The filtered rate (5 x symbol rate) must be at least half the input's | `rate_ok` 167 |
| Undoing a high-pass, equalizing | written (`air_softmodem_rx_hp` 233, `air_softmodem_rx_eq` 254), **not used on the DM-32UV**: its tap gives neither | `dmr_glue.c` 727 |

## Measured on a computer

**Standard packet frames**, 1000 a row, chip pulse, channel filter 3.75 kHz. The last two columns decode the same frames from the soft values the product drops:

| C/N0 dB-Hz | sync found | right today | from soft values | from soft values held to ±32 |
|---|---|---|---|---|
| 44 | 515 | 103 | 67 | 265 |
| 45 | 687 | 428 | 303 | 603 |
| 46 | 829 | 752 | 676 | 816 |
| 47 | 887 | 860 | 844 | 880 |
| 48 | 961 | 956 | 951 | 960 |

1. **The lost sync, not the lost bits, sets today's limit.** At 47 dB-Hz 27 frames fail to decode and 113 are never found.
2. **Soft decoding alone would not help; limited soft decoding gains about half a dB.** An FM click is a large, confident, wrong value. In plain Gaussian noise the same decoder gains as expected, so this is the channel, not a mistake.
   Anyone who models this link with Gaussian noise on the symbols will promise too much.
3. **3.0 kHz instead of 3.75 costs standard M17 about 1 dB** in this model. That is what set-up B uses.

**Slow symbols through the existing modem** (2-FSK, repeated symbols): nothing under 800/s is accepted, and slower is not better. At 1200 and 800/s it still needs 45 to 46 dB-Hz, where a phase-rebuilding receiver needs about 38 at 1200/s:
its filter is one symbol long but works behind the threshold, and its 8-symbol sync is found no earlier.

**Long runs:** 960 equal symbols (0.8 s at 1200/s) come out at the level they went in: the offset average is frozen while locked. Before lock it follows a held tone within about 130 ms, so a slow signal cannot be *acquired* by it.

**False calls:** none in 24 minutes of noise and 3 hours of slow 4-FSK (50 to 1200/s, three deviations, weak and strong). Chance syncs are frequent, up to 34 a second, but the header check stops them all.
The HD receiver, also unmodified: none in 13 hours of slow 2-FSK and 4-FSK and 2 hours of noise (`results/hd_false.json`; a true header opens it). A call needs a checked header or a complete identity record.

## Information thrown away

1. phase continuity: only frequency values are used. **This is the large one: 6 to 14 dB for slow signals.**
2. energy outside one sample per symbol: small at 4800/s
3. soft values, in standard M17: about half a dB if limited, nothing if not
4. everything about frames whose 8-symbol sync was missed: about 1 dB

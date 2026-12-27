<!-- SPDX-License-Identifier: MIT -->
# Recognizing the mode without being told

**Answer: feasible for M17, HD and one slow family at once, in the dedicated profile.** Shown with a fixed-point prototype on synthetic signals; not run on a radio.

## What has to be told apart

M17 and HD already share one modem, distinguished by their sync words. A slow signal is invisible to that modem and must have its own detector on the same 8 kHz samples. So the choice is about the slow side only.

| Architecture | Verdict |
|---|---|
| **Two detectors side by side: today's modem, plus one slow detector** | **recommended.** Neither changes the other; both read the same half of samples |
| One detector for each slow rate | at most two fit in RAM. Better: always start at one rate |
| Shared slow preamble and header at the *slowest* rate, which names the rate of the rest | **recommended** if more than one slow rate is wanted. One pattern to look for |
| A shared preamble for M17 and slow modes | no. M17's is fixed by its standard |
| Energy or RSSI first, detector after | no as a gate: at these levels there is no energy to see. RSSI may only *save* work when strong |
| Two stages: coarse spectra, then the full pattern | how the prototype already works: spectra once, 65 offsets by additions |
| Sequential testing | worthwhile in the receiver (give up early after a bad header), not in the search |

## The detector

16 symbols of 4 tones, each tone four times, chosen for few matches with its own shifts. Four spectra a symbol; carrier within ±1 kHz found at the same time. Length: 200 ms at 80/s, 320 ms at 50/s.

| Rate | Spectra a symbol | Channel filter | Noise run | Limit, 1 hit a day | 90 % found at |
|---|---|---|---|---|---|
| 80/s | 4 | 1.7 kHz | 2.0 h | 231 of 4080 | **27.3 dB-Hz** |
| 80/s | 2 | 1.7 kHz | 2.0 h | 217 of 4080 | **27.0 dB-Hz** |
| 80/s | 4 | 3.75 kHz | 2.0 h | 144 of 4080 | **28.8 dB-Hz** |
| 50/s | 4 | 1.7 kHz | 2.0 h | 133 of 4080 | **25.5 dB-Hz** |
| 50/s | 2 | 1.7 kHz | 2.0 h | 125 of 4080 | **25.6 dB-Hz** |
| 50/s | 4 | 3.75 kHz | 2.0 h | 93 of 4080 | **27.8 dB-Hz** |

SYNTHETIC signal, the C code of `native/lrdet.c`; 200 syncs a point (`results/detect.json`).

The limit for one hit a day is extrapolated from the tail of the noise; the noise actually run is in the table.

### What else crosses the limit

"Share" is the part of the energy in the four tones that sits where the pattern says. A steady carrier gives a quarter of 255, about 64, so it fails a floor of 128.

| Other signal | Result with a floor of 128 |
|---|---|
| Steady carrier, speech-like FM | steady carrier never; FM crossed at 35 dB-Hz at both rates, not at 60 (7 minutes each) |
| M17 4-FSK, steady or keyed | never |
| **A carrier that has just started** | **often**: at 35 dB-Hz 13 % of key-ups at 80/s and 90 % at 50/s; at 60 dB-Hz 81 and 100 %. While the pattern's older symbols still lie in noise, one tone looks right |
| The slow mode's own data | yes, strongly |

A higher floor does not solve the carrier start: 176 still lets 72 % of strong ones pass at 50/s, and costs 2.4 to 3.4 dB. Two rules do:

1. **A hit opens nothing.** It starts a receiver that must read a header with a checksum. Only that opens a message. The prototype's "one hit a day" is a rate of *attempts*, which cost processor time and nothing else.
2. **A clearly better hit replaces the one being followed** (1.25 times the score). A receiver that keeps to its first hit loses real messages behind an unmodulated carrier, and more of them the *stronger* the signal: of 40, 40 right at 28 dB-Hz but 9 at 50, after 45 ms of carrier. With the rule, 359 of 360 are right (`results/onset.json`).
   Every DM-32UV transmission begins with about 45 ms of bare carrier, so this is the normal case, not a rare one.

### False voice calls and false packets

| Direction | Finding | Class |
|---|---|---|
| Slow signal opens an M17 call or packet | 0 in 3 h simulated (50 to 1200/s, three deviations, two levels), unmodified code | HOST |
| Noise does | 0 in 24 min | HOST |
| Slow signal opens an **HD** voice call | 0 heard, and 0 silent openings, in 13 h (50 to 1200/s, 2 and 4 levels, unmodified code): under 1 in 4 h at 95 % | HOST |
| Slow signal opens an HD **data** message | not run (that part was off in the harness); a checksum guards it too | open |
| Slow signal opens S5's *proposed* long-range voice | under its first rule yes, 25 an hour from two-level signals; under its tighter rule 1 in 82 h. Holds for that proposal, not for today's HD | S5, simulated |
| M17 opens a slow message | needs a hit and a 16-bit checksum: under 1 in 65,000 of hits, and none hit | THEORETICAL |
| M17 missed because of the slow detector | none as long as the processor keeps up: the two share samples, not state | ESTIMATED |

Slow signals do cost today's modem work: up to 34 chance syncs a second to reject, and with wide 2-FSK 3 HD decodes a second where noise causes 1.3.

## Price of listening for both

* **About 1 dB in the data and 1.5 to 2.3 dB at the sync**: M17 needs the 3.75 kHz channel filter, the slow mode prefers 1.7. Options: accept it; make the slow sync 32 symbols; or listen narrow in a manual "long range" setting.
* **Latency:** 0.2 to 0.35 s after the sync ends, plus the header.
* **Processor, RAM:** [RESOURCE_BUDGET.md](RESOURCE_BUDGET.md).
* The RF chip has its own "weak signal" narrow filter, set to 1.7 kHz in both set-ups. If it acts on its own at low levels, the slow mode gets the narrow filter for free, and M17 is being hurt by it today. Bench step 3.

## Choosing what to send

The receiver needs no setting. The sender does: automatic choice needs knowledge of the *other* side's reception, and S5 showed that a radio's own received level misleads in asymmetric links.
Recommended: send in the normal mode; with no confirmation after the retries, repeat in the slow mode; a manual choice always wins. The confirmation goes back in the mode that arrived, or slower.

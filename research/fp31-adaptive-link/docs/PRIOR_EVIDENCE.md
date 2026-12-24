<!-- SPDX-License-Identifier: MIT -->
# Prior evidence

## Reproduced

At `d3c3c176`, in a scratch copy (the original directory was only read):

* `bench/adaptive_sim.py` and `bench/data_fer.py`: output **identical** to the committed `adaptive.json` and `data_fer.json`.
* The study's test suite: 197 passed.
* Not repeated: `hd_live_sweep.py`.

| Data goodput, bit/s | best fixed | adaptive | difference |
|---|---|---|---|
| steady strong | 5,071 | 5,029 | −1 % |
| threshold ±2 dB | 3,094 | 2,331 | −25 % |
| shadowing ±6 dB | 3,785 | 3,271 | −14 % |
| interference 7 s of every 35 s | 4,008 | 2,352 | **−41 %** |

The negative result stands and stays on record.

## Why that controller lost under bursts

1. **It took interference for distance.** More than 30 % loss steps down and bars the faster profile for 20 s, doubling to 320 s. A burst comes every
   35 s, so the bar rarely ends before the next one. The good 80 % of the time is spent in a slow profile.
2. **Stepping down could not help.** The interference is a flat 40 dB-Hz, at which no profile works.
3. **Loss was cheap, caution was not.** Selective repeat resends only what is missing, and the profiles are only about 2 dB apart. A fixed fast profile
   simply waits the burst out.
4. **Going up was slow by design**: three good reports with 3 dB of margin, from MCS 1.

Speech differs in point 3: a lost frame is never repeated. It does not differ in points 1 and 2, and our controller behaves the same: 77.5 % usable in
that scenario, as every fixed mode, while it sits needlessly in long range for 48 % of the turns.

## Three things that are not the same

| | Question | Where measured here |
|---|---|---|
| Data throughput | bits a second that arrive | the earlier study only |
| Frame delivery | share of frames exactly right | `phy_*.csv`, `system.csv` |
| Intelligibility | words a person understands | **nowhere**. STOI and a machine recogniser are stand-ins |

The gap is large. Codec2 1600 has the best frame delivery and the worst word accuracy.

| Codec, Hebrew, no channel | STOI (8 clips x seeds here) | machine word error rate ([FP2.1 codec tables](../../fp21-audio-quality/results/tables.md)) |
|---|---|---|
| IMBE 4400 | 0.84 | 53.1 % |
| MBE 2400 | 0.81 | 69.0 % |
| Codec2 3200 | 0.76 | 61.9 % |
| Codec2 1600 | 0.70 | 86.7 % |

The two stand-ins do not even agree on the order of MBE 2400 and Codec2 3200.

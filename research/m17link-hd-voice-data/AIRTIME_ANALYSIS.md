<!-- SPDX-License-Identifier: MIT -->
# Airtime

**SIMULATION** (`bench/airtime.py`, `results/airtime.json`). Times run from first key-up until the sender holds the confirmation. They include preamble, two
headers, coding, end words, 30 ms slot padding, answers, repeats and 150 ms per change of direction (an assumption). Pauses for other users are not included.

## Voice messages, no frame loss

Seconds for 5 / 10 / 30 / 60 s of speech. Bold: shorter than the speech itself.

| Codec | Bytes per 10 s | MCS 1 | MCS 2 | MCS 3 | M17 packets + APL |
|---|---:|---|---|---|---|
| MBE 2400 | 3,008 | **4** / **8** / **24** / **47** | **3** / **6** / **16** / **32** | **2** / **5** / **13** / **25** | **3** / **6** / **18** / **36** |
| Codec2 3200 | 4,008 | 6 / 11 / 31 / 63 | **4** / **7** / **22** / **43** | **3** / **6** / **17** / **34** | **4** / **8** / **24** / **47** |
| IMBE 4400 | 5,508 | 7 / 15 / 43 / 86 | 5 / 10 / 30 / **60** | **4** / **8** / **23** / **46** | 6 / 11 / 33 / 65 |
| AMR 4.75 | 5,946 | 8 / 16 / 47 / 93 | 6 / 11 / 32 / 64 | **4** / **8** / **25** / **49** | 6 / 12 / 35 / 70 |
| Opus 6 | 7,508 | 10 / 20 / 59 / 117 | 7 / 14 / 41 / 81 | 6 / 11 / 31 / 62 | 8 / 15 / 44 / 88 |
| Opus 8 | 10,008 | 14 / 26 / 78 / 156 | 9 / 18 / 54 / 108 | 7 / 14 / 42 / 83 | 10 / 20 / 59 / 118 |
| Opus 12 | 15,008 | 20 / 39 / 117 / 234 | 14 / 27 / 81 / 162 | 11 / 21 / 62 / 124 | 15 / 30 / 88 / 176 |
| Opus 16 | 20,008 | 26 / 52 / 156 / 312 | 18 / 36 / 108 / 216 | 14 / 28 / 83 / 165 | 20 / 40 / 118 / 235 |
| Opus 24 | 30,008 | 39 / 78 / 234 / 467 | 27 / 54 / 162 / 324 | 21 / 42 / 124 / 248 | 30 / 59 / 176 / 352 |

## The same at a weak signal: C/N0 47 dB-Hz

M17's packet frames lose about 10 % there, MCS 1 1.5 %, MCS 2 12 %, MCS 3 25 %.

| Codec | MCS 1 | MCS 2 | MCS 3 | M17 packets + APL |
|---|---|---|---|---|
| MBE 2400 | **5** / **9** / **27** / **52** | **4** / **8** / **23** / **45** | **5** / **8** / **23** / **44** | 26 / 43 / 102 / 187 |
| Codec2 3200 | 6 / 12 / 35 / 71 | 5 / 10 / 31 / 60 | 6 / 11 / 31 / **59** | 32 / 53 / 130 / 243 |
| IMBE 4400 | 8 / 17 / 49 / 97 | 8 / 14 / 42 / 85 | 7 / 14 / 42 / 82 | 40 / 68 / 173 / 326 |
| AMR 4.75 | 9 / 18 / 52 / 105 | 9 / 16 / 46 / 90 | 7 / 14 / 43 / 87 | 42 / 72 / 185 / 351 |
| Opus 6 | 11 / 22 / 67 / 133 | 10 / 20 / 57 / 113 | 10 / 19 / 55 / 109 | 51 / 87 / 229 / 437 |
| Opus 8 | 15 / 29 / 88 / 177 | 14 / 26 / 76 / 151 | 13 / 26 / 73 / 147 | 63 / 111 / 299 / 576 |
| Opus 12 | 22 / 44 / 133 / 266 | 20 / 39 / 113 / 226 | 19 / 39 / 109 / 220 | 87 / 159 / 437 / 852 |
| Opus 16 | 29 / 59 / 177 / 355 | 26 / 51 / 151 / 301 | 26 / 50 / 147 / 290 | 111 / 205 / 576 / 1127 |
| Opus 24 | 44 / 88 / 266 / 533 | 39 / 76 / 226 / 450 | 39 / 73 / 220 / 435 | 159 / 299 / 852 / 1678 |

![Goodput](docs/data_goodput.png)

## Small objects

| Object | MCS 1 | MCS 3 | M17 packet + APL | at 47: MCS 1 | at 47: M17 |
|---|---:|---:|---:|---:|---:|
| position 25 B | 0.66 s | 0.63 s | 0.7 s | 0.66 s | 3.34 s |
| text 40 B | 0.72 s | 0.66 s | 0.7 s | 0.76 s | 3.34 s |
| text 200 B | 1.08 s | 0.84 s | 0.98 s | 1.25 s | 8.11 s |
| file 1 kB | 2.82 s | 1.8 s | 2.53 s | 3.33 s | 20.39 s |
| file 10 kB | 26.37 s | 14.16 s | 20.1 s | 29.87 s | 111.26 s |
| photo 30 kB | 77.88 s | 41.82 s | 58.98 s | 88.4 s | 298.55 s |

## Reading it

- **On a strong link the gain is modest**: MCS 3 is about 1.4 times faster than packets + APL, MCS 1 is slower.
- **On a weak link the gain is large**: about 3 to 6 times at 47 dB-Hz, because one bad frame costs one frame.
- A 10 s IMBE message takes 7.7 s at best and 13.6 to 16.8 s at 47 dB-Hz. Opus at 12 kbit/s takes at least 21 s.
- Opus above 12 kbit/s for a minute of speech means minutes of a shared channel. Technically possible, not sensible.
- At 45 dB-Hz only small objects finish reliably; long transfers end INTERRUPTED. In 4 Hz Rayleigh fading at an average of 54 dB-Hz a 10 s message was
  confirmed in 80 % of runs without operator action. Three queries are few for long fades; a longer wait between queries should be studied.

The M17 baseline is the repository's own formula with unlimited retries and the best fragment size, not a radio measurement. It is favourable to M17 where loss is low.

<!-- SPDX-License-Identifier: MIT -->
# HD DATA compared with M17 packet mode and APL

Label: **SIMULATION**, 60 runs per cell. No radio was involved. Repeat it with `python hddata/bench/compare.py`, then
`python hddata/bench/tables.py --write`.

## In short

- **Strong links, large objects:** a 20 kB file takes about 28 s with HD rate 3, against 39 s with M17 packets or APL.
- **Strong links, short text:** no useful difference. HD rate 1 is even slower than M17 for a file on a strong link.
- **Weak links (46 to 47 dB-Hz):** this is where HD DATA is worth having. At 47 dB-Hz a 1,000 B text arrives every time in about 3 s; APL as the SDK
  runs it delivers none, and with the best packet size about one in five.
- **At 45 dB-Hz** only short texts still arrive (85 % at rate 1); a file does not.
- **Fading:** HD delivers large objects at a mean of 56 dB-Hz, where APL mostly fails. At 48 dB-Hz nothing large gets through.

The gain comes mainly from repeating 40 ms frames instead of whole packets. The coding (K = 7) adds a little.

## Method and limits

- Every method meets the same signal trace. Each frame is lost with the probability the research measured for that frame type on synthetic IQ
  samples through a model of the DM32's receiver.
- Turnaround is 0.15 s everywhere. It is an assumption, not a measured DM32 value.
- **M17 once** sends fragments without an answer; its figure is "all fragments arrived", which the sender never learns. **APL** runs as in the SDK: 822-byte packets,
  3 s timeout, 4 retries. **APL, best size** uses the packet size that did best on that link in hindsight.
- Every other cell shows how often the sender got a confirmation, and the median time until then.
- **Fading is optimistic for every method.** The model is about 2 dB kinder than directly measured fading at 4 Hz, and useless at 40 Hz, so only 4 Hz
  is used. Fast fading was not compared.
- The whole stack (raw interface, real coding, simulated radios) agrees with this message-level model within about 0.3 s for short objects and 1 s for 5 kB.
- C/N0 values are not distances. The research's [link budget](../../research/m17link-hd-voice-data/LINK_BUDGET_AND_RANGE.md) discusses range.

## Results

<!-- compare -->

### position (26 bytes with envelope)

| C/N0, dB-Hz | M17 once | M17 3× | APL | APL, best size | HD 1 | HD 2 | HD 3 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 60 | 100 % · 0.4 s | 100 % · 1.2 s | 100 % · 0.7 s | 100 % · 0.7 s | 100 % · 0.7 s | 100 % · 0.6 s | 100 % · 0.6 s |
| 56 | 100 % · 0.4 s | 100 % · 1.2 s | 100 % · 0.7 s | 100 % · 0.7 s | 100 % · 0.7 s | 100 % · 0.6 s | 100 % · 0.6 s |
| 50 | 100 % · 0.4 s | 100 % · 1.2 s | 100 % · 0.7 s | 100 % · 0.7 s | 100 % · 0.7 s | 100 % · 0.6 s | 100 % · 0.6 s |
| 48 | 92 % · 0.4 s | 100 % · 1.2 s | 100 % · 1.6 s | 100 % · 1.6 s | 100 % · 0.7 s | 100 % · 0.7 s | 100 % · 0.7 s |
| 47 | 70 % · 0.4 s | 97 % · 1.2 s | 85 % · 3.5 s | 85 % · 3.5 s | 100 % · 0.7 s | 100 % · 0.7 s | 100 % · 0.8 s |
| 46 | 28 % · 0.4 s | 52 % · 1.2 s | 25 % · 7.1 s | 25 % · 7.1 s | 100 % · 1.0 s | 100 % · 1.1 s | 98 % · 2.1 s |
| 45 | 5 % · 0.4 s | 7 % · 1.2 s | 0 % | 0 % | 97 % · 3.0 s | 87 % · 4.0 s | 43 % · 5.7 s |
| 60 fading | 87 % · 0.4 s | 100 % · 1.2 s | 100 % · 1.9 s | 100 % · 1.9 s | 100 % · 0.8 s | 100 % · 0.7 s | 100 % · 0.7 s |
| 56 fading | 73 % · 0.4 s | 97 % · 1.2 s | 95 % · 3.2 s | 95 % · 3.2 s | 100 % · 1.2 s | 100 % · 1.1 s | 100 % · 1.1 s |
| 52 fading | 42 % · 0.4 s | 82 % · 1.2 s | 72 % · 7.5 s | 72 % · 7.5 s | 97 % · 2.2 s | 97 % · 1.5 s | 97 % · 1.5 s |
| 48 fading | 10 % · 0.4 s | 43 % · 1.2 s | 5 % · 5.1 s | 5 % · 5.1 s | 73 % · 5.8 s | 70 % · 3.3 s | 67 % · 3.5 s |

### text 100 B (110 bytes with envelope)

| C/N0, dB-Hz | M17 once | M17 3× | APL | APL, best size | HD 1 | HD 2 | HD 3 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 60 | 100 % · 0.5 s | 100 % · 1.5 s | 100 % · 0.8 s | 100 % · 0.8 s | 100 % · 0.9 s | 100 % · 0.8 s | 100 % · 0.8 s |
| 56 | 100 % · 0.5 s | 100 % · 1.5 s | 100 % · 0.8 s | 100 % · 0.8 s | 100 % · 0.9 s | 100 % · 0.8 s | 100 % · 0.8 s |
| 50 | 100 % · 0.5 s | 100 % · 1.5 s | 100 % · 0.8 s | 100 % · 0.8 s | 100 % · 0.9 s | 100 % · 0.8 s | 100 % · 0.8 s |
| 48 | 87 % · 0.5 s | 100 % · 1.5 s | 100 % · 1.9 s | 100 % · 1.9 s | 100 % · 0.9 s | 100 % · 0.9 s | 100 % · 0.9 s |
| 47 | 53 % · 0.5 s | 82 % · 1.5 s | 67 % · 4.5 s | 67 % · 4.5 s | 100 % · 0.9 s | 100 % · 1.1 s | 100 % · 1.2 s |
| 46 | 10 % · 0.5 s | 20 % · 1.5 s | 8 % · 6.3 s | 8 % · 6.3 s | 100 % · 2.0 s | 100 % · 2.4 s | 100 % · 4.7 s |
| 45 | 0 % | 0 % | 0 % | 0 % | 85 % · 5.5 s | 58 % · 15.1 s | 23 % · 24.1 s |
| 60 fading | 80 % · 0.5 s | 100 % · 1.5 s | 100 % · 2.3 s | 100 % · 2.1 s | 100 % · 1.0 s | 100 % · 1.0 s | 100 % · 0.9 s |
| 56 fading | 57 % · 0.5 s | 95 % · 1.5 s | 92 % · 4.0 s | 97 % · 3.9 s | 100 % · 1.6 s | 100 % · 1.5 s | 100 % · 1.4 s |
| 52 fading | 17 % · 0.5 s | 53 % · 1.5 s | 37 % · 8.7 s | 43 % · 8.2 s | 100 % · 3.2 s | 98 % · 3.2 s | 98 % · 2.6 s |
| 48 fading | 0 % | 8 % · 1.5 s | 2 % · 14.9 s | 2 % · 14.9 s | 63 % · 8.0 s | 67 % · 7.9 s | 43 % · 9.7 s |

### text 1000 B (1,010 bytes with envelope)

| C/N0, dB-Hz | M17 once | M17 3× | APL | APL, best size | HD 1 | HD 2 | HD 3 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 60 | 100 % · 2.2 s | 100 % · 6.7 s | 100 % · 2.5 s | 100 % · 2.5 s | 100 % · 2.9 s | 100 % · 2.2 s | 100 % · 1.8 s |
| 56 | 100 % · 2.2 s | 100 % · 6.7 s | 100 % · 2.5 s | 100 % · 2.5 s | 100 % · 2.9 s | 100 % · 2.2 s | 100 % · 1.8 s |
| 50 | 100 % · 2.2 s | 100 % · 6.7 s | 100 % · 2.5 s | 100 % · 2.5 s | 100 % · 2.9 s | 100 % · 2.2 s | 100 % · 1.9 s |
| 48 | 25 % · 2.2 s | 78 % · 6.7 s | 87 % · 8.0 s | 97 % · 7.2 s | 100 % · 3.1 s | 100 % · 2.8 s | 100 % · 2.6 s |
| 47 | 0 % | 0 % | 0 % | 22 % · 19.0 s | 100 % · 3.4 s | 100 % · 3.3 s | 100 % · 3.7 s |
| 46 | 0 % | 0 % | 0 % | 0 % | 100 % · 4.6 s | 100 % · 6.9 s | 97 % · 9.8 s |
| 45 | 0 % | 0 % | 0 % | 0 % | 92 % · 13.9 s | 53 % · 30.9 s | 12 % · 59.0 s |
| 60 fading | 23 % · 2.2 s | 55 % · 6.7 s | 88 % · 9.3 s | 98 % · 7.1 s | 100 % · 3.6 s | 100 % · 2.9 s | 100 % · 2.4 s |
| 56 fading | 5 % · 2.2 s | 12 % · 6.7 s | 23 % · 12.2 s | 83 % · 14.6 s | 100 % · 4.5 s | 100 % · 4.1 s | 100 % · 3.4 s |
| 52 fading | 0 % | 0 % | 0 % | 3 % · 26.4 s | 98 % · 7.8 s | 98 % · 7.1 s | 95 % · 6.1 s |
| 48 fading | 0 % | 0 % | 0 % | 0 % | 42 % · 19.6 s | 42 % · 23.6 s | 40 % · 19.5 s |

### voice 5 s IMBE (2,768 bytes with envelope)

| C/N0, dB-Hz | M17 once | M17 3× | APL | APL, best size | HD 1 | HD 2 | HD 3 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 60 | 100 % · 5.6 s | 100 % · 16.9 s | 100 % · 6.0 s | 100 % · 6.0 s | 100 % · 7.3 s | 100 % · 5.5 s | 100 % · 3.9 s |
| 56 | 100 % · 5.6 s | 100 % · 16.9 s | 100 % · 6.0 s | 100 % · 6.0 s | 100 % · 7.3 s | 100 % · 5.5 s | 100 % · 3.9 s |
| 50 | 100 % · 5.6 s | 100 % · 16.9 s | 100 % · 6.0 s | 100 % · 6.0 s | 100 % · 7.5 s | 100 % · 5.6 s | 100 % · 4.0 s |
| 48 | 3 % · 5.6 s | 50 % · 16.9 s | 83 % · 19.4 s | 97 % · 15.9 s | 100 % · 7.9 s | 100 % · 6.8 s | 100 % · 5.2 s |
| 47 | 0 % | 0 % | 0 % | 20 % · 37.2 s | 100 % · 8.4 s | 100 % · 7.9 s | 100 % · 6.7 s |
| 46 | 0 % | 0 % | 0 % | 0 % | 100 % · 11.2 s | 100 % · 15.0 s | 100 % · 18.0 s |
| 45 | 0 % | 0 % | 0 % | 0 % | 72 % · 32.0 s | 32 % · 62.8 s | 5 % · 98.4 s |
| 60 fading | 2 % · 5.6 s | 27 % · 16.9 s | 58 % · 20.3 s | 98 % · 17.3 s | 100 % · 9.2 s | 100 % · 7.2 s | 100 % · 4.9 s |
| 56 fading | 0 % | 0 % | 0 % | 73 % · 30.0 s | 100 % · 11.0 s | 98 % · 9.0 s | 98 % · 6.7 s |
| 52 fading | 0 % | 0 % | 0 % | 0 % | 90 % · 18.8 s | 98 % · 16.8 s | 93 % · 11.8 s |
| 48 fading | 0 % | 0 % | 0 % | 0 % | 12 % · 42.2 s | 12 % · 43.5 s | 27 % · 26.6 s |

### voice 10 s Opus 8k (10,018 bytes with envelope)

| C/N0, dB-Hz | M17 once | M17 3× | APL | APL, best size | HD 1 | HD 2 | HD 3 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 60 | 100 % · 19.8 s | 100 % · 59.5 s | 100 % · 20.1 s | 100 % · 20.1 s | 100 % · 26.4 s | 100 % · 18.4 s | 100 % · 14.2 s |
| 56 | 100 % · 19.8 s | 100 % · 59.5 s | 100 % · 20.1 s | 100 % · 20.1 s | 100 % · 26.4 s | 100 % · 18.4 s | 100 % · 14.2 s |
| 50 | 98 % · 19.8 s | 100 % · 59.5 s | 100 % · 20.2 s | 100 % · 20.2 s | 100 % · 26.8 s | 100 % · 18.9 s | 100 % · 14.5 s |
| 48 | 0 % | 5 % · 59.5 s | 67 % · 56.8 s | 98 % · 46.6 s | 100 % · 28.2 s | 100 % · 22.2 s | 100 % · 19.2 s |
| 47 | 0 % | 0 % | 0 % | 3 % · 108.5 s | 100 % · 30.5 s | 100 % · 26.0 s | 100 % · 25.5 s |
| 46 | 0 % | 0 % | 0 % | 0 % | 98 % · 39.0 s | 98 % · 47.9 s | 92 % · 67.2 s |
| 45 | 0 % | 0 % | 0 % | 0 % | 28 % · 114.0 s | 0 % | 0 % |
| 60 fading | 0 % | 0 % | 30 % · 65.1 s | 100 % · 59.3 s | 100 % · 32.6 s | 100 % · 23.6 s | 100 % · 18.3 s |
| 56 fading | 0 % | 0 % | 0 % | 42 % · 89.4 s | 98 % · 39.5 s | 100 % · 29.6 s | 100 % · 23.4 s |
| 52 fading | 0 % | 0 % | 0 % | 0 % | 78 % · 63.8 s | 87 % · 51.4 s | 83 % · 41.1 s |
| 48 fading | 0 % | 0 % | 0 % | 0 % | 0 % | 0 % | 2 % · 81.8 s |

### file 20 kB (20,000 bytes with envelope)

| C/N0, dB-Hz | M17 once | M17 3× | APL | APL, best size | HD 1 | HD 2 | HD 3 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 60 | 100 % · 39.2 s | 100 % · 117.7 s | 100 % · 39.5 s | 100 % · 39.5 s | 100 % · 52.1 s | 100 % · 36.1 s | 100 % · 27.7 s |
| 56 | 100 % · 39.2 s | 100 % · 117.7 s | 100 % · 39.5 s | 100 % · 39.5 s | 100 % · 52.1 s | 100 % · 36.1 s | 100 % · 27.7 s |
| 50 | 98 % · 39.2 s | 100 % · 117.7 s | 100 % · 39.6 s | 100 % · 39.6 s | 100 % · 52.9 s | 100 % · 37.2 s | 100 % · 28.5 s |
| 48 | 0 % | 2 % · 117.7 s | 45 % · 99.5 s | 98 % · 86.0 s | 100 % · 55.7 s | 100 % · 43.7 s | 100 % · 37.0 s |
| 47 | 0 % | 0 % | 0 % | 3 % · 203.9 s | 100 % · 59.6 s | 100 % · 51.2 s | 100 % · 49.3 s |
| 46 | 0 % | 0 % | 0 % | 0 % | 98 % · 77.9 s | 97 % · 91.4 s | 93 % · 126.0 s |
| 45 | 0 % | 0 % | 0 % | 0 % | 7 % · 206.6 s | 0 % | 0 % |
| 60 fading | 0 % | 0 % | 8 % · 131.7 s | 100 % · 115.3 s | 100 % · 64.5 s | 100 % · 45.4 s | 100 % · 35.0 s |
| 56 fading | 0 % | 0 % | 0 % | 37 % · 166.5 s | 100 % · 78.9 s | 100 % · 55.6 s | 100 % · 44.0 s |
| 52 fading | 0 % | 0 % | 0 % | 0 % | 57 % · 124.4 s | 77 % · 95.1 s | 80 % · 77.7 s |
| 48 fading | 0 % | 0 % | 0 % | 0 % | 0 % | 0 % | 0 % |

<!-- /compare -->

## A receiver improvement found on the way

Label: **SYNTHETIC** (IQ samples). Near the limit, FM clicks give a few very large, wrong soft values. Limiting every soft value to 0.5 times the frame's
mean magnitude helps strongly, and 3 or 4 bits are then as good as floating point. Frame loss by receiver rule:

<!-- soft -->

| Rate | C/N0 | Doppler | unlimited | 4 bit, limit 1.5 | 4 bit, limit 0.5 | 4 bit, limit 0.3 | 3 bit, limit 0.5 | 2 bit, limit 0.5 | hard |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | 44 | 0 Hz | 69.5 % | 33.9 % | 8.0 % | 8.5 % | 7.9 % | 13.5 % | 27.4 % |
| 1 | 45 | 0 Hz | 32.2 % | 6.0 % | 0.0 % | 0.4 % | 0.2 % | 1.1 % | 3.7 % |
| 1 | 46 | 0 Hz | 10.8 % | 0.5 % | 0.0 % | 0.0 % | 0.0 % | 0.1 % | 0.9 % |
| 1 | 47 | 0 Hz | 3.1 % | 0.0 % | 0.0 % | 0.0 % | 0.0 % | 0.0 % | 0.0 % |
| 1 | 48 | 0 Hz | 0.7 % | 0.0 % | 0.0 % | 0.0 % | 0.0 % | 0.0 % | 0.0 % |
| 1 | 54 | 4 Hz | 15.5 % | 12.2 % | 8.5 % | 8.6 % | 8.6 % | 9.3 % | 9.7 % |
| 3 | 44 | 0 Hz | 99.8 % | 99.7 % | 99.0 % | 99.2 % | 99.0 % | 99.7 % | 99.7 % |
| 3 | 45 | 0 Hz | 93.4 % | 93.5 % | 85.2 % | 84.9 % | 86.0 % | 93.9 % | 95.4 % |
| 3 | 46 | 0 Hz | 65.4 % | 67.0 % | 43.0 % | 46.3 % | 45.4 % | 67.6 % | 74.1 % |
| 3 | 47 | 0 Hz | 28.5 % | 28.8 % | 9.8 % | 10.1 % | 10.8 % | 23.8 % | 27.6 % |
| 3 | 48 | 0 Hz | 8.1 % | 8.0 % | 2.5 % | 2.9 % | 2.5 % | 8.7 % | 10.8 % |
| 3 | 54 | 4 Hz | 25.7 % | 25.7 % | 20.1 % | 20.2 % | 20.4 % | 23.7 % | 24.5 % |

<!-- /soft -->

The comparison above does **not** use it, because M17's decoder would profit from the same rule and has not been measured with it. It changes no bit on air.

One frame in 25,138 damaged ones passed its CRC-16 with wrong content; 0.4 were expected. The check over the whole object catches such a frame. The transfer then ends REJECTED
and has to be sent again.

The Python decoder manages about 6,000 frames per second on the build computer; a radio delivers 25. It was not timed on a Raspberry Pi.

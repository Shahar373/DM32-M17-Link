<!-- SPDX-License-Identifier: MIT -->
# Modulation comparison

**SIMULATION** (`bench/wave_grid.py`): 53 waveforms, two receiver models, 250 coded frames a point, ideal timing. All values: `results/wave_grid.json`, `results/wave_stress.json`.

- *Spacing*: narrowest of 6.25, 12.5, 20 or 25 kHz that holds the 99 % bandwidth **plus** 1.3 kHz for two radios each 1.5 ppm off at 435 MHz. Bandwidth is not spacing.
- *ACP*: power that falls into the neighbour 12.5 kHz away, ±6.25 kHz wide, relative to the carrier.
- *C/N0*: 10 % loss of a 368-bit frame with rate 1/2, K=7. *Eb/N0* is per information bit at that point.
- *DM32*: its receive path, 12.5 kHz filter. "x % floor" is the bit error rate with no noise at all.

| Waveform | Gross bit/s | Outer dev., Hz | OBW 99 %, kHz | bit/s/Hz | ACP, dBc | Spacing, kHz | C/N0, full receiver | Eb/N0 | C/N0, DM32 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 4FSK 2400 dev 0.28Rs | 4,800 | 672 | 2.8 | 1.70 | -95 | 6.25 | 42.8 | 9.1 | 47.3 |
| 4FSK 2400 dev 0.375Rs | 4,800 | 900 | 3.5 | 1.37 | -91 | 6.25 | 43.3 | 9.6 | 47.0 |
| 4FSK 2400 dev 0.5Rs | 4,800 | 1,200 | 4.4 | 1.10 | -82 | 6.25 | 42.8 | 9.1 | 45.9 |
| 2FSK 2400 h=1 | 2,400 | 1,200 | 4.9 | 0.49 | -76 | 6.25 | 39.9 | 9.2 | 42.7 |
| GFSK 2400 h=0.5 BT 0.5 | 2,400 | 600 | 2.5 | 0.97 | -106 | 6.25 | 40.8 | 10.2 | 45.6 |
| GFSK 2400 h=1 BT 0.5 | 2,400 | 1,200 | 4.0 | 0.61 | -90 | 6.25 | 40.2 | 9.5 | 43.7 |
| 4FSK 4800 dev 0.28Rs | 9,600 | 1,344 | 5.6 | 1.70 | -50 | 12.5 | 46.0 | 9.3 | 47.4 |
| 4FSK 4800 dev 0.375Rs | 9,600 | 1,800 | 7.0 | 1.37 | -43 | 12.5 | 46.4 | 9.7 | 47.1 |
| 4FSK 4800 dev 0.5Rs | 9,600 | 2,400 | 8.7 | 1.10 | -35 | 12.5 | 46.1 | 9.5 | 46.0 |
| 2FSK 4800 h=1 | 4,800 | 2,400 | 9.7 | 0.49 | -31 | 12.5 | 42.8 | 9.1 | 42.9 |
| GFSK 4800 h=0.5 BT 0.5 | 4,800 | 1,200 | 4.9 | 0.97 | -60 | 6.25 | 43.8 | 10.1 | 45.5 |
| GFSK 4800 h=1 BT 0.5 | 4,800 | 2,400 | 7.9 | 0.61 | -42 | 12.5 | 43.1 | 9.5 | 43.5 |
| 4FSK 7200 dev 0.28Rs | 14,400 | 2,016 | 8.5 | 1.70 | -32 | 12.5 | 47.5 | 9.1 | 10 % floor |
| 4FSK 7200 dev 0.375Rs | 14,400 | 2,700 | 10.5 | 1.37 | -27 | 12.5 | 47.9 | 9.5 | 10 % floor |
| 4FSK 7200 dev 0.5Rs | 14,400 | 3,600 | 13.1 | 1.10 | -22 | 20 | 47.5 | 9.0 | 11 % floor |
| 2FSK 7200 h=1 | 7,200 | 3,600 | 14.6 | 0.49 | -18 | 20 | 44.7 | 9.3 | 46.3 |
| GFSK 7200 h=0.5 BT 0.5 | 7,200 | 1,800 | 7.4 | 0.97 | -36 | 12.5 | 45.4 | 10.0 | 45.8 |
| GFSK 7200 h=1 BT 0.5 | 7,200 | 3,600 | 11.9 | 0.61 | -25 | 20 | 44.9 | 9.5 | 44.5 |
| 4FSK 9600 dev 0.28Rs | 19,200 | 2,688 | 11.3 | 1.70 | -26 | 20 | 48.9 | 9.2 | 22 % floor |
| 4FSK 9600 dev 0.375Rs | 19,200 | 3,600 | 14.0 | 1.37 | -21 | 20 | 49.4 | 9.7 | 22 % floor |
| 4FSK 9600 dev 0.5Rs | 19,200 | 4,800 | 17.4 | 1.10 | -15 | 20 | 48.7 | 9.0 | 23 % floor |
| 2FSK 9600 h=1 | 9,600 | 4,800 | 19.5 | 0.49 | -13 | 25 | 45.9 | 9.2 | 12 % floor |
| GFSK 9600 h=0.5 BT 0.5 | 9,600 | 2,400 | 9.9 | 0.97 | -33 | 12.5 | 46.9 | 10.2 | 14 % floor |
| GFSK 9600 h=1 BT 0.5 | 9,600 | 4,800 | 15.9 | 0.61 | -17 | 20 | 46.5 | 9.8 | 18 % floor |
| 4FSK 14400 dev 0.28Rs | 28,800 | 4,032 | 16.9 | 1.70 | -16 | 20 | 50.4 | 9.0 | 32 % floor |
| 4FSK 14400 dev 0.375Rs | 28,800 | 5,400 | 21.1 | 1.36 | -12 | 25 | 50.9 | 9.5 | 32 % floor |
| 4FSK 14400 dev 0.5Rs | 28,800 | 7,200 | 26.2 | 1.10 | -9 | over 25 | 50.3 | 8.9 | 39 % floor |
| 2FSK 14400 h=1 | 14,400 | 7,200 | 29.3 | 0.49 | -4 | over 25 | 47.5 | 9.1 | 22 % floor |
| GFSK 14400 h=0.5 BT 0.5 | 14,400 | 3,600 | 14.9 | 0.97 | -18 | 20 | 49.0 | 10.6 | 22 % floor |
| GFSK 14400 h=1 BT 0.5 | 14,400 | 7,200 | 23.9 | 0.60 | -6 | over 25 | 48.4 | 9.9 | 23 % floor |
| 4FSK 19200 dev 0.28Rs | 38,400 | 5,376 | 22.7 | 1.70 | -12 | 25 | 51.7 | 9.0 | 36 % floor |
| 4FSK 19200 dev 0.375Rs | 38,400 | 7,200 | 28.3 | 1.36 | -9 | over 25 | 52.2 | 9.5 | 38 % floor |
| 4FSK 19200 dev 0.5Rs | 38,400 | 9,600 | 35.1 | 1.10 | -6 | over 25 | 51.6 | 8.9 | 46 % floor |
| 2FSK 19200 h=1 | 19,200 | 9,600 | 39.2 | 0.49 | -4 | over 25 | 48.8 | 9.1 | 31 % floor |
| GFSK 19200 h=0.5 BT 0.5 | 19,200 | 4,800 | 19.9 | 0.96 | -12 | 25 | 50.2 | 10.6 | 25 % floor |
| GFSK 19200 h=1 BT 0.5 | 19,200 | 9,600 | 32.1 | 0.60 | -5 | over 25 | 49.6 | 9.9 | 35 % floor |
| 4FSK 24000 dev 0.28Rs | 48,000 | 6,720 | 28.4 | 1.69 | -10 | over 25 | 52.7 | 9.0 | 38 % floor |
| 4FSK 24000 dev 0.375Rs | 48,000 | 9,000 | 35.6 | 1.35 | -7 | over 25 | 53.1 | 9.5 | 44 % floor |
| 4FSK 24000 dev 0.5Rs | 48,000 | 12,000 | 44.0 | 1.09 | -6 | over 25 | 52.5 | 8.9 | 48 % floor |
| 2FSK 24000 h=1 | 24,000 | 12,000 | 49.2 | 0.49 | -4 | over 25 | 49.7 | 9.1 | 38 % floor |
| GFSK 24000 h=0.5 BT 0.5 | 24,000 | 6,000 | 25.1 | 0.96 | -10 | over 25 | 51.2 | 10.6 | 28 % floor |
| GFSK 24000 h=1 BT 0.5 | 24,000 | 12,000 | 40.4 | 0.59 | -5 | over 25 | 50.6 | 9.9 | 38 % floor |
| DM32 4FSK 4800 dev 0.5Rs (chip pulse) | 9,600 | 2,400 | 8.7 | 1.11 | -37 | 12.5 | 45.7 | 9.0 | 45.8 |
| DM32 4FSK 4800 wide dev 4500 | 9,600 | 4,500 | 14.6 | 0.66 | -18 | 20 | 45.5 | 8.8 | 47.9 |
| DM32 2FSK 4800 (chip pulse) | 4,800 | 2,400 | 10.0 | 0.48 | -30 | 12.5 | 42.7 | 9.0 | 42.9 |
| DM32 4FSK 2400 (each symbol twice) | 4,800 | 2,400 | 8.1 | 0.60 | -44 | 12.5 | 43.6 | 10.0 | 44.0 |
| DM32 2FSK 2400 (each symbol twice) | 2,400 | 2,400 | 9.6 | 0.25 | -39 | 12.5 | 41.2 | 10.5 | 41.2 |
| 4FSK 5400 dev 0.375Rs, DM32 pulse | 10,800 | 2,025 | 8.0 | 1.35 | -40 | 12.5 | 46.4 | 9.2 | 47.0 |
| 4FSK 5400 dev 0.5Rs, DM32 pulse | 10,800 | 2,700 | 9.8 | 1.11 | -31 | 12.5 | 46.2 | 9.0 | 46.1 |
| 4FSK 6000 dev 0.375Rs, DM32 pulse | 12,000 | 2,250 | 8.9 | 1.35 | -35 | 12.5 | 47.0 | 9.3 | 47.0 |
| 4FSK 6000 dev 0.5Rs, DM32 pulse | 12,000 | 3,000 | 10.9 | 1.11 | -28 | 12.5 | 46.4 | 8.8 | 46.6 |
| 4FSK 6400 dev 0.375Rs, DM32 pulse | 12,800 | 2,400 | 9.5 | 1.35 | -33 | 12.5 | 47.3 | 9.3 | 2 % floor |
| 4FSK 6400 dev 0.5Rs, DM32 pulse | 12,800 | 3,200 | 11.6 | 1.10 | -26 | 20 | 46.7 | 8.8 | 2 % floor |

![Bit errors](docs/ber_waveforms.png)
![Occupied bandwidth](docs/occupied_bandwidth.png)

## Findings

1. **M17's 4FSK is a good choice.** Within 12.5 kHz, 6000 symbols/s would carry 25 % more for 0.8 dB and 7200 with narrow deviation 50 % more for about 2 dB; nothing is
   better at no cost.
2. **Narrow GFSK is the efficient way up**, if hardware allowed it: 9600 symbols/s at h = 0.5 carries M17's bit rate in 9.9 kHz, 0.8 dB worse on a full receiver.
3. **Wider deviation at 4800 (±4.5 kHz)** gives no gain at the threshold (0.2 dB), needs 20 kHz spacing and puts −18 dBc into the neighbour.
4. **8-level FSK** was not simulated: the DM32 transmitter takes 2-bit symbols, and it would need about 4 to 5 dB more signal (textbook figure).

## Tolerance (candidates, about 2 dB above their threshold)

| Waveform, receiver | Carrier offset for under 5 % loss | Clock error ±1000 ppm | Timing error 0.2 symbol | 12.5 kHz neighbour, equal type | 25 kHz neighbour |
|---|---|---|---|---|---|
| 4FSK 4800, DM32 | ±1.5 kHz | no effect | 1 % loss | fails between +30 and +40 dB | over +50 dB |
| 2FSK 4800, DM32 | ±1.5 kHz | no effect | none | between +30 and +40 dB | over +50 dB |
| 4FSK 7200, full | ±2 kHz | no effect | 1 % | between +10 and +20 dB | over +50 dB |
| 4FSK 9600, full | ±2 kHz | 1 % | 2 % | between 0 and +10 dB | +40 to +50 dB |
| GFSK 9600, full | ±2 kHz | 2 % | 15 % | about +20 dB | over +50 dB |

The clock test re-times every 192 symbols, as a frame sync does. Neighbour figures come from ideal digital filters: a real radio's reciprocal mixing, blocking and the true FD6818 filter make
them **much worse**. Offsets assume the receiver removes the mean; without that, tolerance is far smaller.

**Fading** (flat Rayleigh, 4 Hz): every waveform needs 12 to 15 dB over its static threshold for under 5 % loss. At 40 Hz (about 100 km/h at 435 MHz) 4FSK needs 1 to 3 dB more and
2FSK less, because its frames last longer than a fade. With a line of sight (Rician, 6 dB) 7 dB over the threshold is enough. None of the waveforms avoids this.

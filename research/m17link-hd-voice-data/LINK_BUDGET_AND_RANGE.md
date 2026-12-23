<!-- SPDX-License-Identifier: MIT -->
# Link budget and range

**ESTIMATE from SIMULATION** (`bench/link_budget.py`, `results/link_budget.json`). Trust the ratios. The kilometres depend on assumptions nobody measured.

| Assumption | Value |
|---|---|
| Transmit power | 5 W (37 dBm) at 435 MHz |
| Antennas | −3 dBi each, handheld at 1.5 m |
| Noise figure | 8 dB |
| Margin for terrain, body and fading | 10 dB |
| Path loss | Egli's median: fourth power of distance |

With a fourth-power law 1 dB is 6 % of range, 3 dB is 19 %, 6 dB is 41 %.

## Frames on the DM32 receiver model (10 % loss)

| Frame | C/N0 | Sensitivity | Range | Against M17 voice |
|---|---:|---:|---:|---:|
| M17 voice, Codec2 3200 | 46.5 | -119.5 dBm | 2.6 km | ×1.00 |
| HD LIVE, IMBE 4400 | 45.9 | -120.1 dBm | 2.7 km | ×1.04 |
| HD LIVE, AMR 4.75 | 46.0 | -120.0 dBm | 2.7 km | ×1.03 |
| HD LIVE, MBE 2400 | 44.1 | -121.9 dBm | 3.0 km | ×1.15 |
| M17 packet | 47.0 | -119.0 dBm | 2.5 km | ×0.97 |
| HD DATA MCS 1 | 45.8 | -120.2 dBm | 2.7 km | ×1.04 |
| HD DATA MCS 2 | 47.1 | -118.8 dBm | 2.5 km | ×0.96 |
| HD DATA MCS 3 | 48.0 | -118.0 dBm | 2.4 km | ×0.92 |
| HD header, sent twice | 45.6 | -120.4 dBm | 2.8 km | ×1.05 |

M17 voice at 46.5 dB-Hz is −119.5 dBm.

## Waveforms, all with the same rate 1/2 code

| Waveform | Information rate | Receiver | Sensitivity | Range | × M17's waveform |
|---|---:|---|---:|---:|---:|
| DM32 4FSK 4800 ±0.5 R (chip pulse) | 4,450 bit/s | DM32 | -120.2 dBm | 2.7 km | ×1.0 |
| DM32 2FSK 4800 (chip pulse) | 2,225 bit/s | DM32 | -123.1 dBm | 3.2 km | ×1.18 |
| DM32 4FSK 2400 (each symbol twice) | 2,225 bit/s | DM32 | -122.0 dBm | 3.0 km | ×1.11 |
| DM32 2FSK 2400 (each symbol twice) | 1,112 bit/s | DM32 | -124.8 dBm | 3.5 km | ×1.3 |
| DM32 4FSK 4800 wide dev 4500 | 4,450 bit/s | DM32 | -120.4 dBm | 2.8 km | ×1.01 |
| 4FSK 2400 ±0.5 R | 2,225 bit/s | full bandwidth | -123.2 dBm | 3.2 km | ×1.19 |
| 4FSK 7200 ±0.5 R | 6,675 bit/s | full bandwidth | -118.5 dBm | 2.5 km | ×0.91 |
| GFSK 9600 h=0.5 BT 0.5 | 4,450 bit/s | full bandwidth | -119.1 dBm | 2.6 km | ×0.94 |
| 4FSK 9600 ±0.5 R | 8,900 bit/s | full bandwidth | -117.3 dBm | 2.3 km | ×0.85 |
| 4FSK 14400 dev 0.375Rs | 13,350 bit/s | full bandwidth | -115.1 dBm | 2.0 km | ×0.75 |
| 4FSK 19200 dev 0.28Rs | 17,800 bit/s | full bandwidth | -114.3 dBm | 1.9 km | ×0.71 |
| 4FSK 24000 dev 0.28Rs | 22,250 bit/s | full bandwidth | -113.3 dBm | 1.8 km | ×0.68 |

![Throughput against range](docs/throughput_range.png)

## Reading it

- **Speed costs range.** On a receiver with full bandwidth, 9600 symbols/s doubles the rate for about 15 % less range, 24000 gives five times the rate for about a third less.
- **On the DM32 a slower rate gains little**: its IF filter stays 12.5 kHz wide, so 2400 symbols/s lets in the same noise. Two levels at 4800 gain 2.9 dB; two levels at 2400 gain 4.6 dB (30 % range) but leave
  1.1 kbit/s, too little for any codec here.
- The best long-range voice is not a new modulation. It is **MBE 2400 with a stronger code on today's waveform**: 2.4 dB, about 15 % more range.
- In moving Rayleigh fading every figure needs roughly 10 to 15 dB more.

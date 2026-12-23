<!-- SPDX-License-Identifier: MIT -->
# Variable symbol rate and bandwidth

## Verdict

| Waveform | On the DM-32UV | On other hardware | Why |
|---|---|---|---|
| 4FSK 4800, ±2.4 kHz (M17's) | **GO** | GO | the only fast waveform both ends support |
| 2FSK 4800, ±2.4 kHz | conditional | GO | 2.9 dB better, half the bits; useful as a control mode. Emission not measured |
| 4FSK or 2FSK 2400 (symbols doubled) | **NO-GO** for voice | – | 1.8 / 4.6 dB better, but 2.2 / 1.1 kbit/s of information, and it still occupies 8 to 10 kHz |
| True 2400, 6.25 kHz spacing | **NO-GO** | GO | the transmitter's pulse is fixed; the wide IF filter eats the gain |
| 4FSK 4800, wide deviation | **NO-GO** | NO-GO | no gain, double the channel |
| 5400 to 6400 | **NO-GO** | – | could just be received, cannot be sent |
| 7200 | **NO-GO** | GO at 12.5 kHz with 0.28 to 0.375 deviation | no transmit; 10 % bit errors on receive |
| 9600 | **NO-GO** | GO at 20 kHz, or GFSK at 12.5 kHz | no transmit; 22 % |
| 14400 | **NO-GO** | conditional, 20 to 25 kHz | |
| 19200, 24000 | **NO-GO** | conditional: 25 kHz only with narrow deviation, or wider | over 30 % |

Numbers: [MODULATION_COMPARISON](MODULATION_COMPARISON.md). Hardware reasons: [HARDWARE_RF_LIMITS](HARDWARE_RF_LIMITS.md).

**So "HD" on this radio must come from better codecs, better coding and better repeat logic, not from more bandwidth.**

## What more bandwidth would bring elsewhere

| Needs | Symbol rate, 4FSK, rate 1/2 | Occupied | Enables |
|---|---:|---:|---|
| 4.4 kbit/s | 4800 | 8.7 kHz | today: IMBE or AMR 4.75 live |
| 6.7 | 7200 | 8.5 to 13 | AMR 5.9, or IMBE + 2 kbit/s data |
| 8.9 | 9600 | 11 to 17 | 8 kbit/s Opus or Speex live; files twice as fast |
| 13 | 14400 | 17 to 26 | 12 kbit/s Opus live |
| 18 to 22 | 19200 to 24000 | 23 to 44 | 16 kbit/s Opus live |

Speech scores rise from 0.77 (4.75 kbit/s) to 0.84 (Opus 12) and 0.87 (Opus 24) on Hebrew clips, for 23 to 32 % less range.

Even with a suitable RF chip the DM32's processor would limit this: 9600 symbols/s doubles modem and Viterbi work (estimated 17 % + 8 % of the processor), Opus needs about 17 KB stack against 6 KB in
the audio task and 25 KB of state, and frame deadlines halve. See [RESOURCE_BUDGET](RESOURCE_BUDGET.md).

## Spectrum: read before proposing any transmission

Not legal advice. The licence holder must confirm with the Ministry of Communications.

- **Israel**: the ministry's [amateur allocation table](https://www.gov.il/BlobFolder/service/radio-amateurs-certificates/he/RadioAmateur_terms-of-allocation-of-frequency-band.pdf)
  gives 144–146 MHz (primary) and 430–440 MHz (secondary) and lists digital emission classes such as F1D and F1E. It states no bandwidth limit for these two bands, so the general duties apply: stay in the
  band, do not disturb others, give way to primary users at 430–440 MHz.
- **IARU Region 1 plan** ([UHF plan](https://www.irts.ie/dnloads/IARU-R1-Bandplan-UHF-2020.pdf), voluntary): 12 kHz in the FM and digital voice segments, 20 kHz at 430.000–431.975 MHz, no width limit at
  433.600–434.000 (434.000 is a centre for digital experiments) and 438–440 MHz. On VHF 20 kHz only at 144.500–144.794 MHz.
- A waveform with 8.7 kHz fits every digital segment. 9600 symbols/s and more belongs only in the 20 kHz and unlimited segments. 435–438 MHz is for satellites: keep out.
- Amateur traffic must be identifiable and its coding public. HD frames carry the callsign in the clear and are described here.
- 2.4 kHz deviation is what the radio already uses for M17. Anything else must first be measured into a dummy load.

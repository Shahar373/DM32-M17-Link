<!-- SPDX-License-Identifier: MIT -->
# Performance profiles

SIMULATION and ESTIMATE; range factors from [LINK_BUDGET_AND_RANGE](LINK_BUDGET_AND_RANGE.md) against M17 voice.

| Profile | Waveform | Voice | Data | C/N0, 10 % loss | Range | DM32 |
|---|---|---|---|---:|---:|---|
| **M17** (baseline) | 4FSK 4800 | Codec2 3200 | packets + APL | 46.5 | ×1.00 | today |
| **LONG RANGE** | the same | MBE 2400, rate 1/3 code | MCS 1 | 44.1 voice, 45.8 data | ×1.15 / ×1.04 | **conditional GO** |
| **BALANCED / HD** | the same | IMBE 4400 | MCS 2 or 3 | 45.9 voice, 47.2–48.0 data | ×1.04 / ×0.92–0.96 | **GO** for the next stage |
| **SHORT RANGE / HIGH SPEED** | 9600 4FSK or more | Opus 8–16 live, or voice + data | 9 kbit/s and up | 48.7 and up | ×0.85 and less | **NO-GO** |

## LONG RANGE
Same frame as HD LIVE with 96 voice bits and a strong code. Speech: STOI is higher than Codec2's (0.74 against 0.69 Hebrew), but in the FP2.1 study its Hebrew recognition errors were
higher (34 % against 28 %). A listening test must decide whether the 2.4 dB are worth it. Two-level 2400 modulation reaches 30 % further but carries no codec available here.
Only the voice gains; the call's late-entry record is protected by the same code and gains too.

## BALANCED / HD
The recommended research target. Better codec, slightly better sensitivity, unchanged spectrum, cheaper processor load than Codec2.
Voice and data at the same time: the frame has no spare bits with IMBE. With MBE 2400 and a rate 1/2 code about 66 bits a frame (1.6 kbit/s) could carry position or text. **Theoretical**, not simulated.

## SHORT RANGE / HIGH SPEED
What it would bring on suitable hardware (full-bandwidth receiver, rate 1/2 code):

| Symbols/s | Information | Spacing | Range | 10 s Opus 12 message (rate × 0.8 for overhead) | Live voice possible |
|---:|---:|---:|---:|---:|---|
| 9,600 | 8.9 kbit/s | 20 kHz | ×0.85 | about 17 s | 8 kbit/s |
| 14,400 | 13.4 | 20–25 | ×0.75–0.77 | about 11 s | 12 kbit/s |
| 19,200 | 17.8 | 25 | ×0.71 | about 8 s | 16 kbit/s |
| 24,000 | 22.3 | over 25 | ×0.68 | about 7 s | 16 kbit/s + data |

Range is against M17's waveform. The DM32 can neither send nor receive these ([HARDWARE_RF_LIMITS](HARDWARE_RF_LIMITS.md)).
On the existing waveform, high speed is MCS 3: 6.8 kbit/s, a 10 s IMBE message in under 8 s.

## GO / NO-GO by codec

| Codec | HD LIVE on DM32 | HD DATA through a computer |
|---|---|---|
| Codec2 3200 | stays the M17 standard; keep improving the encoder | GO |
| **IMBE 4400** | **GO** to a listening test and timing build, after a legal check | GO, same check |
| MBE 2400 | conditional, long range only | conditional |
| AMR-NB 4.75 / 5.90 | **NO-GO**: 6 KB encoder stack, 85 KB flash, patent position unconfirmed | conditional: best score per bit; same legal check |
| Speex 5.95 | **NO-GO**: does not fit the frame well, stack | GO: free licence |
| Opus 6 | NO-GO | NO-GO at 6: worse than IMBE at 4.4 |
| Opus 8 to 12 | NO-GO: bandwidth, memory | **GO** |
| Opus 16, 24 | NO-GO | technically yes, airtime makes it unreasonable |
| MELPe, TETRA ACELP | NO-GO: licences | NO-GO |

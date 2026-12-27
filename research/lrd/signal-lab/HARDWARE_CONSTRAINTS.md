# Hardware constraints used

Source, read only: branch `research/lrd-hardware-phy`, commit `a57193017b408a79c26838ceb8b25a88ac1d8250`,
`research/lrd/hardware/HARDWARE_CONTRACT.md` and `hardware_contract.json`, revision **preliminary-1**. The numbers used are copied to
[`configs/dm32.json`](configs/dm32.json), which every run reads; `results/runs.json` stores the commit with each result.

| Item | Contract | In the model |
|---|---|---|
| Receive samples | real, FM discriminator, 8 kHz, 16 bit; no IQ | the same, rounded and clipped |
| Audio response | about 6 Hz to 3 kHz; +0.8 dB at 10 Hz, -4.1 dB at 3 kHz, -32.8 dB at 3.6 kHz | the same points; below 10 Hz assumed flat (A1), above 3.6 kHz falling |
| Scale | 5.7 to 6.0 counts/Hz | 5.8 |
| Channel filter | 1.7 to 4.5 kHz each side, today 3.75 | 3.75 kHz, steep; others as sensitivity |
| Transmit | four frequencies ±D, ±D/3 per 1/4800 s, D from 100 Hz, one D per transmission | the same, with the pulse of today's modem |
| Offset, clock | ±1 kHz (±200 Hz trimmed), 10 ppm | drawn at random in these ranges |
| Free in `m17link-dedicated` | 9.0 KB RAM, 76.9 KB flash (under the 85 % gate) | budget below |
| Free in `m17link-fp3-full` | 2.4 KB RAM, 1.8 KB flash | nothing proposed here fits |
| Processor | CK803S, 168 MHz, no floating point; about 10 % for a new detector, 30 % at peak | budget below |

## What the proposal costs (ANALYTICAL ESTIMATE, `results/resources.csv`)

| | RAM | Flash | CPU |
|---|---|---|---|
| LRD-M, 60 ms formats, one try | 8.7 KB | 47 KB, of it 31.3 KB text model | 3 % searching and receiving, 8 % for 0.3 s while decoding |
| the same with the small text model (5.4 KB) | 8.7 KB | 21 KB | same |
| with soft values kept for a second try | 10.4 KB: **too much** at ±1100 Hz, fits at ±800 Hz | | |
| listening for 30 ms and 60 ms formats at once | +3.6 KB: **too much** at ±1100 Hz, fits for trimmed radios (±300 Hz) | | |

It fits, with 0.3 KB to spare, so memory is the first thing a firmware prototype must check. Three choices came from it: a front made of one repeated
word (a search with stored spectra needs 50 KB), a convolutional code instead of a polar one (37 KB), and one try instead of two.

## Compatibility classes

| Class | Meaning | Who |
|---|---|---|
| H1 | works with what the contract says today | LRD-L |
| H2 | needs facts the contract calls unknown, no new hardware | LRD-M (A1, A2, A4, A6) |
| H3 | needs a transmitter trick outside the contract (dithered dibits) | 8 or more tones, chirps |
| H4 | not on a DM32 receiver; for an SDR or Raspberry Pi | IQ reception of LRD-M, smoothing over the whole burst |

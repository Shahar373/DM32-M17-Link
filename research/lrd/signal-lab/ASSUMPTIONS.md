# Assumptions

Status: **C** from the S1 contract (preliminary-1), **T** tested as a sensitivity here, **U** unknown, to be measured.

| # | Assumption | Status | If it is wrong |
|---|---|---|---|
| A1 | The 8 kHz samples are the discriminator's output, flat down to **0 Hz** or through a known high-pass that can be undone | C down to 6 Hz, below that **U**, T | **LRD-M fails**; LRD-L still works |
| A2 | The discriminator does not limit, blank or smooth its clicks before the low-pass (full range about ±20 kHz) | **U**, T by the independent check | ±12 kHz limit: 8 dB lost; ±5 kHz: LRD-M dead |
| A3 | Scale 5.8 counts/Hz, known to ±2 %; no automatic level control | C 5.7 to 6.0, T | 2 %: 0.5 to 1.5 dB; 5 %: 2.5 to 4 dB. It can be found from the signal itself (independent check: to 1 %) |
| A4 | AFC does not follow the slow tones | **U**, T | behaves like a high-pass: LRD-M fails unless it can be switched off or undone |
| A5 | Channel filter ±3.75 kHz, steep | C, T | ±1.7 kHz: 0.4 to 0.7 dB better; ±5 kHz: about 1 dB worse |
| A6 | Sender: ±D and ±D/3 at 4800 per second, D ≥ 100 Hz, the same dibit repeated for 60 ms holds its frequency | C for the grid; holding for 60 ms **U** (synthesiser with a high-pass?) | the tones droop: LRD-M fails; the balanced chips of LRD-L tolerate it |
| A7 | Receive to transmit and back: 0.25 s | **U** (0.15 to 0.2 s in earlier studies) | each 0.1 s more costs 0.4 % of the burst, 0.02 dB |
| A8 | Decoding: 0.30 s | estimate | as A7 |
| A9 | Carrier offset between two radios within ±1000 Hz, clock within 10 ppm | C | found up to ±1100 Hz; ±300 Hz would save two thirds of the finder's memory |
| A10 | Drift within ±1 Hz/s during a burst | **U**, T at 3 and 6 Hz/s | see `results/stress_radio.csv` |
| A11 | Phase noise within ±10 Hz of the carrier is small against 60 ms tones | **U** | shorter tones: 30 ms cost about 0.3 dB |
| A12 | Transmitting 25 s at a time is allowed (heat, time-out timer, rules of the band) | **U** | shorter bursts: reach falls with the energy |
| A13 | The path is the same both ways, and both transmit the same power | assumption, T at ±3 dB | the answer is stronger than the message needs by the margin in RESULTS.md |
| A14 | Noise is white and Gaussian; interference as listed in `results/stress_air.csv` | assumption | man-made noise raises N0 for every scheme alike |
| A15 | Both radios know each other's pair number beforehand | design | a stranger's message is found but cannot be accepted |

Dropped on purpose: that more symbols per bit give 10·log10 of the ratio in range or energy. Behind the discriminator that is false for linear filtering
(contract, and our curve `plots/waveforms.png`); it is true again only for re-modulated samples.

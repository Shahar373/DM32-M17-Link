# Assumptions

Status: **C** from the S1 contract (revision 1.0), **T** tested as a sensitivity here, **U** unknown, to be measured.

| # | Assumption | Status | If it is wrong |
|---|---|---|---|
| A1 | The 8 kHz samples are flat down to **0 Hz**, or behind a **known** linear high-pass, which can be undone | C down to 6 Hz, below that **U**, T | known corner, even 5 Hz and 10 % wrong: nothing lost with 30 ms tones. Unknown: 30 ms tones stand 0.1 Hz, 15 ms tones 0.3 Hz. Else **LRD-M fails**; LRD-L still works |
| A2 | The discriminator **never saturates** on noise clicks before its low-pass: it takes phase steps modulo one turn | **U**. Likely, because the contract calls the filter in front of it digital, but nobody has looked | **LRD-M fails**: a stop at ±100 kHz costs 6 dB, at ±20 kHz 14 dB (`results/click_limit.csv`). LRD-L does not notice |
| A3 | Scale 5.8 counts/Hz, known to ±2 %; no automatic level control | C 5.7 to 6.0, T | 2 %: about 0.5 dB; 5 %: 2.4 to 2.9 dB for an idle tone, and 60 ms bursts are lost 3 dB above their limit while 30 ms bursts survive. It can be found from the signal itself (independent check: to 1 %) |
| A4 | AFC does not follow the slow tones. The contract: it is **not** switched off by the tables of either RF set-up | **U**, T | like an unknown high-pass, and it cannot be undone: 60 ms tones suffer at 0.1 Hz, 30 ms tones fail at 0.3 Hz, 15 ms at 0.5 to 1 Hz |
| A5 | Channel filter ±3.75 kHz, steep (set-up B: ±3.0 kHz) | C, T; when the ±1.7 kHz weak-signal filter acts is **U** | LRD-M: ±1.7 kHz gives 0.4 to 0.7 dB more. **LRD-L at ±2 kHz deviation fails behind ±1.7 kHz**; at 1.4 kHz it passes every filter |
| A6 | The sender holds a dibit's frequency for 60 ms | **C**: under 0.2 % droop in 300 ms, measured upstream | - |
| A7 | Receive to transmit and back: 0.25 s | **U** (0.15 to 0.2 s in earlier studies) | each 0.1 s more costs 0.4 % of the burst, 0.02 dB |
| A8 | Decoding: 0.30 s | estimate | as A7 |
| A9 | Carrier offset between two radios within ±1000 Hz (±200 Hz trimmed), clock within 10 ppm | C, T | LRD-M: found up to ±1100 Hz. LRD-L: 20 ppm fine, 30 ppm fails |
| A10 | Drift within ±1 Hz/s during a burst | **U**, T at 3, 6 and 10 Hz/s | 3 Hz/s costs nothing 3 dB above the limit; at 6 Hz/s the carrier leaves the tracker's ±120 Hz and most 60 ms bursts are lost; 10 Hz/s: all |
| A11 | Phase noise within ±10 Hz of the carrier is small against 60 ms tones | **U** | shorter tones: 30 ms cost 0.5 dB for text, 3 dB for a position |
| A12 | Transmitting 25 s at a time is allowed (heat, time-out timer, rules of the band) | **U** | shorter bursts: reach falls with the energy |
| A13 | The path is the same both ways, and both transmit the same power | assumption, T at ±3 dB | the answer is stronger than the message needs by the margin in RESULTS.md |
| A14 | Noise is white and Gaussian; interference as listed in `results/stress_air.csv` | assumption | man-made noise raises N0 for every scheme alike |
| A15 | Both radios know each other's pair number beforehand | design | a stranger's message is found but cannot be accepted |

Dropped on purpose: that more symbols per bit give 10·log10 of the ratio in range or energy. Behind the discriminator that is false for linear filtering
(contract, and our curve `plots/waveforms.png`); it is true again only for re-modulated samples.

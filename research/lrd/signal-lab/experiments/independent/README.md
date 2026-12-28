# Independent check of the re-modulation receiver

Written from a description in words, without looking at `src/lrd/` (nothing here imports it), to answer one question: is a weak narrow tone really still
there in the samples of an FM discriminator? IDEAL SIMULATION: tone and symbol times are given.

`run1.sh` and `run2.sh` write into `_work/independent/`; `results.json` is what they gave, merged. Many minutes on 4 cores.

| Question | Answer |
|---|---|
| exp(j·phase) from 8 kHz samples, against non-coherent IQ | **0.9 to 1.15 dB behind**, 18 to 30 dB-Hz (theory of a limiter on noise: 0.64 dB; the rest is the 3 kHz audio filter) |
| Averaging the frequency samples instead | useless at 18 to 30 dB-Hz |
| Scale wrong by 1 / 2 / 5 % | 0.1 / 0.4 to 0.5 / 2.4 to 2.9 dB more. The scale can be found from the signal to 1 % |
| Unknown first-order high-pass, 0.05 / 0.3 / 1 / 5 Hz | 2.2 to 2.4 / 5.9 to 7.1 / 9.3 to 10.5 / 15 to 17 dB lost |
| The same high-pass, known and undone | nothing lost up to 1 Hz; 1 to 1.5 dB at 5 Hz |
| Discriminator limited at ±20 / ±12 / ±5 kHz | 0.6 / 8 to 8.6 dB / nothing left. **Too kind**: simulated at 48 kHz, where the fastest clicks do not exist. At 768 kHz a stop at ±20 kHz costs 14 dB (`e15_click_limit.py`) |
| Noise added to the samples, 1 / 3 / 10 % of their spread | 0.1 / 0.5 / 4 to 4.7 dB |
| A 0.5 ms all-pass at low audio frequencies | 6.4 to 7.1 dB |
| What to measure | raw samples with a weak carrier on a cable: histogram (2.2 kHz rms, tails beyond ±5 kHz) and a line in the spectrum of exp(j·phase) |

The code is kept as it was written; only the licence lines and the paths in the two shell scripts were changed.

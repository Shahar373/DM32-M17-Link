# Baseline

| | Commit | Used for |
|---|---|---|
| Start of this branch, FP3.1 candidate 3 | `63b778430b5f973439c99ead19f364fd7c6b3b62` | nothing outside `research/lrd/signal-lab/` differs from it |
| Earlier study (S5: adaptive link; HD voice and data) | `da3c59d` | read only, extracted with `git archive`, not merged |
| S1 hardware contract, revision 1.0 | `dd8d7de12448d2567f8f840e7c2c1bd8887952f3` | read only, not merged |
| the same, preliminary-1 | `a57193017b408a79c26838ceb8b25a88ac1d8250` | most runs were made under it; the numbers the simulation uses are the same in both |

## Are our dB the same dB?

| Check | Result |
|---|---|
| S5's end-to-end table, run again from its commit | `blind_messages.csv` identical byte for byte (`./run.sh reference-s5`) |
| FP3.1's data frame on **our** chain, filter ±5 kHz as in S5 | loss 8.8 % at 46 dB-Hz against 8.0 % published; all five points of MCS 1 inside our 95 % intervals. M17 packet: one of six points outside (72.5 % against 65.9 % at 45 dB-Hz, 0.15 dB) |
| The same with the contract's ±3.75 kHz | about 0.7 dB better: 10 % loss at 45.3 dB-Hz. This is the yardstick below |
| Orthogonal FSK, BPSK, Shannon, finite length | formulas checked against closed forms and simulation (`tests/test_units.py`) |
| Simulation rate 24, 48, 96, 192 kHz | the discriminator model gives the same symbol errors (`results/rate_check.csv`) |
| The re-modulation receiver, by someone else's code from a written description | 0.9 to 1.15 dB behind ideal IQ; ours: 0.8 to 1.1 dB (`experiments/independent/`) |

## Today's link on the task (steady signal)

FP3.1 HD DATA at its strongest rate, 18-byte frames, only missing ones sent again. HARDWARE-CONSTRAINED SIMULATION, fast model of the frames
(`src/lrd/fp31.py`; against whole waveforms in fading it is right or too kind to FP3.1, `results/fp31_check.csv`).

| Confirmed within 30 s, C/N0 in dB-Hz | 50 % | 90 % | 95 % | 99 % |
|---|---|---|---|---|
| 100 Hebrew characters, as it is: three tries | 44.7 | **45.4** | 45.6 | 46.1 |
| the same, repeating missing frames until 30 s are over (**equal time**) | 43.5 | **43.9** | 43.9 | 44.0 |
| Position, three tries | 44.2 | **45.0** | 45.3 | 45.7 |
| Position, until 30 s | 43.2 | **43.5** | 43.8 | 44.0 |

Thirty seconds of repeats buy today's waveform 1.5 dB. That is the threshold of the discriminator: below about 43 dB-Hz every frame is lost, however often it is
sent. Note that FP3.1's messenger today confirms texts up to 80 bytes (about 40 Hebrew letters); 100 characters go as a data object.
The earlier study's robust text (two-level, four copies, up to four tries, 40 letters) was published at 38.6 dB-Hz delivered and 39.9 confirmed (90 % level).

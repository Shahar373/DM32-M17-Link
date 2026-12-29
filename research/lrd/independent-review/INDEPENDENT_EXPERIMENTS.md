# Independent experiments

Everything is SYNTHETIC. Python 3 with numpy, scipy, numba, pytest. Results in `results/`, one file per script.

```bash
export OPENBLAS_NUM_THREADS=1
python -m pytest -q tests                      # 3 s
python scripts/bounds.py                       # own work only: no S1 or S2 code
git archive 493fc9f research/lrd/signal-lab | tar x -C DIR
export LRD_S2=DIR/research/lrd/signal-lab      # for the scripts marked S2
python scripts/probe_s2.py repro 100
```

| Script | Question | Own code only | Seeds | Main result |
|---|---|---|---|---|
| `bounds.py` | what may any receiver reach? | yes | in file | 500 bits in 20 s: 12.9 dB-Hz coherent, 16 to 18 non-coherent |
| `pathsim.py` | library: channel, filter, 7 kinds of detector, audio, 8 kHz, rebuild | yes | | |
| `exp_detectors.py` | which detectors keep the gain? | yes | in file | phase step and loop yes; saturating, sine, XOR, product no |
| `exp_noise_test.py` | can noise records tell? | yes | in file | no |
| `exp_linewidth.py`, `linetest.py` | can a carrier tell, at a level one can set? | yes | in file; 7,700,000 | yes, 35 to 40 dB-Hz, 12 s |
| `exp_information.py` | what do S2's bursts allow at best? | yes | in file | 19.7, 19.4, 15.0, 15.5 dB-Hz |
| `exp_fp31.py` | is the reference right? | yes | 7,400,000 | 45.4; 43.8 |
| `exp_s1_spacing.py` | do S1's tones hurt each other? | yes | 7,800,000 | no |
| `exp_deviation.py` | what does the transmitter really send? | yes, driver's formula | none | 87 to 114 Hz for 100 |
| `exp_stats.py` | intervals and tails | refits S2's counts | 7,600,000 | 90 % sound, 99 % extrapolated |
| `exp_payload.py` | do real messages fit? | own messages, S2's coder | 4, 1 | 9 of 20 |
| `exp_false.py` | false openings | S2's receiver | 7,500,000 | 9 in 2 h, nothing accepted |
| `probe_s2_phase2.py` | does the receiver that fits work? | S2 phase 2's receiver (`LRD_S2P2`: tree of `db4fbde`) | 7,900,000 | yes, 0.5 to 0.75 dB worse |
| `probe_s2.py` | S2's exchange under new seeds and new conditions | S2's exchange | 7,300,000 and up | below |

Parts of `probe_s2.py`: `repro`, `causal` (first opening wins), `detector`, `linear` (LRD-L), `notch`, `deviation`, `shorter`, `collision`, `strong`. S2's files are never changed; functions are replaced in memory. S2 used seeds 0 to 299 and 100,000 to 100,199.

Each part takes one to two and a half minutes on four cores.

## Phase 3: `scripts/phase3/`

```bash
git archive 1ee6e93 | tar x -C DIR             # the whole tree: S2's package check needs the licence at its root
export LRD_S2P3=DIR/research/lrd/signal-lab/phase3 LRD_WORK=/tmp/lrd-review
python scripts/phase3/service_defects.py
```

| Script | Question | Whose code | Result |
|---|---|---|---|
| `service_defects.py` | F-23 to F-26 | S2's service, unchanged | shown |
| `race.py`, `race.c` | two tasks on one block, with sanitizers | S2's service, own scheduler | no fault |
| `answer_timing.py` | how slowly may the task poll? | S2's service | 32 ms safe, 60 ms not quite |
| `bounds3.py` | the 19 intervals | own arithmetic | all correct |
| `cycles.py` | cycles an instruction, from upstream's one measurement | S2's emulator, one instruction added | 1.77 |
| `paired.py sat`, `fine` | a discriminator that stops | own transmitter, channel, detector; S2's receiver | 0.9 dB at 300 kHz, 2.5 at 100 |
| `paired.py other` | folding detectors, gain, deviation | the same | 5 % low costs 2.1 dB |
| `paired.py fade` | 1 Hz fading, C against Python | S2's channel and receivers, new seeds | 0.72 dB, real |
| `occupancy.py` | bursts under foreign traffic | S2's receiver, own traffic | only free moments count |
| `carrier_rule.py` | does the A7 rule pass an unsound radio? | S2's judge, own signals | no |

`paired.py` takes 20 to 45 minutes, `race.py` 40 s, the others about a minute.

## Limits

* `probe_s2.py`, `exp_false.py` and `exp_payload.py` run S2's code. They show how it behaves, not that it is right. That part rests on the bounds, the detector study and the FP3.1 link.
* 20 to 100 runs a cell: differences under about 10 points mean nothing.
* All paths here use one upstream table for the audio response, as S1 and S2 do.

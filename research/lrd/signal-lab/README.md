# M17Link Long Range Data: signal laboratory (LRD-S2)

How weak may the signal be for 100 Hebrew characters, or a position, to arrive **and be confirmed to the sender within 30 seconds**, between two DM-32UV as they are?

**Everything here is simulation on a computer.** Nothing was flashed, nothing was transmitted, no radio was connected. What decides whether it is true
on a radio is a five-minute measurement on a cable: [HANDOFF.md](HANDOFF.md).

**Phase 2, the laboratory that reads real recordings, is in [phase2/](phase2/README.md)** ([Hebrew](phase2/START_HE.md)). It also corrects some of the figures below: [phase2/docs/HARDWARE_UNCERTAINTY.md](phase2/docs/HARDWARE_UNCERTAINTY.md).

| Read | For |
|---|---|
| [RESULTS.md](RESULTS.md) | the numbers, with their uncertainty and the ideas that failed |
| [RECOMMENDATIONS.md](RECOMMENDATIONS.md) | the three candidates and what to do next |
| [HANDOFF.md](HANDOFF.md) | questions to the hardware work, bench validation, open ends |
| [STATUS.md](STATUS.md) | what is finished |
| [RESEARCH_PLAN.md](RESEARCH_PLAN.md), [BASELINE.md](BASELINE.md) | the method; today's link on the same yardstick |
| [ASSUMPTIONS.md](ASSUMPTIONS.md), [HARDWARE_CONSTRAINTS.md](HARDWARE_CONSTRAINTS.md) | what is taken for granted, and what it costs if wrong |
| [docs/PROTOCOL.md](docs/PROTOCOL.md) | the waveform and the exchange |

## Commands

Linux, Python 3.11 or newer, a C compiler. Run from this directory. `LRD_CPUS=2` limits the processes; `LRD_PYTHON=...` uses another Python.

| Command | What | Time on 4 cores |
|---|---|---|
| `./run.sh setup` | virtual environment in `_work/` | 1 min |
| `./run.sh test` | 170 tests | 40 s |
| `./run.sh smoke` | one message through everything, strong, weak and far too weak | 20 s |
| `./run.sh reference` | FP3.1's frame on our chain against its published curve | 2 min |
| `./run.sh reference-s5` | the earlier study's table, byte for byte, from its own commit | 3 min |
| `./run.sh full` | every experiment, the summary and the plots | about 1.5 h (estimate: the parts were timed one by one) |
| `./run.sh summary`, `./run.sh plots` | thresholds, attribution and candidates; the pictures, from the stored results | 1 min |

One experiment alone: `_work/venv/bin/python experiments/e12_final.py text` (each file says its parts in the first lines).

## Contents

| | |
|---|---|
| `src/lrd/` | `units` numbers and bounds, `radio` waveforms, channels and the DM32's receive path, `fec` + `fec.c` codes, `modem` LRD-M, `linear` LRD-L, `detect` soft values, `text` + `packet` payload, `exchange` the 30 s with the answer, `fp31` today's link |
| `experiments/` | e0 to e16, `independent/` a second implementation of the central claim |
| `configs/` | the S1 contract's numbers, text models, test messages |
| `results/` | CSV; `runs.json` says for each file the seeds, the commit and the contract revision |
| `plots/` | pictures of those files |
| `tests/` | 170 tests |

The text model was trained on sentences of [Tatoeba](https://tatoeba.org) (CC BY 2.0); attribution is needed if the table is ever shipped.

<!-- SPDX-License-Identifier: MIT -->
# LRD-S2, phase 2: a laboratory for real recordings

Does the DM-32UV's discriminator keep enough of a weak signal for LRD-M? This is the tool that will answer it, offline, from recordings. **Not one hardware recording exists yet.** Everything here was tried on simulated radios with planted faults (HOST, SYNTHETIC, SIMULATION).

**Start here: [START_HE.md](START_HE.md) (Hebrew).** Windows: double-click `START_LAB.bat`. Linux and Raspberry Pi: `./start_lab.sh`. To see it without installing anything open [examples/example-report-SYNTHETIC.html](examples/example-report-SYNTHETIC.html) in a browser.

| Page | Answers |
|---|---|
| [docs/RESULTS.md](docs/RESULTS.md) | phase reconstruction, deadlines, candidates side by side, strong signals |
| [docs/HARDWARE_UNCERTAINTY.md](docs/HARDWARE_UNCERTAINTY.md) | what is unknown, corrections to phase 1, **the next recordings, in order**, what stays blocked |
| [docs/DECISION_CRITERIA.md](docs/DECISION_CRITERIA.md) | how a recording becomes a judgement, and what it can never show |
| [docs/MEMORY.md](docs/MEMORY.md) | does the receiver fit the radio |
| [docs/CAPTURE_FORMAT.md](docs/CAPTURE_FORMAT.md) | LRD-CAPTURE-V1 at `3accdc3`: what was compared with S1 |
| [docs/IQ_FORMATS.md](docs/IQ_FORMATS.md) | SDR files, their checks, recording with the RSP1B |

## Commands

```bat
START_LAB.bat
START_LAB.bat demo
START_LAB.bat test
```

By hand, from this folder:

```bash
python -m lrdlab check CAPTURE...                                  # only: does the file obey the contract?
python -m lrdlab analyse CAPTURE... -o report.html --json numbers.json
python -m lrdlab analyse CAPTURE --sdr RECORDING.wav --offset 25000
python -m lrdlab sdr RECORDING.wav --offset 25000                  # is that carrier steady enough to test with?
python -m lrdlab serve --folder D:\recordings
```

The page is served on 127.0.0.1 only. It sends nothing, loads nothing from outside and never opens a radio or an SDR. Reports are single files that work without it.

## Every number again

Linux, a C compiler, Python 3.11 or newer:

```bash
./run.sh setup
./run.sh test
./run.sh example
./run.sh full
```

`test` takes about two minutes, `full` about three hours on 4 cores. `results/runs.json` names command, seeds and time of every table. Phase 1 is untouched: its results, its code and its 170 tests (`../run.sh test`).

## What is where

| | |
|---|---|
| `lrdlab/capture.py`, `iq.py` | readers and their checks |
| `lrdlab/analyse.py`, `phase.py`, `pair.py` | one capture; phase and the growth test; a DM32 and an SDR side by side |
| `lrdlab/decide.py` | the judgements |
| `lrdlab/session.py`, `page.html`, `server.py`, `model.json` | report, page, local server, simulated values shown beside |
| `lrdlab/synth.py`, `path.py` | the synthetic recordings; a DM32 with faults of choice |
| `lrdlab/nocc.py` | decoder without a C compiler |
| `native/` | the receiver in fixed-point C, for the memory question. Not firmware |
| `experiments/`, `results/` | phase 2's simulations |

Not in git: `captures/`, `reports/`, `_work/`. Large recordings do not belong in the repository.

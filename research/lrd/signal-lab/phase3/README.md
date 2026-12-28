<!-- SPDX-License-Identifier: MIT -->
# LRD-S2, phase 3: the 50-symbol/s receiver in C, as small as the radio

Can the long-range waveform of phase 2 live in the DM-32UV's dedicated profile beside ordinary M17Link? This folder holds a working receiver, sender and transaction in fixed-point C, compared with Python, compiled with the firmware's compiler and linked into a throw-away copy of the firmware.

**Nothing here was flashed, transmitted or measured on a radio.** It is not production firmware and not part of FP3.1.

| Page | Answers |
|---|---|
| [docs/RESULTS.md](docs/RESULTS.md) | thresholds, C against Python, K = 7 or 9, transactions, faults of the line |
| [docs/RESOURCES.md](docs/RESOURCES.md) | flash, RAM, stack, processor, deadlines, margins |
| [docs/HARDWARE_UNCERTAINTY.md](docs/HARDWARE_UNCERTAINTY.md) | what the radio may do to it, when to fall back to LRD-L |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | the smallest thing worth building, modes, screen |
| [docs/INTEGRATION_HANDOFF.md](docs/INTEGRATION_HANDOFF.md) | for FP3.1-S7: files, hooks, promises, open points |
| [windows-lab/README.md](windows-lab/README.md) | the analysis laboratory as one ZIP |
| [docs/REVIEW_QUESTIONS.md](docs/REVIEW_QUESTIONS.md) | before the integration review: saturation, memory and processor beside HD DATA, stack paths, durations, false messages, slow fading, what is shown and what is assumed |
| [docs/EARLY_REJECTION.md](docs/EARLY_REJECTION.md) | what other people's bursts cost, and a proposal to let go of them early |
| [STATUS.md](STATUS.md) | what is done, what is not |

## The waveform

Exactly phase 2's `448s1w50`: four tones at ±100 and ±300 Hz, 20 ms each (96 equal dibits of the ordinary 4800/s transmitter), 96 tones of front, a tag of 16 in the middle and at the end, K = 9 rate 1/3 tail-biting, a 24-bit checksum tied to the pair. Formats: 440 tones for 96 bits, 690 for 176, 1040 or 1190 for 448. The answer: 144 tones.

## Commands

Linux, a C compiler, Python 3.11 or newer:

```bash
./run.sh setup
```

```bash
./run.sh test
```

```bash
./run.sh full
```

```bash
./run.sh tables --check
```

```bash
./run.sh package --check
```

`results/runs.json` names command, seeds and time of every table. No number in a table is typed.

Three commands need the firmware's tools. Its build script (`firmware/`, see `docs/development/BUILD_MATRIX.md`) fetches them and leaves a work directory and a log:

| Variable | Is |
|---|---|
| `CSKY_BIN` | `WORK/toolchain/opt/csky-elf/bin` |
| `M17LINK_FW_WORK` | that work directory, with the patched tree in `pr/` |
| `M17LINK_FW_TREE`, `M17LINK_FP31` | `WORK/pr`; a checkout of `integration/field-preview-3.1` |

```bash
CSKY_BIN=WORK/toolchain/opt/csky-elf/bin ./run.sh cost
```

```bash
M17LINK_FW_WORK=WORK ./run.sh trial --log BUILD.log --out /tmp/trial
```

The trial copies the tree and changes only the copies.

## What is where

| | |
|---|---|
| `native/` | receiver, codes, messages, transaction; tables made by `build.py`; `emulate.py` runs the compiled code instruction by instruction |
| `integration/` | the service for the firmware's two tasks and the build trial |
| `experiments/`, `results/` | measurements by simulation, counts, sizes |
| `tests/` | host tests |
| `windows-lab/` | the laboratory's package |

Phases 1 and 2 are untouched.

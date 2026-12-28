<!-- SPDX-License-Identifier: MIT -->
# Status of phase 2

2026-12-28. **The laboratory works on synthetic recordings. No recording from a radio or an SDR exists, so nothing about the DM-32UV has been confirmed or ruled out.** Nothing was flashed, transmitted or connected.

| Part | State | Label |
|---|---|---|
| Reader for LRD-CAPTURE-V1, pinned to `3accdc3`, compared with S1's validator | done | HOST |
| Reader for WAV, RF64, SigMF and raw IQ | done. No file from SDRconnect or an RSP1B was at hand | HOST |
| Analysis of one capture; growth test for clicks and phase; notch at zero | done | SYNTHETIC |
| Pairs of DM32 and SDR | done | SYNTHETIC |
| Decisions | done; thresholds come from simulation | SYNTHETIC |
| Page with 12 views, Hebrew and English, report as one file, local server | done; tried in Chromium on Linux | HOST |
| `START_LAB.bat` | written, checked by reading. **Never run on Windows**: none here | not verified |
| `start_lab.sh` | run from a clean copy with a new environment | HOST |
| Phase receivers, faults, deadlines, candidates side by side, fading, strong signals, K = 7, pauses | done | SIMULATION |
| Independent review | fifteen findings, all fixed, each with a test where one is possible (`tests/test_review.py`) | HOST |
| Receiver in fixed-point C, memory | done; never on the radio, no cycles measured | BUILD, HOST |

Blocked, and by what: [docs/HARDWARE_UNCERTAINTY.md](docs/HARDWARE_UNCERTAINTY.md#what-stays-blocked).

**Next:** the owner decides on S1's laboratory image (receive only, one named radio). Then the noise captures and the weak carrier, in the order given there.

# Hand-off

- Branch `research/lrd-signal-lab`, same branch as phase 1, no pull request (none was asked for). Nothing outside `research/lrd/signal-lab/` was touched. Phase 1's results and code are unchanged; its `README.md` and `STATUS.md` got a pointer to here.
- For the FP3.1 integration: what K = 7 and pauses for the PTT key cost is in [RESULTS](docs/RESULTS.md#two-wishes-of-the-firmware-side-x11_optionspy); the memory page now counts the stack floor and the HD DATA pool.
- For S1: the cost of a detector that stops at ±300 kHz is 3.1 to 3.9 dB, not 1.1 (phase 1 simulated too coarsely). The capture contract stays as it is. The rebuild of S1's 80 and 50 symbols/s modes in `experiments/plans.py` wants a look from S1.
- Tests: `./run.sh test` (113 pass); phase 1: `../run.sh test` (170 pass).
- Not done: a C receiver for S1's 50/s modulation in the long frame, now the first choice for a single waveform; pauses for the PTT key with that modulation; anything on a radio.

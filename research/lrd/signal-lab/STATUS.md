# Status

**Phase 1 finished, as a simulation study** (published at `493fc9f`). Phase 2: [phase2/STATUS.md](phase2/STATUS.md). 2026-12-28. Nothing was flashed, transmitted or measured on a radio.

| Milestone | State | Evidence |
|---|---|---|
| 1 Baseline and reproduction | done | earlier study's table identical byte for byte; FP3.1 curve within 0.15 dB |
| 2 Channel, noise, bounds | done | `tests/test_units.py`, `tests/test_radio.py` |
| 3 Slow FSK against the reference | done | e1, e2 |
| 4 Acquisition and a receiver a radio could hold | done | e5, e6, `lean()` in `src/lrd/modem.py` |
| 5 Compression, codes, combining | done | e3, e4 |
| 6 Whole exchange with answer and 30 s | done | e8, `tests/test_exchange.py` |
| 7 Shortlist, validation with unused seeds, second implementation | done | e12, `experiments/independent/` |
| Added: contract 1.0, saturating discriminator, fast vehicle, width of the fallback | done | e10, e12, e15, e16 |

# Hand-off: Session LRD-S2

- Branch: `research/lrd-signal-lab`, from `63b778430b5f973439c99ead19f364fd7c6b3b62`; no pull request (none was asked for).
- Done (SIMULATION): LRD-M, 100 Hebrew characters confirmed in 30 s at 20.8 dB-Hz (30 ms tones) or 20.3 (60 ms), 90 % of the time; FP3.1 needs 45.4, or 43.9 when it may repeat for 30 s.
  LRD-L, which asks less of the radio: 30.3 dB-Hz, and the only one that works at 90 km/h.
- Not done, and why: anything on hardware (forbidden here, and the next step); firmware (waits for the measurement); coherent reception; 8 or more tones; LRD-L at 1.0 to 1.4 kHz deviation as a
  whole exchange; LRD-M with 15 ms tones as a radio-sized receiver; FP3.1 at 36 Hz Doppler.
- Tests run: `./run.sh test` 170 passed; `smoke`, `reference`, `reference-s5`, `summary`, `plots` from a fresh clone with a fresh environment. `./run.sh full` was not run in one piece: every experiment in it was run by itself.
- Results and code: the simulation files `exchange_*`, `final_*`, `stress_*`, `false` and `bursts_*` were made after the last change to LRD-M that alters a result (`exchange_linear` is older; it does not use that code). Three later changes do not touch them: a switch for a saturating
  discriminator (off by default), a wrong scale for the linear receiver (zero by default), and the contract's revision number (`results/runs.json` still names the revision each file was made under).
- Contracts changed: none. Integration requests: none. Hot files touched: none; nothing outside `research/lrd/signal-lab/`.
- Hardware checks needed: [HANDOFF.md](HANDOFF.md), Q1 to Q8.
- Next step: the five-minute measurement on a cable.

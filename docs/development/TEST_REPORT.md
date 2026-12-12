# Test report

**Date:** 2026-12-12. **Commit:** branch `claude/stoic-goldberg-go1z0c`.

**Host:** Linux container with 4 vCPU (Intel Xeon @ 2.1 GHz), gcc 13, Python 3.12, PySide6 6.12.1 offscreen.

**Every result here is HOST, SIMULATION or BUILD. No hardware measurements exist yet.**

## Summary
| Suite | Result | Label |
|---|---|---|
| `test_core` (C) | 1233 checks, 0 failures | HOST_VERIFIED |
| `test_kiss` (C, includes fuzzing of the decoder and stream/control parsers) | 13,841 checks, 0 failures | HOST_VERIFIED |
| `test_tnc` (C, TNC state machine) | 37 checks, 0 failures | HOST_VERIFIED |
| `test_onair_host` (C, plugin loaded with dlopen by a stand-in host) | 12 checks, 0 failures | HOST_VERIFIED |
| ctest | 4/4 passed | |
| ASan + UBSan (core, KISS, TNC) | clean | HOST_VERIFIED |
| pytest `tests/integration` | **107 passed, 0 failed** | |
| ↳ test_pipeline | 20 (CLI gen → decode, IQ, voice 3200/1600, AWGN, sync loss) | HOST/SIMULATION_VERIFIED |
| ↳ test_kiss | 18 (SDK, simulated TNC, safety rules) | SIMULATION_VERIFIED |
| ↳ test_ui_mock | 51 (navigation, safety, screenshot regression) | SIMULATION_VERIFIED |
| ↳ test_studio | 8 | HOST_VERIFIED |
| ↳ test_onair_manifest | 3 | HOST_VERIFIED |
| ↳ test_replay | 7 (SigMF cf32/ci16/ci8/cu8, 1.92 MS/s, centre-frequency tuning) | SIMULATION_VERIFIED |
| Official m17-conformance f11283b | **969 pass, 0 fail, 0 skip, 0 error, 17 info** | HOST_VERIFIED |
| `m17kiss.py --sim selftest` | PASS | SIMULATION_VERIFIED |
| RadioFoundry host tests on PR 1593 + our overlay | 314 programs, 1,392,821 checks, 0 failures (4 m 35 s) | HOST_VERIFIED (upstream tests) |
| Firmware profiles (csky-elf-gcc 14.2.0) | 5/5 built, 0 warnings; stack check passes | BUILD_VERIFIED |
| Windows (MinGW cross) | core DLL, CLI, tests and plugin DLL built, 0 warnings; **not executed** | BUILD_VERIFIED |
| Windows MSVC, CI on GitHub | not run yet | IMPLEMENTED |

## Required test categories

| Category | Where |
|---|---|
| Callsign encoding/decoding | test_core (addresses, all categories); conformance layer 1 |
| Frame parsing | test_core; conformance layers 2–4 |
| FEC and integrity | test_core (Golay all patterns, Viterbi with error injection, CRC) |
| Packet reconstruction | test_core; test_pipeline (SMS UTF-8, truncated transmission) |
| Codec 2 audio | test_pipeline `test_voice_bits_exact_over_iq` (3200, 1600) |
| KISS framing and escaping | test_kiss (C), test_kiss.py |
| Truncated serial frames, malformed input | test_kiss fuzz: random bytes, bad escapes, overflow |
| Noise and frequency offset | test_pipeline AWGN, ±3 kHz, clock ppm; sweep |
| Sync loss and recovery | test_pipeline `test_sync_loss_and_reacquire` |
| Queue saturation | test_kiss.py (`test_sim_queue_saturation_is_bounded`, `test_client_rx_queue_bounded`); test_tnc (modem queue full → frame dropped and counted) |
| UI navigation | test_ui_mock |
| Resource usage | firmware/profiles.md (flash, RAM, stack); decoder CPU (below) |
| Firmware build reproducibility | pinned SHAs + toolchain digest; `build_profiles.sh` |
| Safe initialization and shutdown | test_tnc (disarmed at power-up, arm pending until confirmed, underrun stop, maximum duration, disarm aborts the stream, RX-only profile refuses arming); test_kiss.py (`test_sim_defaults_to_no_tx`, `test_sim_underrun_sends_empty_frame`, `test_sim_max_tx_duration`, `test_sim_violation_terminates_stream_and_disarm_aborts`) |

## Performance (measured on the host)
- **Decoder CPU, 60.5 s BERT stream, `m17link decode`, one thread:**

  | Input | CPU time | Speed |
  |---|---|---|
  | baseband 48 kHz | 0.25 s | 243× real time |
  | IQ 48 kS/s | 0.41 s | 148× |
  | IQ 240 kS/s | 0.88 s | 68× |
  | IQ 1.92 MS/s | 3.2 s | 19× |

  Peak RSS is 14 MB.
- **Processing latency:** one frame (40 ms) plus filter delay. Not measured end to end on hardware.
- **Queue overruns:** counted everywhere. None occurred in the tests, except where a test provokes them on purpose.

## Simulation results (synthetic, see SDR_DECODER.md)
- **PER, 100-byte packets:** 1.0 at 6 dB CNR, 0.25 at 8 dB, 0 at 10 dB and above.
- **Frequency offset:** −3 … +3 kHz at 20 dB CNR, every packet OK.
- **BERT after FEC:** 8.7e-3 at 6 dB; 0 errors in 39,176 bits at 8 dB.
- **Wrong "trusted" stream payloads:** 35 of 408 frames at 6 dB, 4 of 891 at 8 dB, 0 at 9 dB and above.

## Not tested (needs hardware or the operator)
- anything on the DM-32UV
- RSP1B or PLUTO captures
- OnAir load in the real application
- Windows execution
- Raspberry Pi 5 performance
- on-air goodput, audio continuity on a real link

## Failures
None in the final runs.

Problems found and fixed during development (details in the git history):
- a UBSan report on `memcpy` with NULL when the length is 0
- a spectrum scaling bug in Studio
- the plugin exporting core symbols
- a 1600 Codec 2 non-determinism, worked around by comparing bits
- the trusted-frame gate made stricter after AWGN sweeps

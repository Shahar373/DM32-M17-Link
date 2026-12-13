# DATA ONLY test report (Phase 8)

Date: 2026-12-13. Branch `claude/nice-ramanujan-2zu5nc` on `codex/c1a-timing` 8d7c583.
Environment: Linux container, Python 3, PySide6 offscreen, M17Link Core built with CMake (`build/`).

**Everything here is host or simulation evidence. No radio was connected; nothing is HARDWARE_VERIFIED.**
Simulation level is named per test: PROTOCOL SIMULATION (frame-level two-peer model of the firmware's stream rules,
`m17link.peer_sim`), APPLICATION (session/GUI over that model), MODEL (benchmark with exact air time). No IQ and no
RF simulation is involved in these tests.

## 1. Totals

| Run | Command | Result | Duration |
|---|---|---|---|
| Full host regression | `QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests/sdk tests/integration tests/tools -p no:cacheprovider` | **309 passed, 3 skipped, 0 failed** | 76.7 s |
| Core C tests | `cd build && ctest` | 7/7 passed | 0.3 s |
| New Phase 8/9 tests only | the 7 files below | 77 passed | 40.5 s |
| Baseline before this work | same pytest command on 8d7c583 | 232 passed, 3 skipped | 36 s |

Skipped (pre-existing, unrelated): 3 tests in `tests/integration/test_pipeline.py` need the Codec2 build
(`tools/scripts/build_codec2.sh`).

## 2. New tests

| File | Tests | Level | Covers |
|---|---|---|---|
| tests/sdk/test_data_only_protocol.py | 32 | PROTOCOL SIM | sizes 0,1,12,13,15,16,17,100,255,256,512,1024,2048,3835,3836,3837 (0 and 3837 rejected); binary with NUL, Hebrew; missing first/middle/last frame; corruption; duplicates; wrong callsign/CAN/stream type; broadcast; channel CAN; voice during data; unexpected EOS; wrong length field; CR-001 pacing drift; ring overflow; 0-byte frame vs ABORT; max TX time; seed reproducibility; 1000-transfer run |
| tests/sdk/test_data_session.py | 14 | APPLICATION | states, authorization wait/timeout, validation, no duplicate send, cancel → ABORT, TX inhibit, busy channel, unplug, manual retry, export log, receive and reject, port exclusivity, thread leaks over repeated connect, shutdown during transfer |
| tests/sdk/test_payloads.py | 11 | HOST | UTF-8/Hebrew/RTL detection, HEX, JSON, CSV, files, safe file names, no-overwrite writes |
| tests/integration/test_data_only_studio.py | 7 | APPLICATION (Qt offscreen) | Hebrew send to SUBMITTED, broadcast confirmation, validation messages, file size limits, save without overwrite, export, serial exclusivity with Conversations, tab present in the main window |
| tests/sdk/test_apl_over_data_only.py | 2 | PROTOCOL SIM | fragmented file with selective retransmission over DATA ONLY; without the half-duplex guard datagrams collide |
| tests/tools/test_file_transfer_bench.py | 2 | MODEL | benchmark runs and is deterministic |
| tests/sdk/test_bidi.py | 9 | HOST | required Hebrew sentences; 3000-case differential vs python-bidi |

## 3. Key results

- **No false accept:** 1000 transfers, random sizes 1–3836 B, random binary, loss 0.2 % + corruption 0.2 %
  (seeds: sizes `20261213`, channel `7`): every delivered datagram byte-exact; zero zero-fill. 5.7 s.
- **CR-001 evidence:** the unchanged SDK pacing (relative 40 ms sleeps) delivers 100 B and 1000 B but loses 3836 B
  with 1 zero-filled frame in the real-time run; in the deterministic test 1 ms/frame drift with no lead fails; absolute
  deadlines with a 3-frame lead and ±10 ms jitter pass.
- **Never DELIVERED without ACK:** the session ends at SUBMITTED (radio counters confirm the burst); DELIVERED is
  reserved for a real receipt, which DATA ONLY does not have yet.
- Benchmark (MODEL, docs/development/FILE_TRANSFER_BENCHMARK.md): 50 KB clean — APL over packets 2466 bit/s, stream
  with 1 KB fragments 2113 bit/s, stream with 3836 B fragments 2818 bit/s; at 2 % frame loss only APL over packets
  completes (1281 bit/s).

## 4. Limits

The firmware model follows m17_tnc.c and overlay 0002 as read, not as run: modem timing, LSF/preamble length, the
CDC USB scheduler and RF are modelled, not measured. Busy-channel behaviour of the real radio is unknown (Q-1).
Hebrew screens are Pillow prototypes, not uiSim.

## 5. Reproduce

```bash
cmake -S . -B build && cmake --build build && (cd build && ctest)
pip install PySide6 pyserial numpy pytest python-bidi
QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests/sdk tests/integration tests/tools -p no:cacheprovider
PYTHONPATH=host/sdk/python python3 tools/benchmark/file_transfer.py --quick
```

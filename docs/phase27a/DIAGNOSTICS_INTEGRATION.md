# Device diagnostics integration (SOURCE REVIEW, HOST, SYNTHETIC)

- Level 2 in RC1: debug-link views `m17_diag` (50), `m17_diag_audio` (51), `m17_diag_err` (52), `m17_diag_atest`
  (53, because the Audio Test is linked) plus `m17_stack` and `tasks`. Device info on the radio (OK 8 9).
- Read only, on the radio and on the PC. The collector (`tools/device-diagnostics/devdiag.py`) sends only the six
  allowlisted requests, keeps documented keys only, asks for typed `READ`, checks the port name, and uploads nothing.
- Windows launchers (`*.bat`) honour `M17_NOPAUSE` and `M17_NO_OPEN` (for CI); CRLF line endings kept. CI runs
  `START_DIAGNOSTICS_DEMO.bat` from a path with a space and Hebrew letters and checks that `COLLECT_DIAGNOSTICS.bat`
  without a port stops before connecting (exit 2).

## Evidence

| Check | Result |
|---|---|
| `tests/device_diagnostics` (pytest) | 83 passed (80 from PR #18 + 3 added in 27A) |
| Firmware module, 20,000 snapshot cycles, plain and ASan + UBSan | 0 bad cycles, widest answer 872 B of 1024 |
| Section 53 with the real `m17l_atest.c` | 22 keys, 453 B, 41 checks |
| Host collector, 10,000 damaged synthetic answers | 0 failures (`data/diag_campaign.json`) |
| Example reports (healthy, low stack, low heap, audio exhaustion, unexpected restart, missing fields) | [diagnostics/examples](diagnostics/examples/README.md): PASS, WARN ×5 |

## Collector corrections made in Phase 27A (§14)

1. Audio Test failures graded WARN (PTT preemption and `busy` stay PASS).
2. A full-level radio that does not answer a view: WARN, "NOT ANSWERED … a partial snapshot" (was PASS / "minimal level").
3. Junk schema/units values cleaned before they reach the summary (no terminal control characters).
4. `make_kit.py` runs on Python 3.12 (was 3.13-only).

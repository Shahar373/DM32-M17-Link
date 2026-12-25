<!-- SPDX-License-Identifier: MIT -->
# S4 locking package on integration `1c8de324`

2026-12-25. **HOST / SIMULATION:** real processes and lock files, a pseudo-terminal or the simulated DM32. No radio, no Pi.
No new web page or feature registration is in it.

| Finding | Commit subject | Tests |
|---|---|---|
| S4-1 to S4-4 | the four cherry-picks (`-x` names the original) | `test_fp31_s4_review.py` |
| queued during a lease | "hold what was queued while the cable was lent" | the same file |
| S1-11 (the shared part) | "port locks are all or nothing" | `test_fp31_s4_ownership.py` |
| OW-1 | "the SDK's serial transport locks the port" | the same file |
| S4-5 | not in this package: the code it was in is not on integration | `tests/fp31/test_python311.py` |

## Changes of behaviour

- `SerialTransport` refuses a port that another process holds, or for which a required lock cannot be taken. A process that
  holds the lock already (`hold_port`, a CPS or diagnostic lease) opens as before.
- A user who may not write in a gateway's lock directory can no longer open a serial port on that computer. On the Pi:
  run as a member of `m17gw`, or as the service's user. **Not tested on a Pi**, and the Phase 10 folder's mode there is not verified.
- `hold_port` without `run_dir` locks every known directory. With `run_dir` it locks exactly what was named.

## For the other sessions

- **S7:** apply [004-s7-ow1.patch](requests/004-s7-ow1.patch) in the same merge, or
  `test_sdk_commands_that_still_ignore_the_lock` fails by design. With it `tests/fp31_integration`: 21 passed.
- **S1 (S1-11):** `GatewayLease.acquire` still filters the named directories with `isdir` before it calls `hold_port`.
  Pass `run_dir=lock_dir` and `extra_lock_dirs=extra_lock_dirs` unfiltered, in one call. `LocalLease` passes `run_dir`,
  so direct mode does not lock the gateways' directories: pass none.
- **S2:** `SerialLease` also uses `isdir` for the known directories; `m17link.portlock.present` says "may be there" correctly.

## Open

- A Phase 10 folder that does not exist yet is not locked in. Phase 10 makes it when it first starts.
- `hold_port` and `default_run_dir` do not fold `com5` and `COM5` (S2's request 005, item 5); `SerialTransport` does.
- Legacy Studio and `st02.py` (OW-2, OW-5): Studio's views open through `SerialTransport`, so they are now locked while open;
  `st02.py` opens by its own code and is not.

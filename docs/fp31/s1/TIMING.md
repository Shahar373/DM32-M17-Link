<!-- SPDX-License-Identifier: MIT -->
# Timing: simulation, not measurement

`python tests/fp31_updater/measure_timing.py`: 764,152-byte random image, simulated radio, virtual clock that charges
10 bit times per cable byte at 115200 baud plus an **assumed** 0.12 s erase/program per sector. Human actions cost
nothing here. Objective: routine update under 180 s.

| Scenario | Total (estimate) | of which save current | write | full read-back |
|---|---|---|---|---|
| Routine, 5 sectors changed | 80 s | 0 | 3 s | 76 s |
| Routine, every application sector changed (187) | 167 s | 0 | 90 s | 76 s |
| Same version again | 78 s | 0 | 0 | 76 s |
| Current version not stored here, every sector changed | **234 s** | 67 s | 90 s | 76 s |
| Identify | 2 s | | | |

Host CPU time was 0.2–0.5 s per job (measured on the cloud container).

* Add to every total: two power cycles by a person, radio start-up, the gateway's lease hand-back (not built).
* A real code image compresses better than random bytes, so reading is probably faster. Not measured.
* **Add the package of what the radio runs now to the store** before the first routine update. Otherwise the current
  application is read and saved first and the objective is missed.
* Data-flash backup (16 MiB) is separate: at least 1456 s (24 min) if incompressible. The simulator's 10 s reflects
  an almost empty chip and says nothing about a real one.
* Reuse: the current application is not re-read when its sector CRCs equal a stored artifact; only changed sectors are
  written. The full read-back was kept although CRCs alone would be about 75 s faster.
* A raised baud rate would cut most of this; unverified on the cable, so off.

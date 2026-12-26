<!-- SPDX-License-Identifier: MIT -->
# Physical acceptance procedure — NOT RUN, not approved

Needs the owner's written approval. Radio B first. Dummy load, TX inhibit on, a hand on the plug. Also follow
[HARDWARE_ACCEPTANCE.md](../HARDWARE_ACCEPTANCE.md) (stage 1 first).

Three groups, approved separately. None has been run.

**A. Read-only (low risk: no byte is written to the radio)**

| ID | Step | Pass |
|---|---|---|
| U-1 | Open and close the port through the updater 50 times with the radio on | never keys |
| U-2 | Keep two copies of the kit backup; `register`; `identify` B | right radio; nothing written |
| U-3 | `identify` with radio A on the cable for a job of B | refused `wrong_radio` |
| U-4 | Add the installed version's package; identify | current version recognised |
| U-7 | Start an update; cancel once at "is the radio off", once while waiting for power | radio starts unchanged; no port opened before the confirmation |
| U-11 | Data-flash backup, twice; record time | equal reads |

**B. Writing firmware (own approval, after group A and HARDWARE_ACCEPTANCE stage 1)**

| ID | Step | Pass |
|---|---|---|
| U-5 | Update to the same version | 0 sectors written, verified, radio starts |
| U-6 | Update to a second approved version; time each phase | verified; GET_INFO matches; settings unchanged |
| U-9 | Back to the previous version | verified; starts |
| U-10 | On the Pi, with a gateway that reports contracts 2: web update; restart the gateway and the Pi while the job waits | no job resumes by itself |

**C. Deferred: deliberate interruption of a real write**

| ID | Step | Status |
|---|---|---|
| U-8 | Pull the cable or the power while firmware is written | **DEFERRED by the coordinator. Do not run.** Covered in simulation only |

Stop at the first unexpected result. Record artifact SHA-256, times and the job journals (`jobs/*.jsonl`).

<!-- SPDX-License-Identifier: MIT -->
# Physical acceptance procedure — NOT RUN, not approved

Needs the owner's written approval. Radio B first. Dummy load, TX inhibit on, a hand on the plug. Also follow
[HARDWARE_ACCEPTANCE.md](../HARDWARE_ACCEPTANCE.md) (stage 1 first).

| ID | Step | Pass |
|---|---|---|
| U-1 | Open and close the port through the updater 50 times with the radio on | never keys |
| U-2 | Keep two copies of the kit backup; `register`; `identify` B | right radio; nothing written |
| U-3 | `identify` with radio A on the cable for a job of B | refused `wrong_radio` |
| U-4 | Add the installed version's package; identify | current version recognised |
| U-5 | Update to the same version | 0 sectors written, verified, radio starts |
| U-6 | Update to a second approved version; time each phase | verified; `GET_INFO` matches; settings unchanged |
| U-7 | Cancel while waiting for power | radio starts unchanged |
| U-8 | Pull the cable during writing (owner accepts the risk first) | result `unknown`; recover succeeds |
| U-9 | Back to the previous version | verified; starts |
| U-10 | On the Pi, after the lease API exists: web update; restart the gateway and the Pi mid-wait | no job resumes by itself |
| U-11 | Data-flash backup, twice; record time | equal reads |

Stop at the first unexpected result. Record artifact SHA-256, times and the journal (`journal.jsonl`).

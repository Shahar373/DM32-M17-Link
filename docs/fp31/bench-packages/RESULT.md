<!-- SPDX-License-Identifier: MIT -->
# The two bench packages: result

2026-12-29, [run 52617404787](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52617404787), from the validation commit `0146293a4b38be5e67f884937b00879fb21aaef8`. Artifacts are kept until 2027-03-29. **Not approved for a radio.** Session 8's review: asked for.

| | HW-G2 | ST-02 by reading |
|---|---|---|
| File | `M17Link-FP31-HWG2-Cable-Check.zip` | `M17Link-FP31-ST02-Read.zip` |
| Bytes | 22,937,239 | 23,173,656 |
| SHA-256 | `4da6a746cf12e12ee5c13a30731c815073b2c4a1e2c15ba7df7a3922caeb590c` | `875b5e56ad5463eae87ace4da709add3fa6b3392cb55c6dc48fc058afa864b78` |
| Artifact | 18184689768 | 18183899615 |

- **45 of 45 tests on Windows Server 2022**, in a folder with a Hebrew name and a space: every launcher, the packed Python, both real launchers up to their refusals. HOST, SIMULATION.
- 41 on Linux, where the four Windows tests are skipped. Linux and Windows build the same bytes.
- The real path of both ran to its end with a made-up port and a made-up radio.
- **Not tested:** a CH340, a radio, Windows 11, dropping a file on the window by hand.

Found and corrected on the way: a Windows checkout with other line ends (the pins refused it); a PC that never had a USB device made the preflight stop with an error.

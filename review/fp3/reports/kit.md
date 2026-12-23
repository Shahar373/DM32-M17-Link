<!-- SPDX-License-Identifier: MIT -->
# FP3 installation kit: independent review

`release/fp3-rc1-preparation` @ `1adae42`. HOST, SIMULATION, BUILD, SYNTHETIC. No radio, no port.

**Result: sound. It refuses what it must, and today it cannot approve anything: both candidates are PENDING.** No P0, no P1.

## What was done

- The kit's own tests here: 131 of 131 pass (refusals 27, whole procedures 4, the rest 100). Its CI at `1adae42` is green on Windows and Linux.
- Read whole: `fp3_kit.py`, `fp3_preflight.py`, `fp3_profiles.json`, `release_pins.py`, both packers, the Hebrew instructions. The kit starts one program, with read options only and after a typed confirmation. Nothing in it writes to a radio.
- **The real image** (`tests/kit/real_image.py`): `m17link-fp3-full` of 7c142aa, SHA-256 `fbaa3034…9e08`, built twice, packed as UNVERIFIED with the Gateway a7d1d22. The kit's profile, preflight, stack and pin checks accept it. Its simulated procedure
  passes on both radios: identify, prepare, rehearse, connect, install, read-back, back to FP2, back to stock. The result stays `NOT INSTALLATION-READY`, as it should.
- Own tests, `tests/kit`: the FP2.1 kit's faults **ST-04** (a damaged codec header, bytes after the slot) and **ST-05** (the command names tools that were not checked) are **gone** in this kit.

## Findings

| Id | Level | Defect | Where | Repair |
|---|---|---|---|---|
| KIT-01 | P2 | The release manifest asks only for FW-01, FW-02, GW-01, HD-02 and CT-02. A bidirectional kit can be APPROVED while GW-13, a P1, is open. It also names the review at `4c25fee`, an old state | `tools/fp3-kit/release_manifest.json`, `findings` | Add GW-13, FW-09 and INT-03; name the final review commit |
| KIT-02 | P3 | Only `stub/stubtool.py` is compared by hash. It loads the protected flash regions and the radio's data from `tools/rfoundry/rfoundry/*.py` and `boards/dm32/board.toml` beside it, and these are not compared. With another revision there the kit still says GO and prints the write command | `kit/fp3_kit.py`, `cmd_read`; `tools/fp2/kit/fp2_kit.py:378-392` | Pin these files too, or compare them with the copies in the kit |
| KIT-03 | P3 | A repaired build of the same kind cannot follow the first one: its merged image has the same file name, `prepare` refuses, and the instructions do not say what to do. Safe, but it stops the operator between two builds | `kit/fp3_kit.py`, `cmd_prepare`; `make_fp3_kit.py`, `merged` | Put a few digits of the commit into the file name |

Not covered: the real DM32-Trunking front end (private), Windows by hand, the real cable, `DM32.NRFB.01.050` (the kit refuses to install on it, rightly).

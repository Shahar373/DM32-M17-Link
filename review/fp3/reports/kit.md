<!-- SPDX-License-Identifier: MIT -->
# FP3 installation kit: independent review

`release/fp3-rc1-preparation` @ `d81deec`; `8da6050` after it changes one test. First reviewed at `1adae42`. HOST, SIMULATION, BUILD, SYNTHETIC. No radio, no port.

**Result: sound. It refuses what it must, and today it cannot approve anything: both candidates are PENDING.** No P0, no P1.

## What was done

- The kit's own tests here: 141 of 141 pass. Its CI at `d81deec` was red on Windows only, through a line-end mistake in one new test, repaired in `8da6050`.
- Read whole: `fp3_kit.py`, `fp3_preflight.py`, `fp3_profiles.json`, `release_pins.py`, both packers, the Hebrew instructions. The kit starts one program, with read options only and after a typed confirmation. Nothing in it writes to a radio.
- **The real image** (`tests/kit/real_image.py`): `m17link-fp3-full` of `0ba6560`, SHA-256 `22091120…d7bf`, built twice, packed as UNVERIFIED with the Gateway `6999001`. The kit's profile, preflight, stack and pin checks accept it. Its simulated procedure
  passes on both radios: identify, prepare, rehearse, connect, install, read-back, back to FP2, back to stock. The result stays `NOT INSTALLATION-READY`, as it should.
- Own tests, `tests/kit`: the FP2.1 kit's faults **ST-04** (a damaged codec header, bytes after the slot) and **ST-05** (the command names tools that were not checked) are **gone** in this kit.

## Findings

| Id | Level | Defect | Where | Repair |
|---|---|---|---|---|
| **KIT-04** | P3 | Procedure R, INT-03, channel busy for 10 s: "not sent, not even after the channel clears". Measured with the real Gateway (`tests/combined`, `busy_for_long`): after 12 s and 35 s of busy channel the message is QUEUED, `channel_busy`, and is sent **once** when the channel is free, then acknowledged. The step would fail on correct behaviour | `tools/fp3-kit/make_workbook.py`, line 206 | Expect: while the channel is busy never "transmitted", and one transmission after it clears. To test that nothing is sent, cancel the message first |

**Closed in `d81deec`**, with tests in `tests/kit`: KIT-01 (P2, the manifest now asks for GW-13, FW-09 and both halves of INT-03), KIT-02 (P3, the files that the flashing tool loads are compared; a changed `protect.py`, `boards.py` or `board.toml` is refused),
KIT-03 (P3, the merged image's name holds the commit, so a repaired build can follow).

**The owner's part:** `candidate.json` and `release_manifest.json` are PENDING. They need the integration commit, the Gateway commit, contract revision 4, the image's SHA-256, `closed_in` for each finding, and the final commit of this review as the source.

Not covered: the real DM32-Trunking front end (private), Windows by hand, the real cable, `DM32.NRFB.01.050` (the kit refuses to install on it, rightly).

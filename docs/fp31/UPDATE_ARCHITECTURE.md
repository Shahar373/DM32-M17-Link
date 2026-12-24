<!-- SPDX-License-Identifier: MIT -->
# Firmware update architecture

2026-12-24. Owner of the implementation: S1. Contract `fp31.update` v1. Design only; nothing here flashes anything.

## What exists

- Writing: the boot-ROM stub loader over UART0 (CH340), 115200 8N1, run by **external** tools (`dm32-stubtool.py` from the
  owner's private repository, RadioFoundry's `stubtool.py`), `--write-app`, program flash `0x0300C000` upward. **This repository
  contains no write tool.** S1 may use the existing one through [a verified adapter](#adapter-for-the-external-write-tool) (ID-2).
- Around the write: `tools/fp3-kit/kit/fp3_kit.py` (identify, two-read backup, storage check, merge, preflight, rehearsal,
  read-back and rollback verification). It prints the write command; the operator runs it.
- Pins: `tools/fp3-kit/candidate.json`, `release_manifest.json`. Builds: `firmware/scripts/build_profiles.sh`, `tools/fp3/clean_build.sh`.
- Pi **software** release and rollback scripts exist (`gateway/deployment`). No firmware update from the Pi exists.
- Data flash can be read and **cannot be written back** by any tool.

## Four separate steps (PD-23)

| Step | Produces | Who |
|---|---|---|
| Build | artifact + manifest | anyone, any commit |
| Validate | evidence attached to the SHA-256 | tests, two clean builds, gates |
| Authorize | an approval record: SHA-256, radio `device_id`, scope (install; which TX stages) | **the owner, explicitly** |
| Install | job log, read-back result | operator, with physical actions |

A build from a branch is pinned to the **commit** at request time. A branch name is never an artifact identity. The commit time
is part of the image, so only the exact commit reproduces the hash (HEAD of this branch does **not** reproduce `b880de69`).

## Artifact manifest

`commit`, `branch_requested`, `profile`, make variables, `upstream.lock` pins, toolchain version, application SHA-256 and size,
flash/RAM/stack figures, `capabilities` expected, `compatible` (hardware, data-flash JEDEC, data formats), `built_by`,
`reproduced` (second build equal: yes/no), `evidence`. The **application** artifact and the **device-specific merged image**
(with the codec taken from the user's own stock firmware) are different objects. Only the first may ever leave the machine.
Merged images, codec material, backups and calibration stay local and out of git. `.gitignore` has no rule for `*.bin` or dumps;
S1 keeps its working directory outside the repository.

## Sources (PD-20)

| Source | State |
|---|---|
| local package | first to implement |
| previous verified version | a local store of artifacts that have an approval and a successful install |
| branch / experimental build | build on demand on a PC (WSL) first; labelled EXPERIMENTAL; needs its own approval |
| GitHub Releases | provider interface only, **disabled pending distribution review** ([ID-1](PRODUCT_DECISIONS.md#interim-architecture-decisions)) |

## Adapter for the external write tool

The decision is ID-2; the conditions that make an adapter "verified" are S7's acceptance criteria for S1's merge:

1. **Pinned.** The tool is named by path and SHA-256, checked before every use. Another file is refused. The tool itself is not committed here.
2. **Narrow.** The adapter knows only: identify, read, write the application range `0x0300C000` up to the codec slot, read back. It has no free arguments. Any other
   range, the data flash and the calibration pages are refused before the tool starts.
3. **Behind the states below.** No write without `AUTHORIZED` (SHA-256 and `device_id`), a held lease, `IDENTIFIED` = `verified` and a verified backup.
4. **Result from the read-back**, never from the tool's exit code or text alone. Cut off or unreadable means `UNKNOWN`; no automatic repeat.
5. **Tested against a simulated tool and boot loader:** wrong hash, wrong radio, cut cable, killed process, short read-back, output that is not understood.
6. **Simulation is the default.** The first run on a radio is a hardware stage with the owner's own approval.

## Job states

```
CREATED → FETCHED → VALIDATED → AUTHORIZED → LEASED → IDENTIFIED → BACKED_UP → WAIT_USER(power on for ROM)
        → WRITING → VERIFYING(full read-back) → WAIT_USER(restart) → CHECKING(GET_INFO, capabilities) → DONE
any step before WRITING → ABORTED (radio unchanged)
WRITING or VERIFYING → FAILED (recoverable through the boot ROM) | UNKNOWN (cable or process lost)
UNKNOWN | FAILED → ROLLBACK_OFFERED → the same states with the previous artifact
```

- `IDENTIFIED` must yield binding `verified` and a data-flash JEDEC matching the authorization, else stop.
- `UNKNOWN` is never shown as success or failure and is never retried by itself.
- Cancel is allowed up to `WRITING`; during the write it is refused with the reason.
- Events: `update.*` (C16), with `user_action` naming the physical step in Hebrew.

## Time budget (PD-24: under 180 s)

Raw serial transfer at 115200 8N1 is 11,520 B/s. These are **computed lower bounds**, not measurements; protocol overhead,
erase time and the user's actions come on top.

| Transfer | Bytes | Seconds, one way |
|---|---|---|
| FP3 full application | 764,152 | 66 |
| write + full read-back of the application | | **≥ 133** |
| the whole written area `0xC000`–`0x100000` (application and codec slots) | 1,003,520 | 87 (≥ 174 with read-back) |
| data-flash backup, 16 MiB | 16,777,216 | **≥ 1,456 (24 min)** |

So: a **first install** (with data-flash backup) cannot meet 180 s. A **routine update** can only if it writes the application
alone, reuses a recorded backup, and the tool's overhead stays below about 45 s. Whether the loader can run faster than 115200
is not established in this repository. S1 measures on the simulator first; a number for a real radio needs a hardware session.
Skipping read-back to save time is not allowed.

## Physical actions

Switch the radio off; connect the cable; switch on when asked (the ROM answers for about 48 ms after power-on); wait; switch off
and on; check TX inhibit. Dummy load whenever the radio may transmit. On the Pi path radio B still needs someone to switch it:
**a remote unattended update is not possible** with what is known.

## Rollback

Program flash only: to the previous FP3, to FP2 (radio A) or to stock. What a newer firmware wrote to data flash stays.
Rollback to stock has been rehearsed only in simulation. A release that changes a data-flash format needs its own plan and approval.

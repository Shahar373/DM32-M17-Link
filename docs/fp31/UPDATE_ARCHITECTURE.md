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
`reproduced` (second build equal: yes/no), `evidence`. Optional: `expected_info` (GET_INFO fields that must match) and
`get_info: false` (this firmware has no host interface, so an operator's word is the only evidence of its start). The **application** artifact and the **device-specific merged image**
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
CREATED → FETCHED → VALIDATED → AUTHORIZED → LEASED → WAIT_POWER(power on for ROM) → IDENTIFIED → BACKED_UP
        → WRITING → VERIFYING(full read-back) → WAIT_RESTART → CHECKING(GET_INFO, capabilities, callsign) → DONE
any step before WRITING → ABORTED (radio unchanged)
WRITING or later → DONE | FAILED | UNKNOWN by the facts, see C7
UNKNOWN | FAILED → a new job: check (reads only) or recover (the same states with the previous artifact)
```

**The power-on comes before the identification** (contracts revision 2, asked for by S1). Identification, backup, write and read-back are **one loader
session in one power-on**, so the radio that was identified is the radio that is written: exchanging it on the cable means losing power,
which ends the session. The old order identified first and then asked for the power switch, which left a gap for the wrong radio. Conditions:

- The lease is held and confirmed before the operator is asked to touch the power switch.
- A lost session before `WRITING` starts again at `WAIT_POWER` with a new identification, or aborts. Nothing is carried over.
- `WRITING` is on disk in the journal before the first byte is sent.
- The final states follow the [facts of C7](SHARED_CONTRACTS.md#c7-update-progress-verification-and-rollback--fp31update-v1). `DONE` with `post_check: not_checked` is no longer possible.

- `IDENTIFIED` must yield binding `verified` and a data-flash JEDEC matching the authorization, else stop.
- `UNKNOWN` is never shown as success or failure and is never retried by itself.
- Cancel is allowed up to `WRITING`; during the write it is refused with the reason.
- Events: `update.*` (C16), with `user_action` naming the physical step in Hebrew.

## Confirmation

Two acts by an administrator stay required, and the server checks both: `device_id` and the last 8 digits of the SHA-256 (C15).

| Act | On the screen |
|---|---|
| Approve a version for a radio | type the last 8 digits. This is the owner's decision and is made once for each SHA-256 and radio |
| Start an approved update | no second typing of the same digits: typed twice in a row they are copied, not read. A separate screen shows the radio (name and callsign), the installed version, the new version, the digest and "the radio will not work during the update"; the button names the radio. The page sends `device_id` and `confirm` from that screen |
| `recover`, `restore_stock` | type the digits: no approval came before |
| `check`, `identify`, `config_backup` | none; they write nothing |

The API does not change. The wrong radio is stopped by `IDENTIFIED`, not by typing. S1's present form (typing twice) is safe and does not block the merge.

## Integration test before the updater is merged

Owner S7, in `tests/fp31_integration/`, HOST / SIMULATION. **The updater is not merged without it**, and a skip counts as a failure. No part may be a stand-in for the
other session's code: the real `m17link_vgw` application behind a real loopback HTTP port, and the real `m17link_updater` in **another process**, with real `DeviceLock`
files on both sides (the gateway holds its lock too). Only the radio is simulated.

| ID | Scenario | Pass |
|---|---|---|
| I-1 | whole update | release with `owner` → `held` by the updater's pid → written → `resume` → all facts positive, TX not armed |
| I-2 | gateway unreachable, timeout, 401, 403, 404, 409, 422, 500, broken JSON | ABORTED; no lock taken, no port opened |
| I-3 | `unconfirmed` radio stop | refused; the gateway keeps the port |
| I-4 | the updater's default lock directory differs from the gateway's | locks in the returned directory; the gateway says `held` |
| I-5 | `resume` by an administrator during the write | `port_busy`; the write is not disturbed |
| I-6 | the generation changes, or another program holds the lock, before `WRITING` | ABORTED, radio unchanged |
| I-7 | the gateway is killed during the write, and restarted | the write and read-back finish; the gateway does not open the port |
| I-8 | the updater is killed before, during and after the write | lease `returned`; no automatic resume; after a restart the job is ABORTED, UNKNOWN, UNKNOWN |
| I-9 | nobody confirms the restart; GET_INFO is not answered | UNKNOWN, `boot_unconfirmed`, no resume; `check` settles it |
| I-10 | missing capability; other callsign; no callsign | as in `update_outcomes.json` |
| I-11 | `resume` accepted, the radio stays away | `firmware_installed`, gateway `not_restored`, `gateway_next: resume`, `next: none`; no "success", and no text that recommends another write |
| I-12 | a message is queued before the update | held afterwards, not sent |
| I-13 | a Phase 10 gateway's lock directory exists | locked during the whole job |
| I-14 | the update router | mounted by `build(ctx)`, `GET /features` says available; viewer refused; CSRF; audit |
| I-15 | a folder in `lock_dir` or `extra_lock_dirs` is a file, unreachable, a broken link, refuses files, or is held | ABORTED before a port is opened; no lock kept; the error names the folder |
| I-16 | the cable is lost while writing | UNKNOWN, `recovery_required`, `next: recover`, `gateway_next: wait_for_radio`; the gateway stays off; no routine update until a recovery |
| I-17 | the five status lines after: all well, gateway not back, start unknown, cable lost | installation, read-back, start, identity, gateway, each with its own state; no invitation to write again after a good installation |

**Deliberate physical interruption while firmware is written stays deferred** (coordinator). The cut cable and the killed process are simulated only. S1's physical step U-8 is not to be run.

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

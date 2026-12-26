<!-- SPDX-License-Identifier: MIT -->
# CPS device adapter: the boundary for a real protocol

State: **the firmware can read and write the codeplug** (debug link command `0x1C`; S3 `CPS_AUDIT.md`, source and
host evidence, not tried on a radio). An earlier version of this file said no such operation existed; that was wrong.
Phase 3 implements the reader for **simulated** radios ([CODEPLUG_READ](CODEPLUG_READ.md)); no writer exists, and
`DM32Adapter` (a real radio) still reports every step unavailable. Code of the steps:
`m17link/domain/adapters.py` (`STAGES`, `stages()`, `DeviceInfo`). A file of a kind no firmware has yet is never
reported as a hardware success.

## Steps

| # | Step | The adapter needs from the firmware | Refuse when |
|---|---|---|---|
| 1 | capabilities | GET_INFO (exists) under a lease, after TX_DISARM | no lease; a missing bit disables, it is not an error |
| 2 | identify_format | codeplug magic, schema revision, zone record size, content digest (`0x1C` INFO: exists) | unknown revision: read nothing into the editor |
| 3 | read | chunked read of records **and** the M17 tags of the settings area (`0x1C` SUMS, READ: exists; operations 0-2 only) | a chunk missing, digest differs |
| 4 | compare | host | – |
| 5 | preview | host; lists what stays on the computer | validation errors |
| 6 | backup | the read of step 3, stored and verified on the host | backup does not read back |
| 7 | write | a firmware write API that validates and commits as a unit (exists, but the radio does not gate it; a gate is proposed by S3 and undecided) | binding not `verified`; device digest changed; no approval (random, single use, 5 minutes, bound to the whole document: S8-15) |
| 8 | readback | step 3 again | differs: `failed` |
| 9 | after_reboot | a restart and step 3 again | not available until the firmware supports it |

Outcomes of a write are `not_started`, `done`, `failed`, `unknown`; an interrupted write is never `done`.

## Rules

- Reading comes first: steps 1-6 are released and verified on both radios before a write operation is designed into a UI.
- Serial access only under `m17link.domain.lease` (C3). No external flash tool and no raw flash address: the codeplug
  is changed only through a firmware API.
- Wire numbers, operation codes and capability bits are assigned by S3 (and recorded by S7). None is chosen here; see
  [requests/003](requests/003-s3-cps-questions.md).
- A simulated adapter exists only when the service is created with `simulated=True` (Studio `--demo`, tests).

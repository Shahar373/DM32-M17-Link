<!-- SPDX-License-Identifier: MIT -->
# CPS device adapter: the boundary for a real protocol

State: **no firmware operation reads or writes the codeplug.** `DM32Adapter` reports every step unavailable. Code:
`m17link/domain/adapters.py` (`STAGES`, `stages()`, `DeviceInfo`). A file of a kind no firmware has yet is never
reported as a hardware success.

## Steps

| # | Step | The adapter needs from the firmware | Refuse when |
|---|---|---|---|
| 1 | capabilities | GET_INFO (exists) under a lease, after TX_DISARM | no lease; a missing bit disables, it is not an error |
| 2 | identify_format | codeplug magic, schema revision, zone record size, content digest (does not exist) | unknown revision: read nothing into the editor |
| 3 | read | chunked read of records **and** the M17 tags of the settings area (does not exist) | a chunk missing, digest differs |
| 4 | compare | host | – |
| 5 | preview | host; lists what stays on the computer | validation errors |
| 6 | backup | the read of step 3, stored and verified on the host | backup does not read back |
| 7 | write | a firmware write API that validates and commits as a unit (does not exist) | binding not `verified`; device digest changed; no approval token |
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

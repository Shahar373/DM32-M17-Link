<!-- SPDX-License-Identifier: MIT -->
# DM32 captures: LRD-CAPTURE-V1

LRD-S1 owns the format. This laboratory reads it with a reader of its own, written from S1's specification, and never changes it.

| | |
|---|---|
| Pinned | `3accdc3b9ddf9dd413f2d864cfa3db5a7ec9dc2d` on `research/lrd-hardware-phy`, folder `research/lrd/hardware/capture-v1/` (published in `9ca490a`) |
| Newest commit looked at | `4bd7113`: the folder is unchanged |
| How it is used | read with `git show`, never merged, never copied into this branch |

## What was compared (`tests/test_capture.py`, HOST)

| Check | Result |
|---|---|
| S1's 6 example captures | accepted; every sample, gap and time equal to S1's own reader |
| S1's broken examples | rejected, each with exactly S1's error codes |
| 3,000 random changes to S1's examples | the same set of error codes as S1's validator every time |
| Everything this laboratory writes | accepted by S1's validator, but for the one demo file that is damaged on purpose |

Error codes that begin with `E_` and `W_` are S1's. Those that begin with `L_` are this laboratory's own:

| Code | Level | Meaning |
|---|---|---|
| `L_BYTES_SWAPPED` | error | the samples only make sense with their bytes swapped, though size and hash agree |
| `L_CONSTANT` | error | every sample is the same |
| `L_FAILED` | error | the analysis stopped on this file; the others in the report go on |
| `L_MIXED` | warning | a hardware capture beside a synthetic SDR file: treated as synthetic |
| `L_RATE` | warning | not 8000 samples/s: levels and spectrum are shown, the phase tests are not run |
| `L_UNKNOWN` | note | fields the file calls unknown. They stay unknown; nothing is filled in |
| `L_GAPS` | note | how many gaps; analysis stays between them |
| `L_SHORTENED` | note | only the first part was read, on request |

## What the laboratory does with the numbers

* Before the phase tests the fall of the DM32's own audio path up to 3 kHz (phase 1's model of it) is undone on a copy. That is the only filter used, and only at 8000 samples/s.
* Samples are shown as they are. Counts per Hz are applied to a copy, and the page says which value and where it came from (`file (nominal)`, or the project's nominal value when the file has none).
* A gain that a carrier reveals is reported and used only inside that test.
* A gap ends a stretch. Phase is never carried across. After a gap of unknown length no time is given either.
* `measurement_source` decides the label. `synthetic` and `host_test` can never become "supported by measurement". `hardware` is what the file says; the laboratory cannot check it.

A capture that S1's tool writes from a radio should therefore open here unchanged. **That has not happened yet: no such recording exists.**

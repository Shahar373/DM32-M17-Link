<!-- SPDX-License-Identifier: MIT -->
# The end of a computer's M17 stream (S8-74)

Evidence: SIMULATION (a whole radio, and S7's script with the real gateway process) and BUILD. **Nothing ran on hardware.**

**The fault.** Every stream that a computer sent whole was reported with result 7, "the radio ended it before the EOS frame". When a stream is over, the
radio core cancels what is left of it, also after a good end. The host link task asks after that, and a cancelled stream is not a good one. The fault
is in every image with overlay 0101, the installed FP3 too.

**The correction** (overlay 3500, `CONFIG_M17LINK_STREAM_END`). The radio core keeps the answer before it lets the stream go.

| Rule | How |
|---|---|
| Good means: keyed, the modem did not fail, no reason to stop it, last frame handed over and taken by the modem, not cancelled | `radio_m17_host_stream_finish()` |
| "Not busy" never comes before the answer | it is written before `tx_clear()`, which ends "busy"; the other task asks "busy?" first |
| Nothing is carried over | a new stream clears it first |

| Image | Switch | Flash | RAM | Stack margins |
|---|---|---:|---:|---|
| `m17link-dedicated` | on | 689,124 (+88) | 170,744 (+8) | unchanged |
| `m17link-engineering` | on | 714,160 (+88) | 172,240 (+8) | unchanged |
| `m17link-dedicated-gate` (prototype) | on, from dedicated | 691,692 (+88) | 170,776 (+8) | unchanged |
| `m17link-fp3-full` | **off** | 764,152 (0) | 177,280 (0) | unchanged |
| `m17link-fp3-base` | **off** | 710,828 (0) | 173,320 (0) | unchanged |

**What the switch would cost in the FP3 images** (built, not adopted): `m17link-fp3-full` +88 bytes of flash and no RAM, `m17link-fp3-base` +96 and none; the stack
gate passes with the same margins. They would then no longer be the images that were compared byte for byte so far. With the switch, S7's script passes on
`m17link-fp3-full` too: the voice message is `TRANSMITTED`, the permission stays, the waiting texts go out. **That is the owner's decision.**

## What a program sees with the switch on

| The stream | Result |
|---|---|
| went out whole | 1, sent; `tx_completed` counts it |
| went out whole, but the program was slow and the radio filled gaps with zeros | 2, sent with zero fill |
| ABORT or disarm before the end on air | 3 |
| the last frame never came (cable, held key, stalled program) | 4 |
| too long | 5, or 7 when the radio's own time-out ends it |
| refused | 6 or 7 |
| cut by TX inhibit or the radio's time-out, or the modem stalled, also at the last frame | 7 |

- **A key pressed after the last frame was handed over cuts nothing off.** The stream goes out whole and is "sent"; the operator's own call follows. A channel change waits too.
- A cut that comes when the last frame is on its way out may still be reported as a cut although the other side heard everything. It errs to the safe side.

Tests: `tests/fp3/test_stream_end.py`, four rules taken out one by one in `tests/fp3/mutate_receipts.py`.

## Doubts

- **Older than this change:** between "not busy" and the radio core's cancel there are a few instructions. A new stream that began exactly there would be
  cancelled by the end of the old one. It would be reported as not sent. The simulation runs on one thread and cannot show it.
- The order between the two tasks is shown by the source and by one mutation, not by a test with two real tasks.
- After a modem stall the radio refuses the next stream once, with and without this change (simulated stall).

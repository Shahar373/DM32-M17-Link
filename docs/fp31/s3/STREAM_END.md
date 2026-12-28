<!-- SPDX-License-Identifier: MIT -->
# The end of a computer's M17 stream (S8-74)

Evidence: SIMULATION (a whole radio, and S7's script with the real gateway process) and BUILD. **Nothing ran on hardware.**

**The fault.** Every stream that a computer sent whole was reported with result 7, "the radio ended it before the EOS frame". When a stream is over, the
radio core cancels what is left of it, also after a good end. The host link task asks after that, and a cancelled stream is not a good one. The fault
was in every image with overlay 0101 and still is in the installed FP3 (`5ea1b0d`).

**The correction** (overlay 3500, `CONFIG_M17LINK_STREAM_END`). The radio core keeps the answer before it lets the stream go.

| Rule | How |
|---|---|
| Good means: keyed, the modem did not fail, no reason to stop it, last frame handed over and taken by the modem, not cancelled | `radio_m17_host_stream_finish()` |
| "Not busy" never comes before the answer | it is written before `tx_clear()`, which ends "busy"; the other task asks "busy?" first |
| Nothing is carried over | a new stream clears it first |

**On in `m17link-fp3-full` and `m17link-dedicated` by the owner's decision of 2026-12-28.** `m17link-engineering` and the gate prototype derive from them.
`m17link-fp3-base` was not named and stays as it was, like every other profile.

| Image | Switch | Flash | RAM | Stack margins |
|---|---|---:|---:|---|
| `m17link-dedicated` | on | 689,124 (+88) | 170,744 (+8) | unchanged |
| `m17link-engineering` | on | 714,160 (+88) | 172,240 (+8) | unchanged |
| `m17link-dedicated-gate` (prototype) | on | 691,692 (+88) | 170,776 (+8) | unchanged |
| `m17link-fp3-full` | on | 764,240 (+88) | 177,280 (0) | unchanged |
| `m17link-fp3-base` | **off** | 710,828 (0) | 173,320 (0) | unchanged |

`m17link-fp3-full` keeps 1,712 bytes to its flash line (it had 1,800). With the switch, S7's script passes on it: the voice message is `TRANSMITTED`, the
permission stays, the waiting texts go out.

**The way back is a file, not this profile.** The image installed on the radios is source `5ea1b0d`, SHA-256
`b880de69ad9a9b1eb62cf09afdf853687028c8a23c3b2dd1771023605e0962be`. `m17link-fp3-full` built from these sources is a different program now: keep that file.
In `m17link-fp3-base` the switch would cost 96 bytes of flash and no RAM (built, not adopted).

## What a program sees with the switch on

| The stream | Result |
|---|---|
| went out through its last frame | 1, sent; `tx_completed` counts it |
| went out through its last frame, but the program was slow and the radio filled gaps with zeros | 2, sent with zero fill |
| ABORT or disarm before the end on air | 3 |
| the last frame never came (cable, held key, stalled program) | 4 |
| too long | 5, or 7 when the radio's own time-out ends it |
| refused | 6 or 7 |
| cut by TX inhibit or the radio's time-out, or the modem stalled, also at the last frame | 7 |

- **"Sent" does not count frames** (S8-78): one lost on the cable, or a moment in which the modem ran dry in mid-stream, still ends as "sent". It is no delivery receipt.
- **A key pressed after the last frame was handed over cuts nothing off.** The stream goes out whole and is "sent"; the operator's own call follows. A channel change waits too.
- A cut that comes when the last frame is on its way out may still be reported as a cut although the other side heard everything. It errs to the safe side.

Tests: `tests/fp3/test_stream_end.py`, four rules taken out one by one in `tests/fp3/mutate_receipts.py`, in the radio of `m17link-dedicated` and of `m17link-fp3-full`.

## Doubts

- **Closed, without a change (SOURCE):** between "not busy" and the radio core's cancel a new stream could be cancelled by the end of the old one. That
  cannot happen: the radio task (priority 4) runs both steps in one go, and the host link task (3) that opens streams gets no turn between them, because a
  computer's stream uses no speech encoder and the code between has no other wait. Who adds one there, or raises the host link's priority, opens it again.
- The order between the two tasks is shown by the source and by one mutation, not by a test with two real tasks.
- After a modem stall the radio refuses the next stream once, with and without this change (simulated stall).

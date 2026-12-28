<!-- SPDX-License-Identifier: MIT -->
# S8-62: with the daily radio the gateway goes on after the operator's key

Found by Session 8 in candidate 3, P2. **Seen again by S7** on 2026-12-27, source `66282144`, SIMULATION: the real gateway process and the whole radio's own code. [The script](reproduce.py), two runs for each profile, equal results.

The gateway sends a voice message, two texts wait. The operator presses PTT during the call and lets go some time after its end.

| Key up after the end of the call | `m17link-fp3-full` | `m17link-dedicated` |
|---|---|---|
| 0, 0.2, 0.5 s | **both texts are transmitted**; radio and gateway still count the gateway as allowed | held, permission over |
| 1.0, 3.0 s | held, permission over | held, permission over |

**Why.** The radio's half of S8-01 is only in `dedicated` and `engineering`. The gateway's half (`_judge_unclean`) asks the radio for its next status, and a `full` radio still says "armed".
**Why S7 missed it.** S7's test of both halves is skipped unless the radio is a `dedicated` one, and S7 wrote "closed" without that limit.
Not a new fault: candidate 2 has it too. `full` is the image that the owner reports on both radios. Owner of the correction: S4. The test goes into the suite together with the correction.

## After the correction (S4, `8559bd0d`; SIMULATION)

`reproduce.py`, unchanged, run by S7 on the merged source: 5 of 5 pass with the `m17link-fp3-full` radio, 5 of 5 with the `m17link-dedicated` radio. In all ten the
gateway is disarmed, both texts are held, and nothing is sent after the voice call. `tests/fp31_timing/test_break_in_gateway.py` now runs with both radios, in ci too.

<!-- SPDX-License-Identifier: MIT -->
# S8-74: a complete voice message is reported as broken off

Found by Session 8 on 2026-12-28 in candidate 3, `bc210b37`; P2. **Seen again by S7** the same day. SIMULATION: the real gateway process and the whole radio's own code. [The script](reproduce.py). **Not checked on hardware.**

A voice message of 2 or 6 seconds is sent whole; nobody touches the key. Two texts wait meanwhile.

| Gateway | Radio | Voice message | Permission to send | The waiting texts |
|---|---|---|---|---|
| candidate 3 | `m17link-fp3-full` | `DELIVERY_UNKNOWN`, 2 of 2 | **ends** | **held**, until a person arms and releases them |
| candidate 3 | `m17link-dedicated` | `DELIVERY_UNKNOWN`, 2 of 2 | stays | sent and acknowledged |
| candidate 2 | `m17link-fp3-full` | `DELIVERY_UNKNOWN`, 2 of 2 | stays | sent and acknowledged |

**Cause, read in the firmware by S7 as well:** when the last frame has gone out, `air_tick()` clears the transmission and then calls `m17_msg_finish()`, which cancels the host's stream in every case. `radio_m17_host_stream_ended_well()` wants "not cancelled", so the link task, which asks afterwards, never gets a yes.

**What is old and what is new:** the wrong answer is old; candidate 2 has it, and the code is that of the installed FP3. New in candidate 3 is what follows from it with the daily image: since the correction of S8-62 (`8559bd0d`) a call without a clean end takes the permission away, so **every** voice message does. Nothing is sent that should not be; it errs to the safe side, but the gateway needs a person after each voice message.

**Why no test saw it:** S7's joint test of the break-in only wants a state that is neither "sent" nor "waiting", and has no run without a key. The gateway's other tests use a simulated radio that answers "sent".

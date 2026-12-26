<!-- SPDX-License-Identifier: MIT -->
# D-1: may the radio own the receipts whenever the program may not transmit?

Session 8, 2026-12-26. Revision `08b389239e9d8e097c8372f0bfbeaf17540edb17`. Evidence: SOURCE and SIMULATION
([`evidence/test_d1_receipts.py`](evidence/test_d1_receipts.py), 13 tests, on whole `m17link-dedicated` radios). HARDWARE: none.
Nothing of D-1 was implemented, not even privately. Where a hand-over was needed, a program that declares its role only while it is armed makes the
ownership change hands at the moments D-1 would.

## Verdict: CONDITIONAL GO, for the design. NO-GO for a build that has it before the conditions below are met

The rule is right in direction and closes a gap that exists today. It is not a one-line change: it makes hand-overs frequent, and today's
hand-over rules lose or double a receipt in three reproduced sequences.

## Two questions that must not be mixed

### 1. What the candidate does today

`m17l_port_host_acks()` (`firmware/host_interface/m17link_port.c`) gives the receipts to the computer when it **declared** the gateway role, was heard in the last 12 s,
and is not held after a local PTT. It does not look at the permission, at TX inhibit or at the operator's choice "עצמאי".

| State of the program beside the radio | GET_DEVICE says | Receipts sent, three copies of one message | Sender sees |
|---|---|---|---|
| attached, never allowed | computer | **0** | unknown |
| declared only (as FP3), never allowed | computer | **0** | unknown |
| declared, operator chose Standalone on the radio | computer | **0** | unknown |
| allowed, then disarmed | computer | **0** | unknown |
| message came while TX inhibit was on; inhibit cleared after 2 to 20 s | radio | 0, also later (right) | unknown |

The message itself is received and shown once in every row. The sender's "unknown" is honest; nothing says "delivered" that was not.
ROLE.md documents rows 1, 2 and 4 as an open decision. **Row 3 is not documented** (finding S8-02).

Today's vehicle gateway does not fall into this gap, because it declares the role only while it is armed and every other requirement holds
(`radio/dm32/__init__.py`, `reliable_requirements`, `_evaluate_role`). The price is that it cannot attach, so Automatic never becomes Gateway. A
different program that declares and waits (an SDK tool, an older gateway) does fall into it.

### 2. What D-1 would change

Attach and declare stop meaning "I answer". The permission decides. That removes rows 1 to 4 and lets the gateway attach without silencing the radio. The firmware has
this rule already in one place: HD DATA (`m17link_hd_host_answers()` in `m17link_rf.c`) asks for armed, not held and present. D-1 brings standard M17 in line with it.

## What goes wrong at a hand-over

| Race | Reproduced | Result | D-1 makes it |
|---|---|---|---|
| R1. The operator says yes while the radio's own receipt waits | yes | the radio drops its receipt (`g_withdraw`); the program saw the message when it was not the owner and does not answer. **No receipt** for that copy | more frequent: every arming |
| R2. The operator says yes while the radio's receipt is on the air, and the program decides at the hand-over | yes | **two** receipts for one copy. The second changes nothing at the sender, but costs air time | possible for a program that decides late. The vehicle gateway decides at reception and does not do it |
| R3. The permission ends after the program got the message and before it answered | yes | the radio did not keep it: no receipt for one copy, one receipt if the sender repeats | more frequent: disarm, expiry, inhibit |
| R4. The program's view of `ack_owner` is one poll old | source | same results as R1 to R3 | same |
| R5. The permission lapses (30 s of silence, a new program) with a message on its way | source, existing tests | as R3; the radio takes over at the next copy | same |
| R6. Reconnect during a receipt | existing tests | the radio's own is finished if on the air, else dropped | same |
| R7. PTT during a receipt | existing tests | waits for the release, at most 13 + 5 s, then dropped | same |

None of these gave a false "delivered", a receipt under TX inhibit, or a stale one. With a sender that repeats (3 copies, the default) each ends in at most one
useful receipt, later than needed.

**Can D-1 give a computer a right to transmit?** Not if it only reads the permission. It must never write it: attach has to keep dropping an older permission
(`m17l_port_disarm` in `attach()`, mutation S8-M2), and a radio that owns receipts sends its **own** frame through its own checks.

## Conditions

| # | Condition | Session |
|---|---|---|
| D1-1 | Authority = armed **and** not held after a PTT **and** heard in the last 12 s **and** role declared **and** a profile with host TX. **Not** the 0.8 s "asked just now" window: it is false almost always and would make the owner flap | S3 |
| D1-2 | The owner of a message is fixed **when the message is received** and stays its owner for that copy. A hand-over then moves the next copy, not the one in work. This removes R1 to R3. The radio keeps its own waiting receipt over an arming and sends it, or drops it by the 13 s rule | S3 |
| D1-3 | The program is told the owner **with the message** (a flag in the receive metadata), not only by polling `ack_owner`. It answers only copies marked as its own | S3, S4 |
| D1-4 | A copy that was the program's and was not answered because its permission ended is answered by the radio at the next copy, never retroactively | S3 |
| D1-5 | TX inhibit, receive-only, Standalone: nobody's receipt goes out where the radio may not transmit. In Standalone the radio owns, whatever the program declares | S3 |
| D1-6 | A new capability bit or contract revision. A program without it (the gateway on the Pi today, SDK tools) sees today's rule or a stricter one, never both sides answering. Test: old gateway with new firmware, new gateway with FP3 firmware | S3, S4 |
| D1-7 | Attach while not armed is normal and arms nothing. The gateway may then keep the role declared; its page must say "the radio answers" while that is so | S4 |
| D1-8 | What a receipt means is written down: "this station received the text". From the radio it does **not** mean that the gateway stored it or passed it to Telegram | S4, S7 |
| D1-9 | Regression tests for R1 to R7 on whole radios, a mutation for each new rule, and the composite with the real gateway process | S3, S4, S7 |
| D1-10 | On hardware, after the first controlled install: arm and disarm around incoming messages, 50 times, dummy load; count receipts at the sender: never two for a copy, never one under inhibit | owner |

D-1 is not needed for hardware acceptance of FP3.1. Without it "Automatic" stays "עצמאי" with today's gateway, which is safe and documented.

<!-- SPDX-License-Identifier: MIT -->
# D-1: attached without permission to transmit

S7, 2026-12-26. **Approved by the coordinator as a direction only. NOT IMPLEMENTED.** Session 8 has reported; the start still needs the coordinator's own go.
Candidate 2 (`08b38923`) does not contain it. [C12](SHARED_CONTRACTS.md#c12-delivery-status) and [C5](SHARED_CONTRACTS.md) describe what exists and stay in force.

## The intended behaviour (coordinator)

| # | Rule |
|---|---|
| D1-1 | Being attached and being permitted to transmit are two separate states of a gateway |
| D1-2 | A validated gateway may attach while it is not armed |
| D1-3 | While the program has no valid authority to transmit, the radio may own the receipts of standard M17 messages |
| D1-4 | Owning the receipts never gives a new authority to transmit |
| D1-5 | The radio's own limits stay: TX inhibit, local PTT, battery, temperature, channel, expiry |
| D1-6 | There is exactly one owner of the receipts at any time |
| D1-7 | Where the owner is uncertain, **no** receipt is sent |

## Against what exists (SOURCE, tests of candidate 2)

| Rule | Today | Difference |
|---|---|---|
| D1-1, D1-2 | the attach drops the permission and the operator is asked again, so the radio already knows both states. The gateway declares its role **only while it is armed**, and the attach needs the declared role; it never sends HOST_ATTACH | gateway: declare and attach without being armed. Today that would silence the receipts, because of the next line |
| D1-3 | the owner follows the **declared role** and the last 12 s, not the permission. A program that declared the role and may not send owns the receipts: **nobody answers** ([ROLE](s3/ROLE.md#receipts-have-one-sender)) | radio: the permission becomes a part of the rule |
| D1-4 | a role never permits a transmission; the receipt is the radio's own | none; keep the tests |
| D1-5 | the radio's own receipt passes every check, waits for the key, and expires after 18 s | none; keep the tests |
| D1-6 | one place decides (`m17l_port_host_acks`), and a receipt belongs to who owns it when it goes out | see questions 1 and 2 |
| D1-7 | the radio reports two values, radio or computer; it has no "uncertain". After a program falls silent nobody answers for up to 12 s | see question 3 |

## Open questions, to settle before a line is written

They are questions, not proposals. Session 8's answers follow below.

1. **A permission that changes while a receipt waits or is on the air.** Both directions: armed → not armed, and not armed → armed.
2. **An FP3 program that never attached** loses the receipts after 12 s of silence and keeps its permission for 30 s. If it wakes up in between, two receipts can go out for two copies. Today this is a documented, harmless case; is it compatible with D1-6?
3. **Which states are uncertain?** Candidates: a program silent for less than 12 s, an attach whose answer was lost, a permission that is being asked for or withdrawn, a restart of either side. For each: who decides, and how long nobody answers.
4. **How the owner is reported.** A third value in `ack_owner` is additive only if an older gateway treats an unknown value as unknown.
5. **Old and new together.** New radio with FP3's gateway, FP3's radio with a new gateway: neither may lose receipts that it has today, or answer twice.
6. **Does the gateway know in time** that it is not the owner, so that it does not queue a receipt (`refused` is dropped, never kept)?
7. **Size.** `full` and `dedicated` have little room. S3's estimate, below 50 B of flash and no RAM, is not measured.

## Session 8's answers

[D1_DECISION](s8/D1_DECISION.md): **conditional go for the design, no go for a build** before its ten conditions. Its numbers D1-1 to D1-10 are **not** the rules above; here they are written S8/1 to S8/10.

| Question | Answer of Session 8 | Still to decide |
|---|---|---|
| 1. A change while a receipt waits | three orders lose or double a receipt today (R1 to R3), none gives a false "delivered". S8/2: the owner is fixed for a copy **when it is received**; a change counts from the next copy | **contract:** C12 decides at the moment of sending today. S8/2 turns that round |
| 2. 12 s and 30 s | S8/1: authority = armed, not held after a PTT, heard in the last 12 s, role declared, profile with host TX | – |
| 3. Uncertain states | S8/4: a copy that was the program's and stayed unanswered is never answered later; the radio takes the next copy. Fits rule D1-7 | how long nobody answers after a restart of either side |
| 4. How the owner is reported | S8/3: with each message, not only by `ack_owner` | the form, additive |
| 5. Old and new together | S8/6: a new capability; without it today's rule or a stricter one | – |
| 6. Does the gateway know in time | with S8/3, yes: it answers only what is marked as its own | – |
| 7. Size | not measured | S3, before the go |

No condition contradicts the seven rules. Two go further: S8/5, in "עצמאי" the radio owns whatever a program declares (closes S8-02), and S8/8, a receipt means "this station received the text", not that it was stored or passed to Telegram.
Session 8 also says: D-1 is **not needed** for the hardware acceptance of FP3.1.

**S7's proposal:** accept S8/1 to S8/10 as conditions, in a candidate of its own **after** the P1 and P2 corrections, so that a fault can be attributed.

## What a build must show

Written with the change, each failing before it. S7 repeats them on the merged tree, with S4's real gateway against S3's real firmware code.

| Case | Expected |
|---|---|
| attached, never armed, a message comes | one receipt, from the radio |
| attached and armed | one receipt, from the computer |
| armed → not armed, and back, at every step of a receipt | at most one receipt for one copy |
| local PTT, held and released, in each state | no receipt while held; then by rule |
| TX inhibit, receive-only channel, busy channel, low battery, heat, late | none, in every state |
| cable out, program killed, program restarted, radio restarted | none while uncertain; nothing old comes later; no permission by itself |
| new radio with FP3's gateway; FP3's radio with the new gateway | as today |
| each rule taken out of the code | a test fails |
| both images | stack gate, free memory, reproducible |

Owners: S3 (radio), S4 (gateway), S7 (contract revision, joint tests). Order: Session 8 has reported, S7 has collected → **the coordinator says go** → contract revision 6 → S3 and S4 in one step, on a candidate of its own size.

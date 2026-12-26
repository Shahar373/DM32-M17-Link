# FP3.1 firmware: the automatic radio role (Session 3, Phase D)

Overlay `3300-m17link-fp31-role.patch`, switch `CONFIG_M17LINK_ROLE_AUTO`, on in `m17link-dedicated` and `m17link-engineering` only.
Evidence: **HOST** (the real role, port and TNC code on a made-up radio), **SIMULATION** (screens), **BUILD** (sizes, stacks).
Nothing here ran on a radio. Formats and numbers: [ENABLING.md](ENABLING.md) section 2.

## The three choices (הגדרות ← תפקיד)

| Choice | Role in force | After a restart |
|---|---|---|
| **אוטומטי** (default) | עצמאי, and שער only while a gateway program proves itself | אוטומטי |
| **עצמאי עד להפעלה מחדש** | always עצמאי, whatever is connected | אוטומטי. It is for now only and is not stored (below) |
| **שער** | always שער, as FP3's Gateway chosen by hand | שער |

A radio that stored FP3's "PC / terminal" keeps it until another choice is made; the menu does not offer it any more.

Settings and the Now page show both the choice and its result (`אוטו: שער`), or `עצמאי זמני`. **מצב השער** has a line that says why:
אין מחשב, המחשב לא הצטרף, אות קריאה שונה, המחשב השתתק, לחיצת PTT, בסוף השיחה and so on.

## What makes a Gateway

All six, at the same time: a session; GET_INFO that declares the gateway role; an attach; this radio's callsign in it; the three
promises; and a sign of life in the last 12 seconds. A cable, a program that only talks, and an FP3-era gateway that never attaches
leave the radio עצמאי. The FP3-era gateway still works as it did, and the operator can still choose שער by hand.

**A role never permits a transmission.** Attaching drops a permission given before it. The question on the radio's own keys stays.

| What happens | What the radio does |
|---|---|
| 12 s silence, 30 s silence, program restarted, another program | attach void, permission dropped, waiting transmission withdrawn, עצמאי at once |
| Another channel or callsign, role no longer declared, detach | the same |
| The radio receives or transmits when the attach comes | attached; the role waits for the end of the call |
| The same attach again (its answer was lost) | the same answer, nothing changes |
| A used nonce again | refused |
| The operator chooses another role, also in the middle of a transmission | in force at once, the computer's stream is aborted, permission dropped |
| Restart, power cut | no session, no attach, no permission. Only the choice is read back |

Nothing is sent again by the radio after any of these. A computer starts over with new work only.

### The operator breaks into a computer's transmission (S8-01)

The radio reads no press while it transmits. All it sees of an operator who holds PTT is that the computer's data stops: the key grounds that wire. A call that
ends for this reason is now taken as a local press. The attach ends, the permission is dropped, and what the computer sends next is refused.

| The call that starved | How the radio knows | The computer is told |
|---|---|---|
| HD LIVE | 10 units (400 ms) missing; or the 30 s limit was reached while the computer had been silent for 200 ms and had not ended the call | aborted, HD reason 13 (or 11, time-out) |
| M17 stream, 1600 or 3200 | no frame for 80 ms | stream result "underrun" |

| The program afterwards | Permission | Its next transmission | What it needs |
|---|---|---|---|
| attached | dropped | refused, 13 | a new attach, then the operator's yes |
| never attached (FP3's gateway, and today's) | dropped | refused, 1 "not armed" | the operator's yes |

- **It is not faster.** The call still ends after the 0.9 to 1.1 s above, and a held key may still have to be released and pressed again.
- **A pulled cable, a program that stalls and a lost end-of-call look the same** and also end the permission. That is the safe side. A shorter gap keeps
  the permission. Measured: an M17 stream keeps it at 80 ms and loses it at 81 (HOST). An HD LIVE call 3 units ahead keeps it when nothing arrives for 0.78 s and loses it
  at 0.84 s, because the radio first plays what it holds (SIMULATION, steps of 60 ms).
- The press is not counted in `local PTT events`, because the radio saw none. The reason shown is the one of a press, "לחיצת PTT", also when the cable was the cause.
- **Not covered, and S8-01 is not closed for these:** a key held during a computer's packet or HD DATA burst, or after the last frame of a stream was handed over. Nothing starves there, so nothing tells the radio.

### A key held through the end of the computer's call (S3-7, design note, nothing changed)

The driver marks a low line on which the radio itself has just spoken (`after_send` in `shared_ptt.c`), and accepts no press until the line was high again. When
a computer's call ends, the radio reports it on that same line, so a key that is already down is often not taken: release, and press again.
S7 measured it in its gate model; `test_a_key_pressed_while_the_radio_transmits` shows the same rule in the driver's code. The mark is right: without it
the radio's own bytes could look like a key.

A possible remedy leaves the driver alone: the serial side holds back its reports from the end of a transmission until the line has been read high once, or
for about 60 ms (the driver needs 20 ms, and the key scan two readings). A key that is down is then taken first, and the report follows after the release.
Open points: the program hears of the end later, by the length of the operator's call; the reports waiting need a bound; how the real line behaves is unknown (HW-R5).

## Receipts have one sender

Who answers a message is decided in one place, `m17l_port_host_acks` in `m17link_port.c`. The computer answers while it declares the gateway role
and was heard in the last 12 s, as in FP3. **After the operator's own PTT the radio answers**, until the computer attaches again with a new nonce:
from that press on everything the computer sends is refused with 13, so it could not answer. `ack_owner` in GET_DEVICE says so to the program.

A receipt belongs to who owns the receipts when it goes out, not only when the message came. The radio sends its own only if all of this holds:

| Condition | Where the firmware enforces it | Before this change |
|---|---|---|
| The message is valid and for this radio | `m17l_vd_decode` (CRC), then `target == own(m)` in `handle()`, `m17l_msgr.c`. A broadcast is never answered | the same |
| The radio owns the receipts now | `owner_look()` in `m17l_apps.c`, first thing in every poll, before that poll's messages | looked at only when the message was read, one poll old; what already waited went out all the same |
| The computer gives no second one | the same rule read by the program (`ack_owner`); after a PTT refusal 13; a computer that takes over ends what waits in the queue and in the radio core (`g_withdraw`) | nobody answered after a PTT; a waiting receipt was not taken back |
| The operator's key is up | `m17_msg_guard` in `radio_sm.c`, when a request comes and at every tick while it waits | the same, but three tries in about 6 s used the receipt up |
| TX inhibit, receive-only, band, battery, temperature, clear channel, time-out | `tx_check`, `m17_msg_guard`, `m17_msg_sample`, `m17_msg_tick` in `radio_sm.c`: the path of every packet | the same |
| It is not late | given to the radio core at most 13 s after the latest copy of the message (`M17L_REL_ACK_HAND_MS`), which waits for a free channel for 5 s at most: 18 s, the longest a sender waits (3 x 6 s) | no limit: after three tries it was kept for the operator's next 1600 call, however much later |
| The message is not already answered | a copy that comes while a receipt waits asks for no second one (`rel_ack_schedule`). A copy that comes after it means that the receipt was lost: it is answered again and shown once | the same |
| Nothing of the computer's comes back | the press ends the attach, the permission and what waits (`m17l_ar_poll`, `ptt_down`); nothing is sent again by the radio | the same |

TX inhibit ends a receipt that waits in the radio core. DATA ONLY (the older transfer over standard M17) follows the same two new rules: it ends at a hand-over and after 13 s.
**One thing is gone in FP3.1's two images**: a receipt that could not be sent as a packet no longer rides in the operator's next 1600 call. It was late by design.

**Can both answer, or nobody?**

| Moment | Who answers |
|---|---|
| The program went silent, less than 12 s ago | the computer's turn, so **nobody** if it is dead. The sender repeats after 6 s and again after 12 s more; the radio answers the first copy that comes after the 12 s. With one transmission only there is no receipt and the sender shows "unknown" |
| After 12 s | the radio. An attached program has lost its attach and its permission, so it cannot answer as well. An FP3 program that never attached keeps its permission for 30 s: if it wakes up and answers an old message, the sender can get two receipts for two copies. The second changes nothing there |
| PTT ended the attach, the FP3 declaration is still alive | the radio alone. The computer is refused with 13 |
| The program declared the gateway role and **never attached** (an FP3 gateway), after the operator's PTT | **the program alone**, as in FP3. The press takes back what waited, and what it writes while the key is down is not sent. The attach's hold does not start, so its permission stays, it is not refused, and it keeps the receipts by the 12 s rule |
| The same program without the operator's permission | **nobody**: it owns the receipts and may not send. The same open rule as the next line |
| The program attached again, the operator has not said yes yet | **nobody**: the computer owns the receipts and may not send. FP3's rule, not changed here. A decision is open: see [HANDOFF](HANDOFF.md) |

## Local PTT

A press on the radio's own key, while a computer is attached: the attach ends, the permission is dropped, what waits is withdrawn,
and everything the computer then sends is refused with reason **13** until it attaches again with a new nonce. Then the operator is
asked again. A press injected over the link does not count. This is the only priority there is; no option turns it off.
The key is read from the scan of the radio's own keys, so an injected PTT that is held can neither hide a real press nor keep "held" on.

**The operator's answer.** The question that a computer's request to transmit brings up is answered by the operator alone. An OK counts only if
it came from the radio's keys, and nothing was injected since the question came up, nor in the 10 s before it. Otherwise the answer is No and the
computer can ask again. Someone who drives the menus over the cable therefore waits 10 s before a program asks. Images without the automatic role
keep the older, weaker rule: only the last input must be the radio's own.

### The shared line: what the radio can and cannot see

The DM-32's PTT contact pulls the same line low that carries the cable's data to the radio (`shared_ptt.h` in the pinned tree).

| Moment | Is a press seen? | Source |
|---|---|---|
| Radio idle or receiving, computer silent | yes, about 20 ms after the line goes low | code |
| Computer sends requests now and then | yes, once no good byte arrived for 50 ms and the line was low for 20 ms | code |
| Computer feeds a transmission, or the radio transmits | **no.** While the radio transmits, the driver accepts no new press (`shared_ptt.c:28`), because its own RF can look like one | code |
| The transmission ends, the key is still down | about 20 ms later, **only if the radio said nothing on the cable since the key went down**. If it did, the line counts as latched: release, and press again | the driver's code, run in `test_role.py` |
| What the operator gets then | the key corrupts the data; the call ends for lack of it 870 to 1,110 ms later, with 3 to 8 units sent ahead. The 0.7 s written here before left out the modem's queue and the end words | simulation by S7 (`docs/fp31/PTT_TIMING.md`), [R18](../../fp3/RISKS.md) |
| Both sides send at once | the line can latch low until power is removed | reported on a similar radio, [R17](../../fp3/RISKS.md) |

So "PTT stops the computer at once" is **not available on this cable** and is not claimed. What does work during a computer's transmission by
design: TX inhibit in the settings, the computer's own stop, the 10 s limit and the time-out timer. No software change can separate the
two signals on one wire. Real priority during transmission needs another path (for example the hand-mic contact, if it is a separate
pin, or a data link that does not use this line); that is hardware work for the owner to decide.

A false press can only take rights away from the computer. If cable noise were read as a press, the role would fall back to עצמאי:
`local PTT events` in the role record counts them, and test HW-R4 below looks for it.

## Persistence: simulated only

The host test keeps the choice in a made-up store with two checked slots and cuts the power after every byte written, for every pair of
choices: what is read back is the old choice or the new one, never anything else, and never a permission. This store is **not** in the
firmware.

The firmware uses what FP3 already has: the settings record's role field (0 handheld, 1 Gateway, 2 PC), written by the existing code. Its
format is unchanged, so going back to FP3 reads it correctly. Only a choice made by hand is written; a Gateway that came by itself never
is. So עצמאי is for now only, as decided, and the screen says it. Choosing it from אוטומטי writes nothing. Choosing it after a stored שער writes
the record once, because otherwise the radio would come back as שער. A restart allows nothing and sends nothing.

![Choices](screens/15_role.png) ![Standalone chosen](screens/17_role_standalone.png) ![Settings](screens/18_settings_standalone.png)

## Cost (BUILD)

| | with NAV4 (3200) | with the role (3300) | |
|---|---|---|---|
| dedicated flash | 686,184 | 688,536 | +2,352 |
| engineering flash | 711,220 | 713,576 | +2,356 |
| dedicated RAM | 170,592 | 170,696 | +104 |
| engineering RAM | 172,088 | 172,192 | +104 |
| input task, stack free | 396 | 392 | −4 (floor 364) |
| every other stack margin | | | no change |

The receipt rules and the Standalone texts (S3-3, S3-6), against the images before them:

| | before | after | |
|---|---|---|---|
| dedicated flash / RAM | 688,756 / 170,712 | 688,940 / 170,736 | +184 / +24 |
| engineering flash / RAM | 713,796 / 172,200 | 713,976 / 172,224 | +180 / +24 |
| stack free: host, UI, input, radio | 1256, 1148, 396, 816 (engineering 808) | the same | 0 |

The other 39 images keep their bytes.

## Tests

`tests/fp31_firmware/test_role.py` and `native/test_autorole.c`: every line of the tables above, 200,000 random steps, seven checks
removed one at a time to see that the test notices, the screens in every state. 

SIMULATION: `tests/fp3/test_role_radio.py` runs the whole dedicated radio (its own radio core, messenger, serial port and `m17link_rf.c`)
next to a second one: attach, PTT, cable out, a new program, channel change, manual choice, a busy channel, one receipt, the raw HD port.
The 175 two-radio tests of FP3 pass on the same dedicated radio. How to build it is at the top of that file. Its three `RADIO_EXTRA` switches
are not in the image: RadioFoundry's fake board needs two of them and 64-bit pointers need a larger audio block.
It also has who answers (a held PTT, both directions of the hand-over, cable out, a new attach, repeated copies, TX inhibit, a late receipt) and the
count of settings writes. `tests/fp3/mutate_receipts.py` takes twenty-four rules out one at a time and checks that a test fails each time.
The PTT there is the input task's event. How the real key and the cable behave together is not shown (HW-R3 to HW-R5).

**A limit the tests show**: the radio notices a missing computer after 12 s of silence, and a reception does not count as silence. A
packet the computer asked for, with a permission, just before the cable came out can still go out after a short call. It never waits
longer than the busy channel's 5 s, as in FP3.

## To check on the radios (not done)

| ID | Test | Pass |
|---|---|---|
| HW-R1 | Automatic, cable in, no program | stays עצמאי for 10 minutes |
| HW-R2 | A program attaches; pull the cable | שער, then עצמאי within 13 s; no transmission after it |
| HW-R3 | Attached and allowed; press PTT while idle | the call goes out; the computer's next packet is refused with 13 |
| HW-R4 | Attached, usual polling, one hour, no key touched | `local PTT events` stays 0 |
| HW-R5 | Press PTT during a computer's transmission, dummy load | note the time to the end of the call. Expected about 0.9 to 1.1 s, not at once |
| HW-R6 | IDENT on both radios, ten restarts each | two different values, each the same every time |
| HW-R7 | Choose שער, restart; choose עצמאי, restart | שער; אוטומטי |

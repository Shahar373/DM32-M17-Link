# FP3.1 firmware: the automatic radio role (Session 3, Phase D)

Overlay `3300-m17link-fp31-role.patch`, switch `CONFIG_M17LINK_ROLE_AUTO`, on in `m17link-dedicated` and `m17link-engineering` only.
Evidence: **HOST** (the real role, port and TNC code on a made-up radio), **SIMULATION** (screens), **BUILD** (sizes, stacks).
Nothing here ran on a radio. Formats and numbers: [ENABLING.md](ENABLING.md) section 2.

## The three choices (הגדרות ← תפקיד)

| Choice | Role in force | After a restart |
|---|---|---|
| **אוטומטי** (default) | עצמאי, and שער only while a gateway program proves itself | אוטומטי |
| **עצמאי** | always עצמאי, whatever is connected | אוטומטי. The stored record has no value for it (below) |
| **שער** | always שער, as FP3's Gateway chosen by hand | שער |

A radio that stored FP3's "PC / terminal" keeps it until another choice is made; the menu does not offer it any more.

Settings and the Now page show both the choice and its result (`אוטו: שער`). **מצב השער** has a line that says why:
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

**Receipts have one sender.** Who answers a message is still decided in one place (`m17l_port_host_acks`, FP3's rule: the computer
while it declares the gateway role and was heard in the last 12 s, else the radio). The role does not add a second rule.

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
| Computer feeds a transmission, or the radio transmits | **no.** While the radio transmits, the driver accepts no new press, because its own RF can look like one | code |
| What the operator gets then | the key corrupts the data; the call ends about 0.7 s later for lack of it | simulation, [R18](../../fp3/RISKS.md) |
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
is. The price is that עצמאי is not kept. A new stored value waits until the storage requirements of the hardware are settled.

## Cost (BUILD)

| | with NAV4 (3200) | with the role (3300) | |
|---|---|---|---|
| dedicated flash | 686,184 | 688,536 | +2,352 |
| engineering flash | 711,220 | 713,576 | +2,356 |
| dedicated RAM | 170,592 | 170,696 | +104 |
| engineering RAM | 172,088 | 172,192 | +104 |
| input task, stack free | 396 | 392 | −4 (floor 364) |
| every other stack margin | | | no change |

## Tests

`tests/fp31_firmware/test_role.py` and `native/test_autorole.c`: every line of the tables above, 200,000 random steps, seven checks
removed one at a time to see that the test notices, the screens in every state. 

SIMULATION: `tests/fp3/test_role_radio.py` runs the whole dedicated radio (its own radio core, messenger, serial port and `m17link_rf.c`)
next to a second one: attach, PTT, cable out, a new program, channel change, manual choice, a busy channel, one receipt, the raw HD port.
The 175 two-radio tests of FP3 pass on the same dedicated radio. How to build it is at the top of that file. Its three `RADIO_EXTRA` switches
are not in the image: RadioFoundry's fake board needs two of them and 64-bit pointers need a larger audio block.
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
| HW-R5 | Press PTT during a computer's transmission, dummy load | note the time to the end of the call. Expected about 0.7 s, not at once |
| HW-R6 | IDENT on both radios, ten restarts each | two different values, each the same every time |
| HW-R7 | Choose שער, restart; choose עצמאי, restart | שער; אוטומטי |

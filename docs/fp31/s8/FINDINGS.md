<!-- SPDX-License-Identifier: MIT -->
# Findings of Session 8

2026-12-26. **Every finding is against `08b389239e9d8e097c8372f0bfbeaf17540edb17`.** No radio, Pi, real port, real Telegram or RF was used: nothing here is HARDWARE evidence.
Firmware paths are those of the prepared tree or of `firmware/`. `*.txt` files are under [`evidence/`](evidence/README.md).

**P0: 0 · P1: 5 · P2: 29 · P3: 13.** P1: repair it, or exclude the affected use in writing, before that use. P2: before production use. P3: when convenient.
"Checked": *S8 twice* = found by an area reviewer of this session and run again by the lead; *S8* = found and run by the lead; *reviewer* = run once by the area reviewer only.

| ID | Severity | Finding | Session | Blocks |
|---|---|---|---|---|
| [S8-20](#s8-20) | P1 | In an Internet gap Telegram messages become "uncertain" at the first attempt and are never sent again | S4 | no radio step; blocks relying on Telegram on the Pi |
| [S8-30](#s8-30) | P1 | The direct updater does not lock the gateway's folder for an ordinary user | S1 | direct updates on a Pi: yes. Not a PC without a gateway |
| [S8-31](#s8-31) | P1 | "Read-only" tools write to a port that another program holds | S7 | on the Pi: yes. On a PC: no |
| [S8-40](#s8-40) | P1 | "The radio was not written, it will start as usual", on a half-written radio | S1 | firmware writing: yes |
| [S8-41](#s8-41) | P1 | The updater opens the port, lines raised, before it asks to switch the radio off | S1 | every port opening by the updater: yes |
| [S8-01](#s8-01) | P2 | A PTT that breaks into a computer's call is not remembered: the computer keeps its permission | S3, S4 | first computer transmission on hardware; not the inspection |
| [S8-02](#s8-02) | P2 | Operator chooses "עצמאי" and still nobody answers beside a program that declared the gateway role | S3 | no |
| [S8-83](BENCH_DRAFTS_REVIEW.md#s8-83) | P2 | The cable's check watches the screen, but only lamp and tone show a short refusal | S7, S8 | the cable's check |
| [S8-90](BENCH_PACKAGES_REVIEW.md#s8-90) | P3 | "100 %" never stands on the self-test's screen, but the ST-02 package asks for it. **Closed**, `3b270045` | S7 | – |
| [S8-91](BENCH_PACKAGES_REVIEW.md#s8-91) | P3 | HW-G2: a reported flash can still end as PASS after two contradicting answers. **Closed**, `3b270045` | S7 | – |
| [S8-88](BENCH_PACKAGES_REVIEW.md#s8-88) | P3 | ST-02's `hd_selftest` can PASS although nobody ran the self-test. **Closed**, `827d5d9c` | S7, S8 | – |
| [S8-86](BENCH_PACKAGES_REVIEW.md#s8-86) | P3 | ST-02's preflight opens a port if its name is typed as a file. **Closed**, `827d5d9c` | S7 | – |
| [S8-87](BENCH_PACKAGES_REVIEW.md#s8-87) | P3 | HW-G2: wrong last sentence after FAIL; an interrupted run is forgotten. **Closed**, `827d5d9c` | S7 | – |
| [S8-89](BENCH_PACKAGES_REVIEW.md#s8-89) | P3 | ST-02 accepts an old PASS beside a newer FAIL, and a copied read; A's fresh backup is not described. **Closed**, `827d5d9c` | S7 | – |
| [S8-85](BENCH_DRAFTS_REVIEW.md#s8-85) | P3 | Switching the denied tone on for the check writes a sector of the channel data. **Closed**, `1dda1b7d` | S7, S8 | – |
| [S8-82](BENCH_DRAFTS_REVIEW.md#s8-82) | P3 | The updater does not start on Windows with program and data on two drives | S1 | no |
| [S8-84](BENCH_DRAFTS_REVIEW.md#st02_readpy) | P3 | ST-02's `soft_reset` passes without a restart | S7 | ST-02 |
| [S8-81](GATES_RADIO_A_REVIEW.md#s8-81) | P2 | ST-02 stops at its first write: the firmware refuses memory writes from the cable | S3 or S7 | ST-02 |
| [S8-05](#s8-05) | P2 | The daily image cannot be checked with the project's own memory test | S3, S7 | ST-02 and first install: order |
| [S8-10](#s8-10) | P2 | The timeslot of a contact is lost by the reader | S2, S3 | no; blocks writing |
| [S8-11](#s8-11) | P2 | The simulated write says "done" after dropping a channel's DCS | S2 | no; say it in a demonstration |
| [S8-12](#s8-12) | P2 | Staging: one failed read at the start leaves a mixture for good | S3 | no; blocks staged writing |
| [S8-13](#s8-13) | P2 | Staging: a commit record that could not be erased is applied again later | S3 | no; blocks staged writing |
| [S8-14](#s8-14) | P2 | A backup without its secrets can be written back as if whole | S2 | no; blocks writing |
| [S8-21](#s8-21) | P2 | Consent taken back does not stop what waits for Telegram | S4 | no; before live use |
| [S8-22](#s8-22) | P2 | The location switch says "store and share" but storing and exporting ignore it | S4 (decision: owner) | no; before live use |
| [S8-23](#s8-23) | P2 | An answer from Telegram that is not JSON leaves rows stuck | S4 | no; before live use |
| [S8-25](#s8-25) | P2 | The "95 %" interval of voice delivery covers 70 to 87 % when losses come in bursts (S6-8) | S6 | no; blocks field results |
| [S8-26](#s8-26) | P2 | A call heard by the radio and by the SDR counts twice as delivery | S6 | no; blocks field results |
| [S8-27](#s8-27) | P2 | One late message sets the clock of a whole log, with an uncertainty of 0 (S6-7) | S6 | no; blocks field results |
| [S8-32](#s8-32) | P2 | The lock can be missed: another folder, another name, a deleted file | S4 | no; before the updater runs on a Pi |
| [S8-33](#s8-33) | P2 | The vehicle gateway raises DTR and RTS each time it opens the port | S4 | measure HW-G2, or fix, before the gateway's first connection in acceptance |
| [S8-34](#s8-34) | P2 | A process can take another's lock for its own | S4 | no |
| [S8-35](#s8-35) | P2 | A close that fails gives the lock away | S4 | no |
| [S8-36](#s8-36) | P2 | After a replug with a new number a half-written radio cannot be recovered through the updater | S4 | before a write from the Pi, or a written way around |
| [S8-37](#s8-37) | P2 | The updater's service cannot work with the `oldsdr` user unit | S4, S1 | the updater on that Pi |
| [S8-42](#s8-42) | P2 | A clock set back hides an interrupted write | S1 | firmware writing: yes |
| [S8-43](#s8-43) | P2 | A damaged journal file counts as "nothing open" | S1 | firmware writing: yes |
| [S8-44](#s8-44) | P2 | Another computer does not know that a write was interrupted | S1, S7 | first install: by rule |
| [S8-45](#s8-45) | P2 | A full disk leaves the cable locked and the screen on "writing" | S1 | before Pi use |
| [S8-46](#s8-46) | P2 | Eleven safety checks can be removed and no test notices | S1 | firmware writing: yes |
| [S8-47](#s8-47) | P2 | One package can stop the updater's agent | S1 | before Pi use |
| [S8-48](#s8-48) | P2 | The updater cannot package FP3.1 | S1 | first install with this updater: yes |
| [S8-49](#s8-49) | P2 | The window can be closed during a write without a question | S1 | firmware writing from Windows |
| [S8-50](#s8-50) | P2 | A damaged backup file is announced as saved | S1 | firmware writing: yes |
| [S8-03](#s8-03) | P3 | No test holds the rule that attach drops an older permission | S3 | no |
| [S8-04](#s8-04) | P3 | A hand-over of the receipts can lose or double one | S3, S4 | no; blocks D-1 |
| [S8-06](#s8-06) | P3 | The long port-hand-over run is short | S7 | no |
| [S8-07](#s8-07) | P3 | The workflow for composites was never green | S7 | no |
| [S8-09](#s8-09) | P3 | A second program can inherit the permission for longer than documented | S3 (K14: S7) | no |
| [S8-15](#s8-15) | P3 | The approval of a write can be computed by anyone and used again | S2 | no; blocks writing |
| [S8-16](#s8-16) | P3 | Small CPS points | S2 | no |
| [S8-24](#s8-24) | P3 | Small gateway points | S4 | no |
| [S8-28](#s8-28) | P3 | Exports lose the label "synthetic", and records above 50,000 | S6, S4 | no |
| [S8-29](#s8-29) | P3 | Bad map files, and two labels | S6 | no |
| [S8-38](#s8-38) | P3 | Lock folder and lease, small points | S4 | no; do not install both on one Pi |
| [S8-51](#s8-51) | P3 | The approval covers the image and not its manifest | S1 | no |
| [S8-52](#s8-52) | P3 | Texts that say more than is known | S1 | no |

## S8-01

**P2. A PTT that breaks into a computer's call is not remembered: the computer keeps its permission**

- **Where:** `drivers/input/sharedptt/shared_ptt.c` (no press accepted while `keyed`); `firmware/host_interface/m17link_autorole.c` `m17l_ar_poll` (acts on seen presses only)
- **Sequence:** attached and armed program sends HD LIVE → operator holds PTT → call dies of hunger → operator releases, without a second press → program sends again
- **Expected:** ROLE.md: a press ends the attach and the permission
- **Observed:** role Gateway, armed, next packet **transmitted**. With a press the radio can see: Handheld, refused with 13
- **Evidence:** SIMULATION, `evidence/test_break_in.py`
- **Impact:** the operator took the channel in an emergency and the computer takes it back at once. The delay is documented, this is not
- **Correction:** treat a computer's call that ended `audio_too_late` as a local press and drop attach and permission; gateway: stop the queue after it
- **Session:** S3, S4
- **Regression test:** `test_break_in.py` with the first row expecting Handheld
- **Blocks:** first computer transmission on hardware; not the inspection
- **Checked:** S8

## S8-02

**P2. Operator chooses "עצמאי" and still nobody answers beside a program that declared the gateway role**

- **Where:** `firmware/host_interface/m17link_port.c` `m17l_port_host_acks`
- **Sequence:** policy Standalone → program sends GET_INFO with role gateway, no permission → a message arrives, three copies
- **Expected:** the radio answers: the operator took the role away
- **Observed:** `ack_owner` = computer, 0 receipts, sender "unknown"
- **Evidence:** SIMULATION, `evidence/test_d1_receipts.py`
- **Impact:** received messages look undelivered to the sender. Not with today's vehicle gateway, which declares only while armed
- **Correction:** condition D1-5: in Standalone the radio owns, whatever is declared
- **Session:** S3
- **Regression test:** the third case of that test, expecting one receipt
- **Blocks:** no
- **Checked:** S8

## S8-03

**P3. No test holds the rule that attach drops an older permission**

- **Where:** `firmware/host_interface/m17link_autorole.c` `attach()`, `m17l_port_disarm`
- **Sequence:** role Gateway chosen by hand → armed → attach
- **Expected:** permission gone
- **Observed:** the code is right; with the line removed all 264 role, radio and timing tests pass
- **Evidence:** SIMULATION, mutation S8-M2
- **Impact:** a later change can bring the fault in unseen
- **Correction:** keep the line, add the test
- **Session:** S3
- **Regression test:** `evidence/test_permission_inheritance.py`, last test: passes now, fails on the mutant
- **Blocks:** no
- **Checked:** S8

## S8-04

**P3. A hand-over of the receipts can lose or double one**

- **Where:** `firmware/host_interface/m17link_port.c`, `firmware/apps` `m17l_msgr.c`/`m17l_apps.c` (`owner_look`, `g_withdraw`)
- **Sequence:** R1 to R3 in [D1_DECISION](D1_DECISION.md#what-goes-wrong-at-a-hand-over)
- **Expected:** one receipt for one copy
- **Observed:** none, or two, for one copy; never a false "delivered"
- **Evidence:** SIMULATION, `evidence/test_d1_receipts.py`
- **Impact:** rare today; frequent with D-1
- **Correction:** conditions D1-2 and D1-3
- **Session:** S3, S4
- **Regression test:** R1 to R7
- **Blocks:** no; blocks D-1
- **Checked:** S8

## S8-05

**P2. The daily image cannot be checked with the project's own memory test**

- **Where:** `tools/fp3-kit/st02/st02.py` (accepts `b880de69…` only); profile `m17link-dedicated` (no debug memory writes, no HD self-test); `docs/fp31/HARDWARE_ACCEPTANCE.md` stage 3
- **Sequence:** install `dedicated`, then follow stage 3
- **Expected:** ST-02 and the HD self-test ×10 can be run on the image that is accepted
- **Observed:** both are impossible there; the plan does not say so
- **Evidence:** BUILD, SOURCE
- **Impact:** ST-02 must come **before** the first install. Its result carries over by the equal layout only, which is an argument and not a measurement
- **Corrected on 2026-12-29:** `engineering` has no memory **writes** from the cable either, nor has the installed image; ST-02 as written runs on none of them, and the order named here falls away. See [S8-81](GATES_RADIO_A_REVIEW.md#s8-81)
- **Correction:** write the order into the plan; prepare ST-02 ranges for `engineering` as the FP3.1 stand-in
- **Session:** S3, S7
- **Regression test:** a check that the plan's steps exist in the profile they name
- **Blocks:** ST-02 and first install: order
- **Checked:** S8

## S8-06

**P3. The long port-hand-over run is short**

- **Where:** `tools/fp31/validate.py`, suite `lease`
- **Sequence:** validation of the candidate
- **Expected:** endurance of the hand-over
- **Observed:** 8 rounds; the suite ends after 15 minutes also in a "two hour" plan. In CI at the candidate only `gateway` and `apps` ran for two hours
- **Evidence:** CI artifact 17878500823
- **Impact:** the word "two hours" can be read as covering more
- **Correction:** say it in VALIDATION.md, or repeat to the end of the time
- **Session:** S7
- **Regression test:** the verdict carries minutes and rounds
- **Blocks:** no
- **Checked:** S8

## S8-07

**P3. The workflow for composites was never green**

- **Where:** `.github/workflows/fp31-composite.yml`
- **Sequence:** both runs so far failed and it was not run on the candidate
- **Expected:** a tool that is offered as a gate works
- **Observed:** 0 of 2
- **Evidence:** GitHub run list
- **Impact:** none for this candidate: its scenarios run in `gateway-ci`, a skip fails there
- **Correction:** repair or remove it
- **Session:** S7
- **Regression test:** one green run
- **Blocks:** no
- **Checked:** S8

## S8-09

**P3. A second program can inherit the permission for longer than documented**

- **Where:** `firmware/host_interface/m17_tnc.c` `on_control` (`step == 1`)
- **Sequence:** armed program ends → another starts with exactly the next request number → sends
- **Expected:** RISKS K14: only within 4 s
- **Observed:** works after 0.5, 2, 6, 11 and 20 s, up to the 30 s session
- **Evidence:** SIMULATION, `evidence/test_permission_inheritance.py`
- **Impact:** 1 in 256, and the vehicle gateway disarms first
- **Correction:** correct K14; a random start number per program
- **Session:** S3 (K14: S7)
- **Regression test:** that test
- **Blocks:** no
- **Checked:** S8

## S8-10

**P2. The timeslot of a contact is lost by the reader**

- **Where:** `host/sdk/python/m17link/domain/codeplug_import.py:79` (`"timeslot": None`), `codeplug_native.py:269,284`; firmware: `codeplug.c` `contact_decode`, byte 0x17
- **Sequence:** change a contact's timeslot on the radio → read again
- **Expected:** a listed change and another digest
- **Observed:** digest equal, comparison empty, no note
- **Evidence:** HOST, `evidence/cps/digest_cov.py.txt`
- **Impact:** "is this the configuration I read?" is answered wrongly for a value that decides how the radio transmits
- **Correction:** decode it, keep the raw contact record; `radio_config` version 2
- **Session:** S2, S3
- **Regression test:** byte-flip coverage of a contact
- **Blocks:** no; blocks writing
- **Checked:** S8 twice

## S8-11

**P2. The simulated write says "done" after dropping a channel's DCS**

- **Where:** `host/sdk/python/m17link/domain/service.py:76` `local_only`; `adapters.py:196`
- **Sequence:** load a configuration with DCS → preview → write
- **Expected:** refused, or DCS listed as staying on the computer
- **Observed:** outcome `done`; the tones are gone; no entry in the preview
- **Evidence:** SIMULATION, `evidence/cps/svc.py.txt`
- **Impact:** a false success, in the demonstration only. The same steps with a real adapter would silence a repeater channel
- **Correction:** refuse what cannot be written; compare the full configuration when reading back
- **Session:** S2
- **Regression test:** a document with `dcs_*` never ends `done`
- **Blocks:** no; say it in a demonstration
- **Checked:** reviewer; code read by S8

## S8-12

**P2. Staging: one failed read at the start leaves a mixture for good**

- **Where:** `cps_fast.c:791-807`, `cps_fast_resume`
- **Sequence:** power lost after 1 of 3 blocks → next start, one read of an intact staged block fails
- **Expected:** the record is kept and tried again
- **Observed:** record erased; (new, old, old) also after a healthy start; nothing reports it
- **Evidence:** SIMULATION, `evidence/cps/staged.py.txt`
- **Impact:** latent: no image has a staging area. A sixth gap beside STAGING's five
- **Correction:** keep "could not read" apart from "wrong sum"; never erase a valid record once a block may be applied
- **Session:** S3
- **Regression test:** read fault for each number of applied blocks
- **Blocks:** no; blocks staged writing
- **Checked:** S8 twice

## S8-13

**P2. Staging: a commit record that could not be erased is applied again later**

- **Where:** `cps_fast.c:760, 806` (`ferase` unchecked)
- **Sequence:** all applied → erase fails → operator edits a channel → restart
- **Expected:** the edit stays
- **Observed:** the old blocks replace it, at every start
- **Evidence:** SIMULATION with the record put back by hand, `evidence/cps/erasefail.py.txt`
- **Impact:** latent. A seventh gap, with G-5's effect and no change of firmware
- **Correction:** check the erase; mark the record as used; compare base sums at the start
- **Session:** S3
- **Regression test:** an erase fault in the simulator
- **Blocks:** no; blocks staged writing
- **Checked:** S8 twice

## S8-14

**P2. A backup without its secrets can be written back as if whole**

- **Where:** `host/sdk/python/m17link/domain/codeplug_import.py:178` `serialize`
- **Sequence:** backup → write all blocks
- **Expected:** refused, or merged with the radio's keys
- **Observed:** traffic keys and the programming password are erased; the area has a valid sum
- **Evidence:** HOST, reviewer
- **Impact:** latent. Two documents call writing the backup the way back
- **Correction:** a typed "redacted" result that a writer has to merge; correct CPS_ARCHITECTURE and CPS_AUDIT section 7
- **Session:** S2
- **Regression test:** keys survive a write-back
- **Blocks:** no; blocks writing
- **Checked:** reviewer; code read by S8

## S8-15

**P3. The approval of a write can be computed by anyone and used again**

- **Where:** `host/sdk/python/m17link/domain/adapters.py:149`
- **Sequence:** compute the token without a preview → write; restore; write again with it
- **Expected:** one approval, one write
- **Observed:** accepted both times
- **Evidence:** SIMULATION, `evidence/cps/tok.py.txt`
- **Impact:** simulation only today
- **Correction:** random, single use, expiring, bound to the whole content
- **Session:** S2
- **Regression test:** replay is refused
- **Blocks:** no; blocks writing
- **Checked:** S8 twice

## S8-16

**P3. Small CPS points**

- **Where:** `codeplug_native.py:134, 222`; `cps.py:261`; `edit.py`; `csvio.py`; `webapi.py`
- **Observed:** DTMF kill and wake codes stay in snapshots without a note · a malformed M17 tag is read as transmit where the radio says receive only (54 of 7,680 random slots) · viewers can export contacts · CTCSS outside 67.0–254.1 Hz refused though stored values may be 30–300 · alias length checked in the browser only · CSV cells that begin with `=`
- **Evidence:** HOST, reviewer
- **Impact:** small
- **Correction:** each at its place
- **Session:** S2
- **Regression test:** one each
- **Blocks:** no
- **Checked:** reviewer

## S8-20

**P1. In an Internet gap Telegram messages become "uncertain" at the first attempt and are never sent again**

- **Where:** `gateway/vgw/m17link_vgw/telegram/transport.py:257-261`; `telegram/service.py` `_send_one`. Unchanged since `5ea1b0d`
- **Sequence:** LTE lost → a radio text arrives → send fails before a byte leaves → LTE returns
- **Expected:** service.py: network errors retry with back-off
- **Observed:** 5 of 5 UNCERTAIN, 0 delivered after the return. With only Telegram unreachable: 12 rows in 15 s
- **Evidence:** HOST, `evidence/gateway/test_r_telegram.py.txt`, `test_r_loop.py.txt`; S7 reproduced it
- **Impact:** a field message, also a call for help, does not reach the phone unless someone presses Retry on each row. The state shown is honest. **The installed gateway has the same source**
- **Correction:** `maybe_sent=False` for name, refused, unreachable and connect-timeout errors; keep it after the request was written
- **Session:** S4
- **Regression test:** the live class against a closed local port, then a server that returns; and one that reads and hangs
- **Blocks:** no radio step; **blocks relying on Telegram on the Pi**
- **Checked:** S8 twice

## S8-21

**P2. Consent taken back does not stop what waits for Telegram**

- **Where:** `gateway/vgw/m17link_vgw/telegram/service.py` `_send_one`
- **Sequence:** position and text queued → station's switches off → flush
- **Expected:** expired, not sent
- **Observed:** both sent, coordinates included
- **Evidence:** HOST, `test_r_telegram.py.txt`
- **Impact:** privacy, for up to 6 h of queue
- **Correction:** check the station's switches again when sending
- **Session:** S4
- **Regression test:** that case
- **Blocks:** no; before live use
- **Checked:** S8 twice

## S8-22

**P2. The location switch says "store and share" but storing and exporting ignore it**

- **Where:** `gateway/vgw/m17link_vgw/location/__init__.py:66` `ingest`; `api/__init__.py` tracks, telemetry, positions; text in `he.ts:54`
- **Sequence:** switch off → a position arrives → export
- **Expected:** not stored, or withheld as the lab does
- **Observed:** 1 row stored; CSV, GPX, telemetry and `/positions` show the coordinates
- **Evidence:** HOST, `test_r_consent.py.txt`
- **Impact:** a viewer can download the track of a station that the operator thinks is not stored
- **Correction:** decide the meaning, then enforce it or change the label
- **Session:** S4 (decision: owner)
- **Regression test:** switch off, ask every route
- **Blocks:** no; before live use
- **Checked:** S8 twice

## S8-23

**P2. An answer from Telegram that is not JSON leaves rows stuck**

- **Where:** `gateway/vgw/m17link_vgw/telegram/service.py:730`, `transport.py:251`
- **Sequence:** captive portal answers 200 with a page
- **Expected:** uncertain, with an alert
- **Observed:** SENDING until a restart, no alert
- **Evidence:** HOST, `test_r_telegram.py.txt`
- **Impact:** a silent stop
- **Correction:** wrap it; anything unexpected → UNCERTAIN
- **Session:** S4
- **Regression test:** that case
- **Blocks:** no; before live use
- **Checked:** S8 twice

## S8-24

**P3. Small gateway points**

- **Where:** `telegram/live.py:138`; `service.py` `requeue`; `core/gateway.py:618`; `core/messages.py:286`
- **Observed:** live location "stopped" after a 429 while Telegram still shows it · Retry of an expired row says yes and sends nothing · uncertain rows are never purged · an error in a forwarding hook leaves no trace
- **Evidence:** HOST; the last two by reading
- **Impact:** small; Retry makes S8-20 worse
- **Correction:** each at its place
- **Session:** S4
- **Regression test:** one each
- **Blocks:** no
- **Checked:** S8 the first two

## S8-25

**P2. The "95 %" interval of voice delivery covers 70 to 87 % when losses come in bursts (S6-8)**

- **Where:** `host/sdk/python/m17link/telemetry/labstats.py:102` `clustered`
- **Sequence:** few calls with strong fading
- **Expected:** 95 of 100 intervals hold the truth
- **Observed:** 5 calls: 70 %; 10: 78 %; **30: 87 %**, although 30 is the comparison's own minimum
- **Evidence:** SYNTHETIC, 3,000 trials each, `evidence/gateway/ci_cov.py.txt`
- **Impact:** a range can be declared "met" by chance
- **Correction:** t quantile with calls − 1, a limit on the effective size, at least 10 to 20 calls
- **Session:** S6
- **Regression test:** a seeded coverage simulation
- **Blocks:** no; blocks field results
- **Checked:** S8 twice

## S8-26

**P2. A call heard by the radio and by the SDR counts twice as delivery**

- **Where:** `host/sdk/python/m17link/telemetry/labstats.py:122` `frame_delivery`, used by summary, comparison and report
- **Sequence:** 30 calls, radio 60 %, SDR beside it 99 %
- **Expected:** 0.60 of 30, the SDR apart
- **Observed:** **0.795 of 60**
- **Evidence:** SYNTHETIC, `evidence/gateway/lab_repro.py.txt`
- **Impact:** better than the truth, and with twice the sample
- **Correction:** the intended receiver only
- **Session:** S6
- **Regression test:** that case
- **Blocks:** no; blocks field results
- **Checked:** S8 twice

## S8-27

**P2. One late message sets the clock of a whole log, with an uncertainty of 0 (S6-7)**

- **Where:** `host/sdk/python/m17link/telemetry` (clock estimate from anchors); `sdr/m17link_sdr/provider.py:295`
- **Sequence:** one text delivered 30 s late is the only anchor
- **Expected:** no estimate, or a wide one
- **Observed:** offset 30.0 s, uncertainty 0.0; calls credited to the wrong transmissions
- **Evidence:** SYNTHETIC, `evidence/gateway/s6.py.txt`
- **Impact:** wrong rows look exact
- **Correction:** at least two anchors in agreement; otherwise "unknown"
- **Session:** S6
- **Regression test:** that case
- **Blocks:** no; blocks field results
- **Checked:** S8 twice

## S8-28

**P3. Exports lose the label "synthetic", and records above 50,000**

- **Where:** `host/sdk/python/m17link/telemetry/labexport.py:91`; `gateway/vgw/m17link_vgw/location/__init__.py:181`; `lab/service.py:106`
- **Sequence:** export a demonstration as GPX; export 51,000 records
- **Expected:** marked; complete, or marked as cut
- **Observed:** no mark in either GPX; CSV and preview have 50,000 without a word
- **Evidence:** SYNTHETIC, `lab_repro.py.txt`
- **Impact:** a demonstration track can be taken for a real one
- **Correction:** category in the track's name; `truncated` in the answer
- **Session:** S6, S4
- **Regression test:** both cases
- **Blocks:** no
- **Checked:** S8 twice

## S8-29

**P3. Bad map files, and two labels**

- **Where:** `station_map` map check (S6-11); `lab` import and recorder
- **Sequence:** NaN bounds; a tile that is not a blob; a position without a fix from a simulated source
- **Expected:** refused
- **Observed:** the check raises; the gateway's start is not affected. That event is stored as HARDWARE
- **Evidence:** SYNTHETIC, `mbt.py.txt`, `lab_repro.py.txt`
- **Impact:** small
- **Correction:** validate; carry the label
- **Session:** S6
- **Regression test:** both
- **Blocks:** no
- **Checked:** reviewer; the label S8

## S8-30

**P1. The direct updater does not lock the gateway's folder for an ordinary user**

- **Where:** `updater/m17link_updater/lease.py:39-44`, `LocalLease`
- **Sequence:** Pi with `/run/m17link`; user without `M17LINK_RUN_DIR` updates directly → an SDK program of the service's user opens the port
- **Expected:** refused
- **Observed:** both hold it; the cable got `KISS\nSTUB\n`. Against the gateway itself only the exclusive open helps, after opening
- **Evidence:** SIMULATION, `evidence/serial/e_updir.py.txt`
- **Impact:** foreign bytes in a firmware write
- **Correction:** `portlock.known_dirs()`
- **Session:** S1
- **Regression test:** `LocalLease()` without arguments, another user → refused
- **Blocks:** **direct updates on a Pi: yes.** Not a PC without a gateway
- **Checked:** S8 twice

## S8-31

**P1. "Read-only" tools write to a port that another program holds**

- **Where:** `tools/diagnostics/fw_identify.py:75`, `hw_collect.py:138`, `m17_packet_report.py:98`; `tools/device-diagnostics/devdiag.py:688`; `tools/firmware-validation/fwval.py:318`; `tools/fp3-kit/kit/fp3_kit.py:407`; `st02.py:243`
- **Sequence:** a program holds lock and port → run the tool
- **Expected:** refused, 0 bytes
- **Observed:** 17, 9, 8 and 17 bytes written (four tools run; the kit, `hw_collect` and ST-02 by reading)
- **Evidence:** SIMULATION, `evidence/serial/e_diag.py.txt`
- **Impact:** an inspection disturbs a session or a write, on the wire shared with PTT
- **Correction:** `hold_port` around the client
- **Session:** S7
- **Regression test:** every tool against a held port, 0 bytes
- **Blocks:** **on the Pi: yes.** On a PC: no
- **Checked:** S8 twice

## S8-32

**P2. The lock can be missed: another folder, another name, a deleted file**

- **Where:** `host/sdk/python/m17link/transport.py:57` (not exclusive); `devlock.py:83`
- **Sequence:** the `oldsdr` gateway or an SDK program as one user, a command with `sudo` as another · a link outside `/dev` · lock file deleted · folder made later
- **Expected:** second program refused
- **Observed:** both open, each case
- **Evidence:** SIMULATION, `evidence/serial/e_dirs.py.txt`, `e_more.py.txt`
- **Impact:** two programs on one wire
- **Correction:** exclusive open in the SDK closes all four; also `realpath` always, and an inode check
- **Session:** S4
- **Regression test:** the four cases with real processes
- **Blocks:** no; before the updater runs on a Pi
- **Checked:** S8 twice

## S8-33

**P2. The vehicle gateway raises DTR and RTS each time it opens the port**

- **Where:** `gateway/m17link_gateway/radio.py:60-63`
- **Sequence:** connect or reconnect
- **Expected:** opened with both inactive, as the SDK does
- **Observed:** SET DTR, SET RTS, then CLEAR
- **Evidence:** HOST, `evidence/serial/e_dtr.py.txt`
- **Impact:** may key PTT for a moment: **not known**. OW-6 files it under Phase 10, SAFETY.md says it never happens
- **Correction:** open as the SDK does
- **Session:** S4
- **Regression test:** order of the line changes
- **Blocks:** **measure HW-G2, or fix, before the gateway's first connection in acceptance**
- **Checked:** S8 twice

## S8-34

**P2. A process can take another's lock for its own**

- **Where:** `host/sdk/python/m17link/portlock.py:94-96`
- **Sequence:** A closes and opens again while B takes the lock
- **Expected:** refused
- **Observed:** A was told "yours already": 64 of 27,236 openings under load, and always with B stopped in the gap
- **Evidence:** SIMULATION, `evidence/serial/e_race.py.txt`, `e_race_det.py.txt`
- **Impact:** rare, silent
- **Correction:** decide from the process's own table only
- **Session:** S4
- **Regression test:** the fixed order of `e_race_det`
- **Blocks:** no
- **Checked:** S8 twice

## S8-35

**P2. A close that fails gives the lock away**

- **Where:** `gateway/m17link_gateway/radio.py:69-73`; `transport.py:75-87`
- **Sequence:** close raises EIO; close again
- **Expected:** lock kept while the port is open
- **Observed:** port open, lock free
- **Evidence:** SIMULATION, `evidence/serial/e_close.py.txt`
- **Impact:** rare; the lease itself still says `close_failed`
- **Correction:** release only after a close that worked
- **Session:** S4
- **Regression test:** a second close; the gateway's class
- **Blocks:** no
- **Checked:** S8 twice

## S8-36

**P2. After a replug with a new number a half-written radio cannot be recovered through the updater**

- **Where:** `gateway/vgw/m17link_vgw/core/radio_lease.py:90`; `updater/m17link_updater/lease.py` `_grant`
- **Sequence:** write interrupted → plug out and in, `ttyUSB1` → recover
- **Expected:** recovery starts
- **Observed:** `gateway_bad_answer`, also after restarts
- **Evidence:** SIMULATION, `evidence/serial/test_s8_renumber.py.txt`
- **Impact:** safe but stuck, at the worst moment
- **Correction:** compute the key again when nobody holds the lock
- **Session:** S4
- **Regression test:** that test
- **Blocks:** **before a write from the Pi**, or a written way around
- **Checked:** S8 twice

## S8-37

**P2. The updater's service cannot work with the `oldsdr` user unit**

- **Where:** `gateway/deployment/oldsdr/m17link-gateway@.service`; the updater's unit (`PrivateTmp`)
- **Sequence:** that gateway locks in `/tmp/m17link`; the service has its own `/tmp`
- **Expected:** a managed update works on the shipped deployment
- **Observed:** `lock_folder_unusable`
- **Evidence:** SOURCE
- **Impact:** safe, but there is no managed way on that Pi
- **Correction:** `M17LINK_RUN_DIR` or `lock_dir` in the unit and profile
- **Session:** S4, S1
- **Regression test:** the pair of units under one test
- **Blocks:** the updater on that Pi
- **Checked:** reviewer; unit read by S8

## S8-38

**P3. Lock folder and lease, small points**

- **Where:** the two `tmpfiles.d` files; `storage/__init__.py:220`; `core/gateway.py:266`
- **Observed:** vehicle gateway and Home Station give `/run/m17link` different owners: the second loses · a power cut soon after a hand-over can forget it · a lock folder that failed at start is not tried again
- **Evidence:** SIMULATION
- **Impact:** small, all fail closed except the second
- **Correction:** one owner; full sync for lease changes; try again
- **Session:** S4
- **Regression test:** one each
- **Blocks:** no; do not install both on one Pi
- **Checked:** S8 the power cut; the others reviewer

## S8-40

**P1. "The radio was not written, it will start as usual", on a half-written radio**

- **Where:** `updater/m17link_updater/view.py` `recovery`; `texts_he.py:12, 93`; shown in `qtui.py` and `UpdatePage.tsx`
- **Sequence:** write interrupted → a recovery is cancelled before writing, or an update refused, or `check` through the API
- **Expected:** "recover, do not start as usual" stays
- **Observed:** "המכשיר לא נכתב. כבה והדלק אותו, והוא יעלה כרגיל" beside "בצע שחזור"
- **Evidence:** SIMULATION, `evidence/updater/p1_text_after_aborted_recover.py.txt`
- **Impact:** the operator starts a damaged program. The gate itself holds: a routine update is refused
- **Correction:** advice from `journal.unresolved()`; ABORTED says "this action wrote nothing"
- **Session:** S1
- **Regression test:** no ABORTED job over an unresolved one shows the text
- **Blocks:** **firmware writing: yes**
- **Checked:** S8 twice

## S8-41

**P1. The updater opens the port, lines raised, before it asks to switch the radio off**

- **Where:** `updater/m17link_updater/engine.py` `run()` (`port_factory` before `WAIT_POWER`); `tool.py` `serial_port`
- **Sequence:** start any job but `check`, `identify` too
- **Expected:** radio confirmed off → open → send
- **Observed:** PORT OPENED, then "1. switch off"; DTR and RTS true; 11,708 bytes in 120 s to a radio left on. In managed mode the radio is on for certain
- **Evidence:** SIMULATION, `evidence/updater/p7_port_before_poweroff.py.txt`
- **Impact:** breaks the flasher's own condition. Whether it keys a transmitter is **not known** (HW-G2)
- **Correction:** a confirmed "it is off" before opening; both lines inactive if the loader works so
- **Session:** S1
- **Regression test:** no open and no byte before the confirmation
- **Blocks:** **every port opening by the updater: yes**
- **Checked:** S8 twice

## S8-42

**P2. A clock set back hides an interrupted write**

- **Where:** `updater/m17link_updater/journal.py` `jobs()` sorted by time
- **Sequence:** DONE at T → clock behind T → next write interrupted
- **Expected:** recovery required
- **Observed:** screen: "done"; `unresolved()` none; a routine update runs and saves the half-written image as the previous one
- **Evidence:** SIMULATION, `p2_clock.py.txt`
- **Impact:** false success; needs a clock error
- **Correction:** a counter that only rises, or a stored mark per radio that only DONE clears
- **Session:** S1
- **Regression test:** that order
- **Blocks:** firmware writing: yes
- **Checked:** S8 twice

## S8-43

**P2. A damaged journal file counts as "nothing open"**

- **Where:** `updater/m17link_updater/journal.py` `events`, `jobs`
- **Sequence:** power cut while writing leaves the file empty or filled with zeros
- **Expected:** unreadable = unresolved
- **Observed:** recovery not required; a routine update ends DONE
- **Evidence:** SIMULATION, `p3_corrupt_journal.py.txt`
- **Impact:** fails open
- **Correction:** count it as unresolved; start a line anew after a torn one
- **Session:** S1
- **Regression test:** empty, zeros, cut
- **Blocks:** firmware writing: yes
- **Checked:** S8 twice

## S8-44

**P2. Another computer does not know that a write was interrupted**

- **Where:** journal per data folder
- **Sequence:** PC leaves B half written → the Pi updates B
- **Expected:** warned
- **Observed:** DONE, no warning, garbage saved as the previous image
- **Evidence:** SIMULATION, `p8_two_machines.py.txt`
- **Impact:** the radio ends whole; the backup is worthless
- **Correction:** rule: one updating computer per radio; warn when the program is unknown
- **Session:** S1, S7
- **Regression test:** unknown program → warning
- **Blocks:** first install: by rule
- **Checked:** S8 twice

## S8-45

**P2. A full disk leaves the cable locked and the screen on "writing"**

- **Where:** `updater/m17link_updater/engine.py` `run()`, `finally`
- **Sequence:** journal write fails at any stage
- **Expected:** port and lease given back, state unknown
- **Observed:** thread dead, lock held, recovery refused as `port_busy`
- **Evidence:** SIMULATION, `p4_disk_full.py.txt`
- **Impact:** never DONE; recovery needs a restart
- **Correction:** release in every case; check free space first
- **Session:** S1
- **Regression test:** the four stages
- **Blocks:** before Pi use
- **Checked:** S8 twice

## S8-46

**P2. Eleven safety checks can be removed and no test notices**

- **Where:** `updater/m17link_updater/` engine, store, journal, tool
- **Sequence:** mutations M2, 3, 6, 9, 13–17, 20, 22, singly and all together
- **Expected:** a red test
- **Observed:** 233 and 52 pass
- **Evidence:** HOST
- **Impact:** among them: bootloader and codec compared in the read-back, owner's approval on `recover`, flush of the journal. **The code has them all**
- **Correction:** one test each
- **Session:** S1
- **Blocks:** firmware writing: yes
- **Checked:** reviewer

## S8-47

**P2. One package can stop the updater's agent**

- **Where:** `updater/m17link_updater/manifest.py` `validate`; `view.py` `artifact`; `postcheck.py:33`
- **Sequence:** a package without `name`, or with capabilities that are not numbers
- **Expected:** refused when added
- **Observed:** every start ends with KeyError; or every check ends `internal`
- **Evidence:** SIMULATION, `p6_manifest_dos.py.txt`, `p17_agent_inbox.py.txt`
- **Impact:** recovery on the page is gone too
- **Correction:** validate every field that is used
- **Session:** S1
- **Regression test:** those packages
- **Blocks:** before Pi use
- **Checked:** S8 the package; agent reviewer

## S8-48

**P2. The updater cannot package FP3.1**

- **Where:** `updater/m17link_updater/build.py:11` `PROFILES`
- **Sequence:** build a package for `m17link-dedicated`
- **Expected:** a package
- **Observed:** `bad_request`; also `engineering`; no export for the Pi
- **Evidence:** HOST, `p9_build_profile.py.txt`
- **Impact:** FP3.1 would need a manifest written by hand, see S8-47
- **Correction:** the two profiles, an export, real capabilities
- **Session:** S1
- **Regression test:** package both
- **Blocks:** **first install with this updater: yes**
- **Checked:** S8 twice

## S8-49

**P2. The window can be closed during a write without a question**

- **Where:** `updater/m17link_updater/qtui.py:252`
- **Sequence:** close while WRITING
- **Expected:** refused or asked
- **Observed:** accepted; the job goes on unseen
- **Evidence:** SIMULATION, `p12_window_closed.py.txt`
- **Impact:** the user pulls the cable
- **Correction:** `closeEvent`
- **Session:** S1
- **Regression test:** that
- **Blocks:** firmware writing from Windows
- **Checked:** reviewer

## S8-50

**P2. A damaged backup file is announced as saved**

- **Where:** `updater/m17link_updater/library.py:24`
- **Sequence:** a file of that hash exists but is cut
- **Expected:** checked before "backed up"
- **Observed:** BACKED_UP; later `integrity_mismatch`
- **Evidence:** SIMULATION, `p5_backup_not_verified.py.txt`
- **Impact:** the way back is missing when it is needed
- **Correction:** read back and compare
- **Session:** S1
- **Regression test:** that
- **Blocks:** firmware writing: yes
- **Checked:** S8 twice

## S8-51

**P3. The approval covers the image and not its manifest**

- **Where:** `updater/m17link_updater/store.py`
- **Sequence:** approve → manifest edited to `get_info: false` → silent radio
- **Expected:** asked again
- **Observed:** DONE on the operator's word
- **Evidence:** SIMULATION, `p10_success_text.py.txt`
- **Impact:** needs access to the computer
- **Correction:** bind the manifest; show "no answer will be asked"
- **Session:** S1
- **Regression test:** that
- **Blocks:** no
- **Checked:** S8 twice

## S8-52

**P3. Texts that say more than is known**

- **Where:** `updater/m17link_updater/texts_he.py`
- **Sequence:** stock restored; capabilities not named
- **Expected:** what was checked
- **Observed:** "המכשיר עלה וזוהה" though nothing was asked; "היכולות תואמים" when none were named
- **Evidence:** SIMULATION, `p10_success_text.py.txt`
- **Impact:** small
- **Correction:** own texts
- **Session:** S1
- **Regression test:** exact texts in the scenarios
- **Blocks:** no
- **Checked:** S8 twice

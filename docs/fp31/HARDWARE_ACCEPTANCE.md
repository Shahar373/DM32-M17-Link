<!-- SPDX-License-Identifier: MIT -->
# Hardware acceptance plan for two radios already in use

2026-12-24. **Plan only. Nothing here was run and nothing here is approved.** It adds to
[fp3/ACCEPTANCE.md](../fp3/ACCEPTANCE.md), [TWO_RADIO_PLAN.md](../fp3/TWO_RADIO_PLAN.md) and the Gateway
[HARDWARE_ACCEPTANCE.md](../fp3-gateway/HARDWARE_ACCEPTANCE.md); their safety rules stay.

"Owner" = an explicit written approval. "Tool" = something that does not exist yet.

**Changed on 2026-12-29, and valid where it differs from the text below:** `st02.py` cannot run on any image (S8-81); the first install no longer waits for ST-02; radio A's cable is checked with the radio as detector. [GATES_REASSESSMENT](GATES_REASSESSMENT.md), [RADIO_A_PLAN](RADIO_A_PLAN.md).

**After Session 8** ([HARDWARE_READINESS](s8/HARDWARE_READINESS.md), a recommendation; each step still needs the owner):

- **The whole order, with the laboratory measurements: [HARDWARE_ORDER](HARDWARE_ORDER.md).** The cable alone is measured first.
- **Order:** records, read-only inspection, fresh backups, **ST-02, and only then the first install**. ST-02 accepts the installed image alone, and `m17link-dedicated` has neither debug memory writes nor the HD self-test (S8-05).
- **Stage 1 on a PC**, with the cable moved there and the gateway stopped. With candidate 2 no diagnostic tool runs on the Pi (S8-31), and the updater opens no port, not for `identify` either (S8-41). Candidate 3 corrects both in software (S8-41 closed by Session 8); DTR and RTS still go up at opening, so HW-G2 comes first. `st02.py` never runs beside a gateway.
- **One updating computer for each radio**, always the same: another one does not know of an interrupted write (S8-44).
- HW-G1 and HW-G2 come before the gateway's first connection (S8-33). The dummy load stays on until then.
- HW-G5, one more case: the operator holds PTT through a computer's call and releases **once**. With candidate 2 the computer may transmit again at once (S8-01); with S3 `02ffb1fe` its permission must be gone.
- **Before the first update of a radio with the updater:** add the package of the program that runs in it **now** to the updating computer (`import-fp3` for the FP3 kit) and approve it, and see it in the list. Otherwise a new version that does
  not start leaves no way back on the screen, although the old program was saved (S8-60). If its package cannot be found, there is no first update.
- First install: S8-40 to 43, 46, 48, 50 and 60 are closed in software. Still no, until ST-02 has passed, HW-G2 is measured, there are fresh backups and the way back was rehearsed.

## Stage 0: records (no radio)

| ID | Step | Needs |
|---|---|---|
| R0-1 | Owner states per radio: installed application SHA-256, date, what was transmitted, settings and CPS changes, problems | owner |
| R0-2 | Record the codec build per radio (repository: 049 on both, owner-reported) | owner |
| R0-3 | Locate every existing backup and note date and state it captured | owner |

## Stage 1: read-only, each radio separately (A, then B)

| ID | Step | Needs |
|---|---|---|
| H1-1 | Gateway stopped, port lease free; TX inhibit ON and seen; dummy load | owner action |
| H1-2 | Current backup: CPS channel file; data flash read twice, equal; program flash read | hardware; kit reads (`before`) work for the installed state they expect; extend if they refuse (tool) |
| H1-3 | Program flash equals the artifact of the stated SHA-256; calibration page and JEDEC match the radio (A `852018`, B `ef4018`) | hardware |
| H1-4 | `GET_INFO`: capabilities, codec, role; record | hardware; port opening must not key (H0 of the Gateway plan) |

## Stage 2: boot, persistence, configuration (no setting changed)

| ID | Step | Pass |
|---|---|---|
| H2-1 | Three power cycles; compare settings, channel, zone, callsign, TX inhibit | unchanged |
| H2-2 | Crash record, watchdog, heap free, start-up stacks | no record; stacks above floors |
| H2-3 | Changing one setting and finding it after a restart | **only after ST-02 passed** |

## Stage 3: modem memory and runtime (ST-02)

[ST02_CURRENT_STATE.md](ST02_CURRENT_STATE.md). During it record: HD self-test result ×10, encode/decode times
(`c1600_*`, HD fields of the `m17link` view), `tasks` stack high-water, heap. Needs hardware; radio B approved, A not.
**On the installed FP3 image, before any install.** On `m17link-dedicated` this stage is not possible.

## Stage 4: reception and timing

| ID | Step | Needs |
|---|---|---|
| H4-1 | M17 3200/1600 reception, both directions A↔B, dummy loads and attenuation | owner TX approval |
| H4-2 | HD LIVE and HD DATA reception and decoding; late entry; lost end | owner TX approval |
| H4-3 | Decode and encode timing under traffic; audio under-runs | debug link; polling during traffic only if it does not load the shared line |

## Stage 5: Gateway, cable and local PTT priority

Every step needs radio B, the Pi, a dummy load and a hand on the plug. Stages with RF need owner TX approval.

| ID | Step | Pass |
|---|---|---|
| HW-G1 | Open and close the port 50 times; reboot the Pi with the cable in | never keys |
| HW-G2 | Which of DTR, RTS, TXD move PTT on **this** cable (measure; a three-wire adapter is the alternative) | recorded, not assumed |
| HW-G3 | Operator PTT while idle and while a burst waits | local call wins; burst refused (reason 7) |
| HW-G4 | Operator PTT **during** a host transmission: time to unkey or hand over; does the line latch? Steps PT-1 to PT-8 in [PTT_TIMING](PTT_TIMING.md) | measured; no latch. Failure here means PD-40 cannot be met for that case |
| HW-G5 | After release: the interrupted job | never resumes; state interrupted or unknown |
| HW-G6 | Pull the USB cable while idle, receiving, waiting, transmitting | radio unkeys by itself; gateway shows lost |
| HW-G7 | Reconnect | no transmission without a new action; TX_DISARM and GET_INFO first |
| HW-G8 | Kill and restart the gateway with a queued and an armed item | nothing sent; held for release |
| HW-G9 | Disarm, inhibit, Cancel during each state | stop `confirmed` or honestly `unconfirmed` |

## Stage 6: field

Range, coverage and endurance: FP3.3. No range statement before it.

## Stop conditions

Unwanted transmission; latched PTT; any ST-02 change; a setting or channel that changed by itself; a failed read-back. Stop,
power off, keep logs.

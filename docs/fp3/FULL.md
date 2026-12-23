<!-- SPDX-License-Identifier: MIT -->
# FP3 full: the RC1 evaluation candidate

**Never flashed, never on air. Every result is HOST, SIMULATION or BUILD.** Branch `integration/fp3-full-duplex-features`, profile **`m17link-fp3-full`**. "Full duplex" in the branch name means that
every feature both sends and receives. The radio itself is half-duplex. IMBE's licence and patent review is open: no image may be given to anybody.

| Read | For |
|---|---|
| [TWO_RADIO_PLAN.md](TWO_RADIO_PLAN.md) | the tests with two DM-32, each transmit stage with its own approval |
| [HOST_CONTRACT.md](HOST_CONTRACT.md) | what a computer may expect: Gateway, Studio (revision 4) |
| [HD_VOICE_SERIAL.md](HD_VOICE_SERIAL.md) | HD LIVE over the serial cable, as IMBE frames |
| [HD_LAB.md](HD_LAB.md) | the receive-only checkpoint, commit `36e44c3`, and the receiver's description |
| [RISKS.md](RISKS.md) | known issues and risks |

## Two images

| | `m17link-fp3-hd-lab` | `m17link-fp3-full` |
|---|---|---|
| Purpose | regression, recovery | RC1 evaluation |
| Transmits | no, locked in the image | yes |
| Flash | 737,256 B, 81.82 % | **764,148 B, 84.80 %** |
| RAM | 173,648 B, 82.12 % | **177,280 B, 83.84 %** |
| Limit, 85 % | 765,952 B / 179,737 B | the same, not raised |

The checkpoint is the **commit** `36e44c3`. The laboratory profile built from this branch is 228 B larger, because a D1 position is now accepted over HD.
Left in the full image: 1,804 B of flash and 2,457 B of RAM. That is little: a further feature needs a saving first. HD LIVE over the cable costs 3,188 B of flash and 112 B of RAM
(`CONFIG_M17LINK_HD_SERIAL`) and fits, so there is no separate profile for it. Nothing of FP2.1 was removed.

## Build

```sh
firmware/scripts/fetch_radiofoundry.sh && firmware/scripts/fetch_toolchain.sh
firmware/scripts/build_profiles.sh m17link-fp3-full          # prints the checks and the SHA-256; flashes nothing
```

The commit's time is in the image, so equal commits give equal images and different commits do not. Two clean trees in different folders gave the same file.
`tools/fp3/clean_build.sh OUTPUT_DIR [PROFILE]` does the whole gate: two fresh trees, equal images, preflight, stack gate. For the receive-only profile it uses the preflight's
`--rf-locked` mode, which fails for any image that can transmit.
The script refuses the image if the transmit guard is missing, and refuses HD transmit code in any other profile.

Checked on the candidate, commit **`0ba656008e9afa424c0648b2565cc780dcfacdc4`** (BUILD). Check out exactly this commit to get these hashes; later commits of the branch are documents only:

| Check | Result |
|---|---|
| Two builds, two folders | identical: `220911207756bf1d6d0172b1085e46c4c2705b2b69dfea846179c197310bd7bf` |
| 32 older profiles and `m17link-fp3-base` against the checkpoint | all identical |
| Receive-only profile, two builds, `--rf-locked` | identical: `3c534bce5e3273a868938f68bfd2985f36032d1554abd333991534049616b139`; the lock is proved |
| Every task's stack; stack gate | fits; passes |
| Buffers in the modem SRAM ([list](data/modem_sram_full.json)) | 0 problems |
| Preflight, release files only | as `m17link-lean`: only the network services that both leave out are missing |

## Features

✔ = tested. **SIM** is two complete radio cores of this image in one computer process, talking to each other (`tests/fp3/test_two_radios.py`). It includes RadioFoundry's state machine, message slot, M17 engine and our
messenger. It replaces the RF chip, the microphone and time.

| Feature | Send | Receive | Evidence | Missing |
|---|---|---|---|---|
| M17 voice, Codec 2 3200 | ✔ | ✔ | SIM | radio |
| M17 voice, Codec 2 1600 and data | ✔ | ✔ | SIM | radio |
| M17 text, receipts, contacts | ✔ | ✔ | SIM, FP2.1's suites | radio |
| GPS, D1, DT1; GWS1 (receive) | ✔ | ✔ | SIM, `gateway/tests` RC2.3 | radio |
| **HD LIVE**, IMBE 4400, PTT, end, late entry, callsign | ✔ | ✔ | SIM, also as IQ samples | radio, listening |
| **HD DATA** text, Hebrew and English, up to 80 bytes | ✔ | ✔ | SIM with loss | radio |
| HD DATA position (D1) and telemetry (DT1) | ✔ | ✔ | SIM | radio |
| HD DATA files and recorded voice | from a computer | on a computer | SIM: two computers, two radios | radio |
| Selective repeat, confirmation, unknown result, duplicates | ✔ | ✔ | SIM | radio |
| **HD LIVE between radio and computer over the cable**, compressed | ✔ | ✔ | SIM with a reference program, no codec there | radio, real cable, Gateway's side |
| Raw HD frames for a computer (HDRAW) | ✔ | ✔ | SIM | radio, real cable |
| **DATA ONLY (M17)**, the older APL transfer | from a computer | short texts, with receipts | SIM | radio |
| Screens in Hebrew and English | | | `run-m17l-fp3full`: 18 checked scenes, 6 Hebrew | radio |

![HD modes, English](img/full-menu-en.png)
![HD modes, Hebrew](img/full-menu-he.png)

## Using it

**M17 menu**: M17 mode, Messages, TX inhibit, **HD modes**, **DATA ONLY (M17)**. The Gateway's address, GPS sharing and receipts are where FP2.1 has them.

| Mode | PTT | Messages |
|---|---|---|
| Standard M17, after every start | Codec 2 3200 or 1600 | M17 |
| HD LIVE | IMBE 4400, or Codec 2 on request | M17 |
| HD DATA | Codec 2, or IMBE on request | M17, or HD DATA: choose it under *Deliver* when writing |

- Standard M17 is received in every mode.
- "Send my position" and "Send telemetry" go to the station chosen as Gateway and need a second press.
- **Delivered** means that the other radio confirmed the whole message. **Not confirmed** means that it may have arrived. The radio never sends it again by itself.
- An answer is a transmission too. For HD DATA it goes out only with *Send HD receipts* on; M17 has its own switch, *Send receipts*.

## Who may cause a transmission

| Cause | Rule |
|---|---|
| Operator's PTT, a message, a report | radio keys only. A computer's keys cannot choose a mode or send a report |
| **A standard M17 message with a receipt** | sent again by itself until the receipt comes, one to three transmissions in all as the operator sets, same number. Abort, disarm, a channel change, TX inhibit, a lost session and *Stop sending* end it. An unknown radio result is never repeated ([policy](../protocol/RELIABLE_MESSAGING.md)) |
| HD DATA repeats | only after the other station named the missing parts; at most 120 s |
| A question after silence | after 3 s, then 4.5 s and so on; a few, then "not confirmed" |
| An answer to an HD DATA message | *Send HD receipts* on (its own setting, off after every start); dropped if the channel stays busy for 2.5 s |
| A computer's HD LIVE call | the same, 30 s at most; the call ends when its frames stop |
| A computer's burst | the operator's **existing** remote permission, HD DATA mode, and all checks below |
| Start, reconnect, mode change, setting, restart | **never** |

**With nothing saved, this image starts with TX inhibit on** (first start, factory reset, unreadable or foreign settings). A saved choice, on or off, is kept. Only the radio's own keys switch it off ([K19](RISKS.md)).

Everything goes through M17's own engine and message slot. So these hold for HD as for M17: TX inhibit, receive-only channels, band limits, busy channel, time-out timer, battery and temperature.

TX inhibit switched on while the PTT is held ends that call, too (FW-07; FP2.1 blocks only the next one). A computer's transmission is stopped at once.

## Findings of the independent review

Reviews at `4c25fee`, `7459fe2` and `dadb58a`. The review's own tests are unchanged. Each repair has a test that fails with the code before it and passes after it.

| Finding | Repair | In |
|---|---|---|
| FW-01, FW-02, FW-03, UI-01 | a waiting packet is taken back; a new program has no permission; the port recovers | `f5e7ef3`, `67348b9` |
| HD-01, HD-02, HD-03 | the HD DATA library; what waited over 30 min is held until the operator releases it | `f87f9d1`, `ceab1bd` |
| **FW-04** | 12 s after a Gateway went silent the radio acknowledges by itself again; it was 30 s | `3806053` |
| **FW-06** | the Gateway screen keeps counting without a computer | `3806053` |
| **FW-07** | TX inhibit ends a call whose PTT is held | `3806053` |
| **FW-09** | everything a computer sends needs a status request with exactly the next number at most 0.8 s before. A program that starts after a crash sends nothing. What is left: [K14](RISKS.md) | `11aa03f`, `8363e99` |
| **FW-10** | a refused call or burst no longer makes the radio forget the one before it | `3806053` |
| **GW-13**, the radio's part | what waited through a reception waits 1.0 s more, so that a Gateway can take it back. The rest is the Gateway's (`d14b546` there) | `11aa03f` |
| **INT-01** | the radio leaves HD DATA answers to a computer only if that one said that it answers, may send and is there | `3806053` |
| **INT-03** | a packet counts as sent when it was on air, and its result says how it ended; status bit 0x40 announces that | `3806053`, `11aa03f` |
| **ST-01** | a write that failed is finished from its journal before the next one, in up to three attempts. A sector that stays unwritable does not block the others ([K16](RISKS.md)) | `3806053`, `0716e5f` |
| **ST-02** | each sector is compared with what was meant, before and after it is written, byte by byte. A changed buffer is refused, not stored. **Whether anything changes it needs the radio:** [step 1.5](TWO_RADIO_PLAN.md#step-15-is-the-modem-sram-left-alone) | `3806053` |
| **ST-03** | a factory reset also clears the kept preferences: Gateway, reports, role | `3806053` |
| **ST-06** | the readiness kit says so when an image is not of its commit | `3806053` |
| MD-01 | kept on the review's advice: without the fix whole packets are lost ([K1](RISKS.md)) | – |
| FW-05, INT-02 | the Gateway's | – |
| ST-04, ST-05 | the installation kit's | – |

FP2.1 was not changed ([K13](RISKS.md)).

## Test results

HOST and SIMULATION, on the development machine; nothing here ran on a radio. All suites on the code of the candidate `0ba6560` (run on `0716e5f`, which differs only in one test
of RadioFoundry, `cpsTest`; that test and all other firmware host tests were run again).

| Run | Result |
|---|---|
| Two simulated radios, this firmware on both sides, and the HD laboratory (`tests/fp3`) | 230 passed |
| Core library; with memory-error checks | 38 of 38; 37 of 37 |
| HD DATA; research codec and framing | 313 passed; 197 passed |
| Firmware host tests; menu scenes, English and Hebrew | all pass |
| Preview, audio laboratory, storage, device diagnostics, data/voice | 192, 242, 40, 83, 162 passed |
| Integration, SDK and tools; whole-system integration | 888 passed; 206 passed |
| Gateway of this branch: unit, integration, host, browser | 554, 292, 105, 50 passed |
| Station Map, Home Station, end-to-end scenarios | 175, 145, 50 passed |
| SDR; SDR package; SDR to the real Gateway code | 165, 425, 71 passed |
| The independent review's own tests (`dadb58a`), run here with its Gateway tests on `af5a325` merged | everything passes, or passes although it marks an open finding, now repaired: GW-13, FW-09, INT-01, INT-03, ST-01, ST-02 and older ones. 1 measures the FW-03 defect itself and so fails now. ST-03 is shown by our own test. Its transmit tests need a status request before each packet (contract revision 4) and were run with one |
| Random keys, RC1 image | 5,000 actions, 0 failed |
| Random keys, this image, seeds 2027 to 2030 | 2 seeds pass; **2028 and 2029 are counted as failed**: an M17 message waiting for its receipt repeats by itself ([K12](RISKS.md)). FP2.1 does the same |

## Not complete

| What | Why | Proposal |
|---|---|---|
| Nothing is verified on hardware | not authorised yet | [plan](TWO_RADIO_PLAN.md) |
| Files and recorded voice on the handheld alone | no storage or memory for them | stays with the computer |
| HD text over 80 bytes from the keypad | the messenger's limit | send as M17, which splits it |
| The handheld does not send DATA ONLY | never existed in firmware; HD DATA does this better | none |
| The handheld reads DATA ONLY packets, not its stream form | streams were always for a computer | none |
| HD LIVE over the cable: the codec on the computer | the Gateway session's part | [contract](HD_VOICE_SERIAL.md), `hddata/m17link_hd/liveif.py` |
| The operator's PTT does not interrupt a computer's transmission at once | data line and PTT line are one wire on the DM-32 | [R18](RISKS.md); TX inhibit works at once |
| Automatic reports use standard M17 | an automatic HD DATA report would start answers | owner decides |
| Telemetry is shown from the chosen station only | as in FP2.1. The sender still sees "delivered" | documented |
| HD has no encryption and no proof of the sender | as M17 text | do not act on a received object |
| IMBE in anything given away | licence review open | owner |

## Time and stacks

Every task fits. Free bytes, worst case, static analysis: ui 636, radio 712, audio 1,620, host 1,252, dmrrf 436; the floors are in `firmware/stack_floors.json`.

**No DM-32 time exists.** These are estimates from instruction counts ([method](RESOURCES.md#time), [numbers](data/cost_proxy.json)).

| What HD adds when sending | Has | Estimated need, normal | Longest |
|---|---:|---:|---:|
| IMBE encoder, audio task | 20 ms | 3.6–4.6 ms | 4.5–5.6 ms |
| A voice frame's channel code | 40 ms | 0.5–0.6 ms | 0.5–0.6 ms |
| A data frame's channel code, before keying | – | 0.2 ms | 0.2 ms |

Receiving is the more expensive direction, and unchanged: up to 19–25 ms in one step just after a call ([K8](RISKS.md)). The radio does not send and receive at once, so the two do not add up.

The radio measures the encoder itself: **HD status** shows its longest step and the number of late ones (10 ms or more). A frame that is late is sent as silence and never delays the end of a call.

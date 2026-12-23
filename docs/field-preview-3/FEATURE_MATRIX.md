<!-- SPDX-License-Identifier: MIT -->
# FP3 RC1 feature matrix (`integration/field-preview-3`)

The authoritative list for the integration candidate. Older matrices ([FP2.1](../field-preview-2.1/FEATURE_MATRIX.md), [gateway](../fp3-gateway/FEATURE_MATRIX.md), [firmware](../fp3/FULL.md#features)) are sources, not the list.

**Draft: the regression of this branch is still running, so column S rests on the runs of the source branches until it ends.**

**Nothing in this candidate has run on a radio.** No image of it was flashed or keyed. Where an earlier image had operator reports from hardware (FP2 voice and SMS; the RSP1B gateway), the column still says no: it is not this code on this radio.

## Columns

| | Meaning |
|---|---|
| **I** | implemented |
| **C** | compiled into `m17link-fp3-full` (radio rows) or into the shipped package (computer rows) |
| **E** | on by default. `ask` = off until the operator turns it on or confirms |
| **U** | a person can reach it: menu, key, page or command |
| **S** | verified in simulation or host tests |
| **H** | verified on hardware |

✔ yes, – no, n/a not applicable. **Blocked / planned** says what stands in the way; nothing here is planned as new work in FP3 RC1.

## Radio (`m17link-fp3-full`)

| Feature | I | C | E | U | S | H | Blocked / notes |
|---|---|---|---|---|---|---|---|
| Standard M17 voice, Codec 2 3200, RX and TX | ✔ | ✔ | ✔ | PTT, M17 menu | ✔ | – | – |
| M17 voice and data, Codec 2 1600, RX and TX | ✔ | ✔ | ask | M17 menu | ✔ | – | decode time on the radio unmeasured |
| M17 text, Hebrew and English, contacts, quick replies | ✔ | ✔ | ✔ | Messages | ✔ | – | – |
| Reliable text: receipts, up to 3 transmissions, no duplicates | ✔ | ✔ | ask | Messages; *Send receipts* | ✔ | – | one to three transmissions, chosen by the operator |
| DATA ONLY (older transfers) | ✔ | ✔ | ✔ receive | M17 menu → DATA ONLY | ✔ | – | the radio reads packet-form short texts and confirms; it never sends one. Stream form is for a computer |
| HD LIVE IMBE 4400, receive | ✔ | ✔ | ask | HD modes | ✔ | – | IMBE licence; decode time on the radio |
| HD LIVE IMBE 4400, transmit (PTT) | ✔ | ✔ | ask | HD modes, PTT | ✔ | – | IMBE licence; emission decision; encode time |
| HD DATA receive: text, D1, DT1, confirmations | ✔ | ✔ | ask | HD modes | ✔ | – | – |
| HD DATA transmit: text to 80 B, position, telemetry | ✔ | ✔ | ask | Messages (*Deliver*), HD modes | ✔ | – | emission decision; *Send HD receipts* is off |
| HD DATA files and recorded voice | – | – | n/a | – | n/a | – | by design with a computer: no storage or memory on the radio |
| HD LIVE over USB, radio → computer | ✔ | ✔ | ask | computer (`V_RX_ENABLE`) | ✔ | – | real cable; the codec runs on the computer |
| HD LIVE over USB, computer → radio | ✔ | ✔ | ask | computer, after *Host TX?* on the radio | ✔ | – | real cable; data line is also the PTT line |
| HD DATA over USB (HDRAW, both ways) | ✔ | ✔ | ask | computer, after *Host TX?* | ✔ | – | real cable |
| Position sharing: location v1, D1 reports | ✔ | ✔ | ask | GPS menu, confirmation after every start | ✔ | – | not encrypted |
| Device telemetry DT1, also without a GPS fix | ✔ | ✔ | ask | *Send telemetry*; automatic reports | ✔ | – | the report says *no fix* (`test_m17l_rc23.c`). Automatic reports use standard M17 |
| Status back from the Gateway (GWS1, D1, DT1), receive | ✔ | ✔ | ✔ | Gateway screen | ✔ | – | the sender is not authenticated |
| Channel and zone editing and deletion, guarded | ✔ | ✔ | ✔ | zone editor | ✔ | – | flash writes: see ST-02 |
| Persistent preferences and device role | ✔ | ✔ | ✔ | menus; factory reset clears | ✔ | – | development settings key; ST-02 |
| Hebrew screens and keypad | ✔ | ✔ | ✔ | everywhere | ✔ | – | – |
| Voice messages stored and played on the radio | – | – | n/a | – | n/a | – | dropped by product decision before FP2.1 |
| Permission: PTT, *Host TX?*, TX inhibit, receive-only channel, time-out | ✔ | ✔ | ✔ | keys and menu | ✔ | – | the only stop that needs no cable is the radio's TX inhibit |
| Stops: Abort, disarm, session loss, channel change | ✔ | ✔ | ✔ | menu; computer | ✔ | – | a PTT press during a computer's HD call ends it after about 0.7 s |
| Audio Test, device information, link quality | ✔ | ✔ | ✔ | menus | ✔ | – | – |
| Band scope | ✔ | – | n/a | – | ✔ | – | not compiled (`M17LINK_SCOPE=n`, as FP2.1) |
| DMR, analog FM, broadcast FM, airband (RadioFoundry) | ✔ | ✔ | ✔ | radio menus | – | – | unchanged upstream functions; not retested here |

Older profiles (32) and `m17link-fp3-base` stay byte-identical to their previous builds. `m17link-fp3-hd-lab` is receive-only with the transmitter locked in the image. It does not have the ST-01/ST-02 storage repairs ([K17](../fp3/RISKS.md)).

## Gateway, Raspberry Pi

One backend for radio at a time; a DM32 and an RSP1B can run together ([details](../fp3-gateway/FEATURE_MATRIX.md)). Column C means "in the release package".

| Feature | I | C | E | U | S | H | Blocked / notes |
|---|---|---|---|---|---|---|---|
| DM32 backend: text, position, telemetry | ✔ | ✔ | TX off | web pages | ✔ | – | supervised test |
| DM32 M17 voice, both ways | ✔ | ✔ | ask | Voice | ✔ | – | needs libcodec2, ffmpeg |
| RSP1B backend: receive M17 | ✔ | ✔ | ✔ | pages | ✔ | earlier release only | this candidate on the Pi: untested |
| RSP1B receive HD LIVE and HD DATA | ✔ | ✔ | ask | Voice, HD DATA | ✔ | – | SYNTHETIC IQ only; IMBE library not distributed |
| HD LIVE through the DM32 (receive, record, push-to-talk, recorded voice) | ✔ | ✔ | ask | Voice | ✔ | – | firmware on a radio; IMBE library |
| HD DATA through the DM32 | ✔ | ✔ | `real_transmit` off | HD DATA | ✔ | – | firmware on a radio |
| DATA ONLY | ✔ | ✔ | – | simulator only | ✔ | – | no radio interface for sending |
| Status back to the handheld | ✔ | ✔ | off | Diagnostics | ✔ | – | it transmits by itself once on |
| Telegram bridge | ✔ | ✔ | mock | Telegram page | ✔ | – | tested with a mock only; `live` starts forwarding configured routes |
| Voice recording and playback, listen live in the browser | ✔ | ✔ | recording off | Voice | ✔ | – | recording others: local law |
| Dashboard, map, messages, search and export; Hebrew and English | ✔ | ✔ | ✔ | browser | ✔ | – | – |
| One transmit gate and queue; restart holds everything | ✔ | ✔ | ✔ | Radio | ✔ | – | – |
| Disarm, inhibit, Cancel, shutdown reach the radio (GW-13) | ✔ | ✔ | ✔ | Radio | ✔ | – | firmware before contract revision 4 cannot take a packet back |
| Install, switch, roll back | ✔ | ✔ | n/a | `m17gw` | ✔ | – | first run on the Pi |

## Other computer software

| Feature | I | C | E | U | S | H | Blocked / notes |
|---|---|---|---|---|---|---|---|
| Station Map (live, replay, simulation) | ✔ | ✔ | ✔ | browser | ✔ | – | unchanged in FP3 |
| Home Station dashboard | ✔ | ✔ | ✔ | browser | ✔ | – | unchanged in FP3 |
| SDR receiver with Telegram notice (`sdr/`) | ✔ | ✔ | Telegram off | command line | ✔ | earlier release only | – |
| Studio: messenger, files, voice messages, channels (CPS files), DATA ONLY | ✔ | ✔ | ✔ | tabs | ✔ | – | CPS writing to a radio is refused on purpose |
| Studio: HD DATA | ✔ | ✔ | ✔ | HD DATA tab | ✔ | – | **simulated partner or receive only; no serial port** |
| Studio: HD LIVE | – | – | n/a | – | n/a | – | never built; the Gateway does it |
| SDK and core C library, KISS, contract revision 4, HDRAW v1 | ✔ | ✔ | ✔ | import | ✔ | – | – |
| Installation kit (FP3) | ✔ | n/a | **PENDING** | scripts | ✔ | – | refuses until a candidate is pinned and approved |

## Extension points

GET_INFO capability bits (17 raw frames to send, 18 and 19 HD LIVE over USB), HDRAW version 1 with operations 10–15 and A0–A5, the versioned host contract, KISS port 3, the Gateway's `/api/v1/protocols`.
Room for more firmware is **1,804 B of flash and 2,457 B of RAM** below the 85 % limit.

## Developed earlier and not in this candidate

| Work | Where | State |
|---|---|---|
| Studio: the DATA ONLY history table could lag one step behind the state label | `fix/studio-history-consistency` (`949f76e`) | a display fix that was never merged. **Not added**: this phase merges the three final branches only |
| Persistent settings prototype | `feature/settings-prototype` | host-only research; the radio's preferences use another store |
| Coherent SDR receiver | `feature/sdr-coherent-research` | research, synthetic data |
| Combined-profile build recipe | `integration/rc2-candidate` | its code is here; only the one-off recipe and its script are not |
| Voice messages on the radio, 160-byte texts, combined inbox, band scope | earlier profiles | dropped or off by product or resource decisions ([FP2.1](../field-preview-2.1/FEATURE_MATRIX.md)) |

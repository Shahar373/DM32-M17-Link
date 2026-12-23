# M17Link FP3: independent release readiness review

2026-12-23. Every result here is **HOST, SIMULATION, SYNTHETIC or BUILD**. No radio, SDR, Raspberry Pi or real Telegram was used; nothing was flashed, transmitted, deployed or merged.
**HARDWARE: not verified, anywhere.** Production files are unchanged.

## 1. Verdicts

| Question | Verdict | Conditions |
|---|---|---|
| **Installation**, FP2.1 (commit 144fffb, the lab kit's image) | **GO, with conditions** | Two verified backups of *that* radio (codeplug, calibration, whole flash) made before the first write; one radio first; the default tool folders ([ST-05](reports/storage.md)). |
| **Installation**, FP3 laboratory image (36e44c3) | **NO-GO for now** | CI is red (CI-01 to CI-03), and the project's own hardware plan has not been approved. Nothing found that endangers a radio. |
| **Installation**, bidirectional FP3 (`m17link-fp3-full`) | **NO-GO** | It does not exist: the branch holds only a contract. |
| **RX evaluation**, standard M17 with FP2.1 | **GO, with conditions** | TX inhibit on; Telegram off or without administrators (GW-01). The 144fffb image lacks modem fix 1703 and loses about 0.5 % of strong packets in simulation. |
| **RX evaluation**, HD with the laboratory image | **CONDITIONAL** | After the installation conditions. First steps A2 (transmitter really silent), A4 (real timing), A6 (modem SRAM) of the hardware plan. There is no HD signal source yet. |
| **Standard M17 TX**, from the radio's own keys | **GO into a dummy load, with conditions** | Lowest power, time-out timer set, one operator per radio. On air only after that passed. |
| **Standard M17 TX**, from the Gateway or any computer | **NO-GO until FW-01 and GW-01 are repaired** | Both are still open on the newest branches. May be tried earlier into a dummy load, with an operator at the radio who uses TX inhibit as the stop, and Telegram off. |
| **Experimental HD TX** (IMBE HD LIVE, HD DATA) | **NO-GO** | No transmitting firmware exists. Before a first burst: HD-04, HD-02, CT-01, CT-02 and FW-01 closed, the entry checks in section 5 passed, and the owner's written decision on the IMBE patents and on this emission. |

**P0: none found.** This is not proof of safety: section 6 lists what no computer can show.

"Full duplex" can only mean both directions in turn. The DM32 has one RF chain, so it cannot receive while it transmits.

## 2. What was reviewed

| Name | Branch | Commit |
|---|---|---|
| base | `integration/field-preview-2.1` | `7261563899cfa083bc20056a97940a7654f9b032` |
| live | `feature/hd-live-prototype` | `b62baa5699d6003f27263c50cef01532ed0603cf` |
| data | `feature/hd-data-prototype` | `781f17c9566fba54f19bcb6839e6f3f30a56cec3` |
| modem | `fix/soft-modem-sync-saturation` | `f3e449e1b61ad4827d8af1adf6b6f2c5a2f400d6` |
| res | `claude/focused-gauss-t9loxu` | `1333b33339035543697c667c50278149bd23b748` |
| **hdlab** | `integration/fp3-hd-lab` | `36e44c3a6802c56bc1f2f5c2bd398425e9a44150` |
| **fulldx** | `integration/fp3-full-duplex-features` | `bcc06bb238beb46d7c878b916d3a03c7333eb424` |
| **gw** | `integration/fp3-gateway` | `240d6af6ff1a2b68dd63fd3e9aa2a800d3e95f0d` |

RadioFoundry is pinned at `56417e3e` in all of them. hdlab contains the five inputs; fulldx is hdlab plus two documents. **gw appeared during
the review and was still growing.** At the commit above, all gateway tests of this review were run on it and its transmit paths were read (HD DATA through the DM32, push-to-talk from the browser). Its reception with two
receivers was not reviewed. `release/fp3-rc1-preparation` also appeared, was not in the request and **was not reviewed**.

**Coverage of the new, bidirectional target**

| Function | Transmit | Receive | Judged on |
|---|---|---|---|
| Standard M17 voice, packets, host streams | real firmware code, simulated board | same | base, hdlab |
| Messaging, receipts, GPS, telemetry | real firmware code, three simulated radios | same | base |
| APL | SDK (Python) and the handheld's C code against each other | same | hdlab. The C part is off in every profile |
| HD DATA | computer side and gateway, with simulated radios only | firmware code and computer side | data, hdlab, gw |
| IMBE HD LIVE | encoder and framing in memory only | firmware code | live, hdlab |
| Gateway | fake radio and the project's DM32 simulator, mock Telegram | same | base, gw |

## 3. Findings

Line numbers are at the first tree named; gateway paths without a folder are under `gateway/vgw/m17link_vgw/`. `core/…` is RadioFoundry at the pin with the branch's overlays (`firmware/_work/pr` after `setup.sh --firmware`).
Each finding has a test that fails today for exactly this reason, unless "reading" is noted. To see it fail: `python -m pytest … -k <test> --runxfail` (see [README](README.md)).

Sessions: **FW** = bidirectional firmware (`integration/fp3-full-duplex-features`); **LAB** = `integration/fp3-hd-lab`; **HDD** = HD DATA computer side; **GW** = `integration/fp3-gateway`; **KIT** = release and kit.

### P1: must be fixed before an integrated evaluation

| Id | Defect | Where | Session |
|---|---|---|---|
| **FW-01** | A packet from a computer that waits for a free channel is still transmitted, up to 5 s later, after Abort, Disarm, a role change, or when the computer is gone. Abort even answers OK | `firmware/host_interface/m17_tnc.c:187-197, 434-437`; `m17link_port.h:69` (no operation to take a packet back); `core/radio/radio_sm.c:118` and `m17_msg_guard` | FW |
| **GW-01** | Telegram commands that waited while the gateway was offline are carried out as new. An `/arm` from hours ago arms the transmitter; old texts go on air | `gateway/vgw/m17link_vgw/telegram/service.py:112-130, 218, 259, 356, 367` (`message.date` is never read) | GW |
| **HD-04** | PTT during an HD voice call silences the radio. The transmission takes the audio path, but HD's player goes on believing it has it. No HD call is heard afterwards; by reading, standard M17 voice is not played either, until the channel is retuned | `core/m17/m17Voice.c` `m17VoiceTxStart`; `firmware/rf_tree/core/m17hd/m17hd_voice.c:200-207`; `core/radio/radio_m17.c:1473` (overlay 1900) | FW |
| **HD-02** | An HD DATA object goes out long after it was asked for, as soon as somebody arms the transmitter. The package has no age limit. gw adds one (`queue_ttl_s`), but it does not hold for the **first** object in the queue. Simulated radios only today | `hddata/m17link_hd/station.py:219-262`; `gateway/vgw/m17link_vgw/radio/dm32/hdtrx.py`, `RadioStation.expire` (skips the active job) | GW, HDD |
| **CT-02** | The contract's radio takes 64 frames a burst; the computer builds up to 90 and never reads the limit. In gw one long text **ends the HD DATA thread**: nothing is sent or received until the gateway restarts | `docs/fp3/HOST_CONTRACT.md`; `hddata/m17link_hd/arq.py:29, 107`; `station.py:266`; `rawif.py:151` | FW with HDD |

**Evidence and repair**

- **FW-01.** `tests/tx::test_a_waiting_packet_does_key_late`: on the real radio core a packet waits behind a carrier and keys at 4.68 s. `tests/fw_host::test_a_waiting_packet_is_taken_back`: Abort, Disarm, the
  screen and a role change each leave it queued. *Repair:* a cancel operation down to the radio core, used by all four and by the host session's end; the permission asked again at the moment of keying. The
  contract promises this for HD bursts only: standard packets need it too. *Until then:* TX inhibit on the radio does stop it (tested).
- **GW-01.** Scenario `stale_telegram`, updates six hours old: `armed_before_start: false, armed: true, transmitted: ["go to point A now"]`. *Repair:* refuse `/arm`, `/uninhibit` and `/autonomy` older than 60 s; count a
  text's lifetime from `message.date`; always obey an old `/disarm`.
- **HD-04.** `tests/tx::test_ptt_during_an_hd_call_leaves_the_speaker_working`, the real radio core with HD reception and a transmitter: 17 of 100 speech frames played, then **0 of 100 of the next call**; without PTT 100 and 100.
  The laboratory image is not affected, because it refuses PTT first. *Repair:* `m17VoiceTxStart` must make HD give the audio and the codec memory back, as it does with the Audio Test.
- **HD-02.** `tests/gateway::test_an_object_that_waited_past_its_limit_is_not_sent`: two positions wait unarmed past the limit; the second is cancelled, the first is transmitted when TX is armed.
  Without gw: `tests/hddata::test_a_position_that_waited_six_hours…`. *Repair:* apply the limit to every job that has not been on air yet, the active one too, and make it minutes for positions.
- **CT-02.** `tests/gateway::test_a_radio_with_a_smaller_burst_limit_does_not_stop_hd_data`: `thread_alive: false`, and a short text afterwards stays queued. *Repair:* bursts no longer than HELLO allows, and an error in one
  job must not end the thread.
- **CT-01** (P2, but to be settled before transmit code is written). `tests/hddata/test_contract.py`: two program runs, two different bursts, one transmission, second answer `done`. *Repair:* the radio compares the burst's CRC-32 as well as its id, or forgets the id at HELLO; and
  the computer starts from a random id.

### P2: significant functional defects

| Id | Defect | Where | Session |
|---|---|---|---|
| UI-01 | Ready-made Hebrew replies leave the radio unreadable: "בדרך" goes out as `×?×?×¨×?` (FP2.1) or `???×?` (HE_COMPACT). Typed Hebrew is right | `core/ui/ui_menus.c:511, 646, 1343` → `core/radio/radio_m17_msg_tx.c:69`; use `m17h_display_to_utf8` | FW |
| FW-02 | The transmit permission passes to whatever opens the port within 30 s. *Raised from P3:* the contract now promises "after a reconnect the radio is disarmed" | `firmware/host_interface/m17link_port.c:622`; `core/hostlink/hostlink.c:804-808` | FW |
| CT-01 | The contract's same-id rule can report "done" for a burst that never went out: the computer counts from 1 at each start and, in gw, after each cable loss. HD DATA still asks the other station, so no false "delivered"; an answer can be lost | `docs/fp3/HOST_CONTRACT.md` ("Same id again"); `hddata/m17link_hd/rawif.py:144, 153` | FW with HDD |
| HD-01 | Eight transfers of which only headers arrived fill every slot for 24 h; honest senders get "busy" | `hddata/m17link_hd/station.py:20`; `arq.py:300, 325` | HDD |
| HD-03 | Answers for another block reset the question counter, so a sender can go on asking without end. *Raised from P3:* that is transmission | `hddata/m17link_hd/arq.py:149` | HDD |
| APL-01 | After a restart, a sender whose new message numbers fall among the last 256 is told "delivered" for messages the receiver threw away. Up to 1 restart in 256 lands there. The handheld's C code compares a checksum, except when the first fragment is lost (reading) | `host/sdk/python/m17link/apl.py`, `_on_data` and T_QUERY (`key in self._seen`); `firmware/apps/m17l_aplmin.c` | GW (SDK) |
| GW-02 | The gateway accepts 800 bytes, a DM32 sends 80. Hebrew above about 40 letters fails after three tries | `gateway/vgw/m17link_vgw/config/__init__.py:227`; `core/messages.py:140`. Workaround: `max_text_bytes = 80` | GW |
| GW-03 | An automatic rollback can leave a gateway that cannot start while reporting "restored" | `gateway/deployment/raspberry-pi/upgrade.sh:21-22`; `rollback.sh:18-21` | GW |
| GW-04 | A fix "62 s old or older" is shown as VALID, 62 s | `rc23.py:178, 205`; `location/__init__.py:130, 224` | GW |
| GW-05 | After the clock steps back, an old position hides newer ones. A Raspberry Pi has no clock of its own | `location/__init__.py:93, 225` | GW |
| GW-06 | The field card stops after 5,000 stored positions | `fieldtelemetry.py:40-41` | GW |
| ST-02 | *Conditional.* The buffer behind each codeplug sector write is in the modem's SRAM. If the modem or codec changes a byte there, it is written and reported as good. No such writer was found; the measurement was made with codec 047, these radios have 049 | `core/storage/storage.c:33, 192-200` | FW, and hardware step A6 |
| CI-01 | CI is red on res and hdlab: `m17link_libc_unit`, 9,739 of 600,010 checks fail on Windows. The test assumes `long` and `size_t` have one size. Test only: on 32 bits our 600,000 checks per branch agree with glibc | `tests/unit/test_m17link_libc.c`, job `windows-msvc` | LAB |
| CI-02 | CI is red on hdlab: job `messenger-ui` runs `tests/fp3` without building `libm17link` | `.github/workflows/ci.yml:828-835` | LAB |
| CI-03 | CI is red on hdlab: `gateway-ci`, job `browser`: an HD voice transfer (`opus_8000`) was not delivered within 30 s. Cause not examined; perhaps only a slow machine | run 51316437073 | LAB |
| MD-01 | Fix 1703 costs a little far off frequency. At −1200 Hz wrong frames that look right rise from 2 to 26 of 15,000; at ±1000 Hz 2 → 6 of 30,000. It repairs all lost strong packets (6 → 0 of 1,200). **Keep it** | `core/air/air_softmodem.c`, overlay 1703 | LAB |

### P3: improvements

FW-03 a burst of requests mutes the control link; FW-04 nobody acknowledges for 30 s after a gateway dies; FW-05 a position not from GNSS is stored as a valid fix; FW-06 gateway screen stands still without a host
([details](reports/fw_host.md)). GW-07 to GW-10 ([details](reports/gateway.md)); GW-11 (reading): `[hddata] telegram = true` and `forward_files` are accepted in gw but nothing is connected to them yet; GW-08 matters most: a database that is only locked is set aside as corrupt, and the saved TX inhibit goes with it. ST-01, ST-03 to ST-06
([details](reports/storage.md)). FW-07 (reading, and seen in the random runs): TX inhibit set during a voice transmission does not end it; PTT or the time-out timer does. `tools/fp3/modem_sram_check.py` fails with a relative `--tree`.

## 4. The eighteen priorities

| # | Area | Result |
|---|---|---|
| 1 | Memory and stacks | **Sound (BUILD).** FP2.1 and all FP3 images pass the stack gate. **A transmitter and all HD functions fit together: 745,992 B flash (82.8 %), 174,560 B RAM (82.6 %), every task fits**, least 120 B (idle). Room for HD's own transmit code: about 20 KB of flash and 5 KB of RAM below the 85 % limit. |
| 2 | Modem SRAM | 11 buffers, 11,200 of 12,128 B, placed and aligned. Whether the modem writes there with codec 049: **hardware** (ST-02) |
| 3 | Audio concurrency | The shared block is sound by reading. PTT against HD voice is not: **HD-04** |
| 4 | Small printf | **Sound**: same as glibc on 32-bit Arm; every format in use is supported |
| 5 | Compact Hebrew | Drawing is right; ready-made replies are not: **UI-01** |
| 6 | IMBE deadlines | Estimate only: longest step in an HD call 19.4–24.6 ms of 20 ms, saved by a 64 ms ring. The encoder on top of that is not estimated in a live call. **Hardware** |
| 7 | HD framing beside M17 | **Sound**: no confusion of sync words; 1,882 random raw frames and 301 objects correct under ASan and UBSan |
| 8 | HD DATA storage | Bounded, never a damaged or false object in 400 random transfers. Blockable: HD-01 |
| 9 | Unwanted transmission, stale queues | FW-01, GW-01, HD-02, FW-02. The radio core itself: about 36,000 random operations per tree, **no transmission without a cause, none that outlived it** |
| 10 | USB loss | Dead streams end within 100 ms. Waiting packets do not: FW-01. A real cable: hardware |
| 11 | ACK and duplicates | Handheld and HD DATA: no false "delivered", no double. APL-01 and CT-01 are the exceptions |
| 12 | GPS, telemetry | Privacy on the radio is sound. Gateway shows some old positions as current: GW-04, GW-05 |
| 13 | Codeplug, calibration, bootloader | **Sound**: no write outside our areas, no code that writes program flash, kit refuses damaged images |
| 14 | Power loss | **Sound**: more than 20,000 cuts, always the whole old or the whole new settings |
| 15 | Gateway upgrade, rollback | GW-03 |
| 16 | Interfaces between branches | The overlay conflict and the soft-value mismatch are solved in hdlab. New: CT-01, CT-02. **gw repairs none of GW-01 to GW-10**: the same tests fail there |
| 17 | ±1000 Hz | Confirmed, small, MD-01 |
| 18 | CI and missing evidence | CI-01 to CI-03. hdlab's test report lists tests that were not run, and one unstable system scenario; the system suite passed here (50 of 50) |

**PTT, tested on the real radio core:** a tap during a packet adds no voice; PTT held through a packet starts voice when it ends, and stops 0.2 s after release; PTT refuses a waiting packet, which is not sent
later; each packet ends exactly once; with TX inhibit nothing keys; the receive-only build never keys.

**Push-to-talk from the gateway's page** (gw, simulated radio only, read, not run by us): administrators only and from the same site only; the gate is asked before the start and every second; it ends when the browser
stalls, sends too fast or disappears; no audio is kept for later. No backend for a real radio offers it.

**The laboratory's lock** is real in machine code: the board's `tx()` is two instructions that return "no", the power amplifier's and the modem's start functions are absent or never called. The image hash
published for commit 9c23021 was reproduced (`c05a104afdea5db258c1a8e8827461f2a3ff4f6fb4e12c16a4a4edfdcd3f0b8a`); at 36e44c3 the image is `cbb8829c332606ea290f08bdccf3bd77a650ff528ce2ae781c3638778de0e0de`.

## 5. Entry checks for the bidirectional firmware

When `integration/fp3-full-duplex-features` has code, this review can run on it (README). It should not reach a radio before these hold:

1. FW-01, HD-04, HD-02, CT-01, CT-02 and FW-02 are closed: their tests turn from expected failure to pass.
2. HD bursts go through the **same** gate as M17 packets, once, at the moment of keying: permission, inhibit, band, receive-only, busy channel, battery, temperature, time-out timer. No second path to the transmitter.
3. The contract says **when** a host session ends. Now it says a burst on air is stopped, without a time. Streams manage 100 ms; ask the same.
4. The contract says who answers while the computer's permission lapses. Between "the computer answers" and "the radio answers" there are up to 30 s in which nobody or both may.
5. The contract says what standard M17 receipts, position and telemetry reports do while HD LIVE or HD DATA is chosen.
6. Automatic answers in HD DATA are off until the owner allows them, are visible, and are limited per minute.
7. The random PTT test includes HD LIVE and HD DATA as the transmission, not only as the reception.
8. Build with the transmit code: flash and RAM under 85 %, stack gate unchanged, hash reproduced, CI green. `m17link-fp3-hd-lab` stays locked.
9. Real timings of the laboratory image (A4) are known before the encoder runs in a live call.

## 6. Not verified

- **Everything on hardware:** keying, spectrum, deviation, power; modem SRAM with codec 049; IMBE and Viterbi times; soft values of the real receiver; interrupted flash erases; a pulled cable. A serial adapter may move
  its control lines when the port opens: make the **first connection of every radio with a dummy load** and look at the transmit light.
- HD transmission and the contract's STATUS message: no code exists.
- The standard M17 voice loss after HD-04 was read, not run. The shared audio block and GW code marked "reading" likewise.
- gw's reception with two receivers and its late receipts (`core/diversity.py`); `release/fp3-rc1-preparation`; the image of 144fffb rebuilt from source (7261563 has the same firmware sources).
- The combined image in section 4 was built with the project's safety refusal lifted, only to be measured, and deleted. It has no HD transmitter.
- CI at the end of the review: fulldx `ci` and gw `ci` and `gateway-ci` were still running.

## 7. Order of work

1. **GW:** GW-01 (small), HD-02, then GW-02 to GW-05. **LAB:** CI-01 to CI-03. These need nobody else.
2. **FW:** FW-01 and FW-02 in standard M17 first, HD-04, UI-01. **FW with HDD:** contract revision 2 (CT-01, CT-02 and the points 3 to 5 above) *before* transmit code is written to revision 1.
3. **Radio, receive only:** FP2.1 on one radio, then hardware steps A1 to A6 with the laboratory image once its CI is green.
4. **Radio, dummy load:** standard M17 from the keys, then from the gateway after step 2.
5. HD transmission last.

## 8. Tests

The review's own tests are in `tests/`: 257 cases, 210 pass and 47 are the open findings. Those marked with a finding are expected to fail and turn the run red when the defect is gone. Existing suites repeated at the reviewed commits, all passed:
base C tests 33, preview and memory 212, gateway 817; hdlab `tests/fp3` 55, `tests/hddata` 298, HD research 194, system 50, preview, home and messenger 221.

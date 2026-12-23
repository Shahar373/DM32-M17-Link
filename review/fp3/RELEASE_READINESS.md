# M17Link FP3: independent release readiness review

2026-12-23. Every result here is **HOST, SIMULATION, SYNTHETIC or BUILD**. No radio, SDR, Raspberry Pi or real Telegram was used; nothing was flashed, transmitted, deployed or merged.
**HARDWARE: not verified, anywhere.** Production files are unchanged.

## 1. Verdicts

| Question | Verdict | Conditions |
|---|---|---|
| **Installation**, FP2.1 (commit 144fffb, the lab kit's image) | **GO, with conditions** | Two verified backups of *that* radio (codeplug, calibration, whole flash) made before the first write; one radio first; the default tool folders ([ST-05](reports/storage.md)). |
| **Installation**, FP3 laboratory image (36e44c3) | **NO-GO for now** | CI is red (CI-01 to CI-03), and the project's own hardware plan has not been approved. Nothing found that endangers a radio. |
| **Installation**, bidirectional FP3 (`m17link-fp3-full`, 722ce9c) | **NO-GO for now** | FW-01 is open and CI has not finished for this commit. The image passes every build check here and did well in simulation: see section 4. The nearest of all to a GO. |
| **RX evaluation**, standard M17 with FP2.1 | **GO, with conditions** | TX inhibit on; Telegram off or without administrators (GW-01). The 144fffb image lacks modem fix 1703 and loses about 0.5 % of strong packets in simulation. |
| **RX evaluation**, HD with the laboratory image | **CONDITIONAL** | After the installation conditions. First steps A2 (transmitter really silent), A4 (real timing), A6 (modem SRAM) of the hardware plan. There is no HD signal source yet. |
| **Standard M17 TX**, from the radio's own keys | **GO into a dummy load, with conditions** | Lowest power, time-out timer set, one operator per radio. On air only after that passed. |
| **Standard M17 TX**, from the Gateway or any computer | **NO-GO until FW-01 and GW-01 are repaired** | Both are still open on the newest branches. May be tried earlier into a dummy load, with an operator at the radio who uses TX inhibit as the stop, and Telegram off. |
| **Experimental HD TX** (IMBE HD LIVE, HD DATA) | **NO-GO today; near for a dummy load** | The transmit code exists on fulldx and broke none of the review's rules in simulation. Before a first burst: the entry checks in section 5 and the owner's written decision on the IMBE patents and on this emission. From a real computer it is locked in the host software as well. |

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
| **fulldx** | `integration/fp3-full-duplex-features` | `722ce9c698ca6b31e559b341fbce442d4f701e4d` |
| **gw** | `integration/fp3-gateway` | `1515bd46bcf10c821dec44da350087dc79cfd462` |

RadioFoundry is pinned at `56417e3e` in all of them. hdlab contains the five inputs; fulldx is hdlab plus the transmitting firmware.
**fulldx and gw arrived during the review and are still growing.** For gw: at the commit above, all gateway tests of this review were run and its transmit paths were read (HD DATA through the DM32, push-to-talk from the browser). Its reception with two
receivers was not reviewed; the browser pages and `m17gw` were read in part. `release/fp3-rc1-preparation` also appeared, was not in the request and **was not reviewed**.

**Coverage of the new, bidirectional target**

| Function | Transmit | Receive | Judged on |
|---|---|---|---|
| Standard M17 voice, packets, host streams | real firmware code, simulated board | same | base, hdlab, fulldx |
| Messaging, receipts, GPS, telemetry | real firmware code, three simulated radios | same | base |
| APL | SDK (Python) and the handheld's C code against each other | same | hdlab. The C part is off in every profile |
| HD DATA | firmware on whole simulated radios; computer and gateway with simulated radios | firmware code and computer side | fulldx, hdlab, data, gw |
| IMBE HD LIVE | firmware on whole simulated radios | firmware code | fulldx, hdlab, live |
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
| **HD-02** | An HD DATA object goes out long after it was asked for, as soon as somebody arms the transmitter. The package has no age limit. gw adds one (`queue_ttl_s`), but it does not hold for the **first** object in the queue. Simulated radios only today | `hddata/m17link_hd/station.py:219-262`; `gateway/vgw/m17link_vgw/radio/dm32/hdtrx.py`, `RadioStation.expire` (skips the active job) | GW, HDD |
| **CT-02** | The contract's radio takes 64 frames a burst; the computer builds up to 90 and never reads the limit. In gw one long text **ends the HD DATA thread**: nothing is sent or received until the gateway restarts | `docs/fp3/HOST_CONTRACT.md`; `hddata/m17link_hd/arq.py:29, 107`; `station.py:266`; `rawif.py:151` | FW with HDD |

**Evidence and repair**

- **FW-01.** On fulldx, whole radio and host link, `tests/tx::test_a_waiting_m17_packet_is_withdrawn`: after Disarm and after Abort the packet still goes out. The HD burst beside it is withdrawn in every case, so the pattern
  for the repair exists (`radio_m17_hd_tx_cancel`). `tests/tx::test_a_waiting_packet_does_key_late`: on the real radio core a packet waits behind a carrier and keys at 4.68 s. `tests/fw_host::test_a_waiting_packet_is_taken_back`: Abort, Disarm, the
  screen and a role change each leave it queued. *Repair:* a cancel operation down to the radio core, used by all four and by the host session's end. The contract
  promises this for HD bursts only: standard packets need it too. *Until then:* TX inhibit on the radio does stop it (tested).
- **GW-01.** Scenario `stale_telegram`, updates six hours old: `armed_before_start: false, armed: true, transmitted: ["go to point A now"]`. *Repair:* refuse `/arm`, `/uninhibit` and `/autonomy` older than 60 s; count a
  text's lifetime from `message.date`; always obey an old `/disarm`.
- **HD-02.** `tests/gateway::test_an_object_that_waited_past_its_limit_is_not_sent`: two positions wait unarmed past the limit; the second is cancelled, the first is transmitted when TX is armed.
  Without gw: `tests/hddata::test_a_position_that_waited_six_hours…`. *Repair:* apply the limit to every job that has not been on air yet, the active one too, and make it minutes for positions.
- **CT-02.** `tests/gateway::test_a_radio_with_a_smaller_burst_limit_does_not_stop_hd_data`: `thread_alive: false`, and a short text afterwards stays queued. *Repair:* bursts no longer than HELLO allows, and an error in one
  job must not end the thread.

### P2: significant functional defects

| Id | Defect | Where | Session |
|---|---|---|---|
| UI-01 | Ready-made Hebrew replies leave the radio unreadable: "בדרך" goes out as `×?×?×¨×?` (FP2.1) or `???×?` (HE_COMPACT). Typed Hebrew is right | `core/ui/ui_menus.c:511, 646, 1343` → `core/radio/radio_m17_msg_tx.c:69`; use `m17h_display_to_utf8` | FW |
| FW-02 | The transmit permission passes to whatever opens the port within 30 s. *Raised from P3:* the contract now promises "after a reconnect the radio is disarmed" | `firmware/host_interface/m17link_port.c:622`; `core/hostlink/hostlink.c:804-808` | FW |
| HD-01 | Eight transfers of which only headers arrived fill every slot for 24 h; honest senders get "busy" | `hddata/m17link_hd/station.py:20`; `arq.py:300, 325` | HDD |
| HD-03 | Answers for another block reset the question counter, so a sender can go on asking without end. *Raised from P3:* that is transmission | `hddata/m17link_hd/arq.py:149` | HDD |
| APL-01 | After a restart, a sender whose new message numbers fall among the last 256 is told "delivered" for messages the receiver threw away. Up to 1 restart in 256 lands there. The handheld's C code compares a checksum, except when the first fragment is lost (reading) | `host/sdk/python/m17link/apl.py`, `_on_data` and T_QUERY (`key in self._seen`); `firmware/apps/m17l_aplmin.c` | GW (SDK) |
| GW-02 | The gateway accepts 800 bytes, a DM32 sends 80. Hebrew above about 40 letters fails after three tries | `gateway/vgw/m17link_vgw/config/__init__.py:227`; `core/messages.py:140`. Workaround: `max_text_bytes = 80` | GW |
| GW-03 | An automatic rollback can leave a gateway that cannot start while reporting "restored" | `gateway/deployment/raspberry-pi/upgrade.sh:21-22`; `rollback.sh:18-21` | GW |
| GW-04 | A fix "62 s old or older" is shown as VALID, 62 s | `rc23.py:178, 205`; `location/__init__.py:130, 224` | GW |
| GW-05 | After the clock steps back, an old position hides newer ones. A Raspberry Pi has no clock of its own | `location/__init__.py:93, 225` | GW |
| GW-06 | The field card stops after 5,000 stored positions | `fieldtelemetry.py:40-41` | GW |
| GW-12 | `m17gw rollback --start --database` replaces the database **under a running gateway** when the release to go back to is the current one (the same release activated again after a rollback). The service is not stopped or restarted, keeps writing to the deleted file, and the tool reports success: what it receives until its next restart is lost | `gateway/deployment/oldsdr/m17gw:473`; `tests/gateway/test_m17gw_rollback.py`. Stop every unit whenever `--database` is given | GW |
| ST-02 | *Conditional.* The buffer behind each codeplug sector write is in the modem's SRAM. If the modem or codec changes a byte there, it is written and reported as good. No such writer was found; the measurement was made with codec 047, these radios have 049 | `core/storage/storage.c:33, 192-200` | FW, and hardware step A6 |
| CI-01 | CI is red on res and hdlab: `m17link_libc_unit`, 9,739 of 600,010 checks fail on Windows. The test assumes `long` and `size_t` have one size. Test only: on 32 bits our 600,000 checks per branch agree with glibc | `tests/unit/test_m17link_libc.c`, job `windows-msvc` | LAB |
| CI-02 | CI is red on hdlab and fulldx: job `messenger-ui` runs `tests/fp3` without building `libm17link` | `.github/workflows/ci.yml:828-835` | LAB |
| CI-03 | CI is red on hdlab and gw: `gateway-ci`, job `browser`: the HD voice transfer `opus_8000` is not delivered within 30 s, at the same place in both runs. Cause not examined | runs 51316437073, 51322913352 | GW |
| MD-01 | Fix 1703 costs a little far off frequency. At −1200 Hz wrong frames that look right rise from 2 to 26 of 15,000; at ±1000 Hz 2 → 6 of 30,000. It repairs all lost strong packets (6 → 0 of 1,200). **Keep it** | `core/air/air_softmodem.c`, overlay 1703 | LAB |

### Closed during the review

| Id | Was | Closed by |
|---|---|---|
| HD-04 | PTT during a received HD call silenced the radio until the next retune (hdlab with a transmitter; the locked image cannot meet it) | fulldx: `m17hd_voice_halt` in `m17_tx_prepare`. `tests/tx::test_hd_voice_both_ways_with_an_interruption` passes |
| FW-08 | The build check looked for a function that does not exist and refused every `m17link-fp3-full` (seen at fb86414) | fulldx 9f04b38; built and checked here |
| CI-01 (fulldx only) | The unit test assumed that a long and a size_t have one size, which is wrong on 64-bit Windows | fulldx 9f04b38 changes the test for a sound reason (reading); its Windows run was not finished |
| CT-02 (fulldx only) | The computer ignored the radio's limit of 64 frames | fulldx: `station.py` shortens its bursts. **Still open in gw**, which has the older package and loses its HD DATA thread to it |
| CT-01 | A restarted program could be told "done" for a burst that never left | fulldx: the radio compares id, length and CRC (`m17hd_raw.c`, `begin`). `HOST_CONTRACT.md` revision 2 says so too |

**Changed on fulldx, on purpose, and worth the owner's knowledge:** sending HD from a computer to a real radio was impossible by a constant. It is now an argument, `radio_tx=True` (`hddata/m17link_hd/rawif.py`, `station.py`), off by default.
No program in the repository passes it. The radio still asks for the operator's permission on its own keys. Whoever connects it later should treat that line as the authorization boundary.

### P3: improvements

FW-03 a burst of requests mutes the control link; FW-04 nobody acknowledges for 30 s after a gateway dies; FW-05 a position not from GNSS is stored as a valid fix; FW-06 gateway screen stands still without a host
([details](reports/fw_host.md)). GW-07 to GW-10 ([details](reports/gateway.md)); GW-11 is closed at 1515bd4 (files and Telegram are connected; the user's role and the chat's station list are checked before anything is downloaded or queued); GW-08 matters most: a database that is only locked is set aside as corrupt, and the saved TX inhibit goes with it. ST-01, ST-03 to ST-06
([details](reports/storage.md)). FW-07 (reading, and seen in the random runs): TX inhibit set during a voice transmission does not end it; PTT or the time-out timer does. `tools/fp3/modem_sram_check.py` fails with a relative `--tree`.

## 4. The eighteen priorities

| # | Area | Result |
|---|---|---|
| 1 | Memory and stacks | **Sound (BUILD).** FP2.1 and all FP3 images pass the stack gate. `m17link-fp3-full`: **758,156 B flash (84.1 %), 177,080 B RAM (83.7 %), every task fits**, least 120 B (idle), radio 712 B, UI 636 B, audio 1,620 B. Below the project's 85 % limit about 8 KB of flash and 2.7 KB of RAM are left: nothing large can be added |
| 2 | Modem SRAM | 11 buffers, 11,200 of 12,128 B, placed and aligned. Whether the modem writes there with codec 049: **hardware** (ST-02) |
| 3 | Audio concurrency | The shared block is sound by reading. PTT against HD voice: repaired in fulldx (HD-04) |
| 4 | Small printf | **Sound**: same as glibc on 32-bit Arm; every format in use is supported |
| 5 | Compact Hebrew | Drawing is right; ready-made replies are not: **UI-01** |
| 6 | IMBE deadlines | Estimate only: longest step in an HD call 19.4–24.6 ms of 20 ms, saved by a 64 ms ring. The new encoder has 20 ms for each block and counts what takes 10 ms or more; it does not run together with the decoder. **Hardware** |
| 7 | HD framing beside M17 | **Sound**: no confusion of sync words; 1,882 random raw frames and 301 objects correct under ASan and UBSan |
| 8 | HD DATA storage | Bounded, never a damaged or false object in 400 random transfers. Blockable: HD-01 |
| 9 | Unwanted transmission, stale queues | FW-01, GW-01, HD-02, FW-02. The radio core itself: about 36,000 random operations per tree, **no transmission without a cause, none that outlived it** |
| 10 | USB loss | Dead streams end within 100 ms. Waiting packets do not: FW-01. A real cable: hardware |
| 11 | ACK and duplicates | Handheld and HD DATA: no false "delivered", no double. APL-01 is the exception |
| 12 | GPS, telemetry | Privacy on the radio is sound. Gateway shows some old positions as current: GW-04, GW-05 |
| 13 | Codeplug, calibration, bootloader | **Sound**: no write outside our areas, no code that writes program flash, kit refuses damaged images |
| 14 | Power loss | **Sound**: more than 20,000 cuts, always the whole old or the whole new settings |
| 15 | Gateway upgrade, rollback | GW-03 |
| 16 | Interfaces between branches | The overlay conflict and the soft-value mismatch are solved in hdlab. New: CT-02. **gw repairs none of GW-01 to GW-10**: the same tests fail there |
| 17 | ±1000 Hz | Confirmed, small, MD-01 |
| 18 | CI and missing evidence | CI-01 to CI-03. hdlab's test report lists tests that were not run, and one unstable system scenario; the system suite passed here (50 of 50) |

**PTT, tested on the real radio core:** a tap during a packet adds no voice; PTT held through a packet starts voice when it ends, and stops 0.2 s after release; PTT refuses a waiting packet, which is not sent
later; each packet ends exactly once; with TX inhibit nothing keys; the receive-only build never keys.

**The transmitting image, whole radios in simulation** (fulldx, `tests/tx/test_full_radio.py`, on the project's own simulator):

- A computer's HD burst goes out once for each request. While it waits, Abort, Disarm, TX inhibit, PTT or a computer that has gone withdraw it, with the right final state.
- PTT ends a burst on air and the voice follows. Leaving HD DATA during a burst ends cleanly.
- HD LIVE works both ways, with an interruption by PTT, and standard M17 voice after it.
- HD DATA texts both ways with 30 % of the bursts lost: 11 of 12 "delivered", one honestly "unknown", none twice, none falsely delivered.
- The radio answers HD DATA by itself only when receipts are switched on (off by default), never under TX inhibit.
- Random keys, modes, permissions, inhibits and carriers: 12 runs, 3,000 operations, no rule broken, and voice, text and bursts worked afterwards. TX inhibit is lifted only after a press of the radio's own keys.
- With the FP3 code beside it the locked laboratory image of fulldx is still without a keying function.

**Push-to-talk from the gateway's page** (gw, simulated radio only, read, not run by us): administrators only and from the same site only; the gate is asked before the start and every second; it ends when the browser
stalls, sends too fast or disappears; no audio is kept for later. No backend for a real radio offers it.

**The laboratory's lock** is real in machine code: the board's `tx()` is two instructions that return "no", the power amplifier's and the modem's start functions are absent or never called. The image hash
published for commit 9c23021 was reproduced (`c05a104afdea5db258c1a8e8827461f2a3ff4f6fb4e12c16a4a4edfdcd3f0b8a`); at 36e44c3 the image is `cbb8829c332606ea290f08bdccf3bd77a650ff528ce2ae781c3638778de0e0de`.

## 5. Entry checks for the bidirectional firmware

State at 722ce9c. It should not reach a radio before all of them hold:

| # | Check | State |
|---|---|---|
| 1 | FW-01 and FW-02 closed: their tests turn from expected failure to pass | **open** |
| 2 | HD goes through the same gate as M17: permission, inhibit, receive-only, busy channel, time-out. No second path to the transmitter | met (reading and simulation) |
| 3 | PTT, abort, disarm, disconnect and mode changes leave the radio working, with HD as the transmission too | met (simulation) |
| 4 | Automatic answers in HD DATA off until the operator allows them | met. A limit for each minute is missing |
| 5 | Flash and RAM under 85 %, stack gate unchanged, laboratory image still locked | met (BUILD) |
| 6 | CI green | **open** |
| 7 | `HOST_CONTRACT.md` revision 2 | same-id rule, random first id, inhibit and channel change: met. What happens to a waiting *standard* packet on Disarm: **open**, with FW-01 |
| 8 | HD-02 closed, and CT-02 closed in the gateway's copy too, before a gateway or computer sends HD DATA to a real radio | **open** |
| 9 | Encoder, decoder and Viterbi times measured on a radio, receive only and then into a dummy load | **open, hardware** |

## 6. Not verified

- **Everything on hardware:** keying, spectrum, deviation, power; modem SRAM with codec 049; IMBE and Viterbi times; soft values of the real receiver; interrupted flash erases; a pulled cable. A serial adapter may move
  its control lines when the port opens: make the **first connection of every radio with a dummy load** and look at the transmit light.
- Findings and statements marked "reading" were not run. fulldx's menus and its DATA ONLY part, new on this branch, were not reviewed. Its image was built once here; the hash (`ab30d002…`) has not been compared with another machine.
- gw's reception with two receivers and its late receipts (`core/diversity.py`); `release/fp3-rc1-preparation`; the image of 144fffb rebuilt from source (7261563 has the same firmware sources).
- CI at the end of the review: `ci` for 722ce9c (cancelled by a newer push) and `ci` and `gateway-ci` for 1515bd4 had not finished.

## 7. Order of work

1. **FW:** FW-01 and FW-02 (standard M17), UI-01.
2. **GW:** GW-01 (small), HD-02, then GW-12, GW-02 to GW-05. **GW:** CT-02 by taking fulldx's `hddata`. **LAB:** CI-01, CI-02. **GW:** CI-03. None of these waits for another.
3. **Radio, receive only:** FP2.1 on one radio, then hardware steps A1 to A6 with the laboratory image once its CI is green.
4. **Radio, dummy load:** standard M17 from the keys, then from the gateway after steps 1 and 2.
5. HD transmission into a dummy load, after section 5, and on air last.

## 8. Tests

The review's own tests are in `tests/`: 303 cases, 241 pass and 62 are open findings (several tests repeat one finding on several branches). Those marked with a finding are expected to fail and turn the run red when the defect is gone. Existing suites repeated at the reviewed commits, all passed:
base C tests 33, preview and memory 212, gateway 817; hdlab `tests/fp3` 55, `tests/hddata` 298, HD research 194, system 50, preview, home and messenger 221.
The gateway branch's own suite passed at 240d6af (861, 12 skipped); fulldx `tests/hddata` at fb86414 (302, 2 skipped). The whole-radio tests of fulldx use the project's simulator (`tests/fp3`): a fault in that simulator would be shared.

At 722ce9c the project's own two-radio suite was repeated: 69 passed, 1 skipped. It tests abort, disarm, PTT and inhibit for HD bursts, not for a standard M17 packet that waits, so it does not see FW-01.
`setup.sh --build` was run from nothing and reproduced the FP2.1, fp3-base and hdlab images bit for bit.

## 9. Hand-off

- Branch: `review/fp3-release-readiness`, from `integration/field-preview-2.1` @ 7261563. No PR. Only `review/fp3/` was added; no production, test or CI file of the project was changed.
- Done: HOST, SIMULATION, SYNTHETIC and BUILD, as above. HARDWARE: nothing.
- Not done: section 6. fulldx and gw go on moving; to repeat the review change their line in `REVISIONS` and follow `README.md`.
- Contracts changed: none. Hot files touched: none.
- Requests: the column "Session" of the findings, and section 7.

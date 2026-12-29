<!-- SPDX-License-Identifier: MIT -->
# Review of candidate 4

Session 8, 2026-12-28 and 29. **Final decision on [`83e6afc93886c21ca086c97ae0d1b973089e3027`](#the-second-freeze-83e6afc93886c21ca086c97ae0d1b973089e3027).** First reviewed: **`116966c2502db0ef5e29912b642e62514fdc4609`**, all changes since candidate 3, `bc210b37b2465fcbeb29774a0993a89e472ce5f1`, which [part 2](CANDIDATE_3_REVIEW_2.md) covers.
Labels: HOST, SIMULATION, SYNTHETIC, BUILD, SOURCE. **HARDWARE: none.** No radio, port, Pi, Telegram or transmission was used, and no product code was changed. Evidence: `evidence/candidate4/`.

Also reviewed, after my first message to Session 7: **`3f6d8c5f629c254423667e9c4e14ab1621e66d0c`**, the correction of S8-77, and **`8c9f3b19876c923b6bb53b94187bd99f8d1db5ca`**, the correction of S8-80. The second freeze holds both.

## Result

**`83e6afc93886c21ca086c97ae0d1b973089e3027` is accepted as the host candidate for controlled hardware acceptance.** That is a statement about source, builds and simulations. It permits no step on a radio: the first install stays **NO-GO** until what is listed under [Before the first install](#before-the-first-install) is done.

**The first freeze, `116966c2`, was rejected** for one new P2, [S8-77](#s8-77). The correction in `3f6d8c5f` closes it.

In `116966c2` the gateway could take the "sent" of one voice stream for the next one, which never went on the air. Session 7 confirmed it and rejected the freeze; Session 4 corrected it, for voice and for text packets. **The firmware source did not change after `116966c2`.**

- **S8-74 is closed in the radio.** In 36,000 random streams with random cuts, 18,000 with each image, the radio never said "sent" for a stream of its own number that the other radio did not hear whole.
- **S8-75 is closed. Of S8-76, points 1, 3, 4 and 5 are closed, point 2 in part.**
- **[S8-80](#s8-80), P2, older than FP3.1:** Studio's Conversations says "sent" of a text that was cut on the air, and of several texts sent at once only the first goes out. Closed at `8c9f3b19`.
- Also open and new: [S8-78](#s8-78) and [S8-79](#s8-79), both P3. Neither stops the candidate.
- No P0, no P1. The nine verdicts do not change.
- **The second freeze** is [below](#the-second-freeze-83e6afc93886c21ca086c97ae0d1b973089e3027): accepted, with all its runs read.

## The second freeze, `83e6afc93886c21ca086c97ae0d1b973089e3027`

**Accepted.** Source, ten workflows, the 30-minute run, the two-hour run and the images are checked.

| Checked | Result |
|---|---|
| What changed since `8c9f3b19`, outside `docs/` | three files: the joint test, its step in `ci.yml`, and one line in `tests/integration/test_data_only_studio.py` that lets the made-up radio number its packets. No product file |
| `firmware/`, `core/`, `host/kiss/` since `116966c2` | unchanged |
| The unstable test (S8-80) | corrected: 80 characters, cut at 0 and 0.1 s, and after the end as a control. 10 of 10 with each image here, and the three cut cases four more times each |
| `test_data_only_studio.py`, `test_shared_connection.py`, `test_messenger_packet_result.py` | 41 passed |
| Four images built here | the sizes of `116966c2`; other hashes, because the build carries the commit's time |

**Its runs, read job by job:**

| Run | Result |
|---|---|
| Ten workflows on exactly this commit | **green**, every job; `sdr-modem-extended` is skipped, as before |
| In them `gateway-ci` 52393888172, second attempt | the owner had `sdr-modem` run again: 1,503 passed, 15 skipped, none failed. In the first attempt it was cut off by its limit of 45 minutes, after a checkout of 22. The 15 skipped need a radio library, root or the firmware tree, which this job does not have |
| 30-minute run 52393921865 | **passed**, all 15 jobs, 82 of 82 checks. Its commit has the freeze as parent and adds `.fp31-validation.json` only |
| Images | CI's eight builds have the four hashes below |
| Two-hour run 52402911549 | **passed**, 48 of 48 checks; the three archives have the digests Session 7 named. Its commit has the freeze as parent and adds `.fp31-validation.json` only. It holds gateway, applications and SDR; firmware is in the 30-minute run. The SDR part is two hours of signal, worked off in 12 minutes. It was started before `sdr-modem` was repeated: no objection, the source is the same |

SHA-256 of my own build, the same as CI's:

| Profile | SHA-256 |
|---|---|
| `m17link-fp3-full` | `612b76f27b3d307e0c0e3950698e150b2ce665079c62b28f4b1eacdfa7ce11cf` |
| `m17link-fp3-base` | `6f9357a06268cdd244db37ecf6f6394e9643d5529e4fcbc246d0033e286d3d37` |
| `m17link-dedicated` | `210b4403eeaf18e6514046808ddf3e8acd092a4f3704e7c7093a8c6adfc9e0fe` |
| `m17link-engineering` | `94be9319e5532a4fb8fbaf59fac1957b36eb023aeea3e217d8b1ac54268041b2` |

**The two-hour run in figures** (SIMULATION, HOST, SYNTHETIC): no transmission outside a session or after a kill; at most 109 transmissions and 88.6 s on the air in any hour, 120 and 360 allowed; memory grows by at most 1.2 MB/h; 89 kills of the location store and every old point unchanged; 3,411 of 3,411 clean texts and 593 of 593 voice messages decoded, none false.

### The settings of FP3 at the first start

[HARDWARE_READINESS](HARDWARE_READINESS.md) named this as never tested. Now tested, **in simulation only**: four settings records written by FP3's own radio code, read by `fp3-full` and `dedicated` of this source, and back. Evidence: `evidence/candidate4/upgrade/`.

| | Result |
|---|---|
| Record of FP3 in FP3.1 | read; not rewritten at the start; the gateway station that was chosen stays |
| A minute after the start | nothing sent, with either image |
| "Handheld" in `dedicated` | becomes "automatic", role in force handheld |
| "Gateway" chosen by hand | stays chosen. In `dedicated` it takes effect only when the operator lifts the inhibit; a computer has no permission by that |
| Back to FP3 with the record FP3.1 wrote | read, every value kept |

It does not show the radio's real flash, nor the channels. What the display shows after the first install still has to be compared by eye.

## Before the first install

**Corrected on 2026-12-29 by [GATES_RADIO_A_REVIEW](GATES_RADIO_A_REVIEW.md): ST-02 as written cannot run ([S8-81](GATES_RADIO_A_REVIEW.md#s8-81)) and the install does not depend on it; step 5 writes nothing. Points 4 and 5 below are kept as they were and no longer hold. In point 6 the choice stays; `engineering` can read memory and run the HD self-test, but not ST-02 as written.**

In this order. Each step needs the owner's own yes, and the first that fails stops the rest.

1. **The way back in hand:** the installed image's own file, `b880de69…`, in two places. An `fp3-full` built from this source is another program.
2. **HW-G2:** the cable alone, then with a radio on a dummy load and TX inhibit on. Opening the port must not key it.
3. **Inspection and fresh backups:** both memories read twice and equal, channels through CPS.
4. **ST-02** on the radio that will be written. Session 7 proposes A, **and A is not approved for ST-02.** If the parts that need a transmitter are left out it ends PARTIAL; whether that is enough is the owner's decision.
5. **The way back rehearsed:** the installed image written over itself and read back.
6. **Which image, which radio, which PC**, decided and written down. I propose `engineering` first: same memory layout as `dedicated`, and it can test itself. **Do not install `fp3-full` or `dedicated` first without saying why.**

**What this acceptance does not cover:** anything measured on a radio. That is the flash writer, the stacks and the heap under real traffic, the times of the real tasks, the audio, the cable, and the installation on the real Pi.

## The candidate and its proofs

| Statement | Checked by me | |
|---|---|---|
| Ten workflows on exactly this source | every job and failed step, through GitHub's API | **green**; `sdr-modem-extended` is skipped, as before |
| The 30-minute run 52359847344 | its commit `af338af6` has the candidate as parent and adds `.fp31-validation.json` only; 11 of 13 artifacts read | **passed**, no failed check. For the second freeze see above |
| Image hashes | four profiles built here, six of CI's eight builds read | **equal** |
| Sizes | the same builds | **as stated**; `fp3-full` keeps 1,712 bytes |
| Only the end of the stream changed in the firmware | overlay 3500 read line by line, with the code around it | **true** |
| No LRD code, no D-1, no codeplug writer | names and added lines of the difference | **true**: LRD is documents, and five lines in the ownership list and its test |

## Session 7's questions

1. **Can a stream that did not go out whole be "sent", or one answer be given for the next?**
   - *In the radio:* no wrong owner found. "Sent" means "to its last frame", not "every frame": [S8-78](#s8-78).
   - *In the gateway:* **yes, S8-77**, until `3f6d8c5f`.
   - *The withdrawn doubt about the two tasks:* I read it again and agree. The radio task (priority 4) writes the answer, frees the stream and cancels it without a wait in between; the host link task (3) cannot run there. **Not shown by a test with two real tasks, by me neither.**
2. **Does it take anything from S8-62?** At the last frame, no: a key of 0.3 s or longer that goes down before the call has left the air ended the permission in all 14 runs. A key of 0.12 s that falls between two questions of the gateway is not noticed (1 of 2 with each image); the call is whole then. **After** a whole call a short key is not noticed either: up to 0.3 s with `fp3-full`, 0.8 s with `dedicated`, and the waiting texts go out. With `fp3-full` that is new only because every call used to end the permission; nothing is on the air when the key goes down. S8-77 takes a little, see there.
3. **After the radio's own limit or its operator's inhibit, `dedicated` keeps the permission. Right?** Yes, no finding. Nothing goes out while the inhibit is on, and only the operator lifts it. But it has to be said to the operator in the manual: **lifting the inhibit lets waiting texts go out**; who wants them stopped has to disarm or take the role away.
4. **Is a check weaker?** No. S4-23 only waits for its own transmissions. The test that a radio with the role is believed was changed because the rule changed, and its opposite was added. In CI the daily radio's run in the background keeps its exit code. The joint cases are much stronger than before. What they did not have was a stream that fails **after** a good one: that hid S8-77. `3f6d8c5f` adds it.

## New findings

### S8-77

**P2. The gateway books the result of the previous voice stream for one that the radio never took.** `gateway/vgw/m17link_vgw/radio/dm32/__init__.py`, `_send_segment`; S4. The missing test: S7.

- **Sequence:** a voice message goes out whole. For the next one, or for the next part of a long one, the frame that opens the stream (the LSF) is lost on the cable. One damaged byte is enough.
- **Expected:** no "sent"; delivery unknown, and the permission ends (S8-75).
- **Observed:** the radio has no open stream, ignores all its frames, and its status still shows the result of the stream before: "sent". The gateway believes it.
  - Second message: never on the air, `TRANSMITTED`. **18 of 18.**
  - Second or third part of a long message: a hole of a whole part, `TRANSMITTED`. **18 of 18**, as far as the wire was back before the part ended.
  - The permission stays and the waiting text goes out. The same with both images.
- **Why:** the status carries `stream_id`, which does not move when a stream is not taken. `docs/protocol/KISS_INTERFACE.md` tells a program to compare it, and the SDK's own `bearer.py` does. The gateway's voice path never did. Until candidate 3 this could do no harm, because the radio never said "sent"; **the correction of S8-74 opens it.**
- **How likely:** rare. One damaged frame of some 35 bytes at the start of a stream does it. The operator's key does it only if it goes down in the few milliseconds between the radio's answer and the end of that frame (0.4 to 7 ms measured from the answer to its writing, plus its time on the wire); at the other moments that I tried the key was noticed. In my first message to Session 7 this sounded more likely than it is.
- **Impact:** a person is told that a message was sent which nobody could hear. It errs to the wrong side, unlike S8-74.
- **Correction, `3f6d8c5f`:** a result counts only if `stream_id` moved by exactly one since the status asked just before the stream. The same for text packets with `packet_id`, and after a stop.
- **State: closed.** 40 of 40 cases with a lost start are now `DELIVERY_UNKNOWN`, the permission ends and the text is held; two whole messages stay `TRANSMITTED` with the permission; both images. The new joint tests lose the start of the second message and of the second part, and pass here with both images, 17 of 17 each. For a packet the comparison starts from a status that is asked under the transmit lease, so "exactly one" is safe there too.
- **Left, P3:** two wrong changes stay green in the new tests: a packet's number that moved by more than one, and a burst that counts after a stop although the number stands. The SDK's own Messenger is [S8-80](#s8-80).
- **Blocks:** `116966c2` as the final candidate, not `3f6d8c5f`. **Checked:** S8. `stream_result/`.

### S8-78

**P3. "Sent" is also said for a stream in which a frame is missing.** Overlay 3500 and the gateway; S3, S4.

- **Lost on the cable:** one stream frame in the middle is dropped or damaged. The radio says "sent", 39 of 40 frames are heard. For a damaged one it counts a protocol violation, which `bearer.py` looks at and the gateway does not.
- **Modem ran dry:** the modem gets its next symbols too late once. The radio counts an underrun, says "sent", and 39 of 40 frames are heard. For a **packet** the same underrun counts as failed (`radio_m17_packet_tx_status`).
- `KISS_INTERFACE.md` promises more: "SENT means the radio aired every frame".
- **Impact:** small for speech, 40 ms. Data in a stream is checked by its own checksum at the other end. Whether the modem ever runs dry on hardware is not known.
- **Correction:** at least the sentence; better, let a modem underrun during the stream count as "sent with gaps" (2). That would change the images, so **not now**. **Blocks:** no. **Checked:** S8, SIMULATION; the dry modem with a throw-away switch in the test radio.

### S8-79

**P3. Small remainders.**

1. **S7 for S6, remainder of S8-76.2.** The limit counts steps of the database engine, and one step may be very expensive. A map file of 24 kB whose view builds 100 MB of random bytes for each row stops the registry again: no answer in 40 s. Only a file that a person puts there. **Correction:** refuse views that call functions a map does not need, or a limit of time beside the steps.
2. **S4, beside S8-76.1.** If the computer's **own** clock is far ahead at the first start with the switches, points stored later are again never removed by age: 0 of 5 after 400 days. The row number that is now kept makes the comparison with the time unnecessary. **Correction:** drop `rx_time >= since` where the number is known.
3. **S4, tests.** No test notices when old **reports** (`rc23_reports`) are removed by age after all, or when trimming a full database takes or counts the **positions** from before the switches, or when a silent radio in an HD LIVE call counts as explained (S8-76.5). The product is right in all.

**Blocks:** no. **Checked:** S8.

### S8-80

**P2, older than FP3.1. The SDK's Messenger takes the moment a text goes on the air for its end.** `host/sdk/python/m17link/messenger.py`, `_pump`; used by Studio's Conversations. The gateway has its own judgement in `hostmsg.py`. Session 7 suspected a wrong attribution and asked; what I found on the radio's own code is different.

- **A cut text is "sent".** The operator inhibits or cancels within 0.2 s of key-up: `SENT` in 16 of 16, and in 12 the other radio heard nothing. The radio's status says "ended it" or "aborted", and nobody reads it.
- **Of several texts sent at once, only the first goes out.** "Send selected" with two or three: the next one is written while the first is still on the air, and the radio refuses it. They are shown as failed, with a reason that does not fit.
- **Not found:** a "sent" that belongs to somebody else. The operator's own call, the radio's own receipt and its own text do not move the counters that the Messenger reads. A lost packet is `FAILED`, rightly.
- **Correction:** where the status has `packet_id`, wait for the end of exactly this packet and take its result; give it as long as the radio may wait for the channel. **Tried here in a local throw-away change:** 16 of 16 cut texts are `FAILED`, two of two and three of three go out, both images; 46 Messenger tests pass.
- **Regression tests:** a cut text, two texts at once, a lost packet, an older image that does not report the end. The gateway passes through this code too, so its suites have to run again.
- **State: closed at `8c9f3b19876c923b6bb53b94187bd99f8d1db5ca`** (S4). It goes further than my trial: a status without `packet_id` is never "sent", and a number that moved by more than one ends as unknown. My cases there, both images: 16 of 16 cut texts are `FAILED`, two and three at once all go out, lost packets are `FAILED`. In 1120 cuts at every step of a text (inhibit, cancel, abort, disarm, PTT, channel change, stalled modem) the radio never said "sent" for a text that the other radio did not hear.
- **The rest that Session 4 leaves, accepted:** an older image that never reports the end is believed when it took over exactly this packet and counted a burst. The installed FP3 (`5ea1b0d`) and all FP3.1 images report the end.
- **Its joint test was not stable:** `test_studio_messenger.py`, a text cut after 0.2 s, failed here with both images. The text is so short that it is over by then, and "sent" is right. Corrected in the second freeze.
- **Left, P3, tests:** four wrong changes stay green: a queued packet without a counted burst is sent, "sent with gaps" is not sent, "no result yet" is an end, and no extra time for a packet that waits.
- **Blocks:** no. **Checked:** S8, SIMULATION, both images. `sdk/`.

## State of the earlier findings

| ID | Session 8 says | What was run |
|---|---|---|
| **S8-74** | **closed**; what the gateway made of it was S8-77 | random streams above; the project's cases with both images; 2, 6 and 20 s through the gateway: `TRANSMITTED`, permission stays, texts follow |
| **S8-75** | **closed** | key of 0.6 s at five moments around the pause between two parts, both images: permission ended, texts held, 10 of 10. HD LIVE with a silent radio: tested now |
| **S8-76** | 1, 3, 4, 5 **closed**; 2 **in part** | the limit does not hurt real packages: three shapes with 524,288 tiny rows and no index use 7 to 17 % of it |
| **S8-62** | stays **closed** | its cases again, with both images |

## Nine verdicts

| # | Subject | Verdict | Since candidate 3 |
|---|---|---|---|
| 1 | Further development on a computer | **GO** | same |
| 2 | Demonstration on Windows | **CONDITIONAL GO** | same |
| 3 | Read-only inspection of the radios | **CONDITIONAL GO** | same rules |
| 4 | ST-02 | **NO-GO for both radios** (2026-12-29; until then CONDITIONAL GO for B) | [S8-81](GATES_RADIO_A_REVIEW.md#s8-81): the installed firmware refuses the test's writes |
| 5 | First controlled install | **NO-GO** | S8-74 no longer stands in the way. Left: HW-G2, fresh backups, a rehearsed way back |
| 6 | Gateway on the Raspberry Pi | **NO-GO** | S8-37, HW-G2 |
| 7 | Production CPS writing | **NO-GO** | same: S8-10 (digest), 12, 13 |
| 8 | RF experiments in the field | **NO-GO** | same |
| 9 | D-1 | **CONDITIONAL GO as a design, NO-GO for a build** | not part of this candidate |

**The way back** has changed and is stated rightly in the documents: `m17link-fp3-full` built from this source is a new program. Only the file of source `5ea1b0d` is the way back; keep it with its hash before anything is written.

## What was run

On `116966c2`, Python 3.11, HOST and SIMULATION.

| Suite | Result |
|---|---|
| `tests/fp3` | `fp3-full` 199, `dedicated` 269 passed |
| `tests/fp31_timing` | 33 passed with each image |
| `gateway/tests` without endurance | 1509 passed, 1 failed: `test_install_switch_and_roll_back` needs the installed SDK, which is missing here; the same as on candidate 3, green in CI |
| `tests/fp31`, `fp31_firmware`, `fp31_integration` | 105, 231, 107 passed |
| `tests/preview`, `station_map`, `home_station`, `gateway`, `system`, `storage`, `sdk`, `sdr`, `hddata` | 192, 206, 175, 108, 50, 40, 558, 183, 315 passed |
| `tests/tools`, `fp31_studio`, `fp31_updater` | 175, 206, 329 passed, with libEGL added; without it one test of each fails on this computer |

On `3f6d8c5f`: `test_break_in_gateway.py` with both images, `test_fp31_s4_s8_77.py`, and my own cases. Session 7 states 1515 for `gateway/tests`; not repeated by me.

On `8c9f3b19`: `gateway/tests` 1519 passed, 1 failed for the missing installed SDK as before; `tests/sdk` 578, `tests/gateway` 108, `tests/fp31_studio` 206, `tests/fp31` 105 passed; `tests/preview` 184 passed and 8 skipped; `test_break_in_gateway.py` 17 with each image; `test_studio_messenger.py` of `beab092c` 8 of 9 with each image, see S8-80.

**Wrong changes, one at a time, with a green control:**

- **Gateway and map:** 14 of 22 are caught. Not caught: three about old rows and trimming, the unknown result code, S8-76.5, and three about the map's limit that make little difference.
- **The radio:** "always good", "an old good end stays", a stalled modem, the old question and a result kept too late are caught. Taking away one of the conditions for "sent" is not noticed, because the others cover it: with four of them away together the 300 random streams still found no false "sent". That is a reserve, not a hole.
- **The correction of S8-77:** 5 of 8 are caught; two are named above, and the third changes only the words of the message.

**Not checked:** hardware of any kind; two real tasks; real Telegram; browser pages; `tests/integration` and `tests/system_integration` were not run here, CI is green on them.

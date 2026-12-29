<!-- SPDX-License-Identifier: MIT -->
# The gates for radio A

Session 8, 2026-12-29. Answers to Session 7's seven questions, on `83e6afc93886c21ca086c97ae0d1b973089e3027` and the installed source `5ea1b0df`.
Labels: SOURCE, BUILD, SIMULATION. **HARDWARE: none.** The owner's equipment and wishes are as Session 7 reports them. **This page authorises nothing.** Evidence: [`evidence/gates_a/`](evidence/gates_a/result.txt).

## Result

**ST-02 cannot be done with `st02.py`, on either radio. The installed firmware refuses the memory writes on which the test is built.** [S8-81](#s8-81), P2 for the plan, no danger to a radio.

- **The acceptance of `83e6afc9` as host candidate stands.** The fault is in a bench program and in the plan, not in the product.
- **Verdict 4, ST-02, is now NO-GO for both radios** until there is a program that can run. The other eight verdicts stay. The first install stays NO-GO.
- **The first install does not depend on ST-02.** I give up my rule "ST-02 before the install": both reasons for it were wrong, see [Q2](#q2-what-has-to-be-known-before-the-first-install).
- The way back can be made from the source: I built `5ea1b0df` again and got 764,152 bytes, `b880de69ad9a9b1eb62cf09afdf853687028c8a23c3b2dd1771023605e0962be`.

## S8-81

**P2. ST-02 stops at its first write: the firmware refuses memory writes from the cable**

- **Where:** `tools/fp3-kit/st02/st02.py`, `Ram.fill`; `rx_only_write` in `core/debuglink/debuglink_chipreg.c`, overlays 0003 and 0004; switch `CONFIG_M17LINK_TX_GUARD`, on in every M17Link image that transmits.
- **Sequence:** the program identifies the image (minutes), reads the codec's tables, arms, writes the first word of the pattern.
- **Expected:** the word is written and reads back.
- **Observed:** status 7, "refused". The program ends with "Nothing is judged". No part can run: `idle`, `hd_selftest` and `soft_reset` come after the pattern.
- **Evidence:** the machine code of the installed image; and the project's own program with the pinned debug tool against the firmware's own C code. The installed image and `engineering` refuse. A control without the switch passes the five parts.
- **Why nobody saw it:** the made-up radio in `tests/fp3_kit/test_st02.py` accepts writes that no image accepts. **I missed it as well:** S8-05 and later pages say that `engineering` has memory writes and can test itself. It can read memory and has the HD self-test; it cannot write. `RESOURCE_BUDGET`, `CANDIDATE_2`, `OPTIMIZATION` and S3's hand-off say the same and are wrong too.
- **Do not take the guard out.** It keeps a program on the cable from raising the transmitter's pins.
- **Correction:** a version that only **reads**: take both free ranges, the sector buffer and the codec's tables right after power-on, then again several times during each part, and compare. It needs no write, so it is also the safer test. Its limit has to be written into it: a write of the value that was already there is not seen.
- **Regression test:** the program against the firmware's own `debuglink_chipreg.c`, not a made-up one.
- **Session:** S3 or S7. **Blocks:** ST-02.
- **Not tried:** a real radio. The program ran against the radio's C code on a PC.

## Q1. ST-02 on radio A

**Eligible in principle, but there is nothing to run now** (S8-81). For the corrected program, Session 7's conditions are right. Besides the text, four things are missing in it:

| | Needed |
|---|---|
| The report does not say which radio it is | record the calibration hash and both JEDEC numbers. `verdict()` adds up **every** report in its folder, so B's PASS could complete A's |
| The codec's build is recorded, not checked | stop unless it is 049 |
| `--merged` needs A's own merged file | B's file passes on A when both codec slots are the same, so this is no check of the radio |
| `fm_rx` and `dmr_rx` ask for a signal from the air, and the dummy load is on | they will hardly receive. An antenna only after HW-G2, with its own yes |

## Q2. What has to be known before the first install

**"The write itself does not depend on ST-02" is right.** The updater loads its writer through the chip's boot ROM. That program runs at `0x30000` to `0x37C90`, in ordinary RAM, and by its own document does not use the modem's memory. FP3 is not running then, nor is the codec. Every sector is compared by its CRC, and the whole program flash is read back.

**The order "ST-02 first" had two reasons, and neither holds:**

1. *"It accepts today's image only."* True of the program, not of the question. The eleven buffers have the same addresses and sizes in the installed image, `fp3-full`, `engineering` and `dedicated`.
2. *"After the install it cannot be made up for."* A test that reads works on `engineering` too.

FP3 of today has the same exposure as FP3.1, so waiting on FP3 protects nothing.

**One correction to the proposal:** "no deliberate settings write" is not a condition that can be kept. The radio saves channel, zone and volume by itself, and **TX inhibit is a setting as well**: switching it on is a write. Ordinary settings do not go through the sector buffer but through a 256-byte one (`slot_buf`, `0x180055A8`) in the same memory. The sector buffer serves channels, M17Link's own settings and CPS. What protects the sectors today: they are compared with the flash they came from, not with the RAM (`STORAGE_CHECKED`, in the installed image and in FP3.1).

**So, conditions for one first install of `engineering` on A:** two fresh equal backups; TX inhibit on **before** the backup; no CPS write and no channel edit. **Before daily use, channel edits, CPS writes and release:** the reading ST-02 with its parts under a signal. `idle`, self-test and restart alone say little about that question: the codec hardly works in them.

## Q3. HW-G2 without instruments

**A USB trace shows what was asked for, not what the plug does. Agreed.** But **three wires do not settle it either: TXD itself is the PTT line.** Taking away DTR and RTS leaves TXD low while the adapter has no power, starts or is unplugged. The adapter must be a 3.3 V one.

**Corrected on 2026-12-29 by [S8-83](BENCH_DRAFTS_REVIEW.md#s8-83): watch the lamp and listen for the tone, not the screen; a press takes 30 to 40 ms.**

**There is an instrument: the radio.** With TX inhibit on, a line held low for about 20 to 40 ms shows a refusal on the screen, and nothing is transmitted (SIMULATION of the radio core; the line's driver by SOURCE). This measures exactly what matters. A pulse shorter than that is not seen, and does not key either.

The check, on a dummy load with TX inhibit on and seen:

1. **Control by hand:** press PTT. The refusal must appear. This also proves that the inhibit works.
2. **Control by cable:** a program holds TXD low for 200 ms (a serial "break"). The refusal must appear. Without it, "nothing happened" proves nothing.
3. Then each of the three ways to open, 20 times; plug and unplug the USB side; restart the PC; switch the radio on with the port open. A person watches the screen, better a film of it. **One refusal is a fail.**

| For | The least I accept |
|---|---|
| Inspection, backups and install on A, TX inhibit on throughout | this check, with both controls |
| The gateway, or any cable on a radio whose inhibit is **off** | (a), or (b) **and** this check with the final adapter, computer and program. Never the check with another cable |

This separates the gate without weakening it: with the inhibit on, a low line cannot key, and in the loader no firmware runs. **Step 2 needs a small program that does not exist yet; it needs a review.**

## Q4. Dummy load

**Agreed: from the first cable on a radio on.** Taking the antenna off is no substitute: a transmission without a load can damage the transmitter. It must be rated above the radio's highest power.

**Needs no load:** files and hashes, the Windows demonstration, the cable without a radio, and **an inspection on the radio's own screen without any cable**: version, call sign, TX inhibit, role, channel list by eye. Nobody presses PTT. This can come first of all.

I see no safe separation for reading over the cable. The loader runs no firmware, but when its start fails the normal firmware starts with the cable connected.

## Q5. The earlier install

**Agreed, with your limits.** One more: it counts only for the same cable **and** the same PC, and the owner has to say which these were. In its favour: the FP3 kit and the updater pin the same flasher, RadioFoundry `a8941a69`. Whether the owner used the kit is for the owner to say.

## Q6. Which image first

**`engineering`, then `dedicated` on the same radio: agreed.** `fp3-full` has nothing to offer. My reason changes: `engineering` can **read** memory and has the HD self-test, `dedicated` has neither.

- **English is gone.** By source, a stored "English" is not found in the image, Hebrew is shown, and the stored value stays, so FP3 is English again after going back. Not tested on the screen.
- The owner has to accept in writing what is lost: English, broadcast FM, signalling tones, the crash report over DMR, DMR texts.
- "Handheld" becomes "automatic": a computer on the cable may take the gateway role. It gets no permission to transmit by that.
- New: FP3's settings records were read by `engineering` too, and back: not rewritten at the start, nothing sent, no permission (SIMULATION). My earlier test did not include this image.

## Q7. Rehearsal

**You are right, and my gate was worded wrongly.** The flasher writes only sectors that differ, so the same image means 0 sectors. `HARDWARE_ORDER` step 5 ("the first write of all is one that changes nothing") and gate 5 of `CANDIDATE_4_READINESS` promise a write that does not happen.

**I accept it as a rehearsal of start, identification, reading and comparing. I do not want a forced write:** it adds a risk and proves nothing that the install does not.

**The way back itself is shown only by going back.** So right after the first install and its check, and before `dedicated`, daily use or radio B: `engineering` to `b880de69…` and forward again. Each way writes 187 of 220 sectors. This is a condition, and it needs its own yes, since it writes twice more.

## The order for radio A that follows

| | Step | Load | Writes |
|---|---|---|---|
| 1 | Owner's file `b880de69…` found and its hash read, in two places | no | – |
| 2 | Inspection on the screen, no cable | no | a setting, if TX inhibit has to be switched on |
| 3 | HW-G2 for A, by the check above | **yes** | – |
| 4 | Identity, two equal backups of both memories, channels through CPS | yes | – |
| 5 | Reading ST-02 on today's image, **if it exists by then**; a FAIL stops everything | yes | – |
| 6 | Rehearsal with 0 sectors | yes | – |
| 7 | Install `engineering`, check | yes | 187 sectors |
| 8 | Back to `b880de69…`, check, forward again | yes | 2 × 187 sectors |
| 9 | Reading ST-02 with signals; then `dedicated` | yes | |

Steps 3 and 5 need programs that are not written. Steps 1 and 2 can be done now, if the owner agrees.

<!-- SPDX-License-Identifier: MIT -->
# LRD-S1 phase 3: is the hardware side ready for S2's receiver?

2026-12-28. Reviewed: LRD-S2 at `a5f44880` (its C code and its hook are the same at `31a48159`, the head when this was written), FP3.1 at `3f6d8c5f` (`0b6ad517` adds documents only).
Labels: BUILD, SOURCE, HOST, SIMULATION. **HARDWARE: none.** No radio, no port, no RF, no production file changed. Short form for the other sessions: [PHASE3_HANDOFF](PHASE3_HANDOFF.md).

## Answers

1. **S2's stack result is right and mine of phase 2 was wrong.** The receiver runs in the modem task without one more byte of stack.
2. **All five builds of S2 come out the same here**, against the newer FP3.1. It fits `m17link-dedicated`, not `m17link-fp3-full`.
3. **PTT can be read while the radio transmits.** The pin is scanned every 10 ms all the time; one deliberate condition in the driver throws a new press away. Regular pauses are not needed. A pause as confirmation takes 60 ms at least, 80 to 100 ms recommended.
4. **A detector of 3,200 bytes (2,688 with 512 bytes on the stack) finds LRD without the 4,504-byte workspace**, with no loss. While HD DATA holds the shared block it can only say that a burst was heard.
5. **Gain and a first-order low corner can be taken from the known preamble** of one good burst. Whether the detector stops and what the AFC does cannot: that takes the laboratory.
6. **S8-74 is in the integration branch; my text was out of date.** There is still no accepted freeze, so the recovery target stays as it is.

## 1. Stack

| Task | Its deepest path today | Deepest path through LRD | Free, before and after |
|---|---:|---:|---:|
| `dmr` (modem) | 1,156 | 388 | 696 / 696 |
| `radio` | 2,092 | **2,088** | 816 / 816 |

BUILD, `phase3/stack_paths.py` over FP3.1's own `stack-check`.

- My error: I took "696 free, 676 wanted" as 20 bytes for anything new. Free counts from the **deepest** path. LRD's path runs beside it, not below it, so it may be 768 bytes deeper before the task's figure moves. [Contract 1.4](HARDWARE_CONTRACT.md) says so now.
- `noinline` on the hook: here even a forced inline left the task at 696, so the 12 lost bytes S2 saw do not appear on this tree. Keep `noinline`; it costs nothing and guards against another compiler decision.
- **The radio task is the tight one.** S2's poll hangs deep inside `radio_m17_poll` and ends 4 bytes above the task's deepest path. Any growth there lowers the free figure. Called from the radio task's own loop it would have room.

## 2. Resources

BUILD, `m17link-dedicated` with GCC 6.3 on `3f6d8c5f`; every stack check passes. Lines: 765,952 flash, 179,737 RAM.

| Variant | Flash | RAM | Added | RAM left |
|---|---:|---:|---|---:|
| without LRD | 688,924 | 170,744 | | 8,993 |
| K = 9, shared workspace | 710,272 | 171,288 | +21,348 / +544 | 8,449 |
| K = 9, static | 710,268 | 175,792 | +21,344 / +5,048 | 3,945 |
| K = 7, shared | 710,132 | 171,288 | +21,208 / +544 | 8,449 |
| K = 7, static | 710,128 | 174,616 | +21,204 / +3,872 | 5,121 |
| K = 9 in two parts (mine, item 4) | 710,356 | 174,624 | +21,432 / +3,880 | 5,113 |
| same, transform on the stack | 710,344 | 174,112 | +21,420 / +3,368 | 5,625 |

- The first five equal S2's additions byte for byte. The official image of the profile is 689,124: 200 bytes more, from the version text.
- `m17link-fp3-full` has 1,712 bytes of flash left: **does not fit.** `m17link-engineering` would, at about 735.5 KB (added up, not built).
- The workspace of 4,504 is 456 fixed, 3,908 for the largest phase, and 140 of alignment and sender.
- **Not measured:** processor cycles on a radio. S2's 7.8 to 15.2 % for the search is an estimate.

## 3. PTT during a transmission

**The path** (SOURCE):

| Step | Where | During TX |
|---|---|---|
| Pin | SoC GPIO, port B bit 11, digital, low = pressed. **No ADC.** The same wire is the serial input of the K1 socket | readable |
| Scan | `boards/dm32/input_dm32.c`, every 10 ms in the `input` task | runs |
| Driver | `drivers/input/sharedptt/shared_ptt.c`: 20 ms hold, 50 ms quiet after serial data | **a new press is thrown away while keyed** |
| Radio task | woken by the queue; `radio_sm.c` | runs |
| Burst | `m17_msg_tick()` already ends an **HD DATA** burst at PTT | needs LRD in the same condition |

**Where the restriction comes from**

| | |
|---|---|
| Hardware | the wire is shared with the serial cable. With a cable plugged in and the antenna near, the radio's own RF once gave 350 damaged characters a minute and held the transmitter keyed for a minute (upstream bench). Without a cable nobody has measured it |
| Firmware architecture | none: scan, task priorities and burst control allow it |
| Present code | the condition `keyed` in the driver. It is a deliberate guard against exactly that lock-up: **do not simply remove it** |

A key held since before the transmission is trusted, and its release is seen (17 ms). The side keys and the keypad are on another matrix and work during TX.

**Shortest pause with the driver as it is** (HOST driver, SIMULATED line, 10 ms scan):

| Scan late by up to | 0 | 5 | 10 | 20 | 40 ms |
|---|---:|---:|---:|---:|---:|
| worst case until seen | 39 | 54 | 59 | 77 | 106 ms |

So 40 ms is the floor, 60 ms the practical minimum, 80 to 100 ms the recommendation. Add the carrier's off and on time, which nobody has measured.

**Proposal: watch all the time, pause only on suspicion.** A second, harmless reader looks at the pin during TX. If it stays low for 100 ms without serial data, the burst drops its carrier once, for 100 ms, and the unchanged driver decides. The reader can only end a burst, never start one.

| Low for | A real press is noticed within | False looks in a 25 s burst: no cable | cable, low half the time | cable, low 9 scans of 10 |
|---:|---:|---:|---:|---:|
| 30 ms | 49 ms | 0 | 14.2 | 17 |
| **100 ms** | 119 ms | 0 | 0.4 | 14.7 |
| 400 ms | 419 ms | 0 | 0 | 0.4 |

One look per 1.5 s at most. At that rate S2's figure for the cost is about 0.3 dB, and only while something pulls the line low. "No cable: 0" is the model's assumption, not a measurement.

## 4. Workspace and other modes

**A small detector works** (`phase3/split_workspace.py`, HOST and SIMULATION). The search and the listening for an answer stay in memory; the 3,908 bytes that receive and decode are taken from the shared block when a front is found and given back afterwards.
60 bursts at 21 to 50 dB-Hz, a quarter with gaps: the same 59 decoded as with S2's original, event for event. S2's service, parts and receiver tests pass on both forms.

The gain is modest: 1,168 bytes against the static form, 1,680 with the transform on the stack.

| Mode | Shared block (7,912) | LRD |
|---|---|---|
| M17, HD off | free | receives. The search could even live in the 3,424 bytes that HD leaves unused in the voice block |
| HD VOICE | free | receives |
| **HD DATA** | held as long as the mode is on, not only during a burst | static form: receives. Split form: "a burst was heard". S2's shared form: nothing |
| Audio test | held | as HD DATA |

**Recommendation:** K = 9 static while it fits (3,945 bytes stay free): a static workspace is the only form that receives in every mode. The split form is the way out if FP3.1 needs that RAM.
If shared memory is chosen, HD DATA must be able to wait: when LRD holds the block, its claim fails.

**Coexistence, computer only**

| | Result |
|---|---|
| Ordinary M17 packets with LRD at 22 to 80 dB-Hz between them | 48 a case, 7 cases: none lost, none wrong, no false one. S2's own run had 6 a case |
| HD VOICE calls after LRD instead of noise, 100 a case | heard at 46 dB-Hz: 71 to 79 against 75; at 50: 98 to 100 against 100; at 60: 99 to 100 against 100 |
| LRD alone | no HD call in 100 |
| False fronts of LRD's search (S2) | noise 0.5 an hour, HD-like 2, tone FM 2, drifting carrier 6; no false message |
| **HD DATA reception beside LRD; processor load of both** | **not tested** |

## 5. What the preamble can tell

SIMULATION (`phase3/blind_cal.py`), one front of 96 tones, 1.92 s:

| | Result |
|---|---|
| Gain | 9 of 10 within 1.1 % at 22 dB-Hz, 0.6 % from 25; all within 2 %. LRD allows 5 % |
| Gain with the sender's deviation unknown by 10 % | the same up to 30 dB-Hz. At 40 it mixes the two (64 % within 2 %), where it hardly matters |
| Low corner 0.1, 0.3, 1 or 3 Hz | right every time from 25 to 40 dB-Hz; "none" recognized 91 to 100 % |
| The same from plain noise | poor: 60 s gives 0.1 Hz within 41 %, 1 Hz within 14 % |

| Can be estimated automatically | Needs the laboratory |
|---|---|
| carrier offset, timing, drift, noise level | whether and where the discriminator stops |
| polarity, lost samples | how the AFC behaves, and whether its register bit switches it off |
| gain | the filter's true shape, clipping |
| a first-order low corner | absolute sensitivity |
| ratio of tone spacing to nominal | the sender's absolute deviation, and whether a steady tone stays steady |
| | keying times, PTT line under the radio's own RF, cycles and stack marks |

Limits: storing a front takes about 30 KB, which the radio does not have. Do it on a computer from a capture, or on the radio with three gains side by side, or over decoded bursts. The first front must be found with wrong values, so take a strong one and keep the result. The AFC is not a first-order filter: a good fit does not prove that it is off. S2's `hp` parameter is the place for the corner.

## 6. FP3.1 today

| | |
|---|---|
| S8-74 (`27d6167d`) | in the integration branch, an ancestor of `3f6d8c5f` |
| Candidate 4 | first freeze `116966c2` **rejected** (S8-77, in the gateway); corrected in `3f6d8c5f`; no second freeze yet |
| Recovery target | **unchanged**: the radio's own backup. S7 also says that `fp31` stays closed, because only the updater may install FP3.1 ([HARDWARE_ORDER](https://github.com/Shahar373/DM32-M17-Link/blob/integration/field-preview-3.1/docs/fp31/HARDWARE_ORDER.md)) |
| Order | the laboratory comes after FP3.1's first install. The radio then holds another image than the package expects, so **a new package will be needed for that day** |

### The package has a new revision, the image has not

S7 reviewed image `0ecd0e2f` and package 1 and accepted both for a computer, with one condition, **LK-2**. I confirmed it: five tests, one for each missing register, all failed before the correction. `first-boot` could say "transmitter off" when the answer lacked the register that shows it.

| | Package 1 | **Package 2** |
|---|---|---|
| Image | `0ecd0e2f…` | the same bytes |
| LK-2 | present | corrected: a missing register is a fault, also before a capture |
| LK-1 | no test for "the copy must be on another disk" | test added; it fails when the rule is taken out |
| Texts | S8-74 "not in the branch" | current |
| SHA-256 | `048d91f4…` | `6858dd6cbe449a229829e537de780b161b9c8608ca7883d723fb76be4b4435bf`, 1,658,180 bytes, built twice |

All gates stay open. S7 has not seen package 2.

## Not shown by anything here

Anything on a radio: samples, cycles, stack marks, PTT under RF, keying times. HD DATA beside LRD. A slow or late modem task under full load. Two real tasks competing for the shared block.

## Run it again

Results: `results/phase3_*.json`. Scripts: `phase3/`, each with its use in the first lines. They need a checkout of S2's branch (`LRD_S2`) and FP3.1's prepared firmware tree (`M17LINK_FW_TREE`).

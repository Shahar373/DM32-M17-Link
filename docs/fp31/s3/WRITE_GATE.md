<!-- SPDX-License-Identifier: MIT -->
# Writing the codeplug needs the operator: the gate's prototype

Overlay `3400-m17link-fp31-cps-gate.patch`, switch `CONFIG_M17LINK_CPS_GATE`, off by default. **Only `m17link-dedicated-gate` has it, a prototype
profile for simulation and size. No production profile changes, and no image with it may go on a radio** ([CPS_ARCHITECTURE](../CPS_ARCHITECTURE.md)
section 5). Evidence: **HOST** the firmware's own code on a simulated flash, **SIMULATION** its own screens, **BUILD** measured image. HARDWARE: none.

## What the operator sees

| Settings | Closed | Open, being written |
|---|---|---|
| ![Settings row](screens/gate_1_settings.png) | ![Closed](screens/gate_2_closed.png) | ![Open](screens/gate_3_open.png) |
| **Home while it is open** | **After a cut-off write** | **A program was refused** |
| ![Home](screens/gate_4_home.png) | ![Cut off](screens/gate_5_cut_off.png) | ![Refused](screens/gate_6_refused.png) |

## Rules

| Rule | Behaviour |
|---|---|
| Opening | Only OK on "אפשר ל-5 דקות", pressed on the radio. The page opens on "ביטול". One key injected over the cable since the page was opened **or in the 10 s before it**, or a key held by a program, and the radio answers "לא אושר" |
| Menus driven by a program | The debug link's `KEY` reaches every menu. What a menu stores within 10 s of an injected key counts as a program's single setting: refused while closed, counted while open. An edit made with the radio's own keys needs nothing |
| Not a reason to open | Role Gateway, a KISS session, the cable, an armed transmitter. The gate's code does not know any of them |
| Length | Five minutes from the key. Neither traffic nor a second OK makes it longer |
| Cancel | "חסום עכשיו", at once |
| Restart | Closed. The state is RAM only and nothing about it is stored |
| One use | One write session. Single settings do not end it: any number goes in until a session ends or the time is over. It closes when the session ends, is aborted, times out after 10 s of silence, or loses the window |
| Two programs | While one session holds the window, the other protocol and single settings are refused; the first goes on |
| Reading | Never needs it |
| Refusal | `0x1C`: refused, reason **11**. Stock protocol: `-`, the only refusal it has. `CPKV`: refused, 11. The radio shows "כתיבת הגדרות חסומה, פתח בתפריט הגדרות" |

## When it closes in the middle

| Moment | What is written | What the program hears |
|---|---|---|
| Before the first block is complete | nothing | reason 11 (stock: `-`) |
| Between blocks or inside one, direct mode | the completed blocks stay new, the rest stays old: **a mixture**, and the radio says so | reason 11 |
| Staged mode, before COMMIT | nothing | reason 11 |
| Staged mode, after COMMIT | the copy finishes. Stopping it would make the mixture that staging avoids | done |

Tested at every block border and in every block, by cancel and by clock, for both protocols. The radio remembers the last result: completed, nothing
written, cut off, or "restart to finish". A cut-off stays shown until a later session has written and ended properly.
A block that the flash refused, and a stock session closed with a sector still waiting, also count as cut off, whatever the program says afterwards.
Only what the session itself wrote decides its result.

**Limits**

- A restart clears that memory. After power is lost during a direct write, the radio does not know that it holds a mixture. The host finds out by SUMS.
- "Completed" means that the program ended its session properly. The radio cannot know whether the program sent everything it meant to.
- A program can bring up a page, wait 10 s and leave the last OK to the operator. The page then shows what is asked, and the operator answers it.
- Someone who drives the menus from a computer waits 10 s before the radio's own keys store again.
- The gate protects from programs and mistakes. It does not stop a person with the radio in hand, or other firmware.

## S7's requirements

| # | Answer | Evidence |
|---|---|---|
| W-1 | Covered: stock protocol, `0x1C`, `CPKV` SET and REMOVE, **and three single settings that nobody had listed**: tones (`RADIO` `0x0A`), two DMR data settings operations. S3's audit counted two paths; there are six. **A seventh was missed and found by S7: injected keys in the menus.** All menu stores pass one function, which now asks. A test lists every writer in the source, also the menus', so a new one fails it | HOST |
| W-2 | The real input guard is used. Injected keys since the page opened and in the 10 s before, and keys still held | HOST, SIMULATION |
| W-3 | Below | SOURCE |
| W-4 | The dedicated image has no memory access from the cable. FP3 Full has: there a gate would be no protection, and Full does not get this one | BUILD |
| W-5 | Reason 11. A program that is cut off keeps hearing 11, not "no session" | HOST |
| W-6 | Time left on Home, the Settings row and the page; number of writes; last result | SIMULATION |

**W-3: what other cable commands change permanently (SOURCE)**

| Command | Changes | Covered? |
|---|---|---|
| `RADIO` `0x0A`, tones | a codeplug key | yes |
| `RADIO`, other operations | the radio's own settings: volume, GPS, zone, VFO, power and the like | **no.** Not the codeplug; also saved by ordinary use |
| `STORAGE` `0x0F` | CLAIM erases a settings region only when it belongs to another firmware, and needs the chip's ID | no |
| `HWOPT` `0x21` | SET is refused in every image with the transmit guard | refused already |
| `KEY` in the menus: the radio's own settings and preferences | volume, display, favourites and the like | **no**, as above. Channels, zones, contacts, names, side keys, tones, reset: yes |
| Stock protocol, "save and restart" | saves the radio's own settings, restarts | no |
| Network file service (TFTP) | would write the codeplug | not linked; the build fails if it appears beside the gate |

## Cost (BUILD, measured on both images)

| | Dedicated | With the gate | Difference |
|---|---:|---:|---:|
| Flash | 688,756 | 691,344 | **+2,588** (76.43 % → 76.72 %) |
| RAM | 170,712 | 170,744 | **+32** |
| Stack margin: host / UI / input | 1,256 / 1,148 / 396 | 1,256 / 1,148 / 396 | **0** |
| All other tasks and interrupts | | | 0 |

The audit gave 156 bytes for a gate without a page and *estimated* under 500 for a menu entry. The page, its Hebrew texts, the messages and the four
further write paths cost about four times that. The codeplug reader costs the firmware **0 / 0 / 0**: it uses commands that the installed image has.

With the switch off, all 41 other images have **the same bytes** as without this overlay (one fixed build time). The first version did not: it kept
the sizes and moved 146 bytes in FP3 Full, which S7 found. `tools/fwmatrix/frozen_images.sh` now compares the bytes.

The prototype image at the fixed time: SHA-256 `62a7692cd075f29dea35ec2c55130fcc238c0f9ec1affbece1615a48dcba75b2`. It passes the
stack gate with the dedicated image's floors, and the FP3.1 preflight.

## Before an image with it can be offered

1. Release notes and the installation guide say, in Hebrew, that **qdmr and RadioFoundry's programs cannot write until the operator opens the
   window**. They will show their own error.
2. Reason 11 is checked again against RadioFoundry at every change of the pin.
3. HARDWARE, not done: real qdmr against the refusal, the window and the cut-off; the page on the real panel; ST-02 before any write at all.

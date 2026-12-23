<!-- SPDX-License-Identifier: MIT -->
# HD text and position on the handheld, without a computer

An investigation, separate from [stored voice](HANDHELD_VOICE_STORAGE.md). The code is `hddata/c/m17l_hdmin.[ch]`.

**Verdict: the data part fits. Whether the radio can receive HD frames at all is not known.** Since FP3 the receiver is in one research image, [`m17link-fp3-hd-lab`](../fp3/HD_LAB.md),
with the transmitter locked. This page is the investigation before it; the measured sizes are in [RESOURCES](../fp3/RESOURCES.md).

## What was built

Sender and receiver for one text or position at a time, up to 1,024 bytes with envelope (1,014 bytes of text), one block of at most 88 frames. No heap, no recursion, fixed memory. It has the rules of the computer version: three checks,
repeats only what is missing, one delivery, honest UNKNOWN. It remembers 16 finished objects and keeps a partial for 120 s. All of this is lost when the radio is switched off.

The C code and the Python station talked to each other in both directions over lossy simulated links, and both match the golden vectors (HOST; `tests/hddata/test_hdmin.py`, with address and undefined-behaviour checks).

## Size

Measured with the DM32's compiler (CK803S, `-Os`; `hddata/bench/hdmin_size.sh`). Not linked into an image.

| | hdmin | FP2.1 has free |
|---|---:|---:|
| Flash | 3,503 B | 141,436 B |
| Static RAM: receiver / sender / decoder workspace | 1,416 / 1,072 / 2,906 = **5,394 B** | 32,304 B |
| Largest single stack frame | 88 B | radio task 716 B, UI task 640 B |

The decoder workspace could be shared with another buffer that is never used at the same time. For comparison, the existing DATA ONLY (APL) receiver costs 1,868 B of flash and 1,480 B of RAM and cannot send.

**Not included:** HD sync search and modem changes, screens, compiler helper functions, call depth of the whole stack.

**Not measured:** time. One data frame needs about 20,000 trellis steps; the research estimates 3 to 4 ms on the DM32. A burst arrives at one frame per 40 ms.

## What is missing before anyone can decide

1. Receive proof: does the DM32's receive path give usable soft values for HD frames? (Roadmap H1 and H2, receive only.)
2. Time per frame on the radio.
3. The question of the **automatic answer**. A receiver that confirms transmits without a button press. The current firmware policy counts that as a transmission the operator did not switch on.
   hdmin therefore only *prepares* an answer; its caller decides. A receiver that never answers is possible, but the sender then only gets UNKNOWN.
4. A product decision: a feature that only talks to other HD stations, beside M17 messages that work with everyone.

## The existing DATA ONLY receiver

It stays as it is: off in the current FP2 image, and on only in the two older preview profiles that already had it. `tests/hddata/test_boundaries.py` fails if another profile switches it on, or if HD DATA
is used by a firmware file or profile outside the locked laboratory.

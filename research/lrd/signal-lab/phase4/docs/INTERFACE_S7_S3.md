<!-- SPDX-License-Identifier: MIT -->
# For FP3.1-S7 and LRD-S3

What phase 4A shows, what it does not, and what each of you would have to decide. **This is a research prototype. It is not proposed for merging, and it has never run on a radio.** It takes the place of phase 3's handoff wherever the two differ.

| Pinned | |
|---|---|
| Firmware | candidate 4, `83e6afc93886c21ca086c97ae0d1b973089e3027` |
| Receiver | phase 3's `k9-tight-static`, `1ee6e93`, not a byte changed |
| Hardware contract | revision 1.3, `b4627bf5`. Revision 1.4 (`5c93e880`) exists; it corrects the meaning of a stack figure and changes no result here |

## Compatibility in short

| Question | Answer | Label | Page |
|---|---|---|---|
| Does it still build, and at what price? | yes: whole trial +21,576 B flash, +3,872 B RAM, the same as on `65a1c43` | BUILD | [1](BUILD_COMPATIBILITY.md) |
| Receive only | +17,644 B flash, +3,600 B RAM | BUILD | [2](RECEIVE_ONLY.md) |
| Under the 85 % lines | `m17link-dedicated` yes; `m17link-engineering` by sum; `m17link-fp3-full` no | BUILD, sum | [1](BUILD_COMPATIBILITY.md) |
| Stacks | deepest chains unchanged, floor of `dmr` kept with 20 B to spare as before | BUILD | [1](BUILD_COMPATIBILITY.md) |
| Switch off | 4 of 4 images identical | BUILD | [1](BUILD_COMPATIBILITY.md) |
| Ordinary reception with LRD beside it | bit for bit the same | HOST, SIMULATION | [3](SCHEDULING.md) |
| Processor under 30 % in every block | **not shown, and by estimate not true even without LRD** | ESTIMATE | [3](SCHEDULING.md) |
| Budgets 30, 18, 18, 23 s | hold on a free channel; **not with FP3.1's wait and a window of 2.9 s** | SIMULATION | [5](TRANSACTIONS.md) |

## What changed since phase 3's handoff

| Phase 3 said | Now |
|---|---|
| up to 41 % while HD DATA comes in | replaced: counted together, mean 16 to 21 %, longest block 39 to 60 % (anchored) |
| poll once in `radio_m17_poll`, 4 B under the deepest chain | in the task's loop; LRD's chain there is 660 B instead of 2,088 |
| ordinary window 2.9 s | 2.0 s proposed |
| the sender starts if 0.65 s are left for turnaround | 0.8 s proposed: keying was forgotten |
| the hook must be `noinline` to save 12 B | it stays `noinline`, but not for that reason: beside the deepest chain there is more room than that |

## The interface, receive only

Five functions and one structure: [`lrd_port.h`](../integration/lrd_port.h), explained in [RECEIVE_ONLY](RECEIVE_ONLY.md).

**What it needs from the firmware**

1. All blocks of 256 samples at 8 kHz, after the ordinary modem had them, in the same task.
2. `gap` set when the provider knows of missing samples, and the time of the first sample in microseconds. The length of a gap must be right to a sample.
3. Someone who takes messages at least once a second.
4. `lrd_port_on(false)` while the radio transmits, changes channel or leaves M17.
5. Bandwidth, gain and AFC left as the ordinary M17 session has them. That AFC does no harm is S1's open question.

**What it promises**: reads only, no lock, no heap, no floating point, no wait. Off after every start.

**What a sender would add** (exists as host code in phase 3, not linked here): 3,932 B of flash and 272 B of RAM by difference, keying, transmit limit, channel access, yielding to PTT. None of it has been looked at on hardware.

## Decisions for FP3.1-S7

| | Decision | What we would choose | Why |
|---|---|---|---|
| 1 | Is 3.6 to 3.9 KB of static RAM granted? 5.1 KB are left to the line with the whole trial in | yours | HD DATA's pool stays untouched that way |
| 2 | What does gate G3 mean by 30 %? | a mean, and two neighbouring blocks under 64 ms | the ordinary modem alone breaks today's wording by estimate |
| 3 | Scheduling | A first, measured; C in reserve | [SCHEDULING](SCHEDULING.md) |
| 4 | Rest while M17 speech is decoded? | yes, unless a radio shows it is not needed | a peak frame of Codec 2 leaves 1.3 ms |
| 5 | Ordinary window before the fallback | 2.0 s | otherwise about 74 % of fallbacks are refused |
| 6 | Transmit limit above `M17_MSG_MAX_TX_MS` (2.5 s) | yours and LRD-S3's | a burst lasts 11.4 to 23.4 s |
| 7 | Who owns the hooks in `firmware/` | S3 commits, as your plan says | `m17hd_view.c` must change in `firmware/rf_tree`, the rest as an overlay |

## Questions for LRD-S3 to attack

1. **The anchor.** One measured point (8.5 %) of another build places every "anchored" figure. Codec 2's measured speed would raise them all by a quarter. Is there a better one?
2. **The scenes.** Ten kinds, four stretches of 24 s each. Is there a worse block than those found?
3. **The transaction model.** The ordinary try is a model, not HD DATA's code. Is 0.2 s of turnaround right?
4. **Your open points** F-03 (tone spacing) and F-05 (100 characters) are not touched here. The waveform is what it was.
5. **Reproduce the switched-off proof** with your own method. One of ours was empty for one file until this phase noticed ([why](BUILD_COMPATIBILITY.md#switched-off-nothing-changes)).

Your decision, no-go for integration, stands. Nothing here is a reason to lift it: what it waits for needs a radio.

## What only a radio can answer

| | Who | If the answer is bad |
|---|---|---|
| Does the phase survive the discriminator, its high-pass and AFC? | S1, capture | LRD-M is dead, LRD-L remains |
| Where does the detector stop on clicks? | S1, capture with a weak carrier | up to 1.9 dB (±100 kHz), more if narrower |
| Real processor time | [TIMING_INSTRUMENTATION](TIMING_INSTRUMENTATION.md) | strategy C or B, or none |
| Do speech frames come late? | same | rest during speech |
| Keying, turnaround, reading PTT during a long burst | S1, S7 | the budgets change |
| Heat and battery at 23 s of carrier | S1 | shorter messages |

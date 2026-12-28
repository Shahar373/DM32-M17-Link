<!-- SPDX-License-Identifier: MIT -->
# Handoff to FP3.1-S7

A reference prototype, not a patch to merge. Written against `integration/field-preview-3.1` at `65a1c43` and S1's contract 1.2 at `4bd7113`. **It has never run on a radio. No threshold in these pages is a measurement.**

## The state in one table

**Preferred candidate, subject to a radio's judgement: `k9-tight-static`.** K = 9, rate 1/3, 48 rows, four-bit soft values, memory of its own.

| | Result | Label |
|---|---|---|
| Flash, static RAM | see the first table of [RESOURCES](RESOURCES.md#flash-and-static-ram-build): 21.6 KB, 3.9 KB; about 5.1 KB of RAM left to the 85 % line | BUILD |
| Working memory | 3,188 B receiver, 144 B sender, no heap, HD DATA's pool untouched | BUILD |
| Stack of `dmr` | deepest chain 1,156 B with and without LRD; LRD's own 392 B; 696 B free, 20 B over the floor | BUILD |
| Processor, noise on the channel | up to 24 % searching, 25 % decoding, ordinary modem included | ESTIMATE |
| **Processor, HD DATA coming in at the same time** | **up to about 41 % of a block: S7's 30 % is not shown to hold** ([why](REVIEW_QUESTIONS.md#both-at-once-the-processor)) | ESTIMATE |
| Slow fading, 1 Hz | 0.7 dB behind Python (0.0 to 1.4). **The 0.5 dB aimed at are not shown there** ([why](REVIEW_QUESTIONS.md#8-slow-fading-why-c-lies-behind-python)) | SIMULATION |
| Detector that stops at ±300 kHz | 0.7 dB (0.6 to 0.8), at ±100 kHz 1.9 dB (1.8 to 2.1), paired, 300 bursts a level ([why not 3 to 4](REVIEW_QUESTIONS.md#1-saturation-at-300-khz-why-31-to-39-db-in-phase-2-and-about-05-db-in-phase-3)) | SIMULATION |
| Durations, all included | text 30 s, position 18 s, long telemetry 23 s, the ordinary try first in each ([why](REVIEW_QUESTIONS.md#5-how-long-a-transaction-should-be)) | SIMULATION |
| Other people's bursts | deaf while following them, 73 % of the time on a channel full of them. An own burst that begins meanwhile is lost ([what it means](EARLY_REJECTION.md)) | SIMULATION |
| Early rejection | a proposal with limits, **not implemented** | – |
| Everything that needs a radio | [what is shown and what is assumed](REVIEW_QUESTIONS.md#9-what-is-shown-and-what-is-assumed) | open |

## What to take

| File | Lines | What |
|---|---:|---|
| `native/lrd50.h` | 217 | all types and doors |
| `native/lrd_rx.c` | 794 | receiver: samples in, one event a block out |
| `native/lrd_code.c` | 242 | known sequences, CRC, sender |
| `native/lrd_msg.c` | 264 | text, positions, telemetry |
| `native/lrd_link.c` | 112 | the transaction |
| `native/lrd_tables.h`, `lrd_text_tables.h` | generated | `python native/build.py` |
| `integration/lrd_svc.c`, `.h` | 347 | the service for the two tasks |
| `integration/trial.py` | | the three places the trial patched, as exact text |

No heap, no floating point, no 64-bit arithmetic in the sample path, no static state outside the service.

**Review order and what is ready for it:** [REVIEW_QUESTIONS, part 7](REVIEW_QUESTIONS.md#7-what-s7-can-review-now). **Proposed build:** `k9-tight-static` of `trial.py` (`DEPTH=48`, `PACK=1`, `LRD_STATIC`).

## Where it hooks in

| Place | What | Watch out |
|---|---|---|
| `drivers/modem/hrc7000/hrc7000_air.c`, `rx_samples()` right after the ordinary modem | `lrd_svc_samples(samples, 256, gap_half, sample_time)` | in a `noinline` function of its own: an earlier form without it took 12 of the 20 usable bytes of the `dmr` stack |
| the transmitter's supply of dibits | `lrd_svc_tx(buffer, 132)` while `lrd_svc_busy() == 2` | fewer than asked for means: the burst ends here |
| the receiver's close | `lrd_svc_closed()` | or LRD can never give its memory back when no samples come |
| `radio` task's poll | `lrd_svc_poll(now_ms)` | at least every 60 ms, or the answer comes late. After each: `lrd_svc_take()` until it says no. From the task's main loop, not from `radio_m17_poll`: there only 4 B of stack are between LRD and the task's deepest chain |
| the ordinary receiver | `lrd_svc_heard_normally(pair, number, bits, nbits)` | the message packed exactly as its sender would pack it for LRD, or its repeat is shown twice |
| the ordinary sender | `lrd_svc_normal_over(now, number, confirmed, on_air)` | |
| `m17link_apps/m17l_pool.h` | one more owner, `M17L_POOL_LRD` | only if the memory is lent, and then HD DATA is refused while LRD listens. The proposed build has 3.3 KB of its own and leaves the pool alone |
| build | `CONFIG_M17LINK_LRD`, off everywhere | |

## What the firmware must guarantee

1. **Every lost block is reported.** One block missing without a word loses the message about every second time with a strong signal, and most times with a weak one. Up to 2 s missing and reported cost next to nothing.
2. **The gap's length is right to a sample.** The service takes it from the time stamps. Unknown length: the burst is given up, on purpose.
3. **The answer starts 550 ms after the burst, −70 to +90 ms.** Outside that window it is not heard. Keying time counts. The sender's receiver may come back late: give `lrd_svc_poll()` and `lrd_svc_samples()` the same clock and the window is put right.
4. **Message number:** its lowest 5 bits are the `number` field of the message, the other 3 only in the tag. Count modulo 256 per pair of radios. After a restart it may begin anywhere: repeats are told by content, too.
5. **Register changes** (deviation, AFC, filter) are S1's and S7's. The prototype assumes ±300 Hz deviation at the outer tones and AFC off while a burst is received. The reason: [HARDWARE_UNCERTAINTY](HARDWARE_UNCERTAINTY.md).
6. **Deviation:** the four tones stand at ±100 and ±300 Hz, sent as 96 equal dibits each through the ordinary 4800/s path.

## Answers to S7's questions

| Question | Answer | Basis |
|---|---|---|
| Cost of pauses in which the key is looked at | see the table: 100 ms every 5 s next to nothing, every 1.5 s about 0.3 dB. The receiver needs not know about them | SIMULATION. **That the radio can switch to its receiver or read the key in such a pause is not shown.** S1 or S7 must |
| K = 7 with the code that is there | possible, see the comparison: FP3.1's own function in two blocks loses 0.8 dB. A K = 7 decoder inside LRD loses about 0.2 dB and saves decoding time, but no RAM against the proposed K = 9 | SIMULATION, BUILD |
| RAM with everything | [RESOURCES](RESOURCES.md) | BUILD |
| Finder and modem under 30 % | 18 to 25 % on noise. With HD DATA coming in at the same time possibly more than 30 % | ESTIMATE |
| Does an LRD burst disturb ordinary M17? | no packet lost, nothing heard that was not sent | SIMULATION with FP3.1's own modem code; M17 packets, not HD |
| Deafness while another LRD burst is followed | up to 24 s; the ordinary modem goes on hearing. What it costs and a proposal: [EARLY_REJECTION](EARLY_REJECTION.md) | SIMULATION |
| After a burst cut by its sender | free again after 1.4 to 4.2 s | SIMULATION |

## State names

| S7's plan (C12) | Here |
|---|---|
| ACKNOWLEDGED | `LRD_CONFIRMED` |
| DELIVERY_UNKNOWN | `LRD_UNKNOWN` |
| TRANSMITTED | not reported apart: it becomes UNKNOWN when the window for the answer closes |
| never sent | `LRD_NOT_SENT` |

## Not done here

* No receive-side register sequence, no keying, no transmit lock: the service asks for the transmitter and expects to be cancelled.
* Radio-to-radio pairs need a 24-bit number each side knows (`lrd_svc_peers`, 8 of them). How it is agreed is open. It is **not a secret and no authentication**.
* Two stations that begin a burst at the same moment lose both. The ordinary channel check comes first; LRD itself is far below what it can hear.
* Broadcast without confirmation is possible with the same waveform and has no plan.

## Before an image for a radio (S7's gates)

G2: a recording that says whether the phase survives ([what to record](HARDWARE_UNCERTAINTY.md)). G3: flash, RAM and stacks as in RESOURCES, cycles measured. G4: 50 messages at 5 known levels. **None of these is met.**

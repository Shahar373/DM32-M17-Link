# Findings

Severity as in the assignment: CRITICAL invalidates a primary conclusion or makes it impossible to build; HIGH materially changes performance or feasibility; MEDIUM to be corrected before implementation or measurement; LOW documentation.
Paths: `SL` = S2 `research/lrd/signal-lab` at `493fc9f`; `HW` = S1 `research/lrd/hardware` at `dd8d7de`; `RF` = RadioFoundry at `56417e3`. All reproductions are in `scripts/`, seeds in [INDEPENDENT_EXPERIMENTS.md](INDEPENDENT_EXPERIMENTS.md).

**CRITICAL: none against the pinned evidence.** F-01 with F-02 becomes critical for LRD-M, and for LRD-M only, the day the line test fails.

## HIGH

### F-01 The property everything rests on is unmeasured, and the agreement of S1 and S2 is not evidence for it
* Where: `HW/tools/path_model.py:43`, `SL/src/lrd/radio.py:155`; `SL/RESULTS.md` "The condition"; `SL/results/rate_check.csv`.
* Evidence: both simulators compute `angle(x[n]·conj x[n-1])`. That detector keeps whole turns by construction, at any rate. Upstream documents no detector type for the FD6818.
* Impact: LRD-M's 23 dB at equal time hold if the chip does the same; otherwise about 13 dB remain, by LRD-L.
* Resolution: the line test, [VALIDATION_PLAN.md](VALIDATION_PLAN.md). Until then every LRD-M figure carries "if the detector is sound". The authors do say this; quotations must too.
* Confidence high. **Hardware needed.**

### F-02 Ordinary detectors that do not saturate also destroy LRD-M; neither session tested one
* Where: `SL/RESULTS.md` "The discriminator must not saturate"; `SL/HANDOFF.md` Q2; `HW/BENCH_VALIDATION_PLAN.md`.
* Evidence and reproduction: `exp_detectors.py`: sine curve 7.6 to 9.7 dB at 384 kHz and total failure at 24 kHz; XOR 12 to 16 dB; cross product without limiter fails. `probe_s2.py detector`: S2's own receiver confirms 0 of 20 at 24 dB-Hz behind a sine detector and
  90 % only at 34. `probe_s2.py linear`: LRD-L 40 of 40 behind the same detectors at 31.
* Impact: the question "does it saturate?" is too narrow; a chip can pass it and fail. LRD-L is insensitive, which raises its value.
* Resolution: replace Q2 by the line width; add these detectors to S2's stress list. Confidence high. Hardware needed to know which one it is.

### F-03 The transmitter cannot send ±100 Hz; it sends about 87 to 114 Hz, and 108 Hz on the radio upstream measured
* Where: `RF/drivers/modem/hrc7000/hrc7000_air.c`, `scale_byte`; `RF/docs/spec/m17.md` 6.3 (27.0 Hz a step at 434 MHz); `SL/RECOMMENDATIONS.md` "Transmit deviation"; the step itself is in `HW/SIGNAL_CHAIN.md:64`.
* Reproduction: `exp_deviation.py`; `probe_s2.py deviation`: at 108 Hz the 60 ms text burst drops from 92 % to **0 of 30** at 20.5 dB-Hz and to 57 % at 22; 30 ms from about 92 % to 70 % at 21.
* Impact: LRD-M 60 ms does not work as specified on such a radio; 30 ms loses about 1 dB.
* Resolution: the receiver estimates the spacing, or tests a few; a receiver told 108 Hz recovers everything (93 to 100 %). S2 already found that a scale can be read from the signal to 1 %. Rerun the headline points with 87 to 114 Hz.
* Confidence high for the mechanism, medium for the Hz on the owner's radios. Hardware needed for the value, not for the fix.

### F-04 8.7 KB is not the memory of the receiver that produced the results
* Where: `SL/experiments/e13_analysis.py`, `resources()`; `SL/src/lrd/modem.py`, `close()`, `track()`, `listen()`; `SL/HANDOFF.md` "written the way a radio would work".
* Evidence: 33 carrier states budgeted, 89 used; up to 7.7 KB of past samples and 1.4 to 3.1 KB of tone energies missing; the tail-biting sliding decoder of the budget was never run. [EMBEDDED_REVIEW.md](EMBEDDED_REVIEW.md).
* Impact: 11 to 13 KB likely, about 20 KB literally. "Fits in 9.0 KB" is unproven. Not fatal: 7.9 KB blocks can be lent.
* Resolution: S2 reruns a strictly forward receiver with the buffers it claims; S1 names the block to lend. Confidence high on what is missing, medium on totals. No hardware needed.
* **Status after S2's phase 2 (`db4fbde`): largely answered.** Its fixed-point forward receiver keeps 6.5 KB (30 ms) or 7.5 KB (60 ms) and works; on fresh seeds it is 0.5 to 0.75 dB worse than the published receiver (`probe_s2_phase2.py`). Still open: text
  output, exchange state, a build inside the image. The published thresholds belong to the larger receiver; for the one that fits add 0.75 dB.

### F-05 "Up to 100 characters" is met for ordinary text only
* Where: `SL/RESULTS.md` "Text and position" ("all of these did"); `SL/src/lrd/packet.py`, `pack_text`.
* Reproduction: `exp_payload.py`: of 20 own messages of exactly 100 characters 9 fit the largest burst; none of those with coordinates and numbers, rare words, links or a list.
* Impact: the product requirement is not guaranteed. The rest is refused by the encoder, never sent cut.
* Resolution: state the requirement as "ordinary text", show remaining space in the editor, retrain on radio-like messages, let the encoder also try the 5-bit pages. Confidence high. No hardware.

## MEDIUM

### F-06 The plan misses 30 s when the clock starts at "send"
* Where: `SL/src/lrd/exchange.py`, `_mf` and `DEADLINE_S`; `RF/drivers/modem/hrc7000/hrc7000_air.c` key-up; `RF/docs/spec/m17.md` channel access.
* Evidence: 29.81 and 29.87 s from the first tone, plus 0.12 s of key-up, plus 0.2 s of channel access on average: 30.1 to 30.5 s.
* Resolution: 0.7 to 1 s less data. Costs nothing measurable (`probe_s2.py shorter`). A normal attempt first costs about 1 dB with 30 ms tones. Confidence high. No hardware.

### F-07 A DC filter in the RF chip may cut a notch into the signal
* Where: `RF/drivers/rf/fd6818/fd6818.c:45`, `fd6818_setup_b.c:37,44` (`0x7E = 0xB03F`), `RF/docs/spec/hardware-dm32.md:1206` (`0x3D` = 0 on set-up B). Not mentioned by S1 or S2.
* Reproduction: `probe_s2.py notch`: 60 ms at 23.5 dB-Hz falls to 83 % (15 Hz notch) and 42 % (60 Hz) when the radios are within 40 Hz; 30 ms hardly suffers.
* Resolution: receive 500 Hz off tune on purpose; test both ways. Confidence: medium that it exists. **Hardware needed.**

### F-08 The best existing alternative is missing from the headline
* Where: `SL/RESULTS.md` "The answer"; the figure is in `SL/BASELINE.md:35`.
* Evidence: S5's robust frame: 39.9 dB-Hz confirmed, in seconds, on known receiver behaviour. Against it LRD-M gains 19 dB and LRD-L 9.6.
* Resolution: quote it beside FP3.1. Confidence high.

### F-09 S1's 16 to 19 dB compare unlike things
* Where: `HW/RECOMMENDATIONS.md`, first paragraph and candidate 1; `HW/WAVEFORM_FEASIBILITY.md:32`.
* Evidence: 5 % of raw bits wrong, uncoded, against half of M17's coded packets.
* Resolution: withdraw as a gain; keep 28.8 and 25.3 dB-Hz as raw-error levels, which agree with ours to within 1 dB. Confidence high.

### F-10 The proposed decisive test is needlessly hard, and noise-only records cannot pass anything
* Where: `SL/HANDOFF.md` "The decisive test" (25 dB-Hz, -143 dBm); `HW/BENCH_VALIDATION_PLAN.md` steps 1 and 7.
* Reproduction: `exp_noise_test.py`, `linetest.py`.
* Resolution: the line width at 35 to 40 dB-Hz, 12 s. Confidence high in simulation. **Hardware needed.**

### F-11 A 25 s transmission is outside today's protection limits
* Where: `RF/core/radio/radio_sm.c:120` (`M17_MSG_MAX_TX_MS` 2,500).
* Impact: needs a new limit, reviewed as a safety check, plus heat and drift at the power used. Confidence high. **Hardware needed** for heat and drift.

### F-12 The channel: long, deaf and unheard
* Evidence: 30 s a message; other radios cannot sense an LRD-M burst; the receiver ignores others for up to 26 s after an opening. Two bursts of equal level on one carrier: 47 % get through; 6 dB stronger or 400 Hz apart: all (`probe_s2.py collision`).
* Resolution: run the finder before sending; random carrier offsets of a few hundred Hz would help, and avoid F-07. Say in the product that this mode is for few users. Confidence high.

### F-13 AFC and level control are assumed away
* Where: `SL/ASSUMPTIONS.md` A3; `RF/drivers/rf/fd6818/fd6818_setup_b.c:19` (`0x73 = 0x6681`: AFC on, ±550 Hz, by the BK4819's map). Register 0x4B is never written.
* Resolution: read 0x73, 0x4B, 0x48 on both radios. S1's phase 2 image reads 0x73 and 0x48 but **not 0x4B**. Confidence medium. **Hardware needed.**

### F-14 Free stack: 512 or 676 bytes
* Where: `HW/RESOURCE_BUDGET.md:19` against `firmware/stack_floors.json` (`dmr`).
* Resolution: one build with the stack check. Until then do not plan on that task. Confidence high that they conflict.

## LOW

| | Where | Finding |
|---|---|---|
| F-15 | `SL/results/` | no steady signal above 25 dB-Hz was ever run for LRD-M. Run here at 35 to 95 dB-Hz: 384 of 384. Closed |
| F-16 | `SL/RESULTS.md` "False events" | "0 of 180" and "0 of 72" add three different receivers; 60 and 24 for the DM32 |
| F-17 | `SL/RESULTS.md` "The answer" | 99 % column is extrapolated; other curve shapes move it by up to 1.4 dB |
| F-18 | both, internal rate sweep | an identity of the model, not evidence about the radio |
| F-19 | `SL/src/lrd/packet.py`, `pack_position` | above 4,600 m reports 4,600 m; 8 % battery reads 0 % |
| F-20 | `HW/BENCH_VALIDATION_PLAN.md:10` | recording "over USB": the radio has no USB data port. Corrected in S1's phase 2 |
| F-21 | `SL/src/lrd/exchange.py`, 30 ms plan | the answer is the weak link of 30 ms tones (1.6 dB for a way back 3 dB weaker); the 30 ms position burst lies 4.3 dB above its bound. Known to S2; worth fixing |
| F-22 | `SL` train and test split | near-copies between the parts not removed; F-05 shows the practical effect |

## Suspected and not confirmed

Hidden 3 dB or wrong noise bandwidth; reused noise; receiver given timing or carrier; look-ahead candidate choice (no effect); S1's non-orthogonal spacing (0.1 to 0.2 dB); FP3.1 made to look bad (the opposite); false confirmations.

# Phase 3: S2 `1ee6e93`, S1 `5c93e880`

`P3` = S2 `research/lrd/signal-lab/phase3`. Context and figures: [PHASE3_REVIEW.md](PHASE3_REVIEW.md). **CRITICAL: none.**

### F-23 HIGH. The same words under the same number are confirmed and never shown
* Where: `P3/native/lrd_link.c`, `lrd_link_received()`: entries of `seen[]` never age. `P3/docs/ARCHITECTURE.md:44` and `INTEGRATION_HANDOFF.md:59` say a restarted radio loses nothing.
* Reproduction: `service_defects.py`, HOST: message received, 6 h pass, same words and number again: answered, not shown. 96, 176 and 448 bits.
* Impact: a false delivery with certainty when a radio that was restarted sends the same words as before under the same number, "OK" as first message of the day for instance, and the other heard fewer than eight others since. Also after 256 messages.
* Resolution: age limit of 60 to 90 s, longer than any repeat of one message; and a random first number. A test that repeats after the limit. No change of the signal, no radio needed. Confidence high.
* **Must be repaired before the code runs in any radio that answers or shows text.**

### F-24 MEDIUM. An answer that could not be sent stays due for 28 s
* Where: `lrd_svc.c`, state after `lrd_link` asks for the transmitter; same script, `stale`.
* Impact: own messages refused for 28 s; if the transmitter becomes free later, 144 tones (2.9 s) that nobody can hear, on a channel somebody may be using.
* Resolution: drop the answer 100 ms after it was due.

### F-25 MEDIUM. A burst that cannot end before the deadline is begun
* Where: `lrd_link_send()` checks nothing when `normal_first` is false; the check exists only after an ordinary try. Same script, `deadline`: 10.0 of 23.4 s sent, result UNKNOWN.
* Resolution: refuse with NOT_SENT, by the same test that follows an ordinary try.

### F-26 LOW. Two promises to the firmware are written too loosely
* "Poll at least every 60 ms": with 60 ms of keying the answer is up to 112 ms late, the window ends at 90. Write 32 ms, or let the service subtract the keying time. FP3.1 polls every 25 ms.
* A gap flag whose stamp lies 1 µs before the expected one costs the burst. Treat up to a few samples of negative gap as none.

### F-27 MEDIUM. The sender's side exists only as doors
* The trial links `lrd_svc_tx` and calls it from nowhere in the keying path. Stack, timing of the answer, channel access, transmit limit and the PTT during 24 s are therefore neither built nor shown. Receive-only work does not need it.

### F-28 MEDIUM. The carrier test mostly says "undecided" where it should say "failed"
* Where: S1 `MEASUREMENT_PLAN.md`, "What counts as passed in A7"; `lrdlab/decide.py`. `carrier_rule.py`: unsound receivers never pass, but at 30 dB-Hz most give no line and hence no verdict.
* Resolution: the rule in [PHASE3_REVIEW.md](PHASE3_REVIEW.md), 10; level 28 to 34 dB-Hz; name the carrier beforehand and watch it with the RSP1B.

### F-29 MEDIUM. S1 and S2 differ on a 0.1 Hz corner: 1.4 dB against 7.1 dB
* Where: S1 `WAVEFORM_FEASIBILITY.md:44`, `MEASUREMENT_PLAN.md:34`; S2 `P3/docs/HARDWARE_UNCERTAINTY.md`, table. S2's figure is for the receiver that would be built. S1's decision table reads too kindly until corrected.

### F-30 MEDIUM. The processor sum uses too small a modem and passes 30 % with HD DATA
* Where: `P3/docs/REVIEW_QUESTIONS.md` 224 ff. The 8.5 % was measured on an older modem with the P25 profile. By `cycles.py` today's M17 profile takes about 10.6 %: search 24.6, decoding 27.0, with HD DATA 40 to 43 %.
* Resolution: S7 decides whether its gate includes HD DATA; if so, the search pauses while an HD frame is decoded, or the gate changes openly. `rx_load` in the prototype.

### F-31 LOW. What the false-event figures cover
* Correct arithmetic. But k9-tight alone has 4,500 exchanges (below 6.7 in 10,000), and no experiment repeats a message later, so F-23 could not show.

### F-32 LOW. The C receiver is 0.7 dB behind Python in 1 Hz fading, and it is not chance
* `paired.py fade`, 2,500 bursts: 0.72 dB (0.32 to 1.09) for k9-tight. With S2's two changed limits 0.20 (-0.17 to 0.56). Quote k9-tight's own figure for moving stations, not Python's.

### F-33 MEDIUM. The scale of the samples must be right to a few percent, and nothing sets it
* Where: `LRD_TURN`, one constant for all radios; `P3/docs/HARDWARE_UNCERTAINTY.md`, table. `paired.py other`: 5 % low 2.1 dB, 5 % high 1.0 dB, 10 % low 5.7 dB; the sender's 10 % adds 2 dB of its own.
* Impact: tolerances of radio and sender that point the same way cost 4 dB or more, half of the lead over LRD-L. S2 names the need to calibrate, but its figure for "5 % high" (0.1 dB) comes from 40 bursts a level.
* Resolution: measure counts per Hz of each radio with two carrier offsets (part of S1's carrier step), keep it per radio, aim at 2 %. Or let the receiver try three scales. **Hardware needed for the value.**

## Earlier findings after phase 3

| Finding | Now |
|---|---|
| F-01, F-02 detector unmeasured | **open, hardware.** The lab judge lets no unsound detector pass (F-28 for the wording) |
| F-03 deviation in steps | smaller by design: tones at ±100 and ±300 Hz, but 10 % off costs 2 dB (F-33). The Hz a step on the owner's radios stay open |
| F-04 memory | **closed** by a build, reproduced |
| F-05 100 characters | open as a product statement: "ordinary text" |
| F-06 30 s | partly: the deadline is kept after an ordinary try, not without one (F-25) |
| F-07 notch, F-13 AFC | **open, hardware**; now the largest known risk (F-29) |
| F-10 test level | mostly taken over by S1; F-28 remains |
| F-11 transmit limit, F-12 channel | open; F-12 is now measured, see occupancy |
| F-14 stack | **closed** for the receiving side; F-27 for the sending side |

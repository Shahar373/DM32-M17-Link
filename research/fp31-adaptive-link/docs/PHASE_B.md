<!-- SPDX-License-Identifier: MIT -->
# Phase B: listening, services, and evidence without hints

2026-12-24. **HOST and SIMULATION. Nobody has listened yet, nothing was sent, no radio was touched.** Phase A's [results](RESULTS.md) are unchanged. Objectives: [OBJECTIVES.md](OBJECTIVES.md).

## In short

1. **Automatic codec switching stays "no".** The Phase A objective could not have shown otherwise; under quality-aware objectives there is something to win (at most +17 %), and no tested rule passes AR-2 and AR-3.
2. **The next number needed is a person's**, not a simulation's: long range's word score over HD's. Near 81 % the two fixed modes break even.
3. **Falling back to text and position is worth having, as an offer.** With long-range voice, 81 % of turns are understood by voice alone and 88 to 89 % with the fallback; with HD voice 61 % and 83 to 87 %.
4. **Only the peer can tell me that my voice fails.** Silence must never take voice away.
5. **Robust data works without the hint.** At equal tries it reaches 6 to 7 dB lower than FP3, at equal airtime 3 to 6 dB in steady noise and **about nothing in slow fading**.
6. **Recognition was less safe than Phase A said:** two-level signals open about 25 false calls an hour under its rule. A tighter opening limit brings 992 false openings in 82 hours down to 1. No mode was taken for another in 102,532 calls.

## Audio Lab and owner pilot

[Quick start in Hebrew](../audiolab/README_HE.md) · [codecs](../audiolab/CODECS.md). Commit `ea23da82d95cb4d197c5fd877dc370943947045e`. All four codecs run from pinned sources and match their references bit for bit; IMBE 4400,
Codec2 3200 and 1600 are the radio's own code, MBE 2400 is a host build that no DM32 image contains. The pilot is one listener: exploratory, never a basis for a decision.
Formal test: [HEBREW_WORD_TEST_V2.md](HEBREW_WORD_TEST_V2.md).

## Robust data without a hint

A burst is four equal blocks; each starts with a 40 ms word of 192 known two-level symbols that also says what follows and whether it is new. The receiver looks for five such words at every sample, all the time.
It assumes only the pair's session number. Text = 80 bytes, 2.1 s; position 0.8 s; answer 0.3 s. Each point: 120 bursts or 100 exchanges, random offset to 600 Hz and clock error to 20 ppm.

| | |
|---|---|
| False openings, 14 hours of noise, random symbols, voice of three kinds, tones | 8 in all (0.6 an hour) at the threshold .40; none on noise in 2 h (under 1.5 an hour). A false opening costs a decoder run, not a message |
| Wrong frames accepted from those inputs | 0, even at threshold .30 with 14,890 openings |
| Wrong frames accepted from real bursts | **1 of 147,000** (fading 1 Hz). CRC-16 alone is not enough: a text needs a check over the whole message; 4 of its 84 bytes are free for one |
| Missed bursts, 4 blocks, steady | 0 to 1 % at 39 dB-Hz, 1 to 5 % at 38, a third to a half at 37. The frame fails before the search does |
| Time to acquire | 43 ms at the median; 95 % within 0.24 s for a position at 39 dB-Hz; one lost block of a text costs 0.52 s |
| After missed blocks or bursts | the next block opens again; soft sums are kept for 20 s, so tries add up |

C/N0 for 90 %, dB-Hz (lower is better). FP3 is the published curve plus the chance to see its sync, and its sender is assumed to know what is missing, which flatters it.

| | steady: delivered | confirmed | 1 Hz fading: delivered | confirmed | 10 Hz: delivered |
|---|---|---|---|---|---|
| Text, robust, 1 / 4 tries | 41.7 / 38.6 | 41.7 / 39.9 | 47.2 / 42.2 | 48.5 / 42.7 | 51.1 / 45.3 |
| Text, FP3, same tries | 47.6 / 45.7 | 47.7 / 45.8 | over 52 / 49.0 | over 52 / 50.4 | over 52 |
| Text, FP3, **same airtime** | 44.9 / 44.6 | 44.9 / 44.7 | **45.7** / 42.5 | **46.9** / 43.0 | 51.7 / 48.7 |
| Position, robust, 1 / 4 tries | 41.0 / 38.4 | 41.0 / 39.9 | 45.7 / under 40 | 47.7 / 41.8 | 48.8 / 44.9 |
| Position, FP3, **same airtime** | 45.0 / 44.6 | 45.5 / 44.8 | 46.0 / 42.4 | 48.4 / 44.8 | 51.9 / 48.7 |

* In 1 Hz fading one robust text loses to FP3 with the same airtime: many short tries meet more of the fading than one long burst. **Short tries spread over time are worth as much as coding there.**
* The answer is the weak spot. With the way back 6 dB weaker, everything arrives at 42 to 44 dB-Hz and **nothing is confirmed**. It must read "no confirmation", never "failed".
* **The hinted result of Phase A stays as it was** ([data_frames.csv](../results/data_frames.csv)) and is the upper bound *for a receiver built on the radio's framer*. The receiver here does not use the framer and is
  slightly better (text, 4 copies, 90 %: 41.7 against about 42.4), so that number does not bound it.
* Price: five correlators at 8 kHz, about 12.8 million multiply-adds a second in floating point, and 2.2 KB of soft values. **Not shown to fit a DM32.** One shared word and a two-stage search would be the first savings.

## Service A: recognising the mode

New seeds: 108,000 transmissions of our modes in nine difficult conditions, and 28,000 inputs (82 hours) that are none of them ([recognition_hard.csv](../results/recognition_hard.csv)).
Late entry, no header used. The three errors have different denominators and are never added up. Upper bounds are one-sided 95 %.

| Rule for opening | wrong class, of those decided | missed: whole calls at or above the 90 % point | missed: all nine conditions | false openings, other inputs |
|---|---|---|---|---|
| 2 frames agree in mode and place (Phase A) | 0 of 102,972 (under 2.9e-5) | 42 of 60,000 (under 9.1e-4) | 4.7 % | **992 in 82 h** |
| 3 agree | 0 of 101,950 (under 2.9e-5) | 54 (under 1.1e-3) | 5.6 % | 10 |
| **2 agree, and few repaired bits** | 0 of 102,532 (under 2.9e-5) | 43 (under 9.2e-4) | 5.1 % | **1** (under 0.06 an hour over this mix) |

* **Phase A's rule fails on two-level signals:** 24 to 28 false calls an hour on random two-level symbols and on our own robust data, whichever sync word the data uses. Chance voice-sync patterns pass the CRC-6 with 23 to 29
  repaired bits, where the limit is 34. On M17 voice, noise, four-level symbols and tones it had 0.1 to 0.5 an hour.
* **Remedy:** to *open* a call allow at most 22 repaired bits for Codec2 1600, 45 for MBE 2400, 40 for HD; to follow it keep the old limits. The limits were set on 24 other pieces of signal, not tuned on this run.
  It costs calls only under the threshold: MBE 2400 1 to 4 dB below its 90 % point is missed in 55 % instead of 48 %, Codec2 1600 in 63 % instead of 60 %.
* **Misses are where they should be:** 11 to 63 % at 1 to 4 dB under the 90 % point, 0.3 to 3.3 % when only 3 to 10 frames are sent, 0.9 % for Codec2 1600 with offsets to 2 kHz, at most 0.2 % elsewhere (late entry, clock error to
  100 ppm, a co-channel signal 3 to 9 dB down, 10 Hz fading, a jammed header, right after another mode).
* **The header alone** ([recognition_header.csv](../results/recognition_header.csv)): 900,000 headers with 15 to 50 % wrong channel bits; 16 accepted wrongly, 1 of them naming a voice mode we know. At 20 % errors the bound is 3.2e-5 a header.
* Per single condition and mode the bound on a wrong class is 7.5e-4 or more: 1e-4 (AR-4) is shown for the mix, **not for each condition**. And all of it is the modem code on a computer. **This does not make a receiver ready**; steps 3 and 6 of the
  [hardware plan](HARDWARE_PLAN.md) do.

## Service B: an advisor

It shows "use long range" or "HD is fine" and changes nothing. From the peer's report on my last turns; no fresh report, no advice. 25 scenarios, 65,000 turns ([service_advice.csv](../results/service_advice.csv)):

| Advice from | "HD is fine" was right | HD-worthy turns that got it | "use long range" though HD was fine | no advice | changes in 10 min |
|---|---|---|---|---|---|
| the peer's report, 2 clean turns | 83 % | 52 % | 25 % | 16 % | 5.6 |
| the same, 3 clean turns at 1 % | 86 % | 43 % | 30 % | 16 % | 3.6 |
| my own reception (counterexample) | 60 %; **0 % in the 6 dB asymmetry** | 77 % | 21 % | 5 % | 7.9 |

It is good where the link is steady, asymmetric or drifting (88 to 100 % right) and poor near a threshold and with 60 s steps (0 to 49 %). Without reports it is silent, as it should be.

## Service D: text and position when voice fails

Voice in one fixed mode, so that nothing else acts. A turn is unusable when under half its seconds are usable. States: voice, doubtful, **unknown** (two turns of mine unanswered), **voice unusable** (the peer said so),
**nothing confirmed** (two exchanges without an answer). The peer's word fits into 4 bits: which of my turns it heard last and whether that was usable; so it can also say "not your last one".

Long-range voice, 26 cases of 40 conversations each, 66,000 turns ([service_fallback.csv](../results/service_fallback.csv)):

| Rule | found after, median / 95 % | episodes missed | good voice replaced | voice back after, median | turns that got through |
|---|---|---|---|---|---|
| voice only | | all | 0 | | 80.9 % |
| **1 bad report** | 18 / 39 s | 16 % | **9.9 %** | 19 s | 89.5 % |
| **2 bad reports** | 34 / 50 s | 51 % | 2.4 % | 18 s | 88.2 % |
| 2, and 2 good answers to return | 33 / 49 s | 50 % | 4.4 % | 35 s | 88.4 % |
| 2, silence replaces voice | 34 / 50 s | 51 % | 5.7 % | 18 s | 88.3 % |
| my own reception (counterexample) | 22 / 51 s | 67 % | 1.2 % | 18 s | 85.6 % |
| knows the truth | 0 | 0 | 0 | | 95.8 % |

* **No rule is good enough to act alone.** Turns last 3 to 12 s and news comes with the peer's turn: 18 s is about one round. Hence: after 1 bad report *offer* text beside voice; after 2 say "voice unusable" and put text first.
  The user presses; voice is never locked.
* **Silence.** The first version took two unanswered turns for failure. With one direction dead that took away good voice for good, since the hearing side never talked back in a mode that carries a report. Now silence shows
  "unknown", a text goes out *beside* voice, and data frames carry the peer's word too. A peer who only listens then costs one short text in every third turn, and no voice.
* **"Nothing confirmed" is not "nothing arrived".** In 81 % of the turns with that display the text did arrive (almost all with one direction dead). In total loss it was 4 %. The radio cannot tell the two apart, so it must say what it knows.
* **Voice failure does not mean data works.** When long-range voice is unusable a text arrives in 78 % of turns, by case: 74 % shadowing, 72 % bursts, 100 % steady weak signal, 3 % complete loss, 0 % one direction dead. In 4.2 % of all
  turns nothing gets through at all; that is shown as total loss (PD-62).
* Missing reports: with half of them lost 2 bad reports miss 76 % of episodes; with all lost only silence is left, 83 %. Reports one turn late: 80 %.

**Position.** Sent only if the user has switched sharing on; else nothing leaves the radio and the display says "no consent". A fix older than 90 s (the gateway's own limit) is not sent: 12 % of turns in the outage model.
Its age counts from the fix, not from arrival, and all copies carry the *same* fix, or they could not be added. 95 % arrive under 66 s old; 0.15 % turn stale on the way and must be shown so.
2.1 % arrive without the sender learning it. No voice is recorded or sent later (PD-61).

The fast data model behind this agrees with whole waveforms within 0.17 for delivery, but at 10 Hz fading under 46 dB-Hz it is far too kind; no scenario goes there ([service_check.csv](../results/service_check.csv)).

## A framework for measured quality

`alink/quality.py` keeps seconds by mode and loss, so a new curve needs **no new simulation**: put a file into `curves/`, run `python bench/quality.py value`. Each curve says what it is: hypothetical, machine, pilot or
measured_human, and every row of the result repeats it. The word test's result converts itself (`bench/quality.py wordtest`); under ten listeners it can only become "pilot".
**There is no measured_human curve today.**

Mean of 24 scenarios, against the best fixed mode under each curve ([quality_value.csv](../results/quality_value.csv)):

| | machine recogniser | long range 60 % | 80 % | as good as HD | pleasantness |
|---|---|---|---|---|---|
| fixed HD | **best** | **best** | **best** | −24 % | **best** |
| fixed long range | −18 % | −26 % | −1 % | −7 % | −33 % |
| a person, no advice (assumed behaviour) | 0 % | −3 % | +5 % | −15 % | −6 % |
| a person with the HD-first advisor | −1 % | −4 % | +7 % | −11 % | −6 % |
| B, automatic | −6 % | −11 % | +5 % | −8 % | −14 % |
| HD-first rule, automatic | 0 % | −4 % | +7 % | −11 % | −5 % |
| bound | +11 % | +10 % | +17 % | 0 % | +9 % |

"As good as HD" includes Codec2 1600, which is then the best fixed mode. Facts that need no curve ([quality_facts.csv](../results/quality_facts.csv)), means:

| | usable time | HD kept where HD works | changes a minute | back to HD after | longest hole | turns through, with text (bound) |
|---|---|---|---|---|---|---|
| fixed HD | 60 % | 100 % | 0 | | 5.1 s | 96 % |
| fixed long range | 78 % | 0 | 0 | never | 4.3 s | 96 % |
| a person | 67 % | 72 % | 0.4 | 78 s | 4.9 s | 96 % |
| HD-first advisor | 73 % | 62 % | 0.9 | 28 s | 4.8 s | 96 % |
| B | 77 % | 39 % | 0.6 | 44 s | 4.4 s | 96 % |

The last column is the same for all: **a working text fallback levels out the difference in delivered information between voice modes.** What voice mode is chosen then matters for speech, not for whether a message gets across.

## Recommendations, updated

| Candidate | Before | Now |
|---|---|---|
| IMBE 4400 (HD) | GO | GO, **default** |
| Codec2 3200 | GO for compatibility | same |
| MBE 2400, strong code | CONDITIONAL GO | same; the condition is now sharp: 80 % go on, 60 to 80 % by hand and only if three tests hold, under 60 % stop |
| Codec2 1600, two-level | NO-GO now, arm of the word test | same; also the mode that is recognised least safely |
| Recognition (A) | GO to a bench prototype | GO to a bench prototype **with the tight opening limit**. Not "ready" |
| Advisor (B) | advise only | GO to a bench prototype, HD first, one line on the screen; no sound, no switching |
| Controller (C) | NO-GO | NO-GO. Look again only with a measured curve between about 70 and 90 % |
| Fallback (D) | not studied | GO to a bench prototype **as an offer**, with "unknown", "voice unusable" and "nothing confirmed" kept apart |
| Robust data | GO to a bench prototype | GO to a bench prototype; short tries spread in time, a check over the whole message, and first of all its cost on a DM32 |

**Next experiments, in order:** 1. the owner's 10 to 15 minutes in the Audio Lab; 2. word test, first ten listeners; 3. acquisition in fixed point with its time on a DM32, transmitter inhibited; 4. the [hardware plan](HARDWARE_PLAN.md) from step 1.

## Tests and reproduction

```sh
python -m pytest -q tests                                                   # with and without the modem probe
python bench/blind.py messages && python bench/blind.py bursts noise        # 3 + 17 minutes on 4 cores; needs the probe
python bench/recognition_hard.py header 150 && python bench/recognition_hard.py 4      # needs the probe; 37 minutes
python bench/service.py check fallback advice                               # 5 minutes
python bench/quality.py                                                     # 3 minutes; "value ratio" alone: a second
cd audiolab && python -m s5lab.design                                       # power table
```

All seeded. Times are of this container with other work running.

## Limits

* The blind receiver is floating point on the host, with the radio's 8 kHz tap modelled; it never ran on a DM32. FP3's side is a model from published curves.
* Channels are flat fading and a drop in C/N0 stands for interference. People's behaviour at the switch is assumed, not observed. The user is assumed to follow every offer in D.
* "Usable" is a rule about frames. All curves are hypothetical or a machine's. MBE 2400's patent position and the licence of the `c2fx` tables are still open.
* No claim of distance.

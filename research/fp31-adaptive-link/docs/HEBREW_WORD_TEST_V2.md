<!-- SPDX-License-Identifier: MIT -->
# Hebrew word test, revision 2

A design with tools; **not run, and nobody has listened yet**. It replaces the *assignment, size and scoring* of [revision 1](HEBREW_WORD_TEST.md), which stays as it was. Question,
stages, minimal pairs and the predeclared criteria are unchanged.

## What was wrong with revision 1

| Demand of revision 1 | Words a listener would need |
|---|---|
| 4 codecs x (clean + 5, 10, 20 % x single and in bursts) + the original = 29 conditions, 60 words each, none twice | **1,740** |
| Words there are | 600 |

It also takes 5 hours of listening. A larger corpus does not help the listener, and 6 to 7 words per condition would. So the conditions are cut to those that a decision needs and
the rest becomes a second, optional experiment with other listeners.

## The two experiments

| | Conditions | Decides |
|---|---|---|
| **core** | original; each of the 4 codecs clean and with 10 % single losses; MBE 2400 with 20 % | every decision in the table below |
| **losses** (optional) | IMBE 4400 and MBE 2400: clean, 5 % and 20 % single, 10 % and 20 % in bursts of five | the shape of the loss curve for the simulation |

Each: **10 conditions x 2 lists x 30 words = 600 words, each once.** All 20 lists are heard by every listener; list *l* of listener *j* gets condition *(l + j) mod 10*. Over every 10
listeners each list meets each condition exactly once, and each of the four speakers (5 lists each) meets each condition equally often. Within a listener all words are shuffled over
conditions. Listeners therefore come in **tens**. This is complete for conditions and lists and incomplete only for word x condition within one listener, which cannot be otherwise.

## Work, people, power

| | |
|---|---|
| Listening | about 103 minutes in 10-minute blocks, 143 with breaks and instruction: **two sessions of 70 minutes** on two days |
| Listeners | **20**, native speakers of 18 or over (revision 1: 12) |
| Answers | 12,000; 1,200 a condition |

Simulated experiments (400 each) with random listeners, words, listener x codec and speaker x codec (standard deviations .5, 1.0, .25, .4 on the logit scale: **assumed**, to be replaced after
the first ten listeners). HD at 75 %, long range against it, 95 % interval over listeners *and* lists:

| Listeners | power at 5 points | at 10 points | half width | half width of the ratio near 70 % | coverage |
|---|---|---|---|---|---|
| 10 | 17 % | 58 % | ±9 | ±0.12 | 97 to 99 % |
| **20** | 34 % | **86 %** | ±6 | **±0.08** | 95 to 96 % |
| 30 | 44 % | 93 % | ±6 | | 96 % |
| 40 | 44 % | 95 % | ±5 | ±0.07 | 93 to 95 % |

More than 20 listeners buy little: with 20 lists the words and speakers become the limit. Revision 1's "12 listeners, 80 % power for 10 points" was too hopeful: it counted answers with a design effect of 2.

## Decisions: the criteria of revision 1, unchanged, and what it left open

| Finding | Consequence | |
|---|---|---|
| Clean long range has at least 80 % of HD's word score | long range goes on | as declared |
| Below 60 % | stop; robust data only | as declared |
| Codec2 1600 has at least 80 % of MBE 2400's score | reopen it | as declared |
| 10 % loss costs under 10 points, and 20 % over 20 | the 10 % rule stands; else repeat the simulation with the measured curve | as declared |
| **60 to 80 %** | **new, below** | added before any data exist |
| 80 % reached, but the interval goes under 70 % | ten or twenty more listeners, once, up to 40; then the estimate decides | new |

**Between 60 and 80 %** long range is neither approved nor dropped. It may go on **only as a mode chosen by hand, described as "understood less well than HD"**, and only if all three hold:

1. At equal received signal the words win: put the measured curve into the framework (`bench/quality.py wordtest`, then `value` and `ratio`). Long range must give at least 10 % more value than HD in
   the scenarios below HD's threshold (weak static, asymmetric 6 dB, gradual separation).
2. The field phrases (numbers, directions, places) reach at least 80 % of HD's score.
3. The mean effort score is at least 2.0 (the page asks from 1, "not understood even with effort", to 5, "no effort").

If one fails: robust data only. There is no third round. The default stays HD in every case.

## Running it

1. **Corpus.** Fill [corpus_template.csv](../wordtest/corpus_template.csv): 600 rows, lists 1 to 20, `EXAMPLE` rows are skipped. `accepted` holds other correct spellings, parted by `|`, fixed before the first listener.
   Forty phrases in [phrases_template.csv](../wordtest/phrases_template.csv), scored apart. **We supply no words**: they need a speaker of Hebrew and a frequency list with a licence.
2. **Recording and consent:** [RECORDING_HE.md](../wordtest/RECORDING_HE.md), [CONSENT_HE.md](../wordtest/CONSENT_HE.md). Recordings never enter Git.
3. From `audiolab/` (after the launcher ran once):

```sh
python -m s5lab.formal check   corpus.csv WAVS
python -m s5lab.formal session corpus.csv WAVS --listener 1 --part 1      # then the listener presses "continue" in the Audio Lab
python -m s5lab.formal review  questions.csv                              # spelling questions for two scorers, each a copy
python -m s5lab.formal analyse result.json --scored scorer_a.csv scorer_b.csv
```

* **Blind.** The listener sees a sentence with a gap; file names are random, levels are equal, one hearing (reloading the page would give a second; the listener is told not to). Condition and word stay in the sealed key. The operator must not look into the data folder. The
  scorers get only the word and what was typed, once per pair, in random order.
* **Spelling** by the fixed rules `he-norm-1` in [hebtext.py](../audiolab/s5lab/hebtext.py): vowel points, final letters and punctuation do not count; an extra or missing inner vowel letter or a
  homophone (ט/ת, כ/ק, א/ע ...) is *a question for the scorers*, never decided by the program. Two scorers, Cohen's kappa reported. Where they differ the answer counts as wrong; the lenient reading stands beside it.
* **Missing.** "I heard nothing" is an answer (empty: wrong). Skipped or never played is *missing*: left out, counted, and shown again counted as wrong. Over 5 % missing in any condition: repeat those lists
  with a new listener in the same row before deciding. A listener who stops is replaced, and may have the answers deleted.
* **Effort** from 1 to 5 on a random third of the words, so 20 a condition and listener: means with intervals, shares of each grade, and differences for the planned comparisons. It decides nothing alone.
* **Intervals** resample nothing: linear estimate with variance by listener and by list, t with the smaller number of groups. Four comparisons are planned and all are shown; the decisions rest on
  the estimates and on interval bounds as written above, not on p values.
* Under ten listeners the program prints **"confidence: NONE"** and refuses a decision. The owner's own pilot is another kind of session and never enters this analysis.

## Limits

Headphones, not the radio's speaker and noise (stage 2 and 3). MBE 2400 is a host build: no DM32 image runs it. Typed answers test spelling a little. Words in carrier sentences are easier than names. The phrases need their own sheet; the tools here score words.

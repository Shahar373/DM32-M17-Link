<!-- SPDX-License-Identifier: MIT -->
# Blinded Hebrew word recognition test

> Revision 1, kept as written. Its assignment cannot be carried out with 600 words; use [revision 2](HEBREW_WORD_TEST_V2.md). The decisions below still hold.

A design; not run. It measures what the simulation cannot: how many words people understand.

**Question.** At equal received signal, how many more words get through in long range than in HD, and how much is lost when both arrive clean?

**Stages.** 1: codecs only, by file. 2: the same files through a cable at set levels. 3: the field, steps 0, 4 and 8 of the [plan](HARDWARE_PLAN.md).

## Material

* 600 common Hebrew words of one to three syllables, in 20 lists of 30, balanced for frequency, length and first and last consonant. Half of each list in a neutral
  carrier sentence, half in short unpredictable sentences, so that context cannot fill the gap.
* Minimal pairs for what codecs lose: ס/ש, פ/ת, ב/ד, מ/נ, ח/ה.
* 40 field phrases (numbers, letters, directions, place names), scored apart.
* Four speakers, two women and two men, recorded clean with consent. No personal content.

## Conditions

HD (IMBE 4400), Standard (Codec2 3200), long range (MBE 2400), Codec2 1600, and the uncoded recording as a ceiling. Stage 1: 0, 5, 10 and 20 % frame loss, single and in runs
of five. Stages 2 and 3: at least four signal levels around both thresholds.

## Blinding and order

* A script outside the listening room gives each file a random code. Neither listener nor scorer sees mode, level or place until all answers are locked.
* Latin square: each listener hears every condition and no word twice. New order per listener, breaks every 10 minutes.
* In the field a sealed list sets the mode per transmission. The operator reads a code, not a mode. The two modes alternate within a minute, so that the channel is shared.

## Listeners and size

At least 12 native Hebrew speakers aged 18 or over, normal hearing by their own account, told that they may stop at any time; stored by number only. Sixty words per listener and condition give 720 answers.
For scores near 70 % and a design effect of 2, that finds a difference of 10 points with about 80 % power. A 5-point difference needs four times as many.

## Scoring

* Listeners type what they heard; one hearing, no replay. Spelling variants (with or without vowel letters, homophones such as ט/ת, כ/ק, א/ע where the sound is the same) count as right, by a list fixed beforehand.
* Two scorers work independently and report their agreement.
* **Primary:** share of words right. Secondary: phrases right, time to answer, effort from 1 to 5.
* Mixed logistic model with listener, word and speaker as random effects; 95 % intervals. Holm's correction for the planned comparisons: long range against HD, clean and at each level.

## Decisions fixed beforehand

| Finding | Consequence |
|---|---|
| Clean long range has at least 80 % of HD's word score | long range goes on |
| Below 60 % | stop; robust data only |
| Codec2 1600 has at least 80 % of MBE 2400's score | reopen it: it has 1.2 dB more |
| 10 % loss costs under 10 points, and 20 % over 20 | the simulation's 10 % rule stands; else repeat it with the measured curve |

Report every condition, the bad ones too. Until then no document may call the simulation's "usable" share intelligibility.

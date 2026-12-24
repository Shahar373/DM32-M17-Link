<!-- SPDX-License-Identifier: MIT -->
# Adaptive link research for FP3.2

Session S5, 2026-12-24. **HOST and SIMULATION only.** No radio was flashed, keyed or connected, and no production file imports this directory.

> **Phase B** (same day): [Audio Lab in Hebrew](audiolab/README_HE.md) · [results](docs/PHASE_B.md) · [five objectives](docs/OBJECTIVES.md) ·
> [Hebrew word test, revision 2](docs/HEBREW_WORD_TEST_V2.md). It keeps the answer below for switching, shows that Phase A's objective could not have decided for quality, tests
> text and position as a fallback, drops the hint from robust data, and **corrects one point**: point 5 below holds for the inputs it names, but two-level signals could open a false call, so opening needs a tighter limit.
> No person has listened yet. The rest of this page is Phase A as it was.

## Answer

**Do not build automatic mode adaptation for FP3.2. Build a long-range voice mode the sender picks by hand, which the other radio recognises by itself,
and a slow robust frame for text and position.**

1. **A fixed long-range mode is at least as good as any controller on the primary metric.** In 25 scenarios, none of the four controllers beat the
   best fixed mode by more than a rounding error in usable talk time. This follows from the physics: the modes are ordered, the most robust one loses the
   fewest frames everywhere, and a controller can only spend time in a weaker one.
2. **A controller can only buy sound quality on a strong link, and that does not pay either.** Whatever a second of long-range speech is taken to be worth
   (30 to 100 % of an HD second), adaptation never passes both AR-2 and AR-3. The one clear win is a steady 6 dB asymmetry: +32 % when time is weighted
   by a machine recogniser's Hebrew word accuracy.
3. **The gain from robust coding is real but small.** At 90 % right frames in noise: MBE 2400 with a strong code needs 44.5 dB-Hz, HD 46.3, M17 Standard 47.0.
   That is 1.8 dB better than HD and 2.5 dB better than Standard, roughly 11 % and 16 % in distance under a fourth-power law. It is not a doubling.
   In fading and at the edge it is worth much more in talk time (table below).
4. **Text and position can outlive speech.** Four to eight softly added copies deliver 80 bytes at 41 to 42.5 dB-Hz, 4.5 to 6 dB below one FP3 try.
5. **A receiver can tell the modes apart.** Late entry on two frames that agree in format *and* in their place in the record: 0 wrong of 30,000
   transmissions (95 % bound 1.0 in 10,000). Two agreeing frames without the place check are not enough: 24 false calls in 10,000 pieces of standard M17 traffic.

![Thresholds](docs/img/thresholds.png)

### Usable talk time, both directions, % (SIMULATION)

"Usable" is a rule about frames: at most 10 % lost in a second and no hole of 200 ms. **It is not measured intelligibility.**

| Scenario | fixed HD | fixed Standard | fixed MBE 2400 | fixed Codec2 1600 | A symmetric | B directional | C hybrid |
|---|---|---|---|---|---|---|---|
| weak static, 45 dB-Hz | 0.1 | 0.0 | 72.8 | 98.9 | 72.8 | 72.8 | 72.8 |
| very weak static, 43.5 dB-Hz | 0.0 | 0.0 | 0.6 | 82.0 | 0.6 | 0.6 | 0.6 |
| gradual separation | 55.7 | 50.4 | 68.1 | 76.4 | 66.5 | 65.4 | 66.3 |
| threshold ±2 dB | 46.9 | 32.6 | 76.9 | 98.7 | 76.9 | 76.3 | 76.9 |
| asymmetric 6 dB | 50.0 | 50.0 | 76.6 | 98.9 | 76.6 | 76.6 | 76.6 |
| shadowing 6 dB | 72.8 | 68.7 | 80.6 | 85.7 | 78.9 | 77.6 | 78.5 |
| slow fading 1 Hz | 52.0 | 47.6 | 67.1 | 75.0 | 67.1 | 67.1 | 67.1 |
| fast fading 10 Hz | 18.0 | 8.2 | 75.4 | 84.4 | 75.4 | 75.4 | 75.4 |
| interference 7 s in 35 s | 77.5 | 77.5 | 77.6 | 77.6 | 77.6 | 77.5 | 77.6 |

All scenarios, the worse direction, quality weighting and delivery: [results/TABLES.md](results/TABLES.md). Codec2 1600 wins this table and is still not
the recommendation: a machine recogniser gets 13 % of Hebrew words right through it, clean, against 31 % for MBE 2400 and 47 % for IMBE. A frame that
arrives is worth nothing if nobody understands it, and only the [word test](docs/HEBREW_WORD_TEST.md) can settle that.

## Go / no-go

| Candidate | Verdict | Reason |
|---|---|---|
| IMBE 4400 (HD LIVE) | **GO**, unchanged, for strong links | best speech; 46.3 dB-Hz |
| Codec2 3200 (M17 Standard) | **GO** for compatibility only | weaker than HD in every scenario |
| Codec2 1600 in M17's own frame | **NO-GO** as a range mode | same code as 3200, so no sensitivity; it only frees 64 bits |
| Codec2 3200 with a K = 7 rate 0.42 code | **NO-GO** | 1.0 dB weaker than MBE 2400, which sounds no worse to the machine measures |
| **MBE 2400, K = 7 rate 1/3** | **CONDITIONAL GO** | 1.8 dB on HD. Conditions: Hebrew word test, licence and patent check of the codec, timing on a DM32, room in the dedicated profile |
| Codec2 1600, outer symbols only | **NO-GO now**, keep as an arm of the word test | 3.0 dB on HD, but very poor Hebrew in the machine measure |
| Interleaving over 4 frames | **NO-GO** | hurts MBE 2400 at every fading point measured; helps Codec2 1600 by about 2 dB in fading for 120 ms and more RAM |
| Robust text and position | **GO** to a bench prototype | position first: 4 frames; long text needs 2.2 KB of soft values |
| Universal reception (recognise HD or long range) | **GO** to a bench prototype | passes AR-4 and AR-5 in simulation |
| A. Symmetric controller | **NO-GO** | fails AR-2, AR-3, AR-7; drags the good direction down in an asymmetric link |
| B. Directional controller | **NO-GO** as an automatic; the *architecture* (each sender its own mode, receivers recognise it) is what we recommend, chosen by hand | fails AR-2, AR-3, AR-7 |
| C. Hybrid controller | **NO-GO** | between A and B, with more state |
| Three-mode controller | **NO-GO** | needs Codec2 1600; 12.5 % below it at the threshold |
| Choosing by one's own received signal | **NO-GO** | silent failure: in the 6 dB asymmetric case the weak direction gets 0 % |

## Recommended FP3.2 prototype (bench only, in the dedicated profile)

1. Receiver: accept HD and long range on the HD voice sync; header codec field first, else two consistent frames.
2. Sender: a manual "long range" switch per contact. Never sent to a peer whose header shows an older version. Default stays HD.
3. The 12-bit report of architecture B in spare header bits, used **only to advise**: "the other side hears you badly, use long range". It never switches.
4. Robust position (then short text), offered when speech is lost, with delivered and confirmed shown apart.
5. Order: word test and licence first. If MBE 2400 fails either, items 1 to 3 fall away and item 4 stands alone.

It does not fit `m17link-fp3-full`: 1,800 B of flash are left there. See [docs/RESOURCES.md](docs/RESOURCES.md).

## What would change the answer

* The word test finds long-range speech clearly worse than HD, *and* real links turn out to be steady and asymmetric by several dB.
* A receiver-side measure that works within a transmission. Here evidence is one or two turns old, because the radio is half-duplex and may not key itself.

## Read next

[Prior evidence](docs/PRIOR_EVIDENCE.md) · [design and state machines](docs/DESIGN.md) · [results, criteria and failure cases](docs/RESULTS.md) ·
[Phase B](docs/PHASE_B.md) · [resources](docs/RESOURCES.md) · [hardware plan](docs/HARDWARE_PLAN.md) · [Hebrew word test](docs/HEBREW_WORD_TEST.md)

## Run it

```sh
pip install -r requirements.txt
sh native/build.sh                     # C frame and controller; also the modem probe if a prepared firmware tree is there ($M17LINK_FW_TREE)
python -m pytest -q tests
python bench/system.py main sweep limit && python bench/criteria.py && python bench/plots.py
```

`bench/phy_sweep.py`, `data_frames.py` and `recognition.py` need the probe; `speech.py` also needs the codecs of the earlier study. Results are
seeded: `system.py main` gives the same bytes twice.

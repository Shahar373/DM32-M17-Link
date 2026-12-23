<!-- SPDX-License-Identifier: MIT -->
# Overlay 1703 and voice at ±1,000 Hz

Follow-up to [SOFT_MODEM_OFFSET](../field-preview-2.1/SOFT_MODEM_OFFSET.md). **All of it is HOST, SYNTHETIC. Nothing was tried on a radio.**
No firmware file or overlay was changed.

## Answer

1. **The regression is real and small.** It starts at about 1,000 Hz and grows to 1,200 Hz. Up to 800 Hz nothing was found.
2. **Cause: the modem refuses syncs more than 1.5 levels (1,200 Hz) off its average.** Two refused in a row end the lock *inside* the call,
   and 1703 then clears an offset that was right. It is not mainly the offset kept from the previous call, as first written.
3. **Keep 1703 as it is.** Every rule that keeps the offset longer loses packets again.
4. **A better remedy exists, for a separate change:** while locked, accept syncs up to 2.5 levels off. It removed nearly all of this loss.
5. **Removing the HD-only workaround costs nothing that could be measured.**

## How big

52 dB-Hz unless noted, 40 streams of 25 calls a row (seeds 7000 to 7039), 25,000 frames, the same samples before and after 1703.

| Off, Hz | Missing, before | after | Wrong, before | after | Calls worse / better | p (paired) |
|---:|---:|---:|---:|---:|---:|---:|
| ±600, ±700, ±800 (six rows) | 10 | 10 | 2 | 1 | 0 / 1 | 1 |
| +900 | 4 | 5 | 1 | 1 | 1 / 1 | 1 |
| −900 | 1 | 3 | 0 | 1 | 2 / 0 | 0.5 |
| +1,000 | 14 | 10 | 0 | 0 | 0 / 1 | 1 |
| **−1,000** | 6 | 15 | 1 | 5 | **8 / 0** | 0.008 |
| +1,100 | 48 | 56 | 1 | 4 | 8 / 4 | 0.39 |
| −1,100 | 47 | 50 | 7 | 23 | 20 / 4 | 0.002 |
| +1,200 | 134 | 167 | 5 | 15 | 19 / 4 | 0.003 |
| **−1,200** | 30 | 79 | 3 | 51 | **53 / 5** | 4e-11 |
| −1,200 at 60 dB-Hz | 12 | 60 | 3 | 49 | 51 / 3 | 3e-12 |

- Extra frames per 25,000 at −1,000 Hz, 95 % by resampling streams: missing +9 (3 to 16), wrong +4 (1 to 8). At −1,200 Hz: +49 (36 to 62) and +48 (37 to 60).
- The first report (missing 128 to 203, wrong 6 to 36, of 200,000) is confirmed in kind. Here, both signs together: missing 20 to 25, wrong 1 to 5, of 50,000.
- At 48 dB-Hz noise hides most of it: −1,000 Hz, 24 calls worse and 10 better (p 0.02).
- **Where in the call:** −1,200 Hz at 60 dB-Hz, voice frame 1 missing in 24 calls after against 2 before; other frames change by 6 at most.
- The minus sign is hit more. Why was not studied; the test calls all have the same destination, so one frame's pattern may play a part.

## Why

A trace of one such call (−1,200 Hz, 60 dB-Hz, seed 7001):

| ms | Event | Offset, Hz | Average, Hz |
|---:|---|---:|---:|
| 0 | a chance sync holds the lock: the average stands still, near 0 | −157 | +14 |
| 60 | the link setup's sync is found | −1,264 | +14 |
| 100, 140 | the syncs of voice frames 0 and 1: fitted offset past `OFF_MAX`, refused | −1,264 | +14 |
| 150 | 433 symbols without a sync: `unlock()`. Before 1703 the offset stayed, and was right | **0** | +14 |
| 150 to 180 | the rest of frame 1 is read 1,200 Hz off: lost, and it can come out as a wrong frame | 0 | catching up |
| 180 | next sync found, the call goes on | −968 | −250 |

A call after a free modem is safer: the average moves some 200 to 300 Hz towards the call during the preamble, so its syncs stay inside the
limit. At 1,000 Hz it takes an average that stands about 150 Hz to the wrong side. A single refused sync can also cost a frame without ending the lock,
before 1703 as after it.

Taking one thing at a time out of private copies (60 dB-Hz, 250 calls a sign, seeds 7000 to 7009; [data](data/modem_offset_causes.json)):

| Modem | Calls hit, −1,200 Hz | +1,200 Hz |
|---|---:|---:|
| Before 1703 | 3 | 2 |
| 1703 | 14 (the lock ran out in 12 of them) | 6 (2) |
| 1703 only where the syncs stop | 14 | 6 |
| 1703 only at a level step | 3 | 2 |
| **1703, and syncs up to 2.5 levels off accepted** | **0** | **0** |

So the loss comes from the "syncs stopped" place, and the limit is what triggers it. A changing sign shows the same: with every call on the other side
from the last (±1,200 Hz, 52 dB-Hz), 39 calls are still worse and 7 better, although a kept offset is then wrong for the next call.

## Other rules at the end of the lock

All groups of `sweep.py` and three more, **only 4 streams a case** (seeds 7000 to 7003; [data](data/modem_offset_rules.json)). Packets: lost whole. Voice: frames right against 1703, 95 % in brackets.

| Rule | Packets, strong (1,800) | off frequency (1,200) | offset changes sign (600) | Voice 800 to 1,200 Hz off (15,000) | Voice, 300 ms gone (15,000) |
|---|---:|---:|---:|---:|---:|
| Before 1703 | 10 | 4 | 9 | +19 (3 to 43) | −10 |
| **1703: clear** | **1** | **1** | **0** | 0 | 0 |
| Keep up to 1.5 levels | 1 | 3 | 6 | +14 (0 to 37) | −5 |
| Keep up to 0.75 level | 1 | 2 | 3 | 0 | −1 |
| Halve | 1 | 1 | 2 | +10 (0 to 30) | −5 |
| Move it into the average | 7 | 21 | 9 | −20 | −26 |
| Keep the last real signal's | 1 | 1 | 7 | +16 (1 to 40) | −1 |
| **1703, in-call syncs to 2.5 levels** | **1** | **1** | **0** | **+25 (5 to 54)** | −7 (−22 to 2) |

- Weak packets and strong voice: no useful difference between rules. "Move it into the average" was worse nearly everywhere.
- No signal, 0.4 h each: no false frame or packet with any rule. Chance syncs 2,038 with 1703, 2,120 with the 2.5 level limit, 6,312 before 1703.

**Decision: no rule here is adopted.** Those that keep the offset save a few frames past 1,000 Hz and lose whole packets when two stations differ in frequency.

**Proposed for later: the 2.5 level limit while locked.** Nothing got clearly worse, but weak voice (−4 of 12,500, −9 to 0) and voice with a gap (−7) lean the wrong way in this small run. RadioFoundry's
ten modem, tap, M17 and NXDN host tests pass with it in a private copy. Before adopting it: 40 streams a case, P25 calls, flash and stack in a build.

## HD without its own workaround

The HD overlay once cleared only an offset past 1.5 levels ("workaround", from `b62baa5`). Combined M17 + HD mode, 46, 48, 50 and 52 dB-Hz, 0 and
±600 Hz, 100 streams a point, 9,600 transmissions of each kind, the same samples ([data](data/modem_offset_hd.json)):

| | Neither | Workaround | **1703 only** |
|---|---:|---:|---:|
| M17 calls lost whole | 7 | 0 | **0** |
| M17 voice frames right, of 240,000 | 224,664 | 225,038 | 224,988 |
| M17 packets lost (nearly all at 46 and 48 dB-Hz) | 2,030 | 2,030 | 2,036 |
| HD calls lost whole | 121 | 50 | **51** |
| HD frames good, of 240,000 | 213,555 | 218,070 | 218,047 |

- 1703 against the workaround: packets lost only with the one 22, only with the other 16; HD calls 6 and 5. Neither is a difference (p 0.4 and 1).
- One point stands out: M17 voice at 46 dB-Hz, −600 Hz, 39 of 20,000 frames fewer (18 to 62). The total is −50 of 240,000 (0.02 points).
- The first evidence repeated: single M17 calls 200 ms after opening, 1,000 each at 46 and 48 dB-Hz. Lost whole: neither 4, workaround 0, 1703 0.

## Repeat it

```bash
python tools/modem/offset_study.py
python tools/modem/offset_study.py --full --part offsets
python tools/modem/offset_study.py --full --part causes --seeds 10
python tools/modem/offset_study.py --full --part rules --seeds 4
python tools/modem/offset_study_hd.py --full
```

## Not measured

- **Any radio.** The channel filter is an assumption, so the 1,000 Hz where this starts may lie elsewhere on a DM-32UV.
- The rules with enough streams to tell rare packet losses apart; the first study's 40 streams a case exist for 1703 only.
- P25 in the sweeps, and the cost of the 2.5 level limit in an image.
- The table under "How big" is the printed result of its run; its JSON was not kept. The second command above makes it again.

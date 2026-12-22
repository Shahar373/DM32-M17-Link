<!-- SPDX-License-Identifier: MIT -->
# FP2.1 audio: findings, and the plan for the radio

Research: [research/fp21-audio-quality](../../research/fp21-audio-quality/README.md) (`fce7dea`). HOST and SIMULATION. **FP2.1 changes nothing
in the audio path**: same on-air protocol, Codec 2 and limiter as FP2, no IMBE, no speech enhancement. A test keeps the research code out
of the firmware, the Gateway and the other applications.

## Findings

| Finding | Evidence |
|---|---|
| Most of the metallic sound that can be reproduced offline is Codec 2 3200 itself | STOI 0.896 → 0.750 with the codec; Hebrew character errors 15 → 28 % (SIMULATION, machine listener) |
| The radio's fixed-point pitch estimate is a smaller second cause | with the float encoder Hebrew errors fall 4.9 points (95 % interval 1.8 to 7.7); English: no difference |
| Gain, limiter and microphone filter cost less | same comparison, no codec |
| No enhancement on the Raspberry Pi helped; RNNoise made it clearly worse | +10 and +11 points of errors |
| IMBE 4400 does not fit an M17 voice frame; its lead over Codec 2 3200 is within the noise here | paper design only |

Limits: 16 clips, 8 per language, every Hebrew clip a man; the recogniser already makes 32 % word errors on the clean Hebrew source.
**Nobody has listened blind yet, and nothing was measured on a radio.** 463 of 463 frames in the operator's RSP1B calls shows complete
reception. It does not show a good microphone level or no transmit underrun.

Reproduced here (HOST): the research tests, pure Python and with the codecs built, all pass. The scored study (`evaluate.py`, which
downloads a speech model) was not repeated: its figures are the research branch's.

## Plan for the FP2 radio

It works on the **FP2 image that is already installed**; no new firmware. You do every step. Part A transmits nothing.

### A. On the radio, no transmission (about 15 minutes)

**Tools > M17 Apps & Link > Audio Test**, on an M17 channel. Quiet room, 5 cm from the microphone. Write the numbers down.

| # | Do | Note | Reading |
|---|---|---|---|
| A1 | Microphone level, silence, 10 s | RMS, peak | background |
| A2 | Microphone level, normal speech, then loud | peak, raw peak, clipped samples | clipped samples: the level is too high. Peak below -30 dBFS: too low |
| A3 | Original recording, one sentence; Playback | what you hear | microphone, case and speaker, without a codec |
| A4 | Codec 2 3200, the same sentence; Playback | what you hear; codec time; late and dropped blocks | metallic here but not in A3: the codec, not the air |
| A5 | Codec 2 3200 with Input = built-in signal; Playback | late and dropped blocks | any: a timing fault, whatever the microphone does |

Say the same sentence each time, once in Hebrew and once in English: "היום מזג האוויר נעים ויש רוח קלה מהים" and "The weather is fine today,
with a light wind from the sea".

### B. Three calls to the RSP1B (transmits: your callsign, lowest power, legal channel)

1. Note the audio underruns and overruns in the radio's device diagnostics.
2. Make three 10 s calls: normal, loud, and 20 cm from the microphone. Leave 10 s between them.
3. Note the same counters again. A higher number is a gap that the receiver cannot see.
4. On the Pi, copy the three `.c2` recordings and run the comparison. Nothing is uploaded, and the originals are only read:

```bash
tools/audio-lab/fp21/fp21_oldsdr.sh ~/fp21-calls
```

5. In `report.json` read `silence_frames_mid_call`. More than 0: the radio's encoder ran out of audio.

### C. Blind listening (any computer, offline)

Open `research/fp21-audio-quality/listening/index.html`, rate every version, then press Reveal. Do not open `key.json` first. Best with
three to five people, each alone, with the same headphones.

### Decision

| Result | Next |
|---|---|
| A2 clips, or is very low | set the microphone gain and repeat A |
| A5, B3 or B5 shows drops | a firmware timing fault: fix it before any codec work |
| A3 is already poor | microphone, case or speaker; a codec change cannot help |
| A3 good, A4 metallic, no drops | the codec. First candidate: a better fixed-point pitch estimate in c2fx; it stays compatible with every M17 radio |
| Listeners clearly prefer IMBE in C | only then a separate decision on a private mode, after a patent and licence review |

## Licences

Speech clips: FLEURS, CC BY 4.0, [attribution](../../research/fp21-audio-quality/listening/ATTRIBUTION.md). MBE and IMBE code is built locally
from the pinned RadioFoundry and never committed; patents were not reviewed. [LICENSES](../LICENSES.md) has the full table.

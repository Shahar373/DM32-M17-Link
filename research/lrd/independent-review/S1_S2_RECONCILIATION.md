# S1 and S2 side by side

| Topic | S1 | S2 | Compatible? |
|---|---|---|---|
| Phase can be rebuilt from the samples | yes, 0.5 to 1 dB behind IQ | yes, 1.0 to 1.5 dB behind | yes; this review: 1.1 to 1.2 |
| Headline gain | 16 dB (80/s), 19 dB (50/s) | 25 dB text, 28 dB position (60 ms) | **not the same quantity**, see below |
| First waveform to build | 80 tones/s, D = 300 Hz | 33 tones/s, D = 100 Hz | conflict: a choice of risk |
| Finder | two-tone header, correlator, 5.9 KB and up | repeated words, running sums, 7.1 KB | alternatives, not additive; only S2's was run as a whole exchange |
| Unknown high-pass | 80/s stands 0.3 Hz | 30 ms stands 0.1 Hz, 60 ms does not | consistent: slower tones, lower corner |
| Fallback | wide balanced 2-FSK, no figure of its own | LRD-L, 30.3 dB-Hz | yes, S2 developed it |
| Free RAM / flash | 9.0 / 76.9 KB in `dedicated` | uses the same | yes |
| Kilometres | cautious | cautious | yes |

## The gains must not be compared or added

* S1's 28.8 dB-Hz is **5 % of raw bits wrong**, uncoded, held against 45 dB-Hz where **half** of M17's packets arrive. No code, no message, no answer. S2's 20.3 dB-Hz is a whole message of 100 characters confirmed in 30 s
  against FP3.1 doing the same task. S2's figure is the meaningful one.
* The level difference between S1's 80/s and S2's 33/s mode is mostly the bit rate (3.8 dB) and the code.
* Inside S2's 25.1 dB are: 1.5 dB from using the full 30 s, 0.2 dB from compression in today's link, and 6.4 dB of energy per bit that the text model saves the narrow-tone burst. They are one total, not extras.

## How independent is their agreement?

The two simulators were written separately, and agree. But they share **every assumption that decides**: detector = arctangent phase step modulo one turn; the same audio response table from one upstream radio; no level control;
no IF notch; AFC either removable or modelled as the same loop; transmitted deviation exact. Agreement confirms the arithmetic, **not the radio**. Our simulator, a third one, has the same limit as soon as it assumes an ideal
detector; its use here was to show what happens when it does not.

S2 told S1 that the detector must not saturate; S1's plan does not yet test it by name.

## What each should take from the other

* S1: S2's saturation finding, plus folding detectors and the IF notch (F-02, F-04).
* S2: S1's deviation step of 25 to 27 Hz (F-03), the register facts, and RAM as a list of real buffers.

# Annex: S1 phase 2, `06f0e5a`

Reviewed apart from the pinned evidence: a capture file format, a receive-only laboratory image and its host tool. Tests here: 76 passed, 6 skipped (toolchain absent). **The image was not built in this review; its audit script's claims about the
ELF are S1's.**

**Good, and what this review would have asked for:**

* A separate laboratory profile that cannot transmit: transmit code not linked, PA pins, RF state register, burst key-up and data flash each refused at the lowest function, refusals counted, the ELF checked for it.
* Raw 16-bit samples with numbered blocks and time stamps. A gap is recorded, never hidden, and readers must cut there. That is right for phase rebuilding.
* Registers are read from a fixed list that includes 0x73, 0x43, 0x47, 0x48 and 0x7E, before and after the capture.
* It corrects S1's own plan, which asked for "USB" on a radio without a USB data port.

**Missing for the decisive measurement:**

| | | Severity |
|---|---|---|
| P2-1 | No analysis tool and no pass criterion. `scripts/linetest.py` here is one; 12 s are enough, which is what the tool's `window` mode gives at 115,200 baud without a gap | MEDIUM |
| P2-2 | The only register it can change is AFC-off. The IF notch (0x7E) and the channel filter (0x43) can only be watched. The notch can be tested by tuning 0 and 500 Hz off; the filter cannot | LOW |
| P2-3 | `capture.json` takes `afc_state` from the registers **before** the capture and does not compare with those after, though both are stored. A silent change goes unnoticed unless the reader looks | LOW |
| P2-4 | The gain is written as nominal. One radio showed 5.7 to 6.0 counts/Hz; 60 ms tones need 2 %. The calibration step must come first | LOW |

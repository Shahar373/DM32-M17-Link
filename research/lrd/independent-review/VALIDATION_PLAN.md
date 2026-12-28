# Validation plan

Nothing here has been done and nothing here authorizes it. **Every step below needs the owner's consent**; steps marked TX also need a licence, a dummy load and care for the receivers.

## The one question

Is the detector's output, summed, the phase of the received signal modulo one turn? Everything LRD-M promises beyond LRD-L (about 10 dB) hangs on it.

**Noise recordings cannot answer it.** They can only rule it out ([PHYSICAL_MODEL_AUDIT.md](PHYSICAL_MODEL_AUDIT.md)). It takes a steady carrier.

## Better than the test both sessions propose

S2 asks for a line at 25 dB-Hz (-143 dBm), which needs calibrated attenuators the owner does not have and is easily spoiled by leakage. The **width** of the rebuilt line is visible 10 to 15 dB higher and does not depend on the exact level:

`scripts/linetest.py`, simulated 12 s captures, 16-bit samples, width in Hz (steady / carrier drifting 3 Hz/s):

| Detector | 40 dB-Hz | 35 dB-Hz | 30 dB-Hz |
|---|---|---|---|
| **Sound** | **0.0 / 0.4** | **0.0 / 0.4** | **0.1 / 0.2** |
| Stops at ±100 kHz | 3.4 / 2.4 | 4.2 / 5.2 | 5.1 / 5.4 |
| Sine, 384 kHz | 7.3 / 5.4 | 5.1 / 5.5 | 4.4 / 5.3 |
| XOR, 96 kHz | 5.7 / 5.3 | no line | no line |

35 to 40 dB-Hz is -133 to -128 dBm. S2's phase 2 finds the same with another method, and that from 50 dB-Hz up a bad detector looks sound: **not stronger than 44**. An unknown high-pass of 0.05 Hz or a scale 5 % off also widens the line (`exp_linewidth.py`), so one capture tests P-1, P-2 and P-8 together; if it fails, further steps tell which.

**Pass:** width under 1 Hz *and* a line at 10 ms of at least 0.4 at 40 dB-Hz (0.18 at 35), on both radios. **Fail:** 2 Hz or more, or no line. Between: repeat with calibrated scale and 500 Hz off tune.
The source must itself be steady: the RSP1B, listening to the same carrier, shows its width.

**Setting the level without a calibrated attenuator.** The RSP1B is linear: it measures the carrier against its own noise as a ratio. Or use the DM32 itself: the noise in its samples quiets by a known curve as the carrier rises; the level where
the line at 10 ms is 0.58 is 40 dB-Hz *if* the detector is sound, and the quieting tells the level without that assumption.

## A. Host only (no consent needed)

1. S2's receiver rerun causally, with the memory a radio has, with an estimated tone scale, and with deviation 87 to 114 Hz (F-03, F-05).
2. S2's receiver behind sine, XOR and guarded cross-product detectors, for LRD-M and for LRD-L at 1.4 kHz deviation.
3. The burst shortened by about 0.8 s (F-06).
4. The laboratory image built and its stack checked.

## B. One DM32, receive only

Needs the laboratory image flashed: **owner's decision**, and a full backup first.

1. Terminated input: 60 s of noise, on both set-ups if both exist. Registers. Rules out: clipping (share of samples at the rail under 0.1 %), a high-pass (S1's phase 2: down to 0.1 Hz with twenty records of 5 s), a coarse detector (click area not near one turn). Gives the scale of P-6. **Passing proves little.**
2. A steady carrier from a **signal source other than the DM32**, if one can be borrowed: the test above. A crystal oscillator harmonic, or a steady carrier on the air or from the radio's own reference (S1 phase 2, step A7), would do; level and stability are checked by the RSP1B.
3. The same 0 and 500 Hz off tune (IF notch, P-3), then with AFC off (P-5).

## C. Two DM32 and the RSP1B (TX)

1. Second radio, lowest power, into a dummy load; the receiver in a closed metal box; leakage and distance set the level, the RSP1B beside the receiver reads it. Unmodulated carrier or a held outer tone: the line test. Never a radio connected straight to the RSP1B or to the other radio.
2. RSP1B records the held tones of both radios: Hz per step (F-03), drift over 25 s at the power to be used (P-9).
3. If the line test passes: recorded LRD-M and LRD-L bursts, decoded on a computer, FP3.1 alternating, at 5 levels, 50 messages each. Needs a transmit-capable image: a **separate** decision.

## D. With borrowed equipment

A signal generator with FM and a step attenuator replaces C.1 and gives absolute levels: the first figure that could be called sensitivity.

## Smallest decisive experiment

**One DM32 with the receive-only laboratory image, one steady carrier at about 35 to 40 dB-Hz, the RSP1B beside it, 12 s recorded, `linetest.py`.** It decides between LRD-M and LRD-L.

## Is a separate laboratory profile justified?

Yes. The product must keep its register and transmit guards; a tool that hands raw samples out has no place in it. S1's phase 2 image has the right shape. It should gain nothing that transmits. Any image that transmits bursts of 25 s is another profile and another review.

## Stop rules

* Line test fails on both radios, also off tune and with AFC off: **LRD-M is over**; go on with LRD-L only.
* Passes on one set-up only: LRD-M is offered on that set-up only, or not at all.
* Drift over 3 Hz/s at the power to be used: 30 ms tones or shorter.
* Recorded bursts more than 3 dB behind simulation: stop and explain before any firmware.

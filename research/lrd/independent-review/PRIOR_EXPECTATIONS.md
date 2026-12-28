# Expectations recorded before reading the S1 and S2 results

Written after listing file names only, from the task statement, `scripts/bounds.py` and theory. Not edited after the
reports were opened; what turned out wrong is discussed in NUMERICAL_AUDIT.md.

Convention: complex baseband, `C/N0 = P/N0`, noise variance per complex sample `N0*fs`. No reference bandwidth is needed.

## Information and energy

- 100 Hebrew characters cost about 400-500 bits after a decent statistical model (4-5 bit/char), 1600 raw UTF-8 bits.
  With identity and CRC: 450-600 bits. In a 30 s confirmed exchange about 20 s remain for the message.
- Coherent, unlimited bandwidth, finite length (Polyanskiy et al.), 5 % loss, 500 bits in 20 s: `Eb/N0 = -1.1 dB`, **C/N0 = 12.9 dBHz**.
  Nothing on any receiver may be below this.
- Non-coherent orthogonal 16-FSK, 40-80 ms symbols, 450-600 bits in 20 s: **16.1-17.6 dBHz**. 4-FSK/20 ms: 18.6-19.5.
  A real code is 1-2 dB worse, acquisition and tracking about 0.5 dB. Expected on a *linear* receiver: **18-20 dBHz**.
- An ideal hard limiter costs 1.0 dB at low CNR (`pi/4`), so ideal limited IQ gives 19-21 dBHz.
- A position (about 130 bits) in 8 s: bound 15-16, practical 17-18, with limiter 18-19 dBHz.

## Normal mode

9600 bit/s 4FSK through a discriminator needs a CNR of roughly 8-10 dB in 9-12 kHz: **48-51 dBHz**. Repetition,
acknowledgements and slower HD modes may buy a few dB.

## Gain that is believable

- Limited IQ, or phase exactly recoverable from the discriminator: up to **about 25-30 dB** against one normal frame. Most of it is
  the bit rate (4800 to 25 bit/s is 22.8 dB). It is not a surprising number *if* phase is recoverable.
- Conventional use of the discriminator (tones in the demodulated audio): below threshold the output SNR falls about 2 dB per dB of
  CNR. At 20 dBHz the CNR in 10 kHz is -20 dB. Expect a **loss of the order of 10 dB** relative to limited IQ.

So the entire review turns on one question: does the sum of 8 kHz discriminator samples equal the phase, modulo 2 pi?

## What that needs

At CNR << 0 dB the noise phase winds randomly. Net click rate variance is about `B/sqrt(3)`-like per second (Rice), so within 0.1 s the
unwrapped phase wanders by order 100 rad rms. Therefore:

1. DC gain (rad per LSB) known or trackable to a few parts in 1000;
2. the *area* of every click preserved: no slope clipping, no saturation, no click suppression, no de-emphasis with unequal DC gain;
3. no high-pass filter and no AFC whose bandwidth is near the symbol rate, or a model of it that can be inverted;
4. samples that *integrate* the frequency (a window equal to the sample period, or a low-pass whose DC gain is 1). A pointwise
   sample of a wideband instantaneous frequency is not enough: its variance is infinite in continuous time.
5. noise folding: phase sampled at 8 kHz from an IF wider than 8 kHz folds noise, up to `10 log10(B_IF/8 kHz)`.

A simulator with internal rate `fs` that forms `angle(x[n] conj x[n-1])` satisfies 1-4 by construction. **An internal-rate sweep of such a
simulator cannot test them.** Evidence needed: hardware noise records, or at minimum a set of rival detector models.

## Minimum evidence for a claim of large gain

(a) noise calibration checked against a closed form; (b) blind acquisition with false alarms counted on hours of noise; (c) the baseline
measured with the same radio model and same success criterion; (d) sensitivity to the detector model shown; (e) a statement that it is
not a hardware measurement.

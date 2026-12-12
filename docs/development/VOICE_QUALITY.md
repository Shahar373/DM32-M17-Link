# M17 voice quality: where the robotic audio comes from

Everything on this page was measured in host simulation with synthetic signals and the Codec 2 test speech. **No DM32
audio was recorded and no hardware was measured.** The tables are produced by
`tools/voice_quality/voice_quality.py` and kept in [VOICE_QUALITY_TABLES.md](VOICE_QUALITY_TABLES.md); rerun it with:

```bash
make -C tools/voice_quality C2FX=/path/to/radiofoundry/third_party/c2fx
```

```bash
python3 tools/voice_quality/voice_quality.py
```

CI runs the `--quick` variant in the firmware job and fails if c2fx drifts more than 0.5 dB from the reference codec or
if a clean signal (CNR 10 dB and above) does not reach the decoder bit-exact.

## What the harness compares

| part | question | how |
|---|---|---|
| 1, codec | Is the DM32's codec (c2fx, the fixed-point Codec 2 3200 in RadioFoundry) the cause? | Four chains over 4 speech files and 5 synthetic vowels: reference encoder/decoder (libcodec2 at codec2 commit c7d739e) and c2fx encoder/decoder in every combination. Log-spectral distance (LSD) to the input; pitch errors; the encoders' parameters frame by frame. |
| 2, air path | What does the radio link add? | Speech → M17 voice stream → FM baseband IQ with AWGN (`m17link gen`) → this project's IQ receiver → c2fx, with three policies for frames the receiver does not trust: play silence, decode anyway, conceal. |
| 3, audio plumbing | Do level, clipping or buffer underruns matter? | Scaled and clipped inputs; decoder output with gaps inserted at 1 s, 200 ms and 100 ms intervals. |

`c2fx_tool` (built from the pinned c2fx sources) was checked first: it reproduces all 28 CRCs that c2fx ships for its
own encoder and decoder test vectors.

## Findings

1. **Codec 2 3200 itself sounds robotic, and c2fx is not worse.** Mean LSD over all inputs: reference→reference
   5.86 dB, c2fx→c2fx 6.00 dB. The DM32 decoder adds 0.17 dB against the reference (chain B against A), the DM32
   encoder none (C against A). That difference is not audible as "robotic"; the timbre is the codec's.
2. **The c2fx encoder sometimes picks the wrong octave.** On speech, its pitch index lands within 2 steps of the
   reference on 72.8 – 93.1 % of voiced frames, with octave jumps on up to 4.6 % (kristoff) and 3.0 % (ve9qrp). An
   octave jump is a short squeak or growl in what other radios hear from a DM32. This is c2fx's documented gap
   against the reference pitch estimator, upstream in RadioFoundry; this project does not modify c2fx.
3. **On a good signal the link is transparent.** At CNR 10 dB and above every frame arrives and the audio is
   bit-identical to the clean decode. At 8 dB a few payload bits are wrong (LSD 3.1 dB against the clean decode, no
   silent blocks).
4. **On a weak signal the receiver's handling of bad frames decides what you hear.** At CNR 6 dB 140 of 250 frames
   are received. Muting every frame that is not trusted leaves 59.6 % of the speech silent: choppy, broken audio.
   Concealment (repeat the last good frame, 3.125 dB quieter per 20 ms, for up to two frames, then silence) brings
   that to 30.8 %; decoding untrusted frames anyway to 22.0 % but plays wrong parameters as noise bursts.
5. **Two host bugs made weak-signal audio much worse than it needed to be; both are fixed.**
   - The CLI decoder started a new call on every resync, throwing away the decoder state: at 6 dB it played 27 of
     250 frames. It now keeps the call across resyncs within 2 s, fills up to 25 missing frame numbers with
     concealment, and plays 217 of 250 (`tests/integration/test_pipeline.py::test_voice_continuity_on_a_weak_signal`).
   - The OnAir plugin compared the decoder's result with 0 while the decoder returns the number of samples (320),
     so it never played audio. It now plays, conceals untrusted frames and fills gaps
     (`tests/unit/test_onair_host.c`, 50 frames in, exactly 50 × 320 samples out).
6. **Underruns are expensive.** One 20 ms gap per second costs 3.3 dB LSD against the same audio without gaps; one
   every 200 ms costs 5.7 dB. A DM32 that runs late on its audio buffer sounds broken even on a perfect signal. The
   firmware conceals underruns through `c2fx_decode(NULL)`; how often it underruns on the radio is a bench check
   (see the hardware readiness checklist).
7. **Level and clipping are not the cause.** From −40 to 0 dBFS peak, LSD stays between 6.98 and 7.36 dB; clipping
   6 – 12 dB over full scale changes it by less than 0.1 dB.

## Trusted stream frames at low CNR

A stream frame has no CRC. The receiver trusts a frame when its LICH decodes with a valid counter and zero reserved
bits, the convolutional decoder corrected at most a set number of bits, the frame number continues, and the LICH
matches the known LSF. At low CNR some frames pass that test and are still wrong. Sweep: `m17link gen --mode stream`
(data type 1), 8 seeds × 250 frames per CNR.

Among frames whose LICH decoded, the share that are wrong, by the corrected-bits limit:

| accept if corrected ≤ | accepted | wrong among accepted |
|---:|---:|---:|
| 6 | 2,683 | 0.07 % |
| 9 | 4,053 | 0.22 % |
| 12 | 5,253 | 1.10 % |
| 15 | 6,183 | 2.25 % |
| 18 | 6,886 | 4.26 % |

The Viterbi path metric separates right from wrong frames no better than the corrected-bit count, so the count stays
the criterion.

**Change:** data-only streams (type 1) are now held to 9 corrected bits; voice stays at 18, because for voice a
slightly wrong frame sounds better than a concealed one (finding 4). The type comes from the LSF, or from LICH chunk 2
when the LSF has not been rebuilt yet. The receiver keeps it across resyncs within a call and clears it at EOT.
Without that, every resync forgot the type and the data limit did not apply at all.

| CNR dB | trusted before | trusted wrong before | trusted after | trusted wrong after |
|---:|---:|---:|---:|---:|
| 5.0 | 90 | 22 | 14 | 2 |
| 5.5 | 385 | 59 | 56 | 2 |
| 6.0 | 955 | 83 | 210 | 0 |
| 6.5 | 1,527 | 71 | 644 | 3 |
| 7.0 | 1,866 | 31 | 1,277 | 6 |
| 8.0 | 1,996 | 4 | 1,937 | 1 |

Trusted-but-wrong data frames fall from 270 to 14 over the sweep, at the cost of fewer frames delivered below 7.5 dB.
Even so, stream data has no end-to-end check in M17. An application that needs integrity should use packet mode (CRC-16)
or carry its own check (see [THROUGHPUT.md](THROUGHPUT.md)).

**Firmware:** the DM32 port forwards a stream frame to the host when RadioFoundry reports at most
`M17L_TRUST_MAX_ERRS` (18) errors. Whether RadioFoundry counts errors on the same scale as this receiver's corrected
bits is not verified, so the firmware limit was not changed and no equivalence is claimed. That is an open item.

## Not measured (needs the radio)

- The DM32's own audio chain: DAC, filtering, amplifier, speaker, microphone and AGC.
- How often the firmware's audio buffer underruns on real hardware.
- Real-signal CNR against these synthetic figures: the AWGN model leaves out fading, frequency offset drift and the
  receiver's real noise figure.
- Codec 2 1600 voice (type 3): the firmware classifies voice+data streams but plays only 3200 voice.

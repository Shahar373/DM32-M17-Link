# Experimental offline coherent receiver (research)

**Label: SYNTHETIC / HOST / SIMULATION. Nothing here is a hardware result and nothing here is integrated into production.**
Code: `sdr/research/coherent/` (not imported by `m17link_sdr`; a test enforces that). Raw results: `sdr/results/coherent/`.
Baseline stays the default receiver; no RF bandwidth, frequency correction or default was changed.

## What was built

A CPM trellis receiver (h = 1/3, RRC alpha 0.5 pulse, pulse span L = 4: 384 states, 256 waveforms), run offline on 48 kS/s baseband:

1. **Acquisition from the real preamble and sync.** Burst regions by block power; coarse CFO from the alternating +3/-3 preamble (zero mean modulation);
   16-symbol (8 preamble + 8 sync) matched correlation over a CFO grid for timing; candidate timings at the preamble's 2-symbol aliases are kept
   and resolved by the LSF CRC; then a 200-symbol coherent fit for CFO (FFT, sub-Hz), fractional timing, phase and noise variance.
2. **Start state from the known head** (200 known symbols give the absolute CPM phase index), max-log BCJR soft output, then the core's own
   `m17_payload_soft_prepare` / `m17_decode_lsf` / `m17_decode_packet_frame` / `m17_packet_rx_push`: frames are accepted only by the real FEC and CRCs.
3. If the fixed-phase pass fails, a per-survivor-phase-tracking (PSP) Viterbi pass; optional data-aided phase tracking.

Acquisition lessons (each found by measurement): the preamble has period 2 symbols, so full-preamble correlation aliases every 20 samples and
the timing must come from the 16 known symbols at the preamble/sync boundary; the sync correlation alone picks the wrong alias often at Es/N0 <= 9 dB,
which is why aliases are tried and the CRC decides; a 12 kHz anti-alias mask on the 48 kS/s stream hurt decoding of CFO >= 4 kHz (fixed: 22 kHz).

## 1. The 3-5 % FER floor of the earlier PSP study

The earlier uncoded/coded study (`sdr/benchmarks/demod_study.py`) showed a 3-5 % frame-error floor at Es/N0 >= 9 dB for PSP-MLSE with 3 known symbols
and a random initial phase, against 0 % for the genie. Re-measured here with **the real core FEC/CRC chain** and the real known head (200 trials per row):

| Es/N0 dB | genie, fixed phase, BCJR | full chain: acquisition + BCJR | PSP Viterbi, phase unknown (3 known symbols) | PSP, phase from the 200-symbol head |
|---|---|---|---|---|
| 7 | 0 % | 34 % | 12 % | 9 % |
| 8 | 0 % | 20 % | 2 % | 1 % |
| 9 | 0 % | 10 % | 1 % | 1 % |
| 10 | 0 % | 4 % | 0 % | 0 % |
| 12 | 0 % | 2 % | 0 % | 0 % |

Findings (SYNTHETIC, 200 trials per row, so a row of 0 % means "below about 1.9 % at 95 %"):
- The floor **does not reproduce** with the real code: PSP with an unknown initial phase and only the last 3 known symbols is at 1 % at 9 dB and 0 % from 10 dB (0 of 200).
  The floor in the earlier study is therefore most likely a property of that study's toy decoder (hard bits into a plain K = 5 Viterbi, no
  puncturing/interleaving) and its start condition, not of PSP itself. This is a hypothesis consistent with the data, not a proof.
- The phase from the 200-symbol head helps PSP a little at 7-8 dB (about 1-3 points), not decisively.
- The **full chain still shows a small floor of 4 % at 10 dB and 2 % at 12 dB** (genie 0 %). It comes from acquisition (timing alias or a wrong burst window), so a 'floor' of this size exists in this prototype, but in front of the trellis, not in it; a floor of 3-5 % in the earlier study may have had a similar cause. Not investigated further.
- **The remaining loss is acquisition, not the trellis**: genie-timing BCJR with the true phase is at about 0 % down to Es/N0 7 dB while the full chain loses
  tens of percent at 7-9 dB. Most of it is the timing-alias ambiguity of the 16-symbol sync at low SNR (and the CRC-based alias resolution only partly rescues it).

## 2. Three receivers on identical synthetic IQ (250 kS/s, 50 kHz offset, SMS corpus, 60 bursts per point)

| CNR dB (Es/N0 = +4.16) | baseline | modem | coherent |
|---|---|---|---|
| 2 | 0 % | 0 % | 53 % |
| 3 | 0 % | 0 % | 83 % |
| 4 | 0 % | 5 % | 88 % |
| 5 | 10 % | 27 % | 93 % |
| 6 | 48 % | 62 % | 95 % |
| 8 | 97 % | 95 % | 100 % |
| 12 | 100 % | 100 % | 100 % |

| CFO Hz (CNR 7) | baseline | modem | coherent |
|---|---|---|---|
| -3000 | 47 % | 82 % | 98 % |
| -1000 | 83 % | 92 % | 97 % |
| 0 | 78 % | 82 % | 98 % |
| 1000 | 78 % | 90 % | 93 % |
| 3000 | 45 % | 73 % | 93 % |

Pooled paired comparison (`m17link_sdr.compare`, exact McNemar): coherent 656/720 vs baseline 352/720 (discordant 8 vs 312, p ~ 1e-81) and vs
modem 424/720 (discordant 11 vs 243, p ~ 1e-58). **No wrong payload was accepted by any receiver.** At CNR 8 dB and above coherent equals the others. The
coherent receiver reaches 50 % at about CNR 2 dB; the modem at about 5.5 dB, the baseline at about 6 dB: a **synthetic** sensitivity advantage of roughly 3 dB.
This is a result for **our synthetic transmitter model with its exact M17 CPM parameters**. It says nothing about a real DM32 until the model is
validated (section 4).

## 3. Sensitivity to model mismatch, offset, clock and timing (Es/N0 11 dB, 30 bursts per point, own CPM transmitter -> 48 kS/s IQ)

| Point (Es/N0 11 dB, 30 bursts) | baseline | modem | coherent |
|---|---|---|---|
| dev_scale=0.9 | 16/30 | 23/30 | 21/30 |
| dev_scale=0.95 | 17/30 | 22/30 | 29/30 |
| dev_scale=1.0 | 19/30 | 23/30 | 30/30 |
| dev_scale=1.05 | 20/30 | 27/30 | 29/30 |
| dev_scale=1.1 | 22/30 | 28/30 | 21/30 |
| lpf_hz=0.0 | 19/30 | 23/30 | 30/30 |
| lpf_hz=4000.0 | 12/30 | 12/30 | 30/30 |
| lpf_hz=2400.0 | 3/30 | 3/30 | 30/30 |
| lpf_hz=1500.0 | 0/30 | 0/30 | 28/30 |
| cfo_hz=0 | 19/30 | 23/30 | 30/30 |
| cfo_hz=1000 | 25/30 | 29/30 | 29/30 |
| cfo_hz=2500 | 22/30 | 25/30 | 30/30 |
| cfo_hz=4000 | 4/30 | 25/30 | 30/30 |
| sro_ppm=-100 | 20/30 | 25/30 | 29/30 |
| sro_ppm=-20 | 20/30 | 24/30 | 30/30 |
| sro_ppm=0 | 19/30 | 23/30 | 30/30 |
| sro_ppm=20 | 20/30 | 24/30 | 30/30 |
| sro_ppm=100 | 17/30 | 20/30 | 27/30 |

- **Transmitter deviation (modulation index).** +-5 % costs little; +-10 % costs about a third of the coherent advantage (it is still level with the modem
  at -10 %, below at +10 %). The PSP fallback is what rescues the fixed-phase trellis: without it +-5 % lost nearly everything in the first test.
  This is the quantity a real recording must measure (section 4).
- **Audio-path low-pass** (one-pole on the frequency waveform): the coherent receiver is almost unaffected (30 -> 28 of 30 at 1.5 kHz) while baseline and modem collapse
  (19 -> 0). A real transmitter with a narrow deviation path would favour the coherent model, **if** the model includes it (here the receiver does not know about it).
- **Pulse roll-off alpha** 0.35 to 1.0: no loss visible at this SNR.
- **Carrier offset:** the coherent receiver is unaffected up to 4 kHz (the acquisition measures it to sub-Hz); the baseline fails at 4 kHz, the modem is fine.
- **Sample-clock error:** +-20 ppm no effect; +-100 ppm costs at most 1-3 of 30 bursts (a 0.3 s burst drifts 0.03 symbol at 100 ppm).
- **Fractional timing:** no effect (it is measured per burst).

## 4. Reduced-state and native cost

Op counts per symbol (`Trellis.costs`): full L = 4: 256 shared waveform correlations x 10 samples = 2560 complex MAC + 1536 ACS. This **corrects**
`COHERENT_DEMOD_ASSESSMENT.md`, which said about 15 k MAC per symbol (it did not account for the sharing of branch correlations between states).

| Es/N0 dB | L4_bcjr_soft | L4_viterbi_hard | L4_M64_hard | L4_M32_hard | L4_M16_hard | L4_M8_hard | L2_bcjr_soft | L2_viterbi_hard |
|---|---|---|---|---|---|---|---|---|
| 6 | 0 % | 24 % | 24 % | 25 % | 45 % | 100 % | 100 % | 100 % |
| 7 | 0 % | 4 % | 4 % | 4 % | 5 % | 100 % | 100 % | 100 % |
| 8 | 0 % | 0 % | 0 % | 0 % | 0 % | 100 % | 100 % | 100 % |
| 10 | 0 % | 0 % | 0 % | 0 % | 0 % | 95 % | 100 % | 100 % |
| 14 | 0 % | 0 % | 0 % | 0 % | 0 % | 1 % | 100 % | 100 % |

- **Shortening the pulse (L = 2, 24 states) does not work**: it fails even without noise (symbol error 56 %), because the RRC alpha 0.5 frequency pulse is far longer than
  two symbols. Reduced states by truncation are not an option for this modulation without a re-optimised short pulse (Laurent-type), which was not attempted.
- **M-algorithm**: M >= 16 survivors cost about nothing in FER at 7 dB and above (M = 16 is 5 % vs 4 % for the full Viterbi at 7 dB); M = 8 fails. The M = 16 trellis needs 4 x 16 = 64 correlations instead of 256, i.e. 4x fewer MAC.
- **Soft output matters more than state reduction**: hard Viterbi has 24 % FER at 6 dB where BCJR soft has 0 %.
- Native C micro-benchmark (`native/mlse_bench.c`, HOST x86_64, single core, other jobs running on the machine, random data): branch correlations 2.9 us, full ACS 0.65 us, M = 16 total 1.8 us, M = 8 0.84 us per symbol. At 4800 Bd one real-time channel is
  about 1.7 % of one core (full Viterbi) in C. The NumPy prototype costs 20-140 ms per burst; that is interpreter overhead, not the algorithm.
  BCJR is about 2-3x the Viterbi cost (forward + backward). **Not measured on the Pi.** Using the Pi 5 / x86 ratio of the existing receivers (1.6-1.9x slower, PI5_STAGE_A.md)
  as an indication only, the native trellis would be a few percent of one Pi core per channel; the data-independent parts (burst detection, 48 kS/s conversion, acquisition FFTs)
  would need streaming implementations that this prototype does not have (it converts the whole buffer). Feasible in principle for an offline or burst-triggered receiver; not demonstrated on the Pi.

## 5. Characterising a real DM32 (what must be measured)

Tool: `python -m coherent.characterize FILE.sigmf-meta --known-text "TEXT"` (receive-only, reads a file). When the transmitted text is known it re-modulates the
known symbols and fits deviation scale (modulation index h = scale/3), pulse roll-off, audio low-pass, then reports residual CFO, EVM, phase wander, timing slope.
On synthetic recordings it recovers the deviation scale to +-0.02 (test `test_model_fit_recovers_deviation_scale`); roll-off and low-pass are **partly degenerate** (a 3 kHz one-pole
was fitted as alpha 0.5 with no low-pass) and need a high-SNR long message to separate; the tool reports the score at the nominal model too so a bad fit is visible.

Measurements needed from the physical DM32 to trust the model: (1) modulation index / deviation per symbol level: a high-SNR cable-path recording of a long known message;
(2) the pulse shape: the same recording, fit alpha and low-pass; (3) symbol-clock accuracy and drift (needs bursts of >= 1 s; the 0.3 s SMS gives only thousands of ppm of resolution);
(4) CFO and phase noise, warm and cold; (5) level and compression at the two power settings. Operator checklist (Hebrew): [DM32_RECORDING_CHECKLIST_HE.md](DM32_RECORDING_CHECKLIST_HE.md).
Until then every coherent number above is a prediction for an assumed transmitter.

## 6. Receive diversity with the Pluto and SDRplay

Both devices have independent clocks (Pluto's 40 MHz reference is a plain crystal unless calibrated, tens of ppm; the RSP1A has a TCXO). That means a carrier
offset difference of kHz at 433 MHz and a sample-clock difference of up to tens of ppm, and no common timebase.
- **Packet-level selection diversity: feasible without any clock synchronisation.** Each branch decodes alone; the CRC and the message identity (LSF + payload) deduplicate.
  Simulated (SYNTHETIC; own noise, own Rayleigh fading 5 Hz, 20 ppm and 1.8 kHz offset difference between branches), 60 bursts per row:

| CNR dB (Rayleigh 5 Hz, modem receiver) | branch A | branch B | selection (either) | independent prediction |
|---|---|---|---|---|
| 8 | 23 % | 8 % | 30 % | 29 % |
| 10 | 42 % | 23 % | 58 % | 54 % |
| 14 | 65 % | 55 % | 87 % | 84 % |
| 18 | 87 % | 78 % | 97 % | 97 % |

  The measured selection success follows the independent-branch prediction, so the clock difference costs nothing at packet level. The gain is real only if the fading is independent: antennas at least about half a wavelength (35 cm at 433 MHz) apart, and a fading that changes within the burst or between bursts. It is a **simulation**, not a statement about these two devices.
- **Frame-level selection** (choose per packet frame, by the packet frame counter, the copy with the better Viterbi metric) is possible without sample sync because the frames are self-numbered. Needs a change to the receiver's frame assembly; not built.
- **Soft combining of LLRs** across receivers is possible after each branch's own acquisition (timing, CFO, phase are per burst); it needs the coherent receiver's per-symbol soft output and a common symbol index (the sync words give it). **Pre-detection (IQ) combining is not realistic** with independent clocks (resampling to a common clock to a small fraction of a sample, per burst).
- Practical limits: the SDRplay and the Pluto have different sample rates/latencies, so wall-clock alignment is only to tens of ms (enough for packet matching, not for sample combining); one SDR per USB/IIO owner; a single Pluto is also the TX device in the Gateway, so the Pluto cannot be a second-RX-only box in the same install.

## 7. Conclusions

1. The coherent receiver is worth continuing **as an offline / burst-triggered research path**: about 3 dB synthetic sensitivity over the modem, robust to carrier offset, audio-path filtering and clock error, and no false payloads in the 720 bursts of the comparison and the 540 of the sensitivity study.
2. The weak points are acquisition at Es/N0 below about 9 dB (a timing-alias ambiguity that the CRC mostly resolves) and the deviation (h) mismatch of more than about 5 %. Both are exactly what a real recording can quantify.
3. The 3-5 % PSP floor was not reproduced with the real FEC chain; it was most likely an artefact of the earlier toy study.
4. Compute is not the obstacle in native code; Python is. Nothing was measured on the Pi.
5. No hardware claim is made. Next step is the operator's high-SNR recordings and the characterisation tool, then re-evaluate before any integration discussion.

# Multipath and fast fading: where the remaining losses come from

All results here are **SYNTHETIC** (development host, generated channels). Nothing was measured on hardware.

Reproduce:

* the paired breakdown: `PYTHONPATH=sdr python -m m17link_sdr.compare sdr/results/sweeps --out sdr/results/compare`
  (it reads the committed campaign's `trials.csv`);
* the channel study: `cd sdr/benchmarks && python multipath_study.py --out ../results/multipath_study`.

## 1. What the campaign shows

The sweeps are `multipath` and `fading_hz`. Both run at CNR 15 dB with the `mixed` text. The table pairs the same
seeds for both receivers.

| channel | baseline ok | modem ok | baseline only / modem only | exact McNemar p |
|---|---:|---:|---:|---:|
| echo 10 µs, −6 dB | 50/50 | 50/50 | 0 / 0 | 1 |
| echo 50 µs, −6 dB (90°) | 50/50 | 50/50 | 0 / 0 | 1 |
| echo 100 µs, −3 dB | 43/50 | 45/50 | 0 / 2 | 0.5 |
| echo 200 µs, −3 dB | **0/50** | **0/50** | 0 / 0 | 1 |
| Rayleigh fd 0.5 Hz | 90/100 | 90/100 | 0 / 0 | 1 |
| Rayleigh fd 1 Hz | 75 | 77 | 0 / 2 | 0.5 |
| Rayleigh fd 5 Hz | 60 | 65 | 0 / 5 | 0.06 |
| Rayleigh fd 10 Hz | 70 | 75 | 1 / 6 | 0.13 |
| Rayleigh fd 20 Hz | 65 | 76 | 2 / 13 | 0.007 |
| Rayleigh fd 50 Hz | 57 | 65 | 3 / 11 | 0.06 |
| Rician K = 10 dB, fd 1–50 Hz | 147/150 | 149/150 | 0 / 2 | 0.5 |

Pooled over the fading sweep, the modem is significantly better (37 against 6 discordant trials, p = 1.6·10⁻⁶).
Pooled over the multipath sweep, the two receivers are not distinguishable. Neither receiver ever decoded a wrong
payload.

Failure modes (from the trial counters, per 100 fading trials):

| fd | baseline: CRC fail / LSF fail / no sync | modem: CRC fail / LSF fail / no sync |
|---|---|---|
| 1 Hz | 7 / 1 / 17 | 7 / 1 / 15 |
| 5 Hz | 20 / 5 / 15 | 19 / 3 / 13 |
| 20 Hz | 17 / 9 / 9 | 11 / 6 / 7 |
| 50 Hz | 14 / 16 / 13 | 10 / 12 / 13 |

For the 200 µs echo, 48 of 50 (baseline) and 49 of 50 (modem) trials never reach a decodable frame.

## 2. Long echoes: a channel limit for the discriminator

One M17 symbol lasts 208.3 µs. In a two-ray channel h = δ(t) + a·e^{jφ}·δ(t − τ), the discriminator sees the phase
of the *sum* of two FM signals. When the echo is strong (a ≥ 0.5) and late (τ ≥ ½ symbol), the instantaneous
frequency of the sum is not a delayed copy of either path. It carries spikes wherever the two phasors nearly cancel.

The table is the uncoded SER at Es/N0 30 dB, so it shows the channel's own error floor, averaged over φ.

| echo | τ = 50 µs | 100 µs | 150 µs | 200 µs | 250 µs |
|---|---:|---:|---:|---:|---:|
| −10.5 dB (a = 0.3), discriminator | 0 | 0 | 0 | 0 | 0 |
| −6 dB (a = 0.5), discriminator | 0 | 0.018 | 0.041 | 0.034 | 0.029 |
| −6 dB, coherent PSP, no channel model | 0 | 0 | 0.0004 | 0.0001 | 0 |
| −3 dB (a = 0.7), discriminator | 0.018 | 0.090 | 0.18 | 0.15 | 0.14 |
| −3 dB, coherent PSP, no channel model | 0.013 | 0.072 | 0.12 | 0.083 | 0.073 |

An uncoded SER above a few percent already defeats the rate-1/2 code (coherent study: FER 50 % at SER ≈ 5 %). The
200 µs, −3 dB case (SER 0.15) is therefore lost at **any** CNR. This is a property of the channel and the
detector, not of the AFC, the channel filter or the sync. More SNR, more filtering or better frequency correction
cannot recover it.

What can:

* **an equaliser on the complex signal before the discriminator.** A CMA-type blind equaliser works because FM has a
  constant envelope, and the echo shows up as envelope ripple. Its span must cover the delay: 2–3 symbols, 20–30 taps
  at 48 kS/s;
* **a coherent MLSE whose trellis includes the channel.** For τ ≈ 1 symbol the state needs one more symbol of
  memory (4× states). The channel is estimated on the preamble and sync;
* **antenna diversity** (selection or maximal-ratio combining of two receivers). This is the cheapest physically.

Relevance: τ = 200 µs means a path 60 km longer than the direct path. On VHF/UHF such echoes come from distant
terrain and are usually much weaker than −3 dB. Echoes of a few µs to a few tens of µs (urban, hills) are
harmless for both receivers in the sweep. This limitation is **real but probably rare** for this link. No physical
measurement exists.

## 3. Fast fading: losses at frame granularity

M17 interleaves within one frame (368 bits, 40 ms), not across frames. A packet message is an LSF plus several
packet frames, and it needs **every** frame's CRC to pass. There is no ARQ at this layer. So what matters is the
fade's duration relative to 40 ms.

Clarke/Jakes, with the receiver's threshold ρ below the mean power. A mean CNR of 15 dB and a threshold near 5 dB
give ρ ≈ −10 dB.

| fd | P(below ρ = −10 dB) | fades per second | average fade | frames per fade |
|---:|---:|---:|---:|---:|
| 1 Hz | 9.5 % | 0.72 | 133 ms | 3.3 |
| 5 Hz | 9.5 % | 3.6 | 27 ms | 0.66 |
| 10 Hz | 9.5 % | 7.2 | 13 ms | 0.33 |
| 20 Hz | 9.5 % | 14 | 6.6 ms | 0.17 |
| 50 Hz | 9.5 % | 36 | 2.7 ms | 0.07 |

At 433 MHz, fd = 5 Hz is walking speed and 50 Hz is about 125 km/h.

Interpretation:

* **Slow fading (≤ 1 Hz).** Fades are long (100+ ms) but rare, so a message is either entirely clear or hits a fade
  and loses several frames. Losses are set by the time fraction below threshold and the message length, not by the
  receiver. That is why both receivers score the same here.
* **Around 5–10 Hz (the worst case in the campaign).** Fades last about half a frame and come several times per
  second. Nearly every multi-frame message meets one, and a fade of 13–27 ms erases 60–130 symbols. Spread by a
  one-frame interleaver, that is still far more erased symbols per frame than a rate-1/2 K=5 code can correct. The CRC-failure mode dominates (CRC fail 20 of 40 failures at 5 Hz).
* **Fast fading (20–50 Hz).** Fades are short (3–7 ms, 13–32 symbols), so the interleaver spreads them and the code
  can recover. But the random FM and phase jumps during a fade produce clicks at the discriminator, and the sync and
  the LSF are hit more often (LSF fail 12–16 at 50 Hz). The modem receiver gains here (+11 at 20 Hz, p = 0.007). Its
  narrower filter removes noise outside the 6 kHz channel, and its AFC holds across fades.

The coherent detector of [COHERENT_DEMOD_ASSESSMENT.md](COHERENT_DEMOD_ASSESSMENT.md) would not fix fast fading. Its
phase loop would have to follow phase changes at fd = 20–50 Hz, which a loop that rejects noise at low SNR cannot
do. It would help the slow and static cases, where SNR is the limit.

## 4. Recommendations, in order of cost

1. **Application-level repetition (no RF change).** Most fading losses are whole messages. Sending a short text twice
   with a gap longer than the fade duration (more than 150 ms at walking speed) turns P_loss into roughly P_loss².
   The receivers already deduplicate within a window (`duplicates` counter), so this costs only airtime. The
   decision belongs to the messenger and gateway owners.
2. **Shorter messages per packet.** Fewer frames per message means fewer chances to meet a fade.
3. **Diversity reception** (two antennas or two SDRs, selection per frame on the CRC). This helps every fading case
   and the echo case. It is a hardware project.
4. **A blind equaliser (CMA) before the discriminator** for long echoes. This is a moderate DSP project, and only worth
   it if physical recordings show strong late echoes.
5. **Coherent MLSE.** It helps static weak links, not fast fading. See its own assessment.

## 5. Limits of this study

* The fading model is flat Rayleigh/Rician (one tap), not a measured channel. The sweep uses one CNR (15 dB).
* No frequency-selective fading combined with Doppler. No co-channel interference during fades.
* The fade statistics are analytic, from Jakes' formulas, not measured.

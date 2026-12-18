# Review: the proposed 400 kHz `rx_rf_bandwidth` (G6)

**Decision: no change to any production default.** The gateway keeps `rx_rf_bandwidth = 200 kHz` until SDR-PL-04
has been measured on a real Pluto. This document says why the question matters less than it first seemed, what
would decide it, and how to measure it receive-only.

Labels: the filter numbers are a **MODEL**, not a measurement. Nothing was run on hardware.

## 1. The setting and the geometry

The gateway tunes the Pluto's RX LO 100 kHz below the M17 channel at 1 MS/s, and sets `rx_rf_bandwidth = 200 kHz`.
The channel occupies about ±6 kHz around +100 kHz in baseband.

Our HAL (`sdr/m17link_sdr/hw/pluto.py`, lab use only) defaults to 400 kHz. Its `validate()` flags any value below
2·(|lo_offset| + 7 kHz) = 214 kHz. That rule is a **conservative lab check**: it says "the channel is near the filter
edge", not "the channel is lost". Proposal G6 was to move the gateway to 400 kHz.

## 2. What the setting controls

In the Linux AD9361 driver, `rx_rf_bandwidth` is the complex (two-sided) bandwidth. The driver calibrates the RX analog
baseband filters (a TIA pole and a 3rd-order Butterworth LPF) to a corner related to half that value. The exact
mapping was **not verified in this session**: the clamping minimum, any scale factor in the calibration, and the
part-to-part tolerance. So the model below sweeps the corner over 0.8×, 1.0× and 1.4× of rf_bw/2.

The digital filters after the ADC (the half-band chain and the programmable FIR at 1 MS/s) are a separate stage. They
are set by the sample rate and the FIR, not by this attribute. They are not modelled here.

## 3. Model (`sdr/benchmarks/rf_bw_model.py`, results in `sdr/results/rf_bw_model/`)

Channel at 100 kHz ± 6 kHz:

| rf_bandwidth | corner (scale) | attenuation in channel | tilt | group-delay variation | analog rejection ≥ 20 dB from |
|---|---|---|---:|---:|---|
| 200 kHz | 80 kHz (0.8×) | 6.5–9.1 dB | 2.7 dB | 0.89 µs | 158 kHz |
| 200 kHz | 100 kHz (1.0×) | 2.9–4.6 dB | 1.7 dB | 0.49 µs | 198 kHz |
| 200 kHz | 140 kHz (1.4×) | 0.7–1.1 dB | 0.45 dB | 0.11 µs | 277 kHz |
| 250 kHz | 125 kHz (1.0×) | 1.1–1.9 dB | 0.75 dB | 0.03 µs | 248 kHz |
| 400 kHz | 200 kHz (1.0×) | 0.2–0.3 dB | 0.09 dB | 0.07 µs | 396 kHz |

What these numbers mean for an M17 FM receiver:

* **Tilt and attenuation inside the channel do not distort FM.** The discriminator ignores amplitude. A linear
  filter's amplitude slope across ±6 kHz only produces a small FM-to-AM effect, which the limiter-like discriminator
  discards.
* **Group-delay variation of under 1 µs against a 208 µs symbol is negligible ISI** (< 0.5 % of a symbol), even in the
  worst case modelled.
* **Attenuation costs SNR only where noise is added after the filter.** Thermal noise from the LNA passes through the
  same filter as the signal, so both drop equally. Only ADC and quantisation noise is not attenuated. With the AGC
  raising the gain to keep the ADC level up, the loss is expected to be a fraction of the filter attenuation. At the
  worst corner modelled (9 dB) it could still matter on weak signals; at the nominal corner it is about a dB.
* **The real cost of a wider filter is blocker exposure.** At 400 kHz, signals up to about 400 kHz from the LO reach
  the ADC with less than 20 dB of analog rejection, against about 200 kHz at 200 kHz. The AGC (slow attack) responds to
  total power. A strong neighbour at, say, +250 kHz lowers the gain for everyone, and a very strong one uses up ADC
  headroom. The digital filters remove it from the IQ but not from the AGC's decision. On a band with nearby repeaters
  or pagers this matters more than a dB of attenuation.

So 400 kHz trades a small, uncertain in-channel SNR gain for more blocker exposure. 250 kHz is the middle point: it is
at most about 2 dB down in the channel at the nominal corner, with a modest increase in exposure. **None of the three
is clearly better without a measurement**, and that is why the default does not move.

## 4. How to decide (receive-only, SDR-PL-04)

The filter's shape can be measured without any transmitter. On a terminated input (or an antenna on a quiet band), the
receiver's own thermal noise passes through the analog filter, and the averaged PSD of a recording shows the filter
directly.

1. For each setting (200, 250, 400 kHz) create a session-only config from `sdr/pi/rx_validation.toml.example`, with
   `bandwidth_hz = 200000` (then 250000, then 400000). The attribute is set on the open device for this run only and is
   not stored on the Pluto.
2. Record 60 s with the antenna replaced by a 50 Ω load:
   `sdr/pi/rx_validate.sh --live CONFIG --i-confirm-receive-only --minutes 1`.
3. Compare the `psd_*.json` reports. Look at `channel_flatness_db` and `channel_minus_surroundings_db`: about 0 dB is a
   flat floor, and a slope across the channel means the edge is close.
4. With the antenna connected on the real site, repeat at each setting and compare the signal level and CNR
   in the receiver's events (`level_dbfs`, `above_floor_db` of each message in the session log) and the number of DM32 test messages decoded (`campaign --sent N`). The DM32 transmitting is the
   operator's own procedure from LAB_VALIDATION_HE.md, not part of this package.

Decision rule:

* Change the gateway's default only if a wider setting shows an in-channel floor slope or a decode loss at 200 kHz,
  **and** no blocker penalty on the real site.
* Otherwise keep 200 kHz.
* The change belongs to the gateway session (G6) and needs the measurement attached.

## 5. What was not changed

* The gateway's `rx_rf_bandwidth` (200 kHz). `gateway/` is not touched by this session.
* The HAL default (400 kHz in `hw/pluto.py`, lab tools only), and the `validate()` rule. Changing either without a
  measurement would be the same mistake in the other direction. The HAL's default is documented as a lab value, not
  as a recommendation for production.

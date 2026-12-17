# TX waveform: burst shaping and offline analysis

Label: **SYNTHETIC**. These are computed samples analysed offline. This is not a regulatory measurement: no RF
power, no power-amplifier non-linearity, no calibrated instrument. Nothing was transmitted. Physical confirmation:
SDR-PL-12 (into a dummy load, observed by a second SDR).

Reproduce: `PYTHONPATH=sdr:host/sdk/python python sdr/benchmarks/tx_waveform.py` →
`sdr/results/waveform/tx_ramp_comparison.json`. Single analysis: `m17link-sdr analyze [--file X] [--plot out.png]`.

## What the modem layer adds

The core's modulator (`m17_fm_iq`) produces constant-envelope FM IQ that starts and stops at full amplitude.
`m17link_sdr.modem_tx.shape()`:

1. **Ramp.** It extends the carrier `ramp_ms` before and after the transmission and applies a raised-cosine
   amplitude ramp over those extensions, so the preamble and the EOT keep their full amplitude.
2. **Padding.** It adds `pad_s` of silence on each side, for buffer alignment.
3. **Back-off.** It scales to a `backoff_db` peak back-off (default 1 dB, |z| ≤ 0.891).

`M17Transmitter` (sms / packet / voice) calls the core encoder and `shape()`. It refuses empty or over-long texts
and anything over `max_airtime_s` (default 10.5 s). It returns a `TxBurst` (IQ, airtime, metadata).
**It never opens a device.** Keying belongs to the gateway; see the contract, §4.

## Results (1 MS/s, Hebrew SMS "שלום מהטלגרם", 5 frames, airtime 0.2017 s)

| Ramp | Hard on/off step | Energy beyond ±12.5 kHz (whole burst) | ACPR ±12.5 kHz | Decodes |
|---|---|---|---|---|
| 0 ms (as the core / gateway today) | yes | **−43.8 dBc** | −31.0 dBc | yes |
| 1 ms | no (775 samples to 90 %) | −72.7 dBc | −31.3 dBc | yes |
| 2 ms (default) | no (1550 samples) | −72.8 dBc | −31.3 dBc | yes |
| 5 ms | no (3875 samples) | −72.8 dBc | −31.3 dBc | yes |

In steady state (switch-on and switch-off excluded), energy beyond ±12.5 kHz is −72.8 dBc for every variant. The
switching transient alone is the 29 dB difference.

### Intrinsic properties (not defects)

- OBW 99 %: 9644 Hz. −26 dB bandwidth: 14465 Hz.
- 0.15 % of the power falls outside ±6.25 kHz. The ACPR of about −31 dBc in a 12.5 kHz adjacent channel is the
  M17 spectrum itself (9.6 kHz OBW at 12.5 kHz spacing). A ramp cannot change it.
- Peak deviation 3.40 kHz before the receiver's matched filter: the RRC overshoot of the ±2.4 kHz outer symbols.
  This is expected, because a single RRC is not a Nyquist pulse.
- Levels after the receiver RRC (RRC·RRC is Nyquist): +3 → 2391 Hz, +1 → 795 Hz, −1 → −797 Hz, −3 → −2385 Hz.
  Outer/inner ratio 3.001, eye opening 0.97.
- The mean instantaneous frequency of a short packet is +341 Hz, not 0. It depends on the data (the symbol mix of
  the preamble, LSF and payload). **Do not use a single short packet's mean frequency as a frequency-error
  measurement.** `calibration.estimate_m17_offset` uses the sync-fit residual instead.

## Gateway integration notes

- Back-off is applied once. `shape()` returns ≤ −1 dBFS. The gateway multiplies by `TX_SCALE` (2^14 · 0.5). Either
  keep `backoff_db=0` and the gateway's 0.5, or set `TX_SCALE` to 2^14 with the default back-off. Never apply both
  without intending a −7 dB back-off.
- A ramp longer than the Pluto's TX buffer alignment does not matter; the padding covers it.
- **Not modelled:**
  - the AD9363/AD9364 DAC and LO leakage (the carrier at the LO between bursts: gateway PL-6);
  - the analog TX filter;
  - non-linearity at the Pluto's maximum output.

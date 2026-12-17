# First physical Pluto reception on the Pi 5 (operator-reported) and the pyadi-iio source

Everything under "Evidence" was reported by the operator; the development sessions have no hardware and did not
run it. Label: **HARDWARE (operator-reported), one message.**

## Evidence

Chain: DM32 RC1 -> M17 RF -> ADALM-PLUTO Rev.C (firmware v0.32) -> Raspberry Pi 5 (4 GB, Debian 13 ARM64) -> `ModemReceiver` -> Hebrew SMS.
pyadi-iio 0.0.17, direct IIO over IP.

| Setting | Value |
|---|---|
| Channel | 431 850 000 Hz (actual LO 431 799 998 Hz: 50 kHz offset, -2 Hz rounding/correction) |
| Sample rate / RF bandwidth / buffer | 1 000 000 S/s / 200 000 Hz / 32 768 |
| Gain | `slow_attack`; AFC on, max CFO 8000 Hz; IQ divided by 2048 |

Decoded: source `SHAHAR-1`, destination `@ALL`, CAN 0, type sms, text `בדרך`. Counters: LSF valid 1, CRC valid 1, CRC fail 1,
messages decoded 1. A separate 10 s streaming test measured 999 966 S/s over 306 buffers.

What this does **not** show: a success rate (n = 1), reliability over time, sensitivity, calibration (no per-device
frequency profile), RF voice, half duplex, TX, the SDRplay, or that the modem beats the baseline on real RF. The CRC
failure count (1) is unexplained: it may be a second, damaged copy or noise. Not marked verified.

## Finding 1: capability detection ("1 MS/s unsupported, minimum 2083333")

`sampling_frequency_available` lists only the rates reachable *without* the decimating FIR; 2 083 333 S/s is the lowest of
those. Below it the driver goes through its FIR/half-band chain, which setting `sample_rate` engages, so 1 MS/s works
(and was received). Our `capabilities()` took the listed minimum as the device limit and `validate()` refused 1 MS/s.

Fix (`hw/pluto.py`): when the reported minimum is above the documented low bound, the device is treated as FIR-capable:
effective minimum `FIR_MIN_RATE` = 65 105 S/s, `sample_rate.source = "reported+fir"`, the listed minimum is kept as
`reported_min` and a note says so; `fir_low_rates` is true. Rates below 65 105 S/s are still refused. After opening, the
rate, LO and RF bandwidth are read back into `identity()` / the source's `caps` so a silent rounding by the driver is
visible. Tested with the fake device (`reported_min_rate` = 2083333 yet 1 MS/s accepted). **Not re-run on the real unit.**

## Finding 2: no `soapysdr-module-plutosdr` on Debian 13

New receive source `pluto_iio` (`sources.PlutoIioSource`), built on the existing `hw.pluto.PlutoRadio` in a new
**receive-only** mode (`rx_only=True`): it configures and reads RX only and never writes a TX attribute (no TX LO, no TX
bandwidth, no TX attenuation, no TX buffer); `arm()` is refused. SoapySDR stays as before (`source = "pluto"`).

```toml
[receiver]
source = "pluto_iio"
channel_hz = 431850000
sample_rate = 1000000
lo_offset_hz = 50000
bandwidth_hz = 200000            # 0 = 200 kHz
pluto_uri = "ip:192.168.2.1"     # or usb:
pluto_gain_mode = "slow_attack"  # gain_db >= 0 selects manual gain instead
pluto_buffer_samples = 32768     # 0 = 50 ms
```

```bash
python -m m17link_sdr run --config live.toml --source pluto_iio --pluto-uri ip:192.168.2.1 --receiver modem --no-telegram
```

`sdr/pi/rx_validate.sh --live` now uses `pluto_iio` (`LIVE_SOURCE=pluto` selects SoapySDR); `--uri` is passed through.
`doctor` checks pyadi-iio and opens the URI read-only. No default changed: the source is opt-in and `baseline` stays the
default receiver.

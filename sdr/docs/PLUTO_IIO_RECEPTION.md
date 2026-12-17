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

Five different numbers, kept apart in `hw/pluto.py` (reviewed after the first version of this fix mixed them):

| Quantity | Value | Meaning |
|---|---|---|
| Hardware theoretical minimum | 65 105 S/s | AD936x documentation, full decimating chain. **Not reachable through the selected API; never advertised as supported** |
| IIO driver-reported minimum | 2 083 333 S/s (this Rev.C, fw v0.32) | what `sampling_frequency_available` lists without a loaded FIR: a report, not a limit |
| FIR-assisted minimum | about 520 834 S/s | 2 083 333 / 4: the decimate-by-4, 128-tap FIR that the pyadi-iio setter loads |
| Python API achievable minimum | **521 000 S/s** | `adi.ad936x.sample_rate` raises `ValueError` below `521e3`; checked in the source of pyadi-iio **0.0.17** (the Pi) and 0.0.21 |
| Physically verified | **1 000 000 S/s** only (received; 999 966 S/s measured over 306 buffers) | operator-reported |

Why 1 MS/s worked although the driver lists 2.083 MS/s: the setter of pyadi-iio builds a decimating FIR (the port of
libad9361's `ad9361_set_bb_rate()`) and loads it, so rates down to 521 kS/s are reached through it. The old check read the
listed minimum as the limit and refused 1 MS/s.

Behaviour now: `capabilities()["sample_rate"]` has `value = [521000, max]`, `reported_min`, `api_min`,
`hardware_theoretical_min` (documentation only) and `verified_rates`, source `reported+fir(api)`. `validate()` refuses below 521 000 S/s.
`rate_status(rate)` returns `verified` (1 MS/s), `api_supported_unverified` (anything else at or above 521 000 S/s that was never
received on hardware) or `unsupported`; `identity()["sample_rate_status"]` carries it after `open()`, with the rate/LO/bandwidth
read back. **Not re-run on the real unit.** The earlier constant `FIR_MIN_RATE = 65105` (which claimed too much) is now an alias of the API minimum.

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

## Operator report 2: both directions with one Pluto and the Pi 5 (laboratory scripts)

Operator-reported (not run by the development sessions). Pi 5 (4 GB, Debian 13 ARM64, host `oldsdr`), ADALM-PLUTO Rev.C fw v0.32,
pyadi-iio 0.0.17, DM32-UV on RC1, direct IIO connection; no Windows computer took part in the signal processing.

| Test | Result | How |
|---|---|---|
| DM32 -> Pluto -> Pi -> Telegram | PASS, real Hebrew messages delivered | lab script |
| Telegram -> Pi -> Pluto -> DM32 | PASS, a real message received, confirmed by the operator | lab script |
| Physical reception reliability | 10/10 Hebrew messages decoded | lab script |
| Direct pyadi-iio reception at 1 MS/s | PASS | |
| Single-burst transmission | PASS, 242 000 encoded IQ samples | lab script |

**Not verified, and not claimed:** continuous half-duplex switching (the two directions were validated independently); the
production Gateway application on the physical Pi; calibration; RF voice; sensitivity or reliability beyond 10 messages;
TX spectrum (ramp, occupied bandwidth, deviation, out-of-band energy) and TX frequency accuracy; the SDRplay.
The laboratory scripts are the operator's; their contents are not in this repository and were not reviewed here.

## Integration of the proven paths into the Gateway architecture

The Gateway owns keying, arming, `tx_enabled`, rate limiting and consent (`gateway/`, not modified by the SDR session).
This package supplies the two proven building blocks behind the existing contract
([GATEWAY_INTEGRATION_CONTRACT.md](GATEWAY_INTEGRATION_CONTRACT.md) section 9):

- **RX:** `PlutoIioSource` (receive-only HAL, no TX attribute written) feeding the existing receiver and event stream.
- **TX:** the existing HAL transmit path (`PlutoRadio.transmit`: refused unless `allow_tx` and `arm()`, TX LO powered down
  between bursts, TX attenuation idle) and the half-duplex controller (`hw/halfduplex.py`), driven only by the Gateway.
- **One device, both directions:** the single Pluto cannot be opened by two processes. A Gateway that both receives and
  transmits must open it **once** with the full (non-rx-only) HAL under the half-duplex controller, not combine a
  `pluto_iio` source process with a separate TX process. That combination is exactly what remains to be validated.

The step that is still missing is physical validation of the Gateway application with the half-duplex controller on the
Pi (SDR-PL-14, gateway PL-5), then a time-boxed continuous run. Until then neither continuous bidirectional operation nor
the production Gateway path may be called verified.

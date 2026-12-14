<!-- SPDX-License-Identifier: MIT -->
# ADALM-Pluto on Windows: receive only

Status: **LIVE_SDR_UNVERIFIED**. `SoapySource` is tested against a stand-in `SoapySDR` module that follows the
SoapySDR Python API, with the Pluto's ranges (521 kS/s to 61.44 MS/s, 325 MHz to 3.8 GHz, gain 0 to 73 dB). It has not
run with the real SoapyPlutoSDR driver.

**The Pluto is a transceiver. M17Link never opens its transmit side.** The source calls
`setupStream(SOAPY_SDR_RX, ...)` only, and every setting it makes is on the RX direction (the tests check both). No
`iio` TX attribute is written.

## Install

1. The ADI Pluto USB driver (PlutoSDR-M2k-USB-Drivers), so Windows sees the Pluto, usually at 192.168.2.1.
2. SoapySDR with the PlutoSDR module and its Python 3.12 bindings. PothosSDR for Windows ships these. Check with:
   `SoapySDRUtil --find="driver=plutosdr"`, then `py -3.12 -c "import SoapySDR; print(SoapySDR.getAPIVersion())"`.
   SoapySDR's Python bindings come with SoapySDR, not from pip.
3. `CHECK_SDR.bat` (with `source = "pluto"` in `sdr_rx.toml`), or `py -3.12 -m m17link_sdr devices --source soapy
   --args driver=plutosdr`.

## Settings

- `source = "pluto"`, `soapy_args = "driver=plutosdr"`, or `"driver=plutosdr,uri=ip:192.168.2.1"` for a networked
  Pluto.
- `sample_rate = 1000000`. The Pluto cannot go below about 521 kS/s. 1 MS/s is a safe default, and the decoder is
  tested at 521k, 1M and 2M.
- `lo_offset_hz = 50000` keeps the channel off the Pluto's DC spike.
- `gain_db = -1` uses the hardware AGC. A fixed gain is 0 to 73 dB.
- The Pluto's reference oscillator can be off by up to about ±25 ppm on some revisions, about ±11 kHz at 433 MHz. That is beyond the decoder's
  tested ±3 kHz, and beyond the ±7.5 kHz it handled with a strong SYNTHETIC signal (DECODER_VALIDATION.md). Measure the error on a known signal and set `ppm`. If the driver does not support frequency
  correction, the receiver notes this, and you have to change `channel_hz` instead.

`START_PLUTO_RX.bat` starts it. Everything else (status screen, Telegram, logs, `--record`) is the same as for the
SDRplay receivers.

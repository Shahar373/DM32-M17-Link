<!-- SPDX-License-Identifier: MIT -->
# RSP1B on Windows 11: the receive-only M17 receiver

Status: **LIVE_SDR_UNVERIFIED**. The SDRconnect protocol code is tested against a stand-in server that speaks the
documented SDRconnect WebSocket API 1.0.3 (SDRplay's PDF) with SYNTHETIC IQ. It has not yet talked to a real
SDRconnect or a real RSP1B. The first field test is what verifies it.

## How the RSP1B is reached

```
RSP1B --USB--> SDRplay API service --> SDRconnect (GUI) --WebSocket ws://127.0.0.1:5454--> m17link_sdr
                                                            JSON control + binary int16 IQ
```

SDRconnect owns the device. The receiver asks SDRconnect for its IQ stream (`iq_stream_enable`) and, with
`control = true` (the default), sets the sample rate and centre frequency. It never asks SDRconnect to transmit,
record, or change anything else. Nothing listens on the network: the receiver is a client of SDRconnect, on
127.0.0.1 only.

A direct SoapySDR route (`source = "soapy"`, `soapy_args = "driver=sdrplay"`) is also implemented, for a machine
where SoapySDR and the SoapySDRPlay3 module are installed. It needs SDRconnect closed. It is not the recommended
route for today.

## One-time setup

1. Install the **SDRplay API** (3.15 or later) and **SDRconnect** from sdrplay.com. Reboot if the installer asks.
2. Install **Python 3.12 64-bit** from python.org. Keep "py launcher" ticked.
3. Unzip `M17Link-<version>-windows-x64.zip` somewhere you can write, such as `C:\M17Link`. Avoid Program Files.
4. Double-click `INSTALL_SDR.bat`. It creates `.venv-sdr` with numpy, which needs internet once.
5. Double-click `TEST_OFFLINE.bat`. It must end with `RESULT: PASS`.

## Before each session

1. Close every other program that can open the RSP1B: SDRuno, SDR#, HDSDR, CubicSDR, GQRX, SDR++, OnAir, a second
   SDRconnect, and any rtl_tcp or SoapySDR server. In Task Manager, end `SDRuno.exe`, `SDRSharp.exe`,
   `HDSDR.exe`, `CubicSDR.exe`, `sdrpp.exe` and any extra `SDRconnect.exe`. `CHECK_SDR.bat` lists the ones it finds.
2. Plug in the RSP1B and start SDRconnect. Select the RSP1B and press Play. You should see the spectrum.
3. In SDRconnect, open Preferences, then **WebSocket Server**. Turn it on with port **5454**. If Windows Firewall asks,
   allow **Private networks only**. The receiver connects from the same PC, so no public access is needed.
4. Run `CHECK_SDR.bat`. Expected: Python OK, numpy OK, M17Link native library OK, decoder self-test OK, SDRplay API
   service OK, `SDRconnect WebSocket API (127.0.0.1:5454)` OK, and the device listed.

## Choosing the RSP1B and the frequency

- `SETUP_TELEGRAM.bat` asks for the DM32's M17 channel frequency in MHz, such as 433.475. If SDRconnect has more than
  one device, it asks for the RSP1B's serial. With one device, SDRconnect's active device is used.
- The SDR is tuned **50 kHz below** the channel (`lo_offset_hz = 50000`), so the channel avoids the DC spike at the
  centre. The IQ rate is **250000 S/s**. SDRconnect accepts only 62500, 125000, 250000, 500000, 1M, 2M, 6M, 8M and
  10M, and silently refuses other rates. The receiver checks that the rate took effect.
- Gain: start with SDRconnect's AGC off and the LNA state at a middle value. If the receiver shows an overload
  report, or the level is above about -10 dBFS, raise the LNA state. On SDRplay devices a higher state means less
  gain. You can also move the DM32 farther away. A DM32 a metre away at full power will overload the RSP1B.
- To keep your own SDRconnect settings and only listen, set `control = false` in `sdr_rx.toml`. The receiver then
  uses SDRconnect's current rate and centre, and refuses to start if the channel is outside that band.

## Is IQ really arriving?

`START_RSP1B_RX.bat` shows:

- `IQ  250000 S/s set, ~250000 S/s measured`. The measured rate is wall-clock based. Well below the set rate means
  SDRconnect is dropping data, which it does silently after about 2.5 s of backlog. The receiver counts it as gaps.
- `Gaps / overflows`, `repeated buffers` and `overload reports`.
- `Channel level ... dBFS (uncalibrated)`, and how far the channel is above the band median. Key the DM32: the level
  should rise by tens of dB. This is not dBm and not an SNR.
- `STATUS`: `RECEIVING_IQ` (IQ but no M17 for 30 s), `M17_DETECTED` (sync seen), `PACKET_VALID` (a CRC-valid packet
  in the last 60 s), `IQ_STALLED`, `NO_DEVICE` or `DEVICE_BUSY`.

The session log is in `%APPDATA%\M17Link\sessions\<date>-<id>-live\`. It holds `events.jsonl` (every stage),
`messages.csv` and `summary.json`. It contains no token.

## If nothing decodes

| What you see | Likely cause | Try |
|---|---|---|
| `NO_DEVICE`: nothing listening | WebSocket Server off | Preferences, WebSocket Server, port 5454 |
| `DEVICE_BUSY` | another program holds the RSP1B, or `can_control` is false | close the others; or `control = false` |
| IQ OK, level does not rise when keying | wrong frequency, or the DM32 is not in M17 data mode | check the channel MHz; see FIELD_TEST_TODAY_HE.md |
| Level rises, `M17 sync 0` | deviation polarity, or the frequency more than about 3 kHz off | `invert = true`; check the DM32 frequency |
| Sync rises, `LSF fail` rises | weak or overloaded signal | move the radio, change the LNA state |
| `CRC fail` rises | weak, overloaded, or IQ gaps | as above; look at gaps and the measured rate |
| Messages decoded, `filtered` | callsign not in `allowed_sources` | add your exact callsign |

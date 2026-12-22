# Receive-only gateway with the RSP1B (Raspberry Pi 5 `oldsdr`, Debian 13 ARM64)

One SDRplay RSP1B, no Pluto, no DM32 cable, no transmitter. Backend `radio.backend = "rsp1b"` of the vehicle gateway:
the same receiver as `m17link_sdr`, with the gateway's storage, web application and Telegram.

## What is verified, and what is not

| Claim | Evidence |
|---|---|
| DM32 → RSP1B → SoapySDR → `m17link_sdr` → Telegram: SMS, Hebrew, 250 kS/s, 50 kHz LO offset, modem receiver; 120 s, 29,998,080 samples, no overflows or gaps | **HARDWARE** (operator, standalone receiver) |
| The `rsp1b` gateway backend: SMS, voice 3200 / 1600, D1 position, filters, Telegram routing | **SYNTHETIC** IQ, mock Telegram |
| `record-voice` WAV files | **SYNTHETIC** IQ |
| Live voice from a DM32 off the air (the run above saw 154 stream-frame *candidates*; no call was assembled or heard) | **Not verified** |
| Live location from a DM32 through the RSP1B | **Not verified** |
| The gateway backend, web application, service unit on this Pi | **Not verified** |

**Update 2026-12-22 (operator-reported, no files attached):** this gateway runs on `oldsdr` with the RSP1B as a
systemd user service behind Tailscale Serve, with live SMS, voice, GPS and DT1. The statements in the section above
about what had not run were true when it was written. See the
[validation matrix](HARDWARE_VALIDATION_MATRIX.md). Switching to a DM32: [DM32_BRINGUP](DM32_BRINGUP.md).

## 1. Update the tree (the SDR drivers stay as they are)

The branch contains the `SoapySDRKwargs` fix, so set your local edit of that file aside first.

```bash
cd ~/m17link/FP2 && git stash push sdr/m17link_sdr/sources.py
```
```bash
cd ~/m17link/FP2 && git fetch origin integration/vehicle-gateway-rsp1b && git switch integration/vehicle-gateway-rsp1b
```

## 2. Environment and checks

Set `VENV` to your existing virtual environment (made with `--system-site-packages`, so SoapySDR is visible).

```bash
VENV=~/m17link/FP2/.venv; cd ~/m17link/FP2 && . $VENV/bin/activate && export PYTHONPATH=$PWD/sdr:$PWD/host/sdk/python:$PWD/gateway/vgw
```
```bash
pip install -r gateway/vgw/requirements.txt
```
```bash
cmake -S . -B build && cmake --build build --target m17link_core -j4
```
```bash
python -c "import SoapySDR; from m17link import core, voice_msg; print(len(SoapySDR.Device.enumerate('driver=sdrplay')), 'SDR; Codec 2', voice_msg.Codec2().available)"
```

Expected: `1 SDR; Codec 2 True`. Needed from the OS: `libcodec2-1.2`, `ffmpeg` (both already there; ffmpeg only for
OGG/Opus playback and Telegram voice). The web application is built once, on the Pi or another machine (Node 20+):

```bash
sudo apt install nodejs npm
```
```bash
bash gateway/scripts/build_frontend.sh
```

## 3. SMS

Standalone receiver, unchanged (your existing `sdr_rx.toml`, forwards to Telegram):

```bash
python -m m17link_sdr run --receiver modem
```

The gateway replaces it. **Stop the standalone receiver first**: both take the same device lock, the second one is
refused (`DEVICE_BUSY` / "device in use"), so a message is never forwarded by both. Keep `rx_args` equal to
`soapy_args`, and run both as the same user. SDRconnect or SDRuno holding the RSP1B shows as `DEVICE_BUSY`.

## 4. WAV voice recording (no gateway)

Record your own, authorised test call. Replace the frequency and callsign.

```bash
python -m m17link_sdr record-voice --frequency 431850000 --src 4X1ABC --out ~/m17link/wav
```

Key the DM32 once on digital voice. It prints the file, its length and the missing frames. Play it:

```bash
ffplay -nodisp -autoexit ~/m17link/wav/*.wav
```

## 5. Web dashboard (SMS, voice, map)

```bash
cp gateway/deployment/raspberry-pi/profiles/oldsdr-rsp1b.toml ~/m17link/rsp1b-gateway.toml && nano ~/m17link/rsp1b-gateway.toml
```
```bash
python -m m17link_vgw check-config --config ~/m17link/rsp1b-gateway.toml
```
```bash
python -m m17link_vgw token create admin --role admin --config ~/m17link/rsp1b-gateway.toml
```
```bash
python -m m17link_vgw run --config ~/m17link/rsp1b-gateway.toml
```

From your computer, then open <http://127.0.0.1:8480>, sign in with the token and switch the language to Hebrew:

```bash
ssh -L 8480:127.0.0.1:8480 oldsdr
```

Stop with Ctrl+C; start again with the same command (history is kept). Health: Radio page, or `/api/v1/radio`
(sample rate, gaps, overflows, overload reports, decoder counters, level, last errors). Levels are dBFS and SNR only:
the SDR is uncalibrated, no dBm is shown.

**Voice in the gateway** is off until `voice_record = true`; calls then appear on the Voice page with playback and
*Download WAV*. `voice_telegram = true` also sends them to Telegram (OGG/Opus).

**Telegram**: `mode = "mock"` sends nothing. For live use set `mode = "live"`, `token_file` (the standalone token file,
mode 600) and a `[[telegram.routes]]` with `chat_id_file` (a file holding the number) or `chat_id`. Only sources in
`allowed_sources` are forwarded. Recordings and synthetic IQ never reach a real bot.

## 6. GPS

Position reports are stored with time, source and fix age and shown on the Map page (stale / lost after 90 / 180 s);
no position is made up, and a report with no fix is shown as such.

- Legacy Location v1: accepted from `[field] station` only.
- D1 / DT1: accepted only when addressed to `[gateway] callsign`.

Set those two, turn location sharing on at the radio yourself, run the gateway (section 5) and open the Map page.
To see raw decodes without the gateway, run the standalone receiver (section 3): location reports appear as
`LOCATION` events in its session log (`python -m m17link_sdr logs-dir`).

Telegram live location is off. It needs all of: `sharing_enabled = true`, the station in `location.telegram_sources`,
and a route to a private chat (a positive chat id). A callsign filter is not authentication.

## 7. Optional service (not installed, not enabled)

```bash
mkdir -p ~/.config/systemd/user && cp gateway/deployment/systemd/m17link-rsp1b-rx.service ~/.config/systemd/user/
```

Check the paths inside it (checkout, virtual environment, configuration), then:

```bash
systemctl --user daemon-reload && systemctl --user start m17link-rsp1b-rx
```
```bash
journalctl --user -u m17link-rsp1b-rx -f
```

`systemctl --user enable` would start it at login; do that only when you want it.

## Back to the previous state

```bash
git -C ~/m17link/FP2 switch - && git -C ~/m17link/FP2 stash pop
```

## Outstanding hardware tests

1. Gateway SMS off the air: 10 messages including Hebrew, `gaps = 0`, no duplicate in Telegram.
2. `record-voice`, 3200 and 1600: intelligible audio, missing-frame count, end of call heard.
3. Gateway voice: record, play in the browser, download, Telegram voice.
4. Location: v1 and D1 from the DM32 on the map; fix age and stale state.
5. A 30 minute run; unplug and replug the RSP1B (`reconnecting`, then `connected`); a second program refused.

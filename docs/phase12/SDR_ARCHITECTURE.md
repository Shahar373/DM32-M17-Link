<!-- SPDX-License-Identifier: MIT -->
# Phase 12 SDR receiver: architecture

Receive only, from the antenna to an optional Telegram notification. Nothing in `sdr/` can transmit: no TX stream,
no PTT, no acknowledgement, no network listener.

```
 RSP1A/RSP1B ─USB─ SDRplay API ─ SDRconnect ─ws://127.0.0.1:5454─┐
 ADALM-Pluto / RSP (SoapySDR, RX stream only) ─────────────┤   sources.py: IqSource.read() -> Block(z, wall, gap, retuned, device_changed)
 SigMF / raw recording (REPLAY or SYNTHETIC) ──────────────┤   stats: rate measured against wall clock, gaps, overflows,
 Synthetic scene (real M17 encoder) ───────────────────────┘          repeated buffers, overload reports
                                │
                runner.ReceiverRun.step()  ── gap → decoder.discontinuity()   retune → decoder.retune()
                                │                                 on_block → spectrum / IqRecorder (bounded)
                decoder.Decoder.feed()
                  ├ ChannelLevel: in-channel dBFS per 4096-sample FFT, height above the band median (not SNR)
                  └ m17link.core.IqReceiver (C, libm17link): tune, decimate, FM discriminator, 48 kS/s,
                      sync → LSF (Viterbi + CRC) → packet frames → packet CRC-16 / stream frames
                                │ events: sync, lsf, packet, stream, eot, lost
                Decoder message layer: SMS 0x05 (one trailing NUL, strict UTF-8), VD RAW packet (exact length,
                  VD CRC), VD in 1600 slots (SlotReceiver), encrypted and unknown types rejected, duplicates suppressed
                                │ Message(label LIVE | REPLAY | SYNTHETIC, src, dst, CAN, text, level, crc)
           ┌────────────────────┼───────────────────────────┐
 session.SessionLog      bridge.Bridge (Telegram)            UI: cli.render() / Studio SDR monitor
 events.jsonl            policy: enabled, LIVE only,        status: NO_DEVICE DEVICE_BUSY CONFIG_ERROR
 messages.csv            allow-listed source (required),    RECEIVING_IQ NO_M17_SYNC M17_DETECTED PACKET_VALID
 summary.json            destination/CAN filters            IQ_STALLED; TELEGRAM_DISABLED/READY/SENDING/ERROR
                         bounded queue + overflow kept,
                         429/backoff/possible-repeat
                                │ HTTPS
                         api.telegram.org → one private chat
```

## Modules (`sdr/m17link_sdr/`)

| Module | Role |
|---|---|
| `wsclient.py` | RFC 6455 client (stdlib): handshake check, fragmentation, ping/pong, timeouts that never lose bytes |
| `sources.py` | SDRconnect (WebSocket API 1.0.3), SoapySDR/Pluto (RX stream only), file, synthetic; operator RX controls |
| `decoder.py` | Level meter, C receiver wrapper, message parsing and checks, duplicate filter, stage counters |
| `runner.py` | The loop, the status snapshot, the session's stage-event trail |
| `bridge.py`, `telegram.py` | Forwarding policy and delivery; Bot API client that never puts the token in errors |
| `config.py` | TOML configuration (no secrets), token file with user-only permissions (chmod 600 or SDDL-checked ACL) |
| `session.py` | Per-session logs |
| `recorder.py` | Bounded SigMF ci16 recording |
| `campaign.py`, `dataset.py` | Field-campaign analysis, regression dataset, benchmark |
| `checker.py`, `cli.py` | `check`, `setup`, `telegram-test`, `offline-test`, `run`, `devices`, `campaign`, `dataset`, `bench` |
| `fake_sdrconnect.py` | Stand-in SDRconnect for tests and the offline test (127.0.0.1 only; SYNTHETIC IQ) |

Studio: `studio/m17link_studio/sdr_monitor_view.py` (tab "SDR monitor (RX)"). It uses the same `ReceiverRun` and
never forwards. OnAir: `plugins/onair` (see ONAIR_COMPATIBILITY.md).

## Labels

`LIVE` comes from an SDR. `REPLAY` is a recording of anything not marked synthetic. `SYNTHETIC` is generated, or a
recording marked `m17link:synthetic`. Only LIVE can reach a real Telegram chat. A source cannot tell the stand-in
SDRconnect from the real one, so tests that use it set the label to SYNTHETIC themselves.

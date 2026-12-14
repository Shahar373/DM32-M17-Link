<!-- SPDX-License-Identifier: MIT -->
# SDR receiver: decoder validation (Milestone A)

Everything here is **SYNTHETIC**. The transmissions are made by M17Link's own M17 encoder (`m17_tx_packet_symbols`,
the code the DM32 firmware links), FM-modulated to complex IQ, and decoded by `m17_iq_rx_*` plus the
`m17link_sdr.decoder` message layer. This proves the software chain. It does not prove the RF path, the RSP1A's or RSP1B's
sensitivity or SDRconnect's behaviour, so no sensitivity figure here is a measured RSP1A, RSP1B or Pluto figure.

Suite: `tests/sdr/test_sdr_receiver.py`. It runs in CI on Linux (`linux` job) and on Windows, against the
packaged DLL (`windows-validation` job). `TEST_OFFLINE.bat` from the package also runs on the Windows runner.

| Area | What is checked | Result |
|---|---|---|
| The 10 field messages (Hebrew, English, mixed) | byte-for-byte UTF-8, src/dst/CAN, `crc=valid`, label SYNTHETIC | pass |
| SMS packet (0x05) and VD RAW packet | VD bytes equal the firmware vector `text_utf8_dst_ackreq`; id and ACKREQ recovered | pass |
| VD in Codec 2 1600 slots | the firmware's two copies give one message (duplicates = 1) | pass |
| Invalid packet CRC | a frame spliced from another packet (valid FEC, wrong CRC): crc_fail = 1, no message | pass |
| Truncated transmission | cut at 55 %: no message, crc_valid = 0 | pass |
| Noise only, weak signals | 2 M samples of noise: no message; at 4 low levels, whatever decodes is exactly right | pass |
| Encrypted LSF | never a message; the parser rejects encrypted packet data | pass |
| Unsupported or malformed | non-text type counted as unsupported; SMS without NUL, with an inner NUL, or bad UTF-8 rejected | pass |
| Block sizes | 1, 7, 1000, 4096, random 1..200000, 1 M samples | pass |
| Sample rates | 62.5k, 125k, 250k, 500k, 1M, 2M (every SDRconnect rate up to 2M) | pass |
| Frequency error | ±1.5 kHz and ±3 kHz | pass |
| Frequency error, measured once (not a test) | strong clean signal, 10 messages: all decoded from -7.5 to +7.5 kHz, none at ±8 kHz (channel filter edge). Weak signals lose margin sooner; the tests assert ±3 kHz | info |
| int16 path | SDRconnect's S16 format: hard clipped (amplitude 2.5) and a few LSBs | pass |
| Duplicates | the same text sent twice gives two messages; the same packet event seen twice gives one | pass |
| Discontinuity | 40 ms cut in a transmission: that message dropped, the next decoded | pass |
| Level | amplitude 0.1 reports -20 dBFS ±0.6, more than 20 dB above the band median | pass |
| SDRconnect protocol | stand-in server: rate and centre set and confirmed, IQ type 2, refused rate, `can_control` false, no device, nothing listening | pass |
| Drop and retune | server drops 0.8 s and retunes 10 kHz: gap counted, decoder rebuilt and retuned, both messages decoded | pass |
| WebSocket client | fragmented binary message across a timeout, ping/pong, 16-bit length, server close | pass |
| Telegram policy | allow-list required; destination and CAN filters; disabled; SYNTHETIC or REPLAY never to a real bot | pass |
| Telegram delivery | 429 `retry_after`, backoff, timeout gives "possible repeat", queue full keeps messages, wrong chat kept unsent | pass |
| Telegram down | the receiver keeps decoding; all 5 messages delivered once the API recovers | pass |
| Config and secrets | validation messages; no token field in the config; token file mode 0600 (POSIX) or icacls (Windows); token absent from errors and logs | pass |
| Event trail | RF_DETECTED, M17_SYNC, LSF_VALID, PACKET_RECEIVED, CRC_VALID, MESSAGE_DECODED, MESSAGE_ACCEPTED, TELEGRAM_QUEUED, TELEGRAM_API_ACCEPTED, MESSAGE_FILTERED | pass |

Not covered yet: real RSP1A / RSP1B IQ (LIVE_SDR_UNVERIFIED), real SDRconnect timing and buffering, the Pluto through SoapySDR
path, and DM32 transmitter frequency error and deviation as measured.

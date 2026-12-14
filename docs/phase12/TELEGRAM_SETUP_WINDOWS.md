<!-- SPDX-License-Identifier: MIT -->
# Telegram notifications (receive-only bridge)

A message the SDR decodes can be sent **as a Telegram notification to one private chat**, and only when all of
these hold:

- forwarding is enabled (`telegram.enabled = true`, off by default);
- the message is **LIVE**, decoded from real IQ. SYNTHETIC and REPLAY messages are never sent to a real bot; only
  the mock bot in tests sees them;
- the source callsign is in `filters.allowed_sources` (required; an empty list forwards nothing);
- the destination and CAN are in `allowed_destinations` and `allowed_can`, if you set them;
- the LSF CRC and the packet CRC are valid. Encrypted, malformed or non-text packets are never forwarded.

Nothing is ever transmitted over the air: no acknowledgement, no reply, no PTT. The bridge has no network listener.
It only calls `api.telegram.org`.

## Your own bot

You create the bot yourself. The coding agent never creates one or sees your token.

1. In Telegram, talk to **@BotFather**, send `/newbot`, and pick a name and a username. It gives you a token.
2. Open your new bot and press **Start** (or send any message). A bot can only write to someone who has done this.
3. Run `SETUP_TELEGRAM.bat`:
   - channel frequency, SDR, receiver name;
   - **your callsign(s)**: only these are ever forwarded;
   - paste the token. It is hidden while typed, checked with `getMe`, and written to
     `%APPDATA%\M17Link\telegram_token.txt` with access limited to your Windows user (icacls). It never goes into
     the configuration file, the command line, the logs or a screenshot;
   - the wizard reads your bot's `getUpdates` and lists the private chats that wrote to it. Choose yours, and it
     checks the chat with `getChat`;
   - optionally, a Telegram-only test message, labelled as such;
   - enable forwarding.
4. `TEST_TELEGRAM.bat` sends that labelled test message again at any time.

The configuration is `%APPDATA%\M17Link\sdr_rx.toml`. `CHECK_SDR.bat --online` also checks the token and the chat.

## What a notification looks like

```
📻 M17LINK — New message

From: 4Z5ABC
To: @ALL
Receiver: RSP1B via sdrconnect
Time: 2026-12-14 18:30:05 IST
Frequency: 433.475000 MHz
Signal: -31.2 dBFS (uncalibrated SDR level, 38 dB above the band median)
CRC: Valid
Format: M17 SMS packet
CAN: 0

הודעה מהרדיו לטלגרם
```

## Delivery

- The queue is bounded (`queue_max`, default 200). If it is full, newer messages are kept in an overflow list, not
  dropped. Messages still unsent at exit are listed on screen and in `summary.json`.
- HTTP 429 waits for Telegram's `retry_after`. Network errors back off exponentially, up to 60 s. Decoding goes on
  meanwhile.
- If a request times out, Telegram may or may not have the message. The resend is prefixed
  `⚠️ Possible repeat` and counted as `uncertain`.
- `TELEGRAM_API_ACCEPTED` means Telegram's API accepted the message. It does not prove that anyone read it.

Events in `events.jsonl`: `MESSAGE_ACCEPTED`, `MESSAGE_FILTERED` (with the reason), `TELEGRAM_QUEUED`,
`TELEGRAM_API_ACCEPTED`, `TELEGRAM_FAILED`, `TELEGRAM_UNCERTAIN`.

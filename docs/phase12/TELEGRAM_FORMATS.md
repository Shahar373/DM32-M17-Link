# Telegram notification formats — Phase 12.4

Status: IMPLEMENTED, HOST_VERIFIED (`tests/sdr/test_telegram_formats.py`, offline: the mock API or no API).
No real Telegram API call was made during development.

## Choose

In `sdr_rx.toml` (`%APPDATA%\M17Link\sdr_rx.toml` on Windows):

```toml
[telegram]
format = "detailed"   # the default; the text Phase 12 sent, unchanged
# format = "compact"  # three lines and the message
```

A configuration without `format` loads as `detailed`, so an existing setup and bot keep working without any change.
Any other value is refused at load time: `[telegram] format must be detailed or compact`.

## Preview without sending

```
python -m m17link_sdr telegram-preview                  (both formats)
python -m m17link_sdr telegram-preview --format compact --json
```

The preview uses two SYNTHETIC fixture messages (N0CALL-1 → @ALL "QSL, all good here" and N1TEST → N0CALL
"הכול תקין, נתראה מחר"). It reads no token, opens no network connection and sends nothing. Its real output is in
`docs/development/ui-previews/phase12-4/telegram/`.

COMPACT:

```
🧪 SYNTHETIC N0CALL-1 → @ALL
18:30:05 · 433.4750 MHz · -23 dBFS uncal.
QSL, all good here
```

A live message starts with 📻 instead of the 🧪 label. Frequency and level appear only when known. The level is the
SDR's uncalibrated dBFS, marked "uncal.", never dBm.

DETAILED: the full block (sender, destination, receiver, UTC time, frequency, uncalibrated level, CRC, format, CAN,
then the text), as before.

## What did not change

- The source allow-list: only allow-listed callsigns are forwarded, in either format.
- SYNTHETIC and REPLAY messages are never sent to a real chat, whatever the format.
- The token stays in its own file; neither format nor the preview prints it.
- A notification says the receiver decoded the message. It does not claim the sender's radio got a receipt.

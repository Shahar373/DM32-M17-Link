# Windows package — Phase 12.4

Target: Windows 10/11 x64, Python 3.12 x64, Windows PowerShell 5.1 (the launchers are plain `.bat` files run by
`cmd.exe`; PowerShell is needed only for the CI checks). The package copies every `sdr/windows/*.bat` next to the
Python package (`tools/scripts/package_windows.sh`).

## Launchers

| File | Runs | Touches the radio, RF or Telegram? |
|---|---|---|
| `CHECK_SDR.bat` | `check`: Python, decoder self-test, SDRplay service, SDRconnect, configuration | no (read only) |
| `INSTALL_SDR.bat` | installs the Python requirements | no |
| `TEST_OFFLINE.bat` | `offline-test`: 10 SYNTHETIC messages end to end through the stand-in SDRconnect | no |
| `TEST_CAMPAIGN.bat` | **new**: `campaign --offline --count 100` | no |
| `START_SDRPLAY_RX.bat`, `START_RSP1B_RX.bat` | receive through SDRconnect; forwards allow-listed LIVE messages if Telegram is enabled | receive only; Telegram if configured |
| `START_PLUTO_RX.bat` | receive through SoapySDR / PlutoSDR | receive only; Telegram if configured |
| `SETUP_TELEGRAM.bat` | the setup questions; keeps an existing configuration and token | no network until you test |
| `TEST_TELEGRAM.bat` | sends one test message to your configured chat | **yes: Telegram** (the operator's own action) |
| `OPEN_SESSION_LOGS.bat` | **new**: `logs-dir --open`, opens the session log folder in Explorer | no |
| `EXPORT_DIAGNOSTICS.bat` | **new**: `export-diagnostics`, writes a ZIP for a support request | no (sends nothing) |

Every launcher pauses at the end unless `M17_NOPAUSE` is set, and returns the command's exit status.

## Diagnostics ZIP

`EXPORT_DIAGNOSTICS.bat [--output DIR|FILE.zip] [--last 5] [--include-messages] [--include-iq]`

Always left out: the Telegram token (the token file is never opened), the chat ID, the allow-lists (only their
count), and every private setting. The home folder becomes `~` and the user name `<user>` in every path and log line,
and anything shaped like a bot token is replaced. Left out unless asked for: the text and payload of received
messages, and raw IQ recordings. `MANIFEST.json` inside lists what is included and what was left out.
Tests: `tests/sdr/test_diag_export.py` (searches the whole ZIP for the token, the chat ID and the message text).

## What has been verified where

| Check | Where | Status |
|---|---|---|
| `tests/sdr` (including Phase 12.4 tests) on Windows against the package's DLL | CI job `windows-validation` | runs on push; see the run for this commit (WINDOWS_CI_VERIFIED only once it is green) |
| `TEST_OFFLINE.bat`, `CHECK_SDR.bat` from the unzipped package | CI `windows-validation` | as in Phase 12 |
| `TEST_CAMPAIGN.bat`, `EXPORT_DIAGNOSTICS.bat`, `OPEN_SESSION_LOGS.bat` from the unzipped package | CI `windows-validation` (added in Phase 12.4) | runs on push |
| the same commands on Linux | this development session | HOST_VERIFIED |
| SDRplay / Pluto hardware, Telegram to a real chat | the operator's PC | BLOCKED_BY_HARDWARE (not run in development) |

`OPEN_SESSION_LOGS.bat` opens Explorer only on an interactive desktop; on the CI runner it prints the folder.

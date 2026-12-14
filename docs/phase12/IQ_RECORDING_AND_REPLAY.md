<!-- SPDX-License-Identifier: MIT -->
# IQ recording and replay

Recording is **off by default** and always bounded: at most 600 s and 2 GB per recording. A recording never
overwrites an existing file.

| How | Command |
|---|---|
| While receiving | `py -3.12 -m m17link_sdr run --record 60` (first 60 s; `--record-dir` to choose the folder) |
| From Studio | SDR monitor tab: set the seconds, press "Record IQ" |
| Default folder | `%APPDATA%\M17Link\recordings\<date>-<label>.sigmf-meta/.sigmf-data` |

Format: SigMF, `ci16_le` (the int16 SDRconnect delivers). The metadata holds the rate, the centre frequency, the
channel, `m17link:label`, the number of clipped values, and the note "Receive-only artefact: never to be
transmitted". At 250 kS/s a minute is 60 MB.

## Replay

- `source = "file"`, `file = "...sigmf-meta"` in `sdr_rx.toml`, then `run`. Or Studio, SDR monitor, "Recording".
- A replay of a LIVE recording is labelled **REPLAY**, and a SYNTHETIC one stays **SYNTHETIC**. Neither is ever
  forwarded to a real Telegram chat.
- Recordings go only into the decoder. M17Link has no path that sends a recording to a transmitter, and none will
  be added.

## Regression dataset

`py -3.12 -m m17link_sdr dataset make DIR` writes 9 SYNTHETIC cases plus `manifest.json` (expected messages,
SHA-256). `dataset check DIR` decodes them all and compares. The cases are deterministic (fixed seeds), so the
dataset is rebuilt rather than committed. CI does this on Linux (in the tests) and on Windows.

To add a field recording as a regression case, put its `.sigmf-meta/.sigmf-data` in the folder and add an entry to
`manifest.json`: `{"name", "file", "channel_hz", "expect": [texts in order]}`. Leave out `sha256` if you don't want
a check. Share only recordings of your own station.

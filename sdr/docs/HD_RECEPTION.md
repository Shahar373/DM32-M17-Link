<!-- SPDX-License-Identifier: MIT -->
# HD reception in the SDR receiver (EXPERIMENTAL)

The receiver can also listen for this project's two experimental modes, HD LIVE voice and HD DATA. It is **off by default, receives only, and is for research
only**: patents and licences for IMBE are still under review.

**No HD signal was ever received by an SDR.** Everything below is HOST (tests on a computer) or SYNTHETIC (generated IQ). Nothing here is M17.

## Use

```bash
python -m m17link_sdr run --hd                      # beside normal M17 reception; or [hd] enabled = true in sdr_rx.toml
python -m m17link_sdr hd-decode RECORDING [--json] [--save-dir DIR] [--offset HZ]
```

`[hd] save_dir` (or `--save-dir`) keeps received files and voice messages, at most 200 a run. A voice message also becomes a WAV if this computer has the codec.
Without it, only their names and sizes are logged. For the speech of a live call use the research tool: `python -m hdsdr FILE --wav OUT.wav`.

With the switch off nothing changes: same events, same log, same status, same configuration file. With it on, M17 decoding is untouched; if the HD part fails,
it logs `HD_ERROR` and stops while M17 goes on.

## Events

They go to the session log (`events.jsonl`) and to a count in the status. **They never go to Telegram**, to `messages.csv` or to the Station Map. Each has
`mode: HD`, `experimental: true` and the source's label (LIVE, REPLAY, SYNTHETIC). Contents are under `body`, which the diagnostics export leaves out.

| Event | Meaning |
|---|---|
| `HD_CALL_START`, `HD_CALL_END` | a voice call: who, frames, frames lost, why it ended |
| `HD_BURST` | one burst of a transfer; `have` of `total` frames are known now |
| `HD_OBJECT` | `complete`, `duplicate`, `damaged`, `too_large` (over 65,536 bytes), or `unchecked` (the package `hddata/m17link_hd` is missing) |
| `HD_INTERRUPTED` | no news for 30 s, cancelled, or reception ended: N of M frames. A later burst continues it, for up to an hour |
| `HD_ANSWER`, `HD_CONTROL` | what the stations tell each other |
| `HD_DELIVERY_EVIDENCE` | the addressee was heard saying COMPLETE for a transfer heard here |
| `HD_REFUSED`, `HD_ERROR` | a valid header of another version, kind or codec, or one that contradicts itself; a fault |

## What it can and cannot say

- It is a listener: it never answers and cannot ask for a missing frame. An object it has whole may not have reached its addressee, and the other way round.
- `complete` means complete **here**. Delivery is `not known` until the addressee's own COMPLETE is heard, and even that is not proof: nothing in HD DATA shows who
  really sent a burst.
- Frames count only after their CRC-16; an object after its CRC-32 and its own rules (a file also has a SHA-256).
- If both header copies of a burst are lost, the burst is lost.

## How it works

`hd_rx.py` turns IQ into calls and bursts: 48 kHz inside, FM discriminator, matched filter, sync search, both header copies added, Viterbi. `hd.py` puts transfers together.
The demodulator and decoder were written from the protocol documents ([HD LIVE](../../research/m17link-hd-voice-data/HD_LIVE_PROTOCOL.md),
[HD DATA](../../docs/hd-data/PROTOCOL.md)) and share no code with the transmitters, the firmware or `hddata/m17link_hd/wire.py`. Only the object bodies are read with
`m17link_hd/objects.py`. numpy is the only dependency.

Memory is bounded: 16 unfinished transfers, 256 known ones, 1,024 remembered objects. Beyond that the oldest is reported as interrupted and dropped.

## Measured

SYNTHETIC, white noise, no fading, ideal transmitter, finding the burst included ([data](../../docs/fp3/data/sdr_hd_sweep.json), `sdr/benchmarks/hd_sweep.py`).
Share of all frames received, carrier in the middle:

| C/N0, dB-Hz | 44 | 45 | 46 | 47 | 48 | 49 | 50 | 52 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| voice | 50 % | 75 % | 98 % | 100 % | 100 % | 100 % | 100 % | 100 % |
| data rate 1 | 11 % | 58 % | 88 % | 98 % | 100 % | 100 % | 100 % | 100 % |
| data rate 2 | 3 % | 26 % | 63 % | 85 % | 97 % | 100 % | 100 % | 100 % |
| data rate 3 | 0 % | 7 % | 38 % | 74 % | 90 % | 98 % | 99 % | 100 % |

At ±600 Hz the loss is up to about half a dB. No wrong data frame was accepted in 43,200 sent; 360 s of noise and 105 s of M17 gave no HD event.
Each point is 24 bursts of 25 frames, so differences of a few points are chance.

HOST, one core of a shared x86 machine, noise only (the most work for the search): about 0.2 s of CPU per second at 250 kS/s and 0.45 s at 2 MS/s; the M17 decoder
needs 0.03 and 0.1. Not measured on a Raspberry Pi.

## RSP1B, when a supervised session comes

- Use the M17 settings: SDRconnect, 250 kS/s, `lo_offset_hz` 50000. Any rate from 48 kS/s works; above 2 MS/s it is too slow for live use.
- There is no automatic frequency correction for HD. ±600 Hz were tested, that is 1.4 ppm at 433 MHz for radio and SDR together. Calibrate first
  ([FREQUENCY_CALIBRATION.md](FREQUENCY_CALIBRATION.md)).
- Record IQ (`run --hd --record 60`) and decode the file again with `hd-decode`: the recording is the evidence, the event is not.
- Levels are uncalibrated, so the RSP1B gives relative sensitivity only.
- Not verified: a real transmitter's pulse shape, fading, neighbouring channels, overload.

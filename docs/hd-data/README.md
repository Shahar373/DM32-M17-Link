<!-- SPDX-License-Identifier: MIT -->
# HD DATA prototype

Reliable text, positions, telemetry, small files and recorded voice messages over an M17-shaped 4FSK carrier. It runs **on computers only**. The radio would act as a modem.

| | State |
|---|---|
| Transport, storage, tests | HOST and SIMULATION |
| Gateway API, Studio tab | SIMULATION, off by default in the Gateway |
| Raw-frame interface to a radio | specified and simulated; **no firmware implements it** |
| Handheld text and position in C | investigation code: runs on the computer, compiles for the DM32's processor, is in no firmware profile |
| Anything on air | **not verified, and disabled in code** |

HD DATA frames are not M17 packets. An ordinary M17 radio does not decode them.

## Try it

```bash
pip install numpy
PYTHONPATH=hddata:host/sdk/python python -m m17link_hd --link weak
PYTHONPATH=hddata:host/sdk/python python -m m17link_hd --link weak --mcs 1 --file README.md
```

- **Studio:** Messenger → "HD DATA (simulation)" → Start simulation. The *Interrupted* link shows interruption and resuming.
- **Gateway** (simulator backend only): set `[hddata] enabled = true`. API: [gateway/docs/api/API.md](../../gateway/docs/api/API.md). There is no web page yet.
- **Voice** needs a codec library: `libopus` for Opus; for IMBE the library that `research/m17link-hd-voice-data` builds, or `M17LINK_HD_MBE`. IMBE's
  patent and licence position is open: [legal review](../../research/m17link-hd-voice-data/CODEC_COMPARISON.md) comes before any use beyond research.

## What the operator sees

| State | Meaning |
|---|---|
| QUEUED | Waiting. |
| HELD | Was waiting when the program stopped. Sent only after *Release*. |
| SENDING, WAITING | On its way; waiting for an answer. |
| **DELIVERED** | The other station checked **and stored** the whole object. |
| **INTERRUPTED** | Did not arrive whole. *Resume* asks what is there and sends only the rest. |
| **UNKNOWN** | May or may not have arrived. Nothing is repeated automatically. *Resume* asks again. |
| REJECTED | The other station refused it, for example as too large or damaged. |
| CANCELLED | Cancelled here. |

## Documents

| | |
|---|---|
| [PROTOCOL](PROTOCOL.md) | frames, repeats, delivery rules, storage |
| [RAW_FRAME_INTERFACE](RAW_FRAME_INTERFACE.md) | what a DM32 firmware would have to offer |
| [COMPARISON](COMPARISON.md) | against M17 packets and APL |
| [HANDHELD_TEXT_POSITION](HANDHELD_TEXT_POSITION.md) | without a computer: text and position |
| [HANDHELD_VOICE_STORAGE](HANDHELD_VOICE_STORAGE.md) | without a computer: stored voice, **no-go** |
| [INTEGRATION_ROADMAP](INTEGRATION_ROADMAP.md) | what has to happen, in which order, and who decides |
| [HANDOFF](HANDOFF.md) | what this branch contains and what was tested |

## Code and tests

`hddata/m17link_hd/`: `wire` (coding), `arq`, `objects`, `voice`, `store`, `rawif`, `station`, `sim`, `session`. `hddata/c/`: the handheld code. `hddata/vectors/`: golden vectors.
`hddata/bench/`: benchmarks.

```bash
python -m pytest -q tests/hddata
python -m pytest -q tests/integration/test_hddata_studio.py          # needs PySide6
cd gateway && PYTHONPATH=vgw python -m pytest -q tests/integration/test_api_hddata.py
```

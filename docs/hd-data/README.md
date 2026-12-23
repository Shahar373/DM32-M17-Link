<!-- SPDX-License-Identifier: MIT -->
# HD DATA prototype

Reliable text, positions, telemetry, small files and recorded voice messages over an M17-shaped 4FSK carrier. It runs **on computers only**. The radio would act as a modem.

| | State |
|---|---|
| Transport, storage, tests | HOST and SIMULATION |
| Gateway API and web page, Studio tab | SIMULATION, off by default in the Gateway |
| Receive only from a DM32 (Gateway, Studio) | SIMULATION: tested against a simulated radio, **not verified with a real one** |
| Raw-frame interface to a radio | receiving half: laboratory firmware; sending half: simulated only |
| Handheld text and position in C | investigation code: runs on the computer, compiles for the DM32's processor, is in the laboratory image `m17link-fp3-hd-lab` only ([HD_LAB](../fp3/HD_LAB.md)), where its sender runs in the self-test only |
| Anything on air | **not verified, and disabled in code** |

HD DATA frames are not M17 packets. An ordinary M17 radio does not decode them.

## Try it

```bash
pip install numpy
PYTHONPATH=hddata:host/sdk/python python -m m17link_hd --link weak
PYTHONPATH=hddata:host/sdk/python python -m m17link_hd --link weak --mcs 1 --file README.md
```

- **Studio:** Messenger → "HD DATA (simulation)" → Start simulation. The *Interrupted* link shows interruption and resuming. *Mode* switches to receive only.
- **Gateway**: page *HD DATA*, in English and Hebrew ([picture](../fp3/img/hddata-states-en.jpg)). API: [gateway/docs/api/API.md](../../gateway/docs/api/API.md).

  ```bash
  cd gateway && PYTHONPATH=vgw python -m m17link_vgw sim --hddata          # both directions, with a simulated partner
  cd gateway && PYTHONPATH=vgw python -m m17link_vgw sim --dm32 --hddata   # receive only, over the simulated DM32
  ```
- **Voice** needs a codec library: `libopus` for Opus; for IMBE the library that `research/m17link-hd-voice-data` builds, or `M17LINK_HD_MBE`. IMBE's
  patent and licence position is open: [legal review](../../research/m17link-hd-voice-data/CODEC_COMPARISON.md) comes before any use beyond research.

## What the operator sees

| State | Meaning |
|---|---|
| QUEUED | Waiting. |
| HELD | Was waiting when the program stopped, or waited more than 30 minutes for its turn or the permission. Sent only after *Release*. |
| SENDING, WAITING | On its way; waiting for an answer. |
| **DELIVERED** | The other station checked **and stored** the whole object. |
| **INTERRUPTED** | Did not arrive whole. *Resume* asks what is there and sends only the rest. |
| **UNKNOWN** | May or may not have arrived. Nothing is repeated automatically. *Resume* asks again. |
| **REJECTED** (shown as *Failed*) | The other station refused it, for example as too large or damaged. |
| CANCELLED | Cancelled here. |

## Receive only

`[hddata] source = "dm32"` listens through the DM32 that `[radio] backend = "dm32"` already uses, on the same serial connection. **It never sends**, so:

- The page says *Received and checked; no receipt was sent*. The sending station ends in UNKNOWN or INTERRUPTED although the object may be here.
- Lost frames are not asked for. The same object sent again fills the gaps.
- **At most 2,992 bytes per object** at the fast rate (one block of 88 frames): a sender waits for the answer to its first block. That is about 5 s of IMBE or 2.9 s of Opus 8000.

`m17link_hd/rxsession.py` is the one implementation, used by the Gateway, Studio and the tests.

## In the Gateway's own data

- Received positions and telemetry go into the normal tables and onto the map. The source is `hd-data/gps`, `hd-data/fixed` and so on; telemetry has the path `hd_data`.
- Simulated reports are marked as simulated. They are refused for a station that is known as real, and the other way round.
- **Telegram gets nothing of HD DATA**: no text, file or voice, and no position, not even as an answer to `/location`.
- HD texts are on the HD DATA page only, not in the M17 history.
- With the simulated partner, an HD burst starts only when no M17 transmission is queued or on air. An M17 message waits for one burst at most.

## Documents

| | |
|---|---|
| [PROTOCOL](PROTOCOL.md) | frames, repeats, delivery rules, storage |
| [RAW_FRAME_INTERFACE](RAW_FRAME_INTERFACE.md) | what a DM32 firmware offers or would have to offer |
| [COMPARISON](COMPARISON.md) | against M17 packets and APL |
| [HANDHELD_TEXT_POSITION](HANDHELD_TEXT_POSITION.md) | without a computer: text and position |
| [HANDHELD_VOICE_STORAGE](HANDHELD_VOICE_STORAGE.md) | without a computer: stored voice, **no-go** |
| [INTEGRATION_ROADMAP](INTEGRATION_ROADMAP.md) | what has to happen, in which order, and who decides |
| [HANDOFF](HANDOFF.md) | what this branch contains and what was tested |

## Code and tests

`hddata/m17link_hd/`: `wire` (coding), `arq`, `objects`, `voice`, `store`, `rawif`, `station`, `sim`, `session`, `rxsession`. `hddata/c/`: the handheld code. `hddata/vectors/`: golden vectors.
`hddata/bench/`: benchmarks.

```bash
python -m pytest -q tests/hddata
python -m pytest -q tests/integration/test_hddata_studio.py          # needs PySide6
cd gateway && PYTHONPATH=vgw python -m pytest -q tests/integration/test_api_hddata.py tests/integration/test_api_hddata_dm32.py
PYTHON=python node gateway/tests/browser/hddata.mjs                  # the page; build the frontend first
```

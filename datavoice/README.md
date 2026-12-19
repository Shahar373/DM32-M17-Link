<!-- SPDX-License-Identifier: MIT -->
# datavoice (Session 4)

Additive, host-side modules for bidirectional voice (Telegram <-> M17) and standalone DATA ONLY. Nothing here
transmits, flashes, or talks to a radio, SDR or Telegram. Start with
[docs/data-only-voice/HANDOFF.md](../docs/data-only-voice/HANDOFF.md).

| Path | What |
|---|---|
| `m17link_dv/streamcodec.py`, `playout.py`, `audio.py`, `bridge.py` | streaming Codec 2 <-> M17 payloads, bounded playout, ffmpeg conversion, Telegram <-> M17 pipelines |
| `m17link_dv/harness.py`, `__main__.py` | offline validation paths A-F (`python -m m17link_dv --out DIR`) |
| `m17link_dv/dataonly/` | router, application envelope, operator screen model, reliability contract, throughput simulation |
| `c/m17l_aplmin.[ch]` | bounded C subset of APL + DATA ONLY framing (not in any firmware image) |
| `m17link_dv/cnode.py` | ctypes access to the C layer (builds with gcc on demand) |
| `tools/measure_resources.py` | flash/RAM/stack host estimate of the C layer |
| `pi/` | Raspberry Pi validation package |

```bash
cmake -S . -B build && cmake --build build --target m17link_core
export PYTHONPATH=host/sdk/python:sdr:datavoice M17LINK_LIB=build/core/libm17link.so
python -m pytest -q tests/datavoice
```
Needs libcodec2, ffmpeg and gcc (missing ones skip the dependent tests).

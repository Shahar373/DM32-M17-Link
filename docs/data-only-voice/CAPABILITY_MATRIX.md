<!-- SPDX-License-Identifier: MIT -->
# Capability matrix (V0, existing implementation inventory)

Session 4, base `origin/develop` f1b05a6, 2026-12-18. Read from the repository, then confirmed by running the tests named
in the last column on a Linux x86-64 container (HOST). Nothing was run on a radio, an SDR, a Raspberry Pi or Telegram.

Columns: **Impl** code exists · **Sim** SIMULATION_VERIFIED · **Host** HOST_VERIFIED · **FW build** BUILD_VERIFIED ·
**HW** HARDWARE_VERIFIED. `-` = no; `n/a` = does not apply.

## 1. M17 operating modes (spec 2.2.0)

| Mode | Payload per 40 ms frame | Rate | Impl | Sim | Host | FW build | HW | Notes |
|---|---|---|---|---|---|---|---|---|
| A voice (Codec 2 3200) | 16 B voice (2 x 8 B codec frames of 160 samples) | 3200 bit/s | core, SDR assembler, firmware (upstream c2fx) | yes (IQ) | yes | yes | RX/TX of M17 voice on the DM32: **not verified in this project** | LSF stream type data type 2 |
| B voice + data (Codec 2 1600) | 8 B voice (1 x 8 B frame of 320 samples) + 8 B data | 1600 + 1600 bit/s | core, firmware overlay 0005 (native 1600), VD slots | yes | yes | yes | not verified | data type 3; VD ride only on the operator's own PTT |
| C data stream (DATA ONLY) | 16 B data | 3200 bit/s gross | SDK `data_only.py`, `bearer.py`; firmware relays host frames (overlay 0002) | yes | yes | yes | not verified | datagram = u16 length + data + CRC-16, max 3836 B |
| D packet | 25 B per frame, CRC-16 over the packet | 5000 bit/s raw | core, firmware (SMS 0x05, RAW 0x00) | yes | yes | yes | **text messages both ways with Telegram operator-reported (RC1)** | max 822 B payload |

**Implementation-specific limits found:** DATA ONLY exists only host-driven over KISS port 2 (the radio has no source or
sink of its own); 1600 voice is host-played in `daily`, native only in `experimental`/Preview profiles; a stream is
ended by the firmware after 10.5 s (the 30 s voice message limit is therefore a Gateway-side TX concern: the Gateway
radio backend sends over IQ, not through the DM32 cable, and has its own `max_voice_tx_seconds = 31`).

## 2. Voice building blocks

| Block | Where | Impl | Sim | Host | FW build | HW |
|---|---|---|---|---|---|---|
| Codec 2 reference (libcodec2) wrapper | `host/sdk/python/m17link/voice_msg.py` `Codec2` | yes | n/a | yes | n/a | n/a |
| Codec 2 C wrapper (dlopen) | `core/src/m17_voice.c` | yes | n/a | yes | n/a | n/a |
| Radio fixed-point c2fx 3200 / c2x1600 | `research/codec2/c2x1600`, overlays 0005, 1300 | yes | n/a | yes (audio lab `radio-fx`) | yes | not verified |
| Golden vectors ref/fx 3200/1600 | `tools/audio-lab/audiolab/golden_vectors.json` | yes | n/a | yes | n/a | n/a |
| M17 stream/LSF framing, FEC | `core/src/m17_frames.c`, `m17_fec.c`; `sdr/m17link_sdr/m17ref.py` | yes | yes | yes | yes | not verified |
| Synthetic IQ generators | `sdr/m17link_sdr/{synth,modem_tx,voice,channel}.py`, `captures/synthetic` | yes | yes | yes | n/a | n/a |
| Receiver and voice assembler (order, loss, dup, EOS, concealment) | `sdr/m17link_sdr/{modem_rx,voice}.py` | yes | yes | yes | n/a | not verified (Pluto RX of DM32 packets verified by operator, voice not) |
| Gateway audio pipeline (ffmpeg Opus, voice queue, Telegram voice) | `origin/feature/gateway` (PR #23, **open**) `gateway/vgw/m17link_vgw/{audio,core/voice.py,telegram}` | yes | yes (MockTransport) | yes | n/a | not verified |
| Gateway radio backends (simulator, Pluto, split SDR, DM32 line) | PR #23 `radio/` | yes | yes | yes | n/a | Pluto half-duplex text cycles operator-reported |
| Stored voice messages (VMSG, `m17l_vmsg`) | `voice_msg.py`, `firmware/apps/m17l_vmsg.*`, overlay 0306/1300 | yes | yes | yes | not in a profile | **superseded by the RC2 product decision** |

## 3. DATA ONLY and application layer

| Block | Where | Impl | Sim | Host | FW build | HW |
|---|---|---|---|---|---|---|
| DATA ONLY datagram bearer | `bearer.py` `M17StreamBearer`, `data_only.py`, `pacing.py` | yes | yes | yes | n/a | not verified |
| APL (fragmentation, selective ACK, QUERY, CANCEL, resume, dedup, bounded partials) | `apl.py`, `docs/protocol/APP_LAYER.md` | yes | yes | yes | n/a (host only) | not verified |
| VD (voice+data application messages, packets) | `vdata.py`, `firmware/apps/m17l_vd.*` | yes | yes | yes | yes | not verified |
| KISS/TNC host interface | `host/kiss`, `firmware/host_interface` | yes | yes | yes | yes | RC1 packet path operator-reported |
| Transport model / bearer choice | `transport_model.py`, `tools/benchmark` | yes | model | yes | n/a | n/a |
| **Standalone DATA ONLY on the handheld** | none | **missing** | - | - | - | - |
| Reliable messaging / ACK / retry shared layer (Session 1) | `gateway/docs/integration/RELIABLE_MESSAGING_PROPOSAL.md` (PROPOSAL only) | not found | - | - | - | - |

## 4. What Session 4 added (this branch)

| Item | Where | Label |
|---|---|---|
| Streaming Codec 2 <-> M17 payload coder (one state, <= 40 ms buffered) | `datavoice/m17link_dv/streamcodec.py` | HOST_VERIFIED |
| Bounded playout buffer (dup, late, reorder, loss, wrap) | `playout.py` | HOST_VERIFIED |
| Telegram <-> M17 pipelines (`to_radio`, `to_telegram`) with limits, normalisation, clipping and silence checks | `bridge.py`, `audio.py` | HOST_VERIFIED |
| Harness paths A-F, fixtures 1/5/10/15/30 s | `harness.py` | HOST_VERIFIED, SIMULATION_VERIFIED (IQ) |
| Bounded C application layer on the existing APL wire + DATA ONLY datagram framing | `datavoice/c/m17l_aplmin.[ch]`, `cnode.py` | HOST_VERIFIED (interop with Python APL), not in any firmware |
| Router, application envelope, operator screen model, reliability contract | `dataonly/` | HOST_VERIFIED |
| C-in-the-loop throughput simulation | `dataonly/throughput.py` | SIMULATION_VERIFIED |
| Pi validation package | `datavoice/pi/` | HOST_VERIFIED here; **PI_VERIFIED only after the operator runs it** |

## 5. Required integration changes (owned by other sessions; patches proposed, not applied)

See [INTEGRATION_CONTRACT.md](INTEGRATION_CONTRACT.md).

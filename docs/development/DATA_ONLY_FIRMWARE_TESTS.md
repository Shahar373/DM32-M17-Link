<!-- SPDX-License-Identifier: MIT -->
# DATA ONLY through the firmware: path and tests (Session 2)

DATA ONLY v1 (PHASE8.md): one clear M17 **stream of type 1 (data)** per datagram, 16 bytes every 40 ms, sent by the
host over KISS **port 2**; at most 240 frames (9.6 s), 3,836 bytes of user data after M17Link's length and CRC16
framing. This file follows such a stream through the radio's code and lists what is tested where. Status:
HOST_VERIFIED and SIMULATION_VERIFIED. **No DATA ONLY stream has gone through a radio yet.**

## 1. Path through the firmware

| Step | Code | What it checks or does |
|---|---|---|
| 1 | `m17_tnc.c` `on_stream` (port 2, first frame = 30-byte LSF) | LSF CRC, stream bit; TX allowed: armed, profile has TX_STREAM, own callsign known, **source = own callsign**, radio not inhibited; no encryption bits (refusal 6, since `fef59f1`); previous transmission not still draining or on air (refusal 7) |
| 2 | `m17link_port.c` `hal_stream_begin` | destination valid; stream bit; **data type taken from the LSF** (type 1 = data stays data); no encryption, signature or META; **CAN must equal the radio channel's CAN** (else refused: code 10) |
| 3 | `m17link_rf.c` `stream_begin` | refuses while the radio still holds a host stream (`radio_m17_host_stream_busy()`, since Session 2); opens the radio's host ring; requests the stream from the radio task |
| 4 | `radio_m17.c` `radio_m17_stream_tx_prepare` | M17 channel with TX, idle, own callsign, data type 1..3; `stream_data = 1`; the radio builds its own LSF (its callsign, the host's destination and type, the channel's CAN) |
| 5 | per 40 ms frame: TNC → `hal_stream_frame` → host ring (8 frames) | payload (16 bytes) passed unchanged; the radio numbers frames itself; frame CRC errors from the cable are dropped as protocol violations |
| 6 | air | starts once 2 frames are queued; a late host frame is replaced by zeros (counted: `zero_fill`); 80 ms without a host frame ends the stream (underrun) |
| 7 | limits | TNC: 10 s (`max_tx_seconds`, stops when `(frames + 2) × 40 ms > 10 s`, i.e. from frame 249); radio: 10.5 s (`M17_HOST_STREAM_MAX_MS`). 240 frames = 9.6 s fits both |
| 8 | end | EOS frame → TNC idle at once (`stream_active` = 0); the radio drains up to 8 frames; then `last_result` = SENT, or SENT_ZERO_FILL if any frame was zero-filled (status extension) |

## 2. Findings

| # | Finding | Kind | Action |
|---|---|---|---|
| D1 | The host's CAN must equal the selected channel's CAN, or every DATA ONLY stream is refused as "the radio declined" (10). The CLI defaults to `--can 0` | CONFIRMED by code reading | The channel's CAN is now readable: GET_INFO extension `channel_can` and GET_STATUS byte 10 (CR-006). Session 1/3 should default `--can` to it |
| D2 | A second datagram sent right after the EOS frame of the first could reset the radio's ring under the engine and cut the first one's tail | CONFIRMED by code reading; FIXED in `f758e3e` | TNC refuses with 7 (still on air); the binding refuses while busy. Hosts wait for `on_air` = 0 |
| D3 | An encrypted LSF was refused with code 10 instead of 6 | CONFIRMED; FIXED in `fef59f1` | |
| D4 | SENT means the radio transmitted the stream through its last frame; single frames may be missing (S8-78). It does not mean the far end received it | by design | DATA ONLY needs an application-level receipt for delivery |
| D5 | Zero-filled frames corrupt the datagram (its CRC16 fails at the receiver); they are counted, not repaired | by design | Host reads `zero_fill` / SENT_ZERO_FILL and retries if the user asks |

## 3. Tests

| Test | What | Result |
|---|---|---|
| `tests/unit/test_tnc.c` section 14 (`test_data_only_max`) | a 240-frame type 1 stream through the TNC: all 240 frames to the radio side, EOS, no air-time stop, no underrun | PASS (81 checks in the file) |
| `tests/unit/test_tnc.c` sections 4, 13 | stream LSF, frames, EOS; encrypted LSF refused with 6; status extension; drain and completion | PASS |
| `tests/unit/test_m17link_port.c` | LSF checks in the port (CAN, META, type), the status capability | PASS (56 checks) |
| `tests/sdk/test_data_only.py` | host framing, stream selection, loopback, 3,836-byte maximum, against the simulator | PASS (3 tests, SIMULATION) |
| RadioFoundry host suite with the overlays (`make -C tests/host run`) | the binding and radio code compiled for the host | PASS at `fef59f1` |

Run them:

```bash
cmake -S . -B build && cmake --build build && ctest --test-dir build
```

```bash
M17LINK_LIB=build/core/libm17link.so python3 -m pytest tests/sdk/test_data_only.py tests/tools
```

## 4. Simulator against the firmware (Session 1's `tnc_sim`)

| Item | Simulator | Firmware | Match |
|---|---|---|---|
| Ring, start threshold, underrun watchdog | 8 frames, start at 2, 80 ms | same; the firmware polls every 20 ms, so the watchdog fires between 80 and 100 ms | yes, with that resolution note |
| Zero fill | counted | counted (`zero_fill`) | yes |
| `stream_active` at EOS | drops at EOS | drops at EOS (the radio still drains) | yes |
| Cancel | one more zero EOS frame | same | yes |
| Encrypted LSF | refused, 6 | refused, 6 (since `fef59f1`) | yes now |
| New stream while the previous drains | refused | refused, 7 (since `f758e3e`) | yes now |
| TX inhibit at arming | arming refused | arming accepted, every TX then refused with 2 | **differs**: harmless (no TX either way), noted for Session 1 |
| Simulator's DATA ONLY buffer | 240 frames, waits for EOS | radio ring 8 frames, airs as it goes | the simulator does not model radio buffering (PHASE8.md says so) |

## 5. On the radio (not done)

Needs [TX APPROVAL], two radios or a radio and an SDR, dummy loads: T5 of RXTX_OPERATOR_TEST_PLAN.md with a DATA ONLY
datagram of 12, 13, 3,836 bytes, reading `tnc_status.py` before and after (expect `last_result` 1, `zero_fill`
unchanged, `tx_completed` +1).

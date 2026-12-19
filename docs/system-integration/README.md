<!-- SPDX-License-Identifier: MIT -->
# System integration and end-to-end verification (Session 4, follow-up to PR #39)

Independent of the component sessions: nothing here changes Firmware, Gateway or SDR code. Everything runs on **HOST / SIMULATION /
SYNTHETIC** data. No RF, no radio or SDR, no real Telegram, no flashing. **Product decision unchanged: no stored voice on the DM32
(live PTT and live playback only); storage belongs to the Gateway and Telegram.** Hebrew report: [REPORT_HE.md](REPORT_HE.md).
Single matrix: [INTEGRATION_MATRIX.md](INTEGRATION_MATRIX.md).

## 1. The composite tree (exact component SHAs)
`tools/system_integration/build_composite.sh [dir]` creates a detached worktree of `origin/develop`, merges the open component heads
with `--no-ff`, builds the core library and writes `COMPOSITE_SHAS.json`. Nothing is pushed and no component branch is touched.

| Component | Ref | SHA (this report) | Merge |
|---|---|---|---|
| develop (incl. PR #39 and PR #40, reliable messaging) | `origin/develop` | `f48c6651ee60b7a6c27555630c361d17bf5b306a` | base |
| Gateway, PR #23 | `feature/gateway` | `9d3864a0d7531c0cede916919ed564bfaaf77fd2` | clean |
| SDR integration, PR #43 | `feature/sdr-offline-integration` | `cdc33c855eb2d1d8e7b211fe5f4fc766b5657e72` | clean |
| Firmware gateway-interop (one retry owner, one acknowledger), PR #45 | `feature/rc2-gateway-interop` | `14ae1aa6f6f5055011d7d9984defa9ab06c2311a` | clean |
| composite (local only) | detached | `2bef48a19ffb136ce9b3e6227132d4ee0eacdec6` | - |

Not in the composite: PR #46 `feature/rc2-aplmin` (`623da28f5e74`, DATA ONLY receiver in firmware): **merge CONFLICT with #45** in `firmware/apps/m17l_apps.c` (owner: Firmware); PR #42 `feature/rc2-boot` (boot, unrelated); PR #33 (coherent-receiver research); PR #47 (docs). Earlier reports of this PR used Gateway `0fa6d20`, `c323b24` (PR #40, now merged) and SDR `d92c47d`. Branch heads move: re-run the script; `data/composite_shas.json` is the record.

## 2. What is real and what is not
REAL (the implementations the product uses): firmware messenger `m17l_msgr.c` + `m17l_vd.c` (compiled for the host, **reliable and
legacy builds**, via `tools/system_integration/m17link_si/fwnode.c`), Gateway `Gateway`/`VoiceService`/`DvEngine`/`Reliable`/
`AckResponder`/`MessageService`, Gateway `M17Modulator` (including its R-TX-1 `frame_baseband` adapter) and `M17Demodulator`, SDR modem
receiver / decoder / voice assembler / channel model, M17Link core library, SDK `vdata`, datavoice bridge and Codec 2, ffmpeg/Opus.

| # | Double / simulator / unsupported interface | Where | Owner of the real thing |
|---|---|---|---|
| D1 | Radio under the firmware messenger: slot, TX result, channel-busy are scripted | `fwnode.c` | Firmware (a lab radio, operator only) |
| D2 | Gateway **simulator backend** (not a physical SDR backend); the spy only observes `TxFrame`s | `world.py` | Gateway physical backend (gated by `allow_physical`, off) |
| D3 | Simulated DM32 PTT (`SimDM32` + stream encoder), not firmware audio | `m17link_dv` | Firmware (`m17l_*` voice path, not in scope of PR #40) |
| D4 | Channel: synthetic IQ (`channel.Impairments`), not an air interface | SDR `channel.py` | operator lab |
| D5 | Telegram: OGG bytes in/out, no network | `VoiceService.create` | - |
| D6 | Time: firmware clock is virtual (wall x 4); Gateway timers are wall-clock with a shortened ack window (0.35 s per try) | `world.py` | - |
| D9 | Several stations: one real firmware messenger each (`fleet.py`), same scripted radios; station-to-station frames bypass the Gateway | `fleet.py` | operator lab |
| D7 | `glue_vd_ack`: a decoded VD ack (type 6) is injected into the Gateway as an `RxFrame("ack")`, using the packet bodies the real SDR decoder validated | `world.py` | SDR `on_ack` (**R-SDR-1, open**) |
| D8 | `glue_rx_fields` (only for older Gateway trees): fills `ackreq`/`text_crc`; unused on the current composite (`glued_rx == 0` is asserted) | `world.py` | closed in Gateway 0fa6d20 |
| U1 | **SDR receiver hands over no VD receipt**: `ModemReceiver` has no `on_ack`; decoder rejects VD type != text/location | SDR `decoder.py` | **SDR** |
| U2 | Physical Gateway backend therefore reports `reliable_owner="none"` and sends plain SMS (honest fallback, tested) | Gateway `modem.py` | follows U1 |
| U3 | No firmware image has the reliable messenger enabled (profile `m17link-preview-reliable` only) and nothing was run on a handheld | firmware | Firmware / operator |
| U4 | Gateway voice record does not show lost frames (G-3) | Gateway | **Gateway** |

## 3. Reproduce
```bash
cmake -S . -B build && cmake --build build --target m17link_core        # not needed for the composite, it builds its own
tools/system_integration/build_composite.sh /tmp/m17link-composite       # prints the SHAs
export SI_TREE=/tmp/m17link-composite
pip install numpy pytest fastapi uvicorn pydantic python-multipart websockets pyserial httpx    # + ffmpeg, libcodec2, gcc
python -m pytest -q -rxXs -p no:cacheprovider --junitxml=si.xml tests/system_integration     # 55 tests, ~2.5 min (async tests need no plugin)
python tools/system_integration/guard.py si.xml --total 55 --xfail test_lost_frames_are_visible_in_the_gateway_voice_record
SI_SOAK_S=240 python -m pytest -q -s -p no:cacheprovider tests/system_integration -k soak       # the long mixed-traffic run
python tools/system_integration/vehicle_channel.py --seeds 10 --packets 20 > docs/system-integration/data/vehicle_channel.json
```
Without `SI_TREE` every test is **skipped and says why**. Each Python suite runs in its own pytest process.
Result on the composite above: **54 passed, 1 xfailed (G-3)**, guard OK. The junit guard (`tools/system_integration/guard.py`) requires the *exact* set of non-passing tests to be the expected xfail, reported as `xfail` (a plain skip, a missing, renamed or extra test, or a G-3 fix all turn it red), and the exact total.

## 4. Test map
| File | Covers |
|---|---|
| `test_voice_chain.py` | Telegram OGG -> Gateway -> SDR IQ -> receiver; DM32 PTT -> IQ -> Gateway -> OGG; Codec 2 3200 and 1600; airtime = frames x 40 ms; half-duplex turnaround; consecutive calls (0.3/0.6/1.0 s); interrupted call; lost frames; replay; G-1 verification; G-3 |
| `test_reliable.py` | both directions with the real firmware messenger: one attempt, lost data, lost ack, lost everything (3 copies max), late ack, one retry owner, legacy firmware both ways, busy-channel deferral (and EXPIRED), broadcast never acked, concurrent GPS + voice + messaging, physical-backend capability |
| `test_delivery_levels.py` | queued / transmitted / received / delivered / played; "played" cannot exist |
| `test_traffic.py` | 4 stations, station-to-station, host-owned receipts (PR #45), delayed/lost acks, Gateway restart, 8 consecutive bidirectional calls (both modes), concurrent GPS+voice+text, hourly TX budget, firmware table wrap, 240 s mixed soak with memory/queue bounds |
| `test_guard.py` | the junit guard itself |
| `tools/system_integration/vehicle_channel.py` | loss vs corruption vs false delivery in vehicle channels |

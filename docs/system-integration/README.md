<!-- SPDX-License-Identifier: MIT -->
# System integration and end-to-end verification (Session 4, follow-up to PR #39)

Independent of the component sessions: nothing here changes Firmware, Gateway or SDR code. Everything runs on **HOST / SIMULATION /
SYNTHETIC** data. No RF, no radio or SDR, no real Telegram, no flashing. **Product decision unchanged: no stored voice on the DM32
(live PTT and live playback only); storage belongs to the Gateway and Telegram.** Hebrew reports: **[ACCEPTANCE_REPORT_HE.md](ACCEPTANCE_REPORT_HE.md) (round 4, single handheld)**, [REPORT_HE.md](REPORT_HE.md) (rounds 1-2).
Single matrix: [INTEGRATION_MATRIX.md](INTEGRATION_MATRIX.md).

## 1. The composite tree (exact component SHAs, round 4)
`tools/system_integration/build_composite.sh [dir]` creates a detached worktree of `origin/develop`, merges the open component heads
with `--no-ff` and writes `COMPOSITE_SHAS.json`. Nothing is pushed and no component branch is touched. `SI_VARIANT=full` (default: Gateway,
boot, #52, draft #50/#51/#53) or `stable` (no drafts; not run on the final heads). A branch that conflicts is **never dropped silently**:
it is merged with a documented resolution script (`resolutions/<branch>.sh`, only `docs/INDEX.md` rows; status `merged-with-resolution`) or recorded as `CONFLICT`.

| Component | Ref | SHA (this report) | Merge |
|---|---|---|---|
| develop (incl. #39 #40 #43 #45 #46 #48 #49 #54) | `origin/develop` | `d3b19a12864901869cb119e1e4ddedb63258601f` | base |
| Gateway, PR #23 | `feature/gateway` | `edb2cf640952f60a3e9668d2262ae552820dc86b` | clean |
| Boot experience, PR #42 | `feature/rc2-boot` | `ebab7887f9a57c0fb1c465dc2b5cfc373245cca6` | with documented resolution |
| Storage audit, PR #52 | `docs/persistent-settings-audit` | `e00ba8436d89b0a8b96a18475cb466326f93dc5e` | with documented resolution |
| Device roles, draft #50 | `feature/device-roles` | `b253d7dfa1957138d5ceae1f2f591a3ca861d667` | with documented resolution |
| GET_DEVICE, draft #51 (stacked on #50) | `feature/gateway-session-v1` | `7c830baaabbbc6ebb41076cc8b1d8e16d557be04` | with documented resolution |
| Identity record, #53 (on #51) | `feature/gateway-hostid` | `736902d21efd46dc7ba9f4cefdb300c4630ceb93` | with documented resolution |
| composite (local only) | detached | `02de192ce1fccf0370179035ce3c8fd7be66f815` | - |

Branch heads move (after this composite: Gateway `03efe8f`, #50 `f145a4b`, develop `5fbc3d9`): re-run the script; `data/composite_shas.json` is the record.
The composite is built on the final heads of the round; its firmware unit tests (ctest 24/24) pass (HOST). Not in the composite: PR #47 (docs), PR #33 (coherent-receiver research).
(coherent-receiver research). Branch heads move: re-run the script; `data/composite_shas.json` is the record.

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
| D7 | `glue_vd_ack`: **RETIRED in round 3** (default off; the real SDR `on_ack` -> Gateway path is used and asserted with `glued_rx == 0`) | `world.py` | closed (R-SDR-1) |
| D8 | `glue_rx_fields` (only for older Gateway trees): fills `ackreq`/`text_crc`; unused on the current composite (`glued_rx == 0` is asserted) | `world.py` | closed in Gateway 0fa6d20 |
| U1 | (closed in round 3) SDR hands over VD receipts (`on_ack`) | SDR PR #48 | - |
| U2 | Physical SDR backend reports `reliable_owner="gateway"` only with receipts + `allow_physical` + TX enabled (tested); **DM32 serial backend stays "none" (G-5)** | Gateway | Gateway |
| U3 | No firmware image has the reliable messenger enabled (profile `m17link-preview-reliable` only) and nothing was run on a handheld | firmware | Firmware / operator |
| U4 | (closed in round 3) voice record shows lost frames (G-3) | Gateway `c5c436b` | - |
| D10 | **PATH B**: the firmware KISS host port (`m17link_port.c`, `m17_tnc.c`, `kiss.c`) and a second firmware messenger (the vehicle radio's own) are compiled for the host (`fwport.c`); the radio, the air and the keypad operator are scripted | `port.py`, `fwport.c` | operator lab |
| D11 | Telegram = the Gateway's real `TelegramService` on its in-memory `MockTransport` (no network, no token) | Gateway | - |
| U5 | **No voice, no GPS over the DM32 KISS cable** (Dm32 backend: rx/tx voice False, rx_location False) | Gateway/firmware | out of scope |
| U6 | **Device Roles architecture** is in no head; only the host role over KISS exists (tested) | Firmware + Gateway | Firmware / Gateway |

## 3. Reproduce
```bash
tools/system_integration/build_composite.sh /tmp/m17link-composite       # prints the SHAs and every resolution used
export SI_TREE=/tmp/m17link-composite
pip install numpy pytest fastapi uvicorn pydantic python-multipart websockets pyserial httpx    # + ffmpeg, libcodec2, gcc
SI_MATRIX_OUT=docs/system-integration/data/matrix_round4.json \
python -m pytest -q -rxXs -p no:cacheprovider --junitxml=si.xml tests/system_integration     # ~15 min (async tests need no plugin)
python tools/system_integration/guard.py si.xml --total TOTAL --xfail-file tests/system_integration/EXPECTED_XFAIL.txt   # TOTAL = the workflow value
# endurance (real time, every safety limit unchanged): 60 minutes (supported config), then the accelerated simulation-only stress run
python tools/system_integration/endurance.py --tree $SI_TREE --mode normal --duration 1860 --out normal.json
python tools/system_integration/endurance.py --tree $SI_TREE --mode stress --duration 300 --out stress.json
python tools/system_integration/fn_inflation.py --tree $SI_TREE > docs/system-integration/data/fn_inflation.json   # G-6 rate
python tools/system_integration/vehicle_channel.py --seeds 10 --packets 20 > docs/system-integration/data/vehicle_channel.json
```
Without `SI_TREE` every test is **skipped and says why** (except the guard's own tests). Each Python suite runs in its own pytest process.
The junit guard (`tools/system_integration/guard.py`) requires the *exact* set of non-passing tests to be `EXPECTED_XFAIL.txt`, each reported as
`xfail` (a plain skip, a missing, renamed or extra test, or a fix that turns a strict xfail into XPASS all turn it red), and the exact total.
Procedure when a defect is genuinely fixed: verify the fix on the component, delete the xfail marker and the line in
`EXPECTED_XFAIL.txt` (the total does not change). G-3 was removed this way in round 3.

## 4. Test map
| File | Covers |
|---|---|
| `test_voice_chain.py` | Telegram OGG -> Gateway -> SDR IQ -> receiver; DM32 PTT -> IQ -> Gateway -> OGG; Codec 2 3200 and 1600; airtime = frames x 40 ms; half-duplex turnaround; consecutive calls (0.3/0.6/1.0 s); interrupted call; lost frames; replay; G-1 verification; G-3 |
| `test_reliable.py` | both directions with the real firmware messenger: one attempt, lost data, lost ack, lost everything (3 copies max), late ack, one retry owner, legacy firmware both ways, busy-channel deferral (and EXPIRED), broadcast never acked, concurrent GPS + voice + messaging, physical-backend capability |
| `test_delivery_levels.py` | queued / transmitted / received / delivered / played; "played" cannot exist |
| `test_traffic.py` | 4 stations, station-to-station, host-owned receipts (PR #45), delayed/lost acks, Gateway restart, 8 consecutive bidirectional calls (both modes), concurrent GPS+voice+text, hourly TX budget, firmware table wrap, 240 s mixed soak with memory/queue bounds |
| `test_paths.py` | round 3: PATH A and PATH B matrices (Hebrew text both ways, voice, operator gate, G-5) |
| `test_roles_real.py` | round 4: REAL #50/#51 firmware role code through the real KISS port (safe default, role change, session interruption, restart, unsupported commands, GET_DEVICE accuracy, Gateway reads role/owner) |
| `test_get_device.py` | round 4: GET_DEVICE 69/74/93-byte records vs Gateway and SDK parsers; missing fields, extended bits, malformed, old firmware, ownership loss |
| `test_g5.py`, `test_g5_modes.py` | round 4: G-5 in default-disabled and supported-enabled mode (lost original, lost first ACK, duplicate, late ACK, disconnect, ownership transfer, older radio, unsupported id, exactly-once); G-5b strict xfail; Gateway witness |
| `test_g6_fix.py` | round 4: G-6 original scenario unchanged, sweeps, wrap, airtime bound (#54), 8082-frame guard, memory bounds |
| `test_roles.py` | round 3: Device Roles (host role over KISS, disconnect, Pi restart, reconnection, lost authorisation, unsupported firmware, missing capabilities) |
| `test_acceptance.py` | round 3: one-to-one acceptance scenarios (single handheld) |
| `test_reeval.py` | round 3: R-TX-1, IR-S4-8, long-carrier BUSY, firmware compile of the composite |
| `test_guard.py` | the junit guard itself, incl. the expected-failure file |
| `tools/system_integration/endurance.py` | 31-min real-time run + accelerated stress; `fn_inflation.py` G-6 rate |
| `tools/system_integration/vehicle_channel.py` | loss vs corruption vs false delivery in vehicle channels |

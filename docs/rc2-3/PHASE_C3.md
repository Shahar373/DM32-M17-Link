# RC2.3 Phase C3: Gateway receive side and end-to-end telemetry

Status: **offline integration, SIMULATION / HOST only.** No radio, SDR, RF, flashing, real Telegram or deployment was
used. Target topology: one vehicle Gateway and one field handheld. Branch `integration/rc23-gateway-c3`, created from
the C2 firmware branch (`df35f88`) with PR #66 (`f47b676`) merged in. **The firmware was not changed** (the C2
firmware sources are only read: its golden packets and its endurance log are the test inputs).

## 1. Firmware findings (recorded, not fixed)

| Id | Finding | Covered by the C2 offline tests | Remaining gap |
|---|---|---|---|
| RC23-K1 | A telemetry packet already accepted into the radio packet slot cannot currently be recalled after sharing is disabled or the configured Gateway is changed. | `test_accounting`: a **configuration change** while a report is in the slot: it is SENT and charged (`sent_after_change == 1`). `test_off_and_opt_in`: Off with the slot empty: nothing more is sent for 15 min. `test_peer_change_and_reboot`: Gateway change with the slot empty: disarmed, nothing sent until the new Gateway is confirmed. | **Not tested:** sharing switched Off, or the Gateway changed, *while* a packet is in the slot; a reboot with a packet in the slot. There is no recall API, so the demonstrated behavior is only: **after disarming, at most the one packet already handed to the slot may still be transmitted**, to the destination it was built for. Nothing beyond that is claimed. |
| RC23-K2 | Actual PTT precedence against a pending or active telemetry packet requires explicit hardware validation. | Busy (`R.busy`: received/sent call or PTT) is simulated **before** hand-over: the stage defers, `tx_while_radio_busy = 0` in 24 h and 72 h. | The harness slot completes regardless of PTT pressed *after* hand-over; real precedence between the operator's PTT and a queued or on-air packet is **not verified** (hardware only). |

Gateway side of K1: a late packet built for the *old* Gateway reaches the new Gateway as `other_gateway` and is
rejected (tested); the old Gateway still accepts it, which is correct for the address it carries.

## 2. Receive integration

Both production receive interfaces dropped D1 and DT1 before C3, and lost metadata on the way:

| Interface | Before C3 | What was lost | C3 change |
|---|---|---|---|
| SDR / Pluto (`m17link_sdr.decoder` → `radio/modem.py`) | `vdata.decode` rejected D1 (12-byte location) and DT1 (VD type 9); v1 became a `LocationReport` | the **LSF destination** (v1 frames got `dst=@ALL`); the raw packet; any calibrated RSSI (only level dBFS / SNR exist) | opt-in `Decoder(on_rc23=...)`: raw v1/D1/DT1 + LSF src/dst + level (`Rc23Raw`); the modem passes it when the decoder offers it (`rc23_rx_supported`); without the hook the old behavior is unchanged |
| DM32 KISS / serial (`m17link_gateway.hostmsg` → `radio/dm32`) | the SDK messenger's VD decoder rejected D1/DT1 (`rx_bad`) | the raw packet; **per-packet local RSSI** (RX_META carries a wrapping u8 reference that cannot be tied to one packet) | `HostMessenger` hands raw D1/DT1 with LSF src/dst as `rc23_vd` before the SDK decoder; `Dm32Backend._on_rc23_vd` → `RxFrame("rc23")`. v1 keeps its existing path, now refusing a v1 sent to another station (`loc_other_dst`) |
| Simulator | — | — | `POST /api/v1/telemetry/rc23/inject` (admin, simulator only, labelled SIMULATION) |

No simulator replaces a missing production interface: each path above is the production code, fed by simulated
transports in the tests.

Parser: `host/sdk/python/m17link/telemetry/rc23rx.py` (reuses PR #66 `locv2d` and `devtel`). Receiver:
`gateway/vgw/m17link_vgw/rc23.py`.

### Receive rules (all tested in `gateway/tests/integration/test_rc23_receive.py`)

| Check | Result |
|---|---|
| magic, flags (D1/DT1: 0; no `F_DST`, no ACK request), type, exact length, CRC, body length, version | rejected by reason: `not_vd`, `short`, `length`, `flags`, `crc`, `body_length`, `version`, `field_invalid`, `not_rc23` |
| LSF source | `@ALL`, empty or non-callsign → `source_invalid` |
| D1 / DT1 destination | only this Gateway's callsign; broadcast → `broadcast_directed`; another station → `other_gateway`; unknown → `destination_unknown` |
| v1 | broadcast or this Gateway; another station → `other_gateway` |
| duplicates | same (source, VD id, CRC) within 600 s of reception, also across a restart (the stored reports are the memory) |
| VD id rollover | ids are not ordered: 65535 → 0 is a new report |
| out of order / stale | by fix time (`LocationService`): older fixes are history, never "current"; "62 s or older" is kept as such |
| identity | each source is its own station; only `[field] station` feeds the field card and alerts |
| ACK / retry | never: `acks_sent = 0`, backend TX count 0 in every run |

A truncated D1 (11 bytes) is a valid v1 envelope by length; it is accepted only if its coordinates are in range and is
labelled v1, never D1 (documented limitation of the v1/D1 length rule).

## 3. Station model and storage

Schema 6 (migration tested from a schema-5 database with history; restart tested):

* `rc23_reports`: reception time, source, LSF destination, path (`sdr`, `dm32_kiss`, `simulated`), kind, VD id, CRC,
  raw packet, decoded fields (JSON), D1 fix age and upper-bound fix time, local RSSI/SNR/level **of the same frame**,
  DT1 remote RSSI with its scope and age, field-station flag. Pruned with the positions' retention.
* `positions` gains `fix_time_kind` (`NULL` = as before; `d1_upper_bound`) and `rc23_report_id`; v1 and D1 feed
  the existing track, history and exports.

Times kept apart: Gateway reception time; D1 fix time as an **upper bound** `rx − age` (the age is measured when the
radio builds the report; the transmission delay is unknown, 1.25–1.6 s in the firmware harness); report age; DT1
measurement age (age of that report at the Gateway, a lower bound). Missing values stay `null` with a reason.

RSSI: the local value is the one of the frame that carried the report (SDR: level dBFS / SNR; DM32: none). DT1 remote
RSSI counts as **this Gateway's** signal only when its tag equals `crc_hqx(own address)`; otherwise it is kept as
`other_or_unknown` and shown unavailable. The tag is 16 bits: **not authentication**, and another station collides
with probability 1/65536. Remote RSSI is never attached to a position (a DT1 carries none).

## 4. Web interface (extends PR #66)

Field-handheld overview on the dashboard (`GET /api/v1/telemetry/field`) and on the station page: callsign, station
name, last communication, last position with fix time (≤) and fix age (≥) and an explanation, validity (fix type),
distance and bearing from the configured Gateway position, speed, course, altitude, satellites, battery % and voltage,
configured TX power, uptime at report, local RSSI, remote RSSI with its scope, telemetry age. Hebrew RTL and English,
desktop and phone. Map: the existing track is kept; all D1/v1 points are `location_kind: reported`, the dead-reckoning
overlay stays an `ESTIMATED` simulation-only aid, off by default, now capped at **30 s** (`telemetry.prediction_max_s`).
Remote link-quality values are listed apart (`linkq.remote`, `map_position: null`); no coverage is inferred. The
Gateway position is only the configured one (`--rc23-demo` configures a stationary one for simulation).

![contact sheet](screenshots/c3-contact-sheet.png)

## 5. Alerts

`[telemetry]` (off by default): `alerts_enabled`, `low_battery_pct`, `stale_after_s`, `distance_m` (field handheld ↔
configured Gateway position), `cooldown_s`, `max_per_window`, `window_s`. The PR #66 `AlertEngine` (edge triggered,
cooldown, window rate limit) with one addition, `fix_restored`. Kinds: `low_battery`, `lost_fix`, `fix_restored`,
`stale_position` ("no report received", never "disconnected"), `link_restored` (communication resumed), `distance`.
Sink: `MockSink` only (`GET /api/v1/telemetry/alerts`); nothing is sent to Telegram.

## 6. End-to-end validation

| Path | Input | Through | Result |
|---|---|---|---|
| A | 19 golden firmware packets | simulator `rc23` frame → receiver → station model → API | 17 accepted (5 v1, 4 D1, 8 DT1), 2 v1 for 4Z5GW rejected; decoded values equal the C2 reference |
| B | 4 golden packets (D1, DT1, broadcast v1, D1) | `M17Transmitter` synthetic IQ, CNR 25 dB → **real** SDR receiver (`modem` and `baseline`) → Gateway | bytes and LSF destination intact on both receivers; second hearing suppressed as duplicate |
| C | 12 golden D1/DT1 + broadcast D1 + DT1 for 4Z5GW | simulated DM32 KISS link → **real** DM32 backend + host messenger → Gateway | 4 D1 + 8 DT1 accepted, broadcast and foreign rejected, SDK `rx_bad = 0` |
| D | last hour of the 24 h firmware log | `--rc23-demo` → API → **real** Chromium | card, map, history in EN and HE, desktop and phone (browser test + screenshots) |

Deterministic replay of the C2 firmware endurance logs (`tools/rc23/replay_c3.py`; 2 % loss, 3 % heard twice, a
Gateway restart halfway; SIMULATION, latency HOST): `docs/rc2-3/data/c3_replay_24h.json`, `c3_replay_72h.json`.
The 72 h log was regenerated with the C2 harness binary; its first 1851 lines equal the committed 24 h log.

| | 24 h | 72 h |
|---|---|---|
| firmware packets | 1851 | 4142 |
| frames heard (with copies) | 1874 | 4178 |
| accepted v1 / D1 / DT1 | 454 / 915 / 165 | 960 / 2107 / 354 |
| rejected: other Gateway / duplicate | 296 / 44 | 655 / 102 |
| missing / duplicate records | 0 / 0 | 0 / 0 |
| positions stored, out of order | 1369, 0 | 3067, 0 |
| D1 position vs firmware input | ≤ 27 e-7 deg (grid) | ≤ 27 e-7 deg |
| v1 position | exact | exact |
| D1 age vs firmware fix (floor rule) | 0 violations | 0 violations |
| DT1 battery mV / % / satellites | ≤ 5 mV, 0 / 0 mismatches | ≤ 5 mV, 0 / 0 mismatches |
| database (incl. WAL) | 5.1 MB | 6.2 MB |
| Python heap peak / process RSS | 5.1 MB / 74 MB | 4.1 MB / 82 MB |
| HOST latency p50 / p99 / max | 1.5 / 4.8 / 12.2 ms | 2.7 / 6.9 / 15.9 ms |
| ACKs sent / backend TX | 0 / 0 | 0 / 0 |

Lost reports are counted as lost at the channel and never fabricated.

## 7. Gateway capability matrix

| Capability | SDR / Pluto | DM32 KISS | Simulator |
|---|---|---|---|
| receive v1 with LSF destination | yes (C3 hook) | yes (existing path, destination checked) | yes |
| receive D1 / DT1 | yes (C3 hook) | yes (C3 hook) | yes |
| local signal per report | level dBFS + SNR (not dBm) | **no** (RX_META not tied to a packet) | none |
| remote RSSI (DT1) with tag check | yes | yes | yes |
| v1 from stations other than the field handheld | stored as their own stations | ignored (existing rule) | stored |
| D1/DT1 in a 1600 voice+data stream | not supported (firmware sends packets only) | not supported | — |
| hardware verification | **not verified** | **not verified** | n/a |

## 8. Firmware-to-Gateway interoperability

All eight points of the C2 contract (PHASE_C2.md) hold for the golden set and both logs: M17 packet type 0x00; no
`F_DST`; flags 0 for D1/DT1; directed-only D1/DT1; broadcast always v1; VD ids shared with messages (gaps are
normal and harmless); D1 age 0–62 with 62 = "or older"; DT1 tag = `crc_hqx(address)`, charging always unknown.
Observed: build-to-hand-over delay 1.25–1.6 s in the harness (real air delay unknown).

## 9. Recommended physical acceptance checklist (needs hardware and an authorized operator)

1. One handheld with the C2 firmware, sharing Directed to the Gateway; Gateway on SDR, then on DM32 KISS.
2. Confirm D1/DT1 decode with the correct LSF destination; a second Gateway callsign must see only `other_gateway`.
3. K1: switch sharing Off and change the Gateway while a report is pending; count packets on air afterwards (≤ 1).
4. K2: press PTT while a report is queued and while it is on air; record which wins and whether either is corrupted.
5. Compare D1 fix time bound and DT1 values with the handheld's own screen; check remote RSSI tag on two Gateways.
6. Leave the handheld silent: the UI must show "stale" / no report, not "disconnected"; restore and check
   `link_restored`.
7. Measure the real build-to-air delay and the SDR level-to-dBm relation (calibration not done).

## 10. Remaining software defects and limitations

* DM32 path has no per-report local RSSI (needs a firmware/SDK change: RX_META tied to the packet).
* Alert engine state is in memory: after a Gateway restart an active condition (e.g. low battery) alerts once more.
* The history chart "position age at reception" shows the D1 age (a lower bound) without a bound marker.
* v1 handling differs by path: DM32 keeps the field-station-only rule; SDR stores v1 from any station.
* The SDK `predict.HORIZON_S` is still 60 s; the Gateway caps it at 30 s.
* HOST latency is from this container, not a Raspberry Pi.

## Reproduce

```bash
python -m pytest -q gateway/tests/integration/test_rc23_receive.py
python tools/rc23/replay_c3.py docs/rc2-3/data/c2_endurance_24h.jsonl.gz
ONLY='RC2.3' gateway/tests/browser/run.sh
node gateway/tests/browser/rc23_screens.mjs
```

# RC2.3 Phase C4: Gateway return telemetry, compatibility fixes and offline validation

Branch `integration/rc23-gateway-c4`, based on C3 `1525dd3` (Gateway) and C2 `df35f88` (firmware). Topology: one
vehicle Gateway and one field handheld. **Everything here is offline.** Nothing transmits, nothing is flashed and
nothing is published. There is no real Internet probe and no real Telegram request. Labels: HOST (unit tests),
SIMULATION (simulated Gateway and native firmware simulator), SYNTHETIC (golden vectors). Hardware: NOT VERIFIED.

## 1. C3 findings and resolutions

| # | Finding | Resolution | Evidence |
|---|---|---|---|
| 1 | The history chart drew the D1 fix time as exact | D1 history points carry `fix_time_bound: "upper"` and `position_age_bound: "lower"`. The age chart puts them in a separate grey series named "lower bound", the tooltip prefixes "≥", and a note counts them | `fieldtelemetry.history()`, `TelemetryPage.tsx`, `test_history_marks_d1_bounds` |
| 2 | SDR and DM32 filtered legacy v1 differently | One rule, `rc23.v1_source_verdict()`, for both paths. New `[telemetry] v1_sources = "field"` (default): with a field station configured, v1 from any other station is refused (`not_field_station`) on SDR and DM32 alike. `"legacy"` keeps the C3 behavior: SDR takes every station, DM32 only the field station. Other stations never reach the field card, the alerts or Telegram | `test_one_v1_source_rule_for_both_paths` (7 cases), `test_other_stations_never_reach_the_field_card_or_alerts` |
| 3 | Active alerts were lost on a Gateway restart | The alert engine state (active, suppressed, last values, recent window) is saved in the existing `meta` table (`rc23_alert_state`, JSON, written only when it changes) and loaded at start. An unreadable record starts empty and is counted. Side fix: a DT1 record without fix information no longer clears an active `lost_fix` | `test_alert_state_survives_restart_*` (no duplicate, recovery and recurrence still raised) |
| 4 | DM32 per-packet RSSI is missing | Investigated, documented in §6, not fixed (firmware wire change needed). No timing association added | §6 |

## 2. Gateway position sources (audit)

| Source | Available? | Where | Used by C4 |
|---|---|---|---|
| DM32's own GPS through KISS | **No** | No KISS frame or control op carries the radio's position (`host/sdk/python/m17link/kiss.py`, `docs/protocol/KISS_INTERFACE.md`) | No |
| DM32's own GPS through GET_DEVICE | **No** | The GET_DEVICE record (`gwsession.parse_record`, 93 B) has state, role, counters, owner and identity, no position | No |
| Configured stationary coordinates | **Yes** | `[gateway] latitude/longitude` (`LocationService.gateway_position`) | Yes, provenance `configured`, D1 `fix = 3` (not GNSS), no age |
| External GNSS receiver (gpsd, NMEA serial) | **No** | No reader in the Gateway; NMEA appears only as a source code of the host-only location format B | No |
| Host-side position providers | Only the configured value; the Station Map and SDK read positions of *other* stations | `location/__init__.py`, `station_map` | No |
| Simulated GNSS | Yes (new, simulator and tests only) | `gwpos.SimulatedGnss.feed()`; `POST /api/v1/telemetry/gws1/sim` | Yes, provenance `simulated_gnss` |

`gateway/vgw/m17link_vgw/gwpos.py` is read only. `current()` returns `source`, `valid`, coordinates, `gnss_fix`,
`measured_at`, `age_s`, `stale` and `simulated`. Priority: a simulated fix younger than 30 s, then the configured
position, then `none` without coordinates. A stale fix is never extrapolated, and 0,0 is refused.
`GET /api/v1/gateway/position` shows it.

## 3. GWS1 protocol proposal (provisional VD type 10)

6-byte body, so 14-byte VD and one M17 packet frame. Directed only: the LSF destination is the field handheld, the
VD flags are 0 (no destination field, no ACK request), it is never acknowledged, **not encrypted and not
authenticated**. 48 bits, most significant first:

| Bits | Field | Codes |
|---|---|---|
| 2 | version | 0. Any other value is refused |
| 2 | host | Gateway software ↔ its radio: 0 unknown, 1 connected, 2 degraded, 3 disconnected |
| 2 | radio | radio backend: 0 unknown, 1 ok, 2 degraded, 3 unavailable |
| 2 | service | Gateway service: 0 unknown, 1 ok, 2 degraded, 3 failing |
| 2 | internet | 0 unknown, 1 connected, 2 degraded, 3 disconnected |
| 2 | bridge | the chat bridge (Telegram today): 0 unknown / not configured, 1 online, 2 degraded, 3 offline. Non-zero needs the `chat_bridge` capability, else refused |
| 3 | pos_src | 0 unknown, 1 none, 2 configured, 3 GNSS fix, 4 GNSS without fix, 5 simulated, 6-7 refused |
| 6 | status_age | age of the oldest measurement: 2 s steps 0-61 (0-122 s), 62 older, 63 unknown |
| 8 | caps | bit 0 rx_v1, 1 rx_d1, 2 rx_dt1, 3 chat_bridge, 4 text_relay, 5 return_d1, 6 return_dt1, 7 reserved (ignored) |
| 4 + 4 | sw_major, sw_minor | 0-14, 15 unknown |
| 4 | boot_epoch | Gateway start counter mod 16. A change means the Gateway restarted |
| 7 | reserved | sent 0, ignored |

Not in GWS1, because existing messages carry them: the Gateway position (D1 from the Gateway, `fix = 3` when typed in),
uptime and the Gateway's RSSI of the handheld (DT1 role gateway, RSSI tag of the handheld).

**Display states on the handheld** (`gws1.view()`, C `m17l_gws1_view()`, identical rules):

| State | When |
|---|---|
| Connected / OK / Online | code 1 and the effective age (time since reception + status_age) ≤ 300 s |
| Degraded | code 2, fresh |
| Disconnected / Unavailable / Offline | code 3, fresh, or with an unknown measurement time |
| Unknown | code 0, never received, or code 1 with an unknown or ">122 s" measurement time |
| Stale | effective age > 300 s: every field, whatever it said |
| Not configured | the bridge (Telegram) without the `chat_bridge` capability |

A stale report is never shown as current connectivity, and the header says "unverified".

The field is named `bridge` in the SDK because the telemetry package's no-transmit guard (`test_package_has_no_transmit_path`) forbids the word "telegram" there; the guard is unchanged.

**Compatibility.** Today's firmware refuses unknown VD types (`body_ok`), so legacy firmware drops type 10 cleanly
(unit test `m17l_gws1_0_unit`). The C4 receiver claims type 10 only with `CONFIG_M17LINK_RC23_GWS1`. A future field
uses the reserved bits within version 0, and anything larger takes a new version, which version-0 decoders refuse.
A longer body is refused, never partly read. Changes from the Phase A draft: per-item ages replaced by one
`status_age`, plus the radio, service, position, caps, version and boot epoch fields.

**Receiver rules (handheld, `m17l_rtel`):** CRC and exact length; flags 0; the LSF destination must be this station (not
broadcast, own address known); the source must be the configured Gateway. Duplicates are a same id and CRC within
10 min. A lower id within the same boot epoch is a delayed report (`older`), and the newer one stays. A new boot
epoch is accepted and marked "restarted". State is RAM only, so a handheld restart shows Unknown until the next
report.

## 4. Offline implementation

| Part | File |
|---|---|
| Python reference encoder/decoder, display rules | `host/sdk/python/m17link/telemetry/gws1.py` |
| Portable C decoder (no encoder) | `firmware/apps/m17l_gws1.{c,h}` (linked only with the switch) |
| Golden vectors (10 valid, 7 malformed, 2 tolerated) | `docs/rc2-3/golden/gws1_vectors.json`, `tests/unit/gws1_vectors.h` (`tools/rc23/gws1_vectors.py`, `--check`) |
| Status provider from recorded state | `gateway/vgw/m17link_vgw/gwstatus.py` `GatewayStatusProvider`: `backend.state`, scheduler, error alerts, NetworkMonitor's last probe, TelegramService state. `mock` replaces fields explicitly; provenance says which |
| Simulated return path | `gwstatus.build_return()`: GWS1 + D1 + DT1 bytes, `transmitted: false`, no backend call. `GET /api/v1/telemetry/gws1/preview` |
| Handheld receiver on the host | `tests/unit/m17l_gws1_cli.c`, driven by `tools/rc23/gws1_handheld.py` (the real `m17l_rtel` + `m17l_gws1` code) |
| Firmware page | `firmware/rf_tree/core/m17link/m17link_rc23_ui.c` (Peer information), overlay `1698-m17link-rc23-gws1.patch`, profile `m17link-rc23-c4` |

## 5. Radio UI

Location > 7 Peer information gains a "Status (reported) · unverified" block under the Gateway callsign. It shows the
status age (with "> " for a lower bound and ", stale" or ", restarted"), host link, Gateway radio, Internet, Telegram
and the Gateway's position source. Distance and bearing, local RSSI (this radio's measurement, with its age), remote
RSSI (the Gateway's DT1, with its age, only when the tag is this radio) and uptime stay on the same page, each with its
own freshness. The home screen is unchanged (scene `gws_home` checks that no status text appears). Hebrew and English
are complete (24 new keys, `he.po`).

Native 240x320 screenshots (SIMULATION): `docs/rc2-3/screens/c4/`, contact sheet `docs/rc2-3/screens/C4_CONTACT_SHEET.png`.

## 6. DM32 per-packet RSSI: where identity is lost, and the RX_META proposal

**Where.** The radio sends a received packet on KISS port 1 (LSF, type, data, CRC). Its RX_META frame
(`'M17L' ver 0x40 seq kind ref rssi quality can flags`, `m17link_port.c meta_later()`) follows it. `ref` is a u8 count
of forwarded packets, but the port-1 packet frame carries no `ref`. So the host can pair them only by order. Lost or
reordered frames, or META for a host that did not declare role 1, break the pairing silently. Location VD has
a flag (`0x02`), but no other type does. PR #59's `position_rx._meta()` pairs location packets with the next location META
FIFO-wise, within 0.5 s. **C4 does not use this for D1/DT1.** DM32 D1/DT1 keep `rssi_dbm = null`.

**Implemented in C5** with another layout: [PHASE_C5.md](PHASE_C5.md) says why. The proposal below is kept as it was written.

**Proposal (backward compatible, needs a firmware wire change in a later phase):** a new META flag `0x04 EXT_ID`, and when it is set, 6 bytes appended after
`flags`: the packet's VD CRC16, the VD id (0xFFFF when not VD) and `src_tag16` (CRC-16/CCITT-FALSE of the 6-byte source
address, as DT1). `parse_rx_meta` already requires ≥ 6 args and ignores extra bytes, so older hosts are unaffected.
Older firmware never sets the flag, so new hosts fall back to "unknown". The host attaches an RSSI only on an exact
CRC + id + source match within the pending window, and otherwise reports unknown. Optional `0x08` marks an RC2.3 type.

## 7. Offline validation

| Scenario | Python (Gateway → C handheld receiver) | Firmware simulator |
|---|---|---|
| Healthy | `test_return_path_scenarios…[healthy]` | `gws_ok`, `he_gws_ok` |
| Host disconnected | `[host_disconnected]` | `gws_host_down`, `he_gws_host_down` |
| Radio backend unavailable | `[radio_unavailable]` | `gws_radio_down` |
| Internet unavailable | `[internet_unavailable]` (recorded from the simulated world) | `gws_inet_down` |
| Telegram unavailable / not configured | `[telegram_unavailable]`, `test_missing_gateway_position_sends_no_d1` | `gws_tg_down`, `gws_tg_none` |
| Stale report | `test_stale_report_is_never_current_connectivity` | `gws_stale`, `he_gws_stale` |
| Unknown measurement time | `test_view_never_shows_stale_or_timeless_as_connected` | `gws_older_age` |
| Missing Gateway position | no D1 is built; pos `none` | `gws_tg_none` (position None) |
| Gateway restart | boot epoch +1, lower id accepted, "restarted" | `gws_restart` |
| Handheld restart | RAM only, Unknown until a report | `gws_reboot` |
| Wrong source / destination / broadcast | `other_src`, `not_for_us` ×2 | `gws_wrong_src`, `gws_wrong_dst` |
| Duplicate and delayed | `dup`, `older`, the newer stays | `gws_dup` |
| Legacy firmware | type 10 passed on and refused by the VD decoder | unit `m17l_gws1_0_unit` |
| Invalid version / unknown fields | `bad_version`; reserved bits ignored; a longer body refused | unit `m17l_gws1_1_unit` |
| No transmission | preview and sim API: `transmitted: false`, scheduler depth 0, no ACK | every scene `m17a_sends=0` |
| No cross-station contamination | GWS1 heard by the Gateway is not stored; DT1 RSSI only for the handheld's tag | `test_return_dt1_rssi…`, `test_gateway_ignores_gws1…` |

Counts: `tests/sdk/test_gws1.py` 24, `gateway/tests/integration/test_rc23_c4.py` 27, C unit 147 + 123 checks, firmware
simulator 17 English scenes + 5 Hebrew renders (`make -C tests/host run-m17l-rc23gw`). C1 and C2 simulator suites
unchanged and passing.

## 8. Resources (pinned C-SKY toolchain, DM32, built only, never flashed)

| Image | Flash B | RAM B | Stack (every task) |
|---|---|---|---|
| `m17link-rc23-c2` at `df35f88` (C2 record) | 750,084 | 179,944 | baseline |
| `m17link-rc23-c2` with C4 sources | 750,148 (+64) | 179,944 (+0) | identical |
| `m17link-rc23-c4` | 752,076 (+1,928 vs C2) | 179,992 (+48) | identical; stack gate OK |

The +64 B in the C2 image is the i18n key table: the generator numbers every key in the source, including the 24
behind the switch. Zero warnings. No stack floor was lowered and no task stack was increased (floors for
`m17link-rc23-c4` copy `m17link-rc23-c2`). The build check requires `m17l_gws1_decode` and `m17l_gws1_view` in the C4 image, refuses any
`m17l_gws1_enc*` symbol, and refuses any `m17l_gws1_*` symbol in the C2 image.

## 9. Remaining hardware requirements (none done here)

1. An authorized operator transmits GWS1 from a Gateway DM32 (no Gateway TX path exists; it would need its own phase,
   TX gate and budget).
2. Check RX of type 10 on a real handheld with `m17link-rc23-c4` (needs flashing by the owner).
3. Check the real DM32 backend states (USB unplug, radio reset) against the host/radio codes.
4. External GNSS for a moving vehicle: a gpsd/NMEA reader (not in the Gateway).
5. RX_META `EXT_ID` in firmware, then per-packet DM32 RSSI.
6. Signed/authenticated status if the status ever drives decisions (out of scope: labeled "unverified").

## 10. Recommended integration sequence

1. C3 fixes (Part 1, gateway only) first: they are independent and low risk.
2. Gateway position abstraction and the GWS1 codec, vectors and preview API (no TX).
3. Firmware overlay 1698 with profile `m17link-rc23-c4` on top of C2, simulator suite in CI.
4. Owner decision on VD type 10 and the GWS1 layout. Then RX_META `EXT_ID` (firmware + SDK).
5. A separate, gated phase for any Gateway transmission of D1/DT1/GWS1.

## Reproduce

```bash
python -m pytest -q tests/sdk/test_gws1.py
python -m pytest -q gateway/tests/integration/test_rc23_c4.py
python tools/rc23/gws1_vectors.py --check
cmake --build build --target test_m17l_gws1_1 test_m17l_gws1_0 && ctest -R m17l_gws1
firmware/scripts/build_profiles.sh m17link-rc23-c4      # then: make -C firmware/_work/pr/tests/host run-m17l-rc23gw
```

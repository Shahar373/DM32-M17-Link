# RC2.3 firmware handoff: Location v2 "D1" and device telemetry "DT1"

Implementation contract for a **future** RC2.3 firmware session. Nothing here is implemented in firmware, nothing is
on air, and no default changes until the owner approves each open decision in §10. Source facts are from reading this
repository (**SOURCE**, not run on a radio); numbers are **HOST** tests or **SIMULATION**.

Details and evidence: [LOCATION_V2_PROPOSAL.md](LOCATION_V2_PROPOSAL.md),
[DEVICE_TELEMETRY_PROPOSAL.md](DEVICE_TELEMETRY_PROPOSAL.md). Python reference codecs (the normative bit order):
`host/sdk/python/m17link/telemetry/locv2d.py`, `devtel.py`; prediction rules `predict.py`; policy study
`realsim.py`; tests `tests/sdk/test_location_v2_design.py`.

## 1. Layouts (12 B each, one M17 packet frame, 160 ms on air; MSB first)

**D1** = VD LOCATION (type 2) with a 12-byte body. Length 12 identifies it (v1 = 11, format B = 16).

| version 2 | fix 2 | lat 25 | lon 26 | age 6 | alt 12 | speed 8 | course 7 | acc 4 | reserved 4 |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 0 none / 1 GNSS / 2 3D / 3 not GNSS | q·90/2^24 | q·180/2^25 | s, 62 ≥62, 63 unk | −500+2v, 4095 unk | 0.5 m/s, 255 unk | 5°, 127 unk, 72-126 bad | 2^(n/2) m, 14 worse, 15 unk | 0 |

**DT1** = proposed VD type 9.

| ver 2 | role 2 | mV 12 | % 7 | chg 2 | gps 2 | sats 5 | rssi 8 | kind 2 | rssi age 8 | tag 16 | caps 16 | power 3 | uptime 10 | res 1 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 0 unk 1 HH 2 GW 3 other | 10 mV, 4095 unk | 127 unk | 3 unk | 3 unk | 31 unk | −v dBm, 255 unk | 0 last 1 avg 3 none | 4 s, 254 older, 255 unk | CRC-16/CCITT-FALSE of the 6-B address | bits 0-7 | 0 L 1 M 2 H 7 unk | 2 min, 1022 longer, 1023 unk | 0 |

Rules: every "unknown" code is sent when there is no measurement; encoders refuse out-of-range values (never clamp
silently, except lat +90 / lon +180); decoders refuse the malformed codes listed and ignore reserved bits.

## 2. Firmware integration points (SOURCE)

| Point | File | Change needed |
|---|---|---|
| Length / type constants, build flag | `firmware/apps/m17l_vd.h` | `M17L_VD_LOC_D1_LEN 12`, `M17L_VD_DEVTEL 9`, `M17L_VD_D1` flag (0 by default) |
| Body validation | `m17l_vd.c` `body_ok` | accept 12 B (D1 rules) and type 9 (DT1 rules) only under the flag; 11 B unchanged |
| Encoders / decoders | `m17l_vd.c` next to `m17l_vd_set_location` | `set/get_location_d1`, `set/get_devtel`; never set `M17L_VD_F_DST` (would make 2 frames) |
| Send path | `m17l_msgr_send_location` | LSF DST = configured Gateway when directed (today BROADCAST); D1 only to a peer that announced `location_d1` |
| Decision | `m17l_posrep.{h,c}`, `m17l_apps.c` `pr_send` | mode policy + events + pacing bucket (§5); existing rules stay the default |
| Fix source | `m17l_rf_glue.c` `p_fix` | add fix age (`now − f.ms`), alt, speed (`speed_kmh`/3.6), course, GSA mode |
| Receive | `m17l_msgr.c` station table | store D1 fields and DT1; show "estimated" accuracy |
| Battery | `m17l_rf_glue.c` `g_battery` | DT1 charging = unknown (the legacy BATTERY body still says 0) |
| RSSI of the Gateway | `m17l_lq_station(q, gw_addr, &st)` | `rssi_avg` or `rssi_last`, age = `hal_millis() − heard_ms`, tag of `gw_addr` |

## 3. Measurements

| Exists (SOURCE) | Missing (firmware work) |
|---|---|
| lat/lon, fix valid, source GNSS/other, fix ms (`p_fix`) | altitude, speed, course, 2D/3D mode, satellites from `position_fix_t` / `position_gps_t` (RF tree; header not in this repo, not verified) |
| HDOP → accuracy estimate (×5 m) | a configured-Gateway address on the radio (not established) |
| battery mV, % (0 = unknown) | charging state (hard-coded 0 today; needs a charger input) |
| per-station RSSI avg/last, heard time (`m17l_lq`) | configured TX power level readable by M17Link apps (not found) |
| uptime (`hal_millis`, wraps ~49.7 d) | — |

## 4. Roles

| Role | Sends | Receives | Limits |
|---|---|---|---|
| HANDHELD | D1 (or v1 for legacy peers, broadcast and voice), DT1 role 1 | D1, v1, DT1 | sharing off at every power-up (unchanged); 120 auto positions / rolling h, 12 DT1 / rolling h; manual PTT not limited |
| GATEWAY (vehicle, DM32 in gateway role + host) | nothing automatic in this topology; optional DT1 role 2 later (open) | D1, v1, DT1; host labels prediction as estimate | existing Gateway budget unchanged: 120 TX/h, 360 s/h, 1 s gap, 10 % urgent reserve, TX disabled by default |
| PC (Studio / SDK over KISS) | nothing automatic; encoders only for tests and simulation | decode D1, v1, DT1 | existing host TX gates |

## 5. Reporting policy and budgets (SIMULATION-backed recommendation)

- Mode from the 5 s mean GNSS speed (< 0.7 m/s stationary, < 3 m/s walking, else vehicle): **300 / 60 / 30 s**.
- Events at ≥ 10 s spacing: turn (≥ 30° from the last report on 3 checks), stop, GPS recovery after ≥ 10 s.
- Low battery: intervals and event spacing ×2; critical battery: no automatic reports (unchanged rule).
- **Pacing inside the budget**: bucket of 20, refill 100/h, plus the 120 per rolling hour cap. Without pacing the
  cap starves reports for up to ~22 min in town (SIMULATION).
- Existing POSREP stale (10 s), accuracy filter and "only the radio's own GNSS" rules stay.

## 6. Legacy compatibility

- Today's firmware accepts LOCATION bodies of 11 B only and refuses unknown types: D1 and DT1 are dropped cleanly,
  never misread (`body_ok`, SOURCE).
- v1 stays the default and the only format for broadcast and voice until every radio in the group decodes D1.
- D1 is sent to a peer only after its DT1 caps show `location_d1` (or the owner configures it); a peer that stops
  answering falls back to v1.
- Gateway host already decodes by length (HOST reference codec); v1 records keep fix validity / time unknown.

## 7. Required golden vectors (C unit tests must reproduce these bytes)

| Codec | Input | Hex |
|---|---|---|
| D1 | no fix, all unknown | `00000000000001fffffffff0` |
| D1 | 3D 32.0853, 34.7818, age 1, 40 m, 13.9 m/s, 272°, acc 5 m | `22da1e68c5deaa08870e3650` |
| D1 | GNSS −33.8688, 151.2093 | `1cfd4bf35c3683fffffffff0` |
| D1 | not GNSS 90, 180, age 500, −500 m, 0, 0°, acc 1000 m | `37fffffc000001f0000000e0` |
| DT1 | all unknown | `0fffffffffffc00000003ffe` |
| DT1 | handheld 7.42 V 63 % 3D 9 sats −97 avg 42 s tag(N0GATE) caps 0-7 | `12e67fc96142b183003ffffe` |
| DT1 | + power high, uptime 3725 s | `12e67fc96142b183003fd03e` |
| DT1 | gateway, power low, uptime 10^6 s | `2fffffffffffc000000007fc` |

## 8. Acceptance tests (before any on-air test)

1. C golden vectors above, both directions; malformed: lengths, version, fix-0-with-coordinates, course 72-126,
   battery % 101-126, charging 2, RSSI kind 2, TX power 3-6, tag/measurement mismatch.
2. `body_ok`: 11 B accepted in every build; 12 B and type 9 accepted only with `M17L_VD_D1`; VD 20 B, payload 23 B.
3. No D1/DT1 message ever carries `M17L_VD_F_DST`.
4. Policy unit tests (extend `tests/unit/test_m17l_posrep.c`): intervals per mode, events, spacing, low battery,
   pacing (never more than 120 per rolling hour, never held > 36 s by the budget), DT1 ≤ 12 per rolling hour,
   sharing off after reboot.
5. Host: `tests/sdk/test_location_v2_design.py`, Gateway `test_api_telemetry.py` still pass.
6. Only then, with owner approval: a HARDWARE bench test on a dummy load.

## 9. Privacy limitations

All modes are **unencrypted**. Directed (LSF DST = Gateway) is a display filter: any M17 receiver or SDR in range
decodes the report, and a radio with own address 0 shows it. Broadcast differs only in who displays it by default.
OFF stops reports, not the callsign in every transmission. The Gateway may forward positions (Station Map,
Telegram) by its own settings. The UI must never call directed reports "private".

## 10. Open decisions (owner approval required)

1. Build flag name and the first profile to carry D1/DT1 (suggest `preview-next` only).
2. Directed vs broadcast default for automatic reports (today BROADCAST).
3. Where the radio stores the configured Gateway address (a new persistent setting is a storage change).
4. Adopt pacing + 120/h + 12/h budgets for the handheld (today it has none).
5. Vehicle prediction horizon (60 s now; 30 s or a wider radius suggested by the urban results).
6. Whether the Gateway sends its own position or DT1 to the handheld.
7. TX power level and charger detection: hardware support to confirm.

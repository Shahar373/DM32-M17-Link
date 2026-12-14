<!-- SPDX-License-Identifier: MIT -->
# GPS firmware feasibility audit (read only)

Phase 13A, Session 2. Base commit `5be7a85`. **No firmware file was changed.** Each finding cites the file and line it
came from. Where the source is not in this repository, the finding says so.

## 0. Scope and source limits

- The RadioFoundry tree is not vendored. `upstream/README.md` and `firmware/upstream.lock` pin it by SHA only
  (RadioFoundry `606f3fe`, M17 PR `56417e3`). **The GPS driver (`drivers/gps`) and `core/position` sources are not
  on disk.** Everything about them below comes from build tables, translation strings and the one call site this
  project owns.
- Whether the operator's DM-32UV has working GPS hardware is **unverified**. Gate HW5, which includes GPS, is OPEN
  (`docs/release/READINESS_MATRIX.md:88`), and the radio UI simulator reports "No GPS on this radio".

## 1. GPS data on the radio

| Question | Finding | Evidence |
|---|---|---|
| GPS driver present | RadioFoundry `drivers/gps` (694 B flash, every profile) and `core/position` (3,894 B flash in daily) | `firmware/RESOURCE_REPORT.md:154,168` |
| How it is enabled | `CONFIG_POSITION` is on when any of GPS, APRS, DMR_LRRP or DMR_GPS is on | `firmware/overlays/0001-dm32-lab-rx-only.patch:32` |
| GPS task | priority 1, 1,536 B stack, 988 B free (static estimate) | `firmware/RESOURCE_REPORT.md:88`, `docs/development/RTOS_TIMING_AUDIT.md:25` |
| API this project calls | `position_now(&lat, &lon, &err, &dmr_gps, hal_millis())`, which returns a bool | `firmware/rf_tree/m17link_apps/m17l_rf_glue.c:107-125` |
| Coordinate format | `int32_t` copied into `lat_e7` / `lon_e7`, so presumably degrees × 1e7 (1e-7° ≈ 1.1 cm). The real accuracy is that of the receiver, not of the integer. | same |
| Validity flag | only the bool return value. There is no separate quality flag, satellite count or HDOP at this call site. | same |
| Accuracy | `err` (probably an error radius) is returned and **ignored** | same |
| Source | `dmr_gps` (the position came from DMR rather than the local receiver) is returned and **ignored** | same |
| Fix time (UTC) and date | **not read** by this project. Whether `core/position` keeps them is unknown until its header is read. | — |
| Altitude, speed, heading | **not read**: `alt_m = 0`, `flags = 0` (altitude invalid) | same |
| Update rate | not documented | — |
| GPS UI in RadioFoundry | a Position / GPS screen, Settings > Location, "Fixed position", "Position source", "Answer GPS requests", "Save GPS position", "NMEA on USB". Seen only as strings in the Hebrew menu overlay. | `firmware/overlays/0206-radio-ui-hebrew-menus.patch` (around 2359, 2919, 5874-5905, 6044, 6235-6260, 6414-6500), `docs/development/RADIO_MENU_AUDIT.md:64,70,108` |

**"Fixed position" warning.** RadioFoundry has a manual fixed-position option. If `position_now()` can return a
fixed (typed-in) position, a receiver cannot tell it from a live fix: the VD location message has no source field.
This must be resolved before any map shows radio positions as "GPS".

## 2. Location on the M17 side

### 2a. M17 LSF META GNSS (M17 spec, META type 1): implemented in `core/`, receive side only

- Struct `m17_gnss_t` (`core/include/m17link/m17.h:266-272`): source, station type, validity nibble, radius
  (log2), bearing, lat, lon, altitude, speed.
- Encode and decode in `core/src/m17_packet.c:132-170`:
  - lat/lon signed 24 bit, lat × 90/8388607 and lon × 180/8388607, a step of about 1.1 m (lat) and 2.1 m (lon at the
    equator);
  - altitude u16 in 0.5 m steps, offset −500 m;
  - speed 12 bit in 0.5 km/h steps;
  - bearing 9 bit;
  - **no time field**.
- `core` uses `double` and `lround`: host code. The firmware does not use it, and
  `docs/protocol/PROTOCOL_CAPABILITIES.md:56` says "RX yes, TX META 0": the radio never sends META GNSS.
- Tests: `tests/unit/test_core.c:146-155` and the conformance vectors `voice-meta-gnss`. The CLI writes
  `"gnss":{"valid","lat","lon"}` (`tools/cli/m17link.c:308-310`).

### 2b. M17Link VD type 2 "location": implemented and host-tested

- Spec: `docs/protocol/M17LINK_VD.md:21,34`. Frame `0xD1 | type | flags | id:u16 | [dst:6] | len:u8 | body | crc16`.
- Body, 11 bytes: `lat_e7:i32 lon_e7:i32 alt_m:i16 flags:u8` (bit 0 altitude valid). 19 bytes on the wire with
  header and CRC: 3 slots of the 1600 data half.
- **Not carried:** fix time, speed, heading, accuracy, source (live or fixed), a sequence number tied to the fix.
- C: `firmware/apps/m17l_vd.h:77-81`, range check `m17l_vd.c:80-85`, `m17l_vd_set_location` / `_get_location`
  `m17l_vd.c:186-211`. Python: `host/sdk/python/m17link/vdata.py:101-103,143-145,165-166`.
- Tests: `tests/unit/test_m17l_apps.c:80-88,363-384`, `tests/sdk/test_vdata.py:41-51`, shared vector
  `tests/vectors/m17l_vd_vectors.json:4`. Nothing went over the air (`M17LINK_VD.md:11`).

## 3. Position APIs and sharing controls on the radio

- Callback `bool (*location)(void *ctx, m17l_vd_location_t *out)` in `firmware/apps/m17l_msgr.h:117`,
  `m17l_apps.h:51`; bound to `g_location` in `m17l_rf_glue.c:107,356`.
- **Transmit:** `m17l_msgr_voice_tx_start()` (`firmware/apps/m17l_msgr.c:448-472`) adds one location message to a
  **locally keyed** 1600 voice+data transmission, only while `set.share_location` is on and a fix exists. The radio
  never keys for a position by itself.
- **Receive:** `m17l_msgr.c:574-578` stores the position in `m17l_station_t` (`m17l_msgr.h:89-99`: `has_loc`,
  `loc`, `at_ms`) for at most `M17L_MSGR_STATIONS` = 6 stations. `at_ms` is the receive time, not a fix time.
- **Setting:** `share_location`, opt-in, default off (`m17l_msgr.h:102`; test `tests/unit/test_m17l_apps.c:302`).
  UI row "Share my position" with a warning mark when on (`firmware/rf_tree/core/m17link/m17link_ui.c:2220,2246,2257`).
  These settings last until power-off (comment at 2201-2203).
- **Latent persistence conflict.** `m17l_msgr_save` / `_load` store bit 0 = `share_location`
  (`m17l_msgr.c:768,820`). Persistence is compiled out today (`m17l_rf_store.c`: `CONFIG_M17LINK_PERSIST` unset,
  `M17L_PERSIST_ADDR 0`), but if it is enabled, sharing would survive a power cycle. That contradicts "off at
  every power-up". **Request to Session 1:** mask bit 0 on load, or never save it.
- **Display bug (read-only finding).** The Stations screen toast (`m17link_ui.c:2186-2191`) prints
  `lat_e7 / 10000000` and then the absolute fraction. For −1° < x < 0° the integer part is `0`, so the minus sign is
  lost: −0.5° prints as `0.5000`. This affects longitudes just west of Greenwich and latitudes just south of the
  equator. **Request to Session 1:** print the sign separately.
- Health key `apps.share_location` (`firmware/apps/m17l_apps.c:344`, `host/sdk/python/m17link/health.py:69`).

## 4. Host side today

| Component | Location handling | Evidence |
|---|---|---|
| SDR decoder | VD messages that are not text are rejected as "unsupported". **Locations are dropped.** META GNSS is not parsed. | `sdr/m17link_sdr/decoder.py:340-343,368-370` |
| Host SDK messenger | `_heard` sets `Contact.lat/lon` (altitude dropped) | `host/sdk/python/m17link/messenger.py:575-586,144-145` |
| Gateway | `lat`, `lon` columns. The dashboard prints `lat.toFixed(4)` in the contacts table: no map, no age, no staleness. | `gateway/m17link_gateway/core.py:143,659-660`, `db.py:54`, `web/static/app.js:241` |
| Studio | can build a location VD message from "lat,lon" text. No map. | `studio/.../apps_panels.py:107,145-146` |

## 5. Memory and CPU

Measured figures (from the reports cited):

| Item | Flash | RAM | Source |
|---|---|---|---|
| `drivers/gps` | 694 B | — | `firmware/RESOURCE_REPORT.md:168` |
| `core/position` (daily) | 3,894 B | — | `firmware/RESOURCE_REPORT.md:154` |
| Integration image | 751,804 B | 184,200 B of 211,456 B | STATUS.md, `docs/phase11/MEMORY_REPORT.md` |
| UI task stack free (integration) | — | 392 B (CI target 384 B) | `docs/phase11/MEMORY_REPORT.md:64-77` |
| Heap `ucHeap` | — | 33,152 B; 6,776 B free measured on the radio | `FIRMWARE_MEMORY_AUDIT.md:25`, STATUS.md |

Estimates for a future location-report integration (**not measured**: to be confirmed by a build):

| Change | Flash | RAM | CPU |
|---|---|---|---|
| Add fix time (u32 seconds) and a source/quality byte to the VD location body (11 → 16 B) | ~150–250 B (encode, decode, range checks) | +5 B per stored station (6 stations: +30 B) | negligible: a few hundred cycles per message |
| Read fix time, speed, heading from `core/position` | ~100–200 B | 0–12 B | negligible |
| Station table of 6 → 16 entries | ~0 | about +560 B (`m17l_station_t` ≈ 56 B, estimated) | linear scan of 16 entries: negligible |
| A new UI screen (position detail) | 1–2 kB | **stack risk**: the UI task has 8 B above its CI target | — |
| META GNSS on TX (core encoder ported to fixed point) | ~400–600 B | 14 B | negligible |

The binding constraint is the **UI task stack** (392 B free against a 384 B gate), not flash or heap. Any new
position screen must live off the UI task's deepest path or come with a stack increase that Session 1 measures.

## 6. Implemented and planned

- **Implemented, host-tested only:** VD location encode and decode (C and Python, shared vectors); opt-in sharing on
  the operator's own 1600 TX; the radio's 6-entry station table; the `position_now` glue; META GNSS encode and
  decode in `core` and the CLI; gateway lat/lon columns.
- **Planned (docs only):** ROADMAP items "GPS sharing" and "Station map" (`ROADMAP.md:14,168-169`); the Hebrew plan
  (`docs/phase12/VALIDATION_AND_NEXT_HE.md`). The ≈16 B CRC-8 position format in
  `docs/architecture/STANDALONE_VOICE_DATA.md` is an older design that VD superseded.
- **Never verified:** GPS hardware on the DM-32UV, any position over the air, any two-radio exchange.

## 7. Options for a future report (for review, not decided)

No new wire protocol is proposed here. Two existing formats fit:

| Option | What it is | For | Against |
|---|---|---|---|
| A. VD type 2 as it is | The format the radio already sends | No firmware change; already tested | No fix time: the map must use receive time, so it can only mark the position "fix time unknown". No source field, so a fixed position looks like GPS. |
| B. VD type 2, version 2 body | Append `fix_time:u32` (UTC seconds), `src_q:u8` (live, fixed, DMR; fix quality) and optional speed/heading. Keep the 11-byte v1 prefix; a receiver tells v1 from v2 by `len`. | Gives the map everything it needs; backward compatible | Firmware, Python SDK and vectors change together; +5 to +9 bytes on air |
| C. M17 META GNSS in the LSF | The M17 standard field | Interoperable with other M17 equipment | No time field; the LSF META is shared with other uses (text, extended callsign); TX not implemented; needs a fixed-point encoder on the radio |

Recommendation for review: **B**, with A accepted as a degraded input (the map shows "fix time unknown" and never
"current GPS"), and C decoded when it is received (the `core` decoder already exists). The station map's adapter
for each option is in [INTEGRATION_CONTRACT.md](INTEGRATION_CONTRACT.md) §6.

Before any of these, Session 1 should read `core/position/position.h` upstream to learn whether the fix time,
speed, heading and the fixed/live source are available at all.

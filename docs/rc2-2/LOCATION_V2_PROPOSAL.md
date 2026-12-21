# Location v2 proposal "D1" (RC2.2 round 3, DESIGN + OFFLINE VALIDATION)

Status: **proposal only.** No firmware change, nothing on air, no default changed. The live protocol stays VD
location v1. Reference codec: `host/sdk/python/m17link/telemetry/locv2d.py` (not connected to any transmit path).
Tests: `tests/sdk/test_location_v2_design.py` (golden vectors, malformed input, simulation). Device telemetry:
[DEVICE_TELEMETRY_PROPOSAL.md](DEVICE_TELEMETRY_PROPOSAL.md). Earlier proposal (B, C1, C2):
[../protocol/LOCATION_V2_PROPOSAL.md](../protocol/LOCATION_V2_PROPOSAL.md).

Topology: one vehicle Gateway and one field handheld. Priorities: coordinates, validity and freshness first.

Evidence labels: **SOURCE** = read in this repository's firmware sources (not run on a radio), **HOST** = Python
tests, **SIMULATION** = synthetic route and traffic. Nothing here is **HARDWARE**.

## Owner decision table

| # | Decision | Recommendation | Alternative | Cost if adopted |
|---|---|---|---|---|
| 1 | Location body | **D1, 12 B, 1 frame** (validity, fix age, speed, course, accuracy) | keep v1 (11 B) / B (16 B, 2 frames) | firmware encoder + decoder, Gateway decoder |
| 2 | Addressing | **LSF DST = configured Gateway, no in-VD destination** | broadcast (today's POSREP) | firmware: POSREP destination setting |
| 3 | Sending D1 | only to a peer that announced `location_d1` (DT1 caps); v1 otherwise and for broadcast | D1 everywhere | none extra; legacy radios drop D1 |
| 4 | Report policy | **adaptive with dead reckoning** (needs D1), else today's POSREP rules | fixed 60 s | firmware policy work |
| 5 | Device telemetry | **DT1, new VD type 9, every 600 s** | existing BATTERY only | firmware: sats, Gateway RSSI selection |
| 6 | Privacy wording | "directed" = **addressed, not private** in UI and docs | — | documentation only |

## 1. What the firmware does today (SOURCE)

| Item | Fact | Where |
|---|---|---|
| Body | v1: `lat_e7 i32, lon_e7 i32, alt_m i16, flags u8` (bit 0 altitude valid), 11 B | `m17l_vd.h:51`, `m17l_vd.c` `body_ok` |
| Accepted lengths | 11 only; also 16 (format B) when `M17L_VD_LOC_V2`, which is 0 in every profile | `m17l_vd.c:80-93` |
| Unknown type | `body_ok` default → refused | `m17l_vd.c:110` |
| Automatic POSREP | LSF DST **BROADCAST**, no in-VD destination, 19 B VD / 22 B payload, 1 frame; `preview-next` only | `m17l_msgr_send_location`, `build_profiles.sh:116` |
| Voice share | location in the voice stream's data slots; LSF DST = the call's destination; no extra packet | `m17l_msgr_voice_tx_start` |
| Receive filter | target = F_DST ? VD dst : LSF DST; accepted when own address is 0, target is me, or BROADCAST | `m17l_msgr.c` `for_us` |
| Fix data | valid, source (GNSS / other), fix ms, lat/lon e7, acc estimate = HDOP×10 × 0.5 m (5 m per HDOP) | `m17l_rf_glue.c:178-204` |
| Not read by M17Link | speed, course, altitude-validity source, satellites, 2D/3D mode (held by the RF tree's `position_fix_t` / `position_gps_t` per the earlier proposal; header not in this repo, **not verified**) | — |

## 2. Recommended layout D1 (12-byte VD LOCATION body)

96 bits, most significant first. Version is identified by **length 12** (v1 11, C1/C2 14, B 16) and a 2-bit version
field that must be 0.

| Bits | Field | Resolution | Valid range | Unknown | Malformed |
|---|---|---|---|---|---|
| 2 | version | — | 0 | — | 1-3 (refused) |
| 2 | fix | 0 none, 1 GNSS (2D or not reported), 2 GNSS 3D, 3 not from GNSS (typed in) | 0-3 | — | fix 0 with non-zero coordinates |
| 25 | lat | 90/2^24 ° = **0.597 m** | ±90 (+90 sent as 2^24−1) | fix = 0 | — |
| 26 | lon | 180/2^25 ° ≤ 0.597 m | −180 .. <180 (+180 → −180) | fix = 0 | — |
| 6 | fix age | 1 s (truncated: never younger than it is) | 0-61 s; 62 = "62 s or older" | 63 | — |
| 12 | altitude | 2 m from −500 m | −500 .. 7688 m | 4095 | — |
| 8 | speed | 0.5 m/s | 0-127 m/s | 255 | — |
| 7 | course | 5° | 0-355° (codes 0-71) | 127 | 72-126 |
| 4 | accuracy | upper bound 2^(n/2) m | n 0-13 = 1 .. 90.5 m; 14 = worse | 15 | — |
| 4 | reserved | — | sent 0 | ignored by decoders | — |

Freshness without a clock: the receiver computes `fix_time = rx_time − age` (± 1 s plus 0.16 s airtime). The
sender needs no UTC (unlike B and C2). A firmware encoder would take `age = now_ms − fix.fix_ms`; the POSREP stale
rule (10 s) keeps automatic reports at ages 0-10.

Accuracy honesty: the only figure the radio has is the HDOP-based estimate (SOURCE). A D1 encoder sends that estimate
or 15 (unknown); the Gateway must label it "estimated".

Golden vectors (HOST, `test_d1_golden_vectors`):

| Input | Body (hex) |
|---|---|
| no fix, all unknown | `00000000000001fffffffff0` |
| 3D, 32.0853, 34.7818, age 1 s, 40 m, 13.9 m/s, 272°, acc 5 m | `22da1e68c5deaa08870e3650` |
| GNSS, −33.8688, 151.2093, rest unknown | `1cfd4bf35c3683fffffffff0` |
| typed in, 90, 180, age 500 s, −500 m, 0 m/s, 0°, acc 1000 m | `37fffffc000001f0000000e0` |

Malformed input refused (HOST): wrong length (0, 11, 13), non-bytes, version ≠ 0, no fix with coordinates, course
code 72-126. Encoder refuses out-of-range values instead of clamping them silently (exception: +90 / +180 edges).

## 3. Comparison (sizes and airtime: arithmetic, `locv2.cost`)

Airtime = (preamble + LSF + N data frames + EOT) × 40 ms. Key-up and tail are not counted (not measured).

| Layout | Body | VD | Payload | Frames | Airtime | +in-VD dst | Validity | Freshness | Speed/course | Accuracy | Version id |
|---|---|---|---|---|---|---|---|---|---|---|---|
| v1 (live) | 11 | 19 | 22 | 1 | 160 ms | 2 fr / 200 ms | none | none | no | no | length 11 |
| B | 16 | 24 | 27 | **2** | 200 ms | 2 / 200 ms | source + 2D/3D | UTC s (needs clock) | no | no | length 16 |
| C1 | 14 | 22 | 25 | 1 | 160 ms | 2 / 200 ms | none | 2 s mod 388 d (needs clock) | no | no | **ambiguous with C2** |
| C2 | 14 | 22 | 25 | 1 | 160 ms | 2 / 200 ms | source | time of day 2 s (needs clock) | no | no | **ambiguous with C1** |
| META GNSS (LSF) | 0 extra | — | — | 0 extra | 0 | — | validity bits | none | yes | radius | LSF META type |
| **D1** | **12** | **20** | **23** | **1** | **160 ms** | 2 / 200 ms | 4 states | **age, no clock** | **yes** | 4-bit bound | length 12 + version |

Precision: v1 1 cm, D1 0.6 m. D1's 0.6 m is far below GNSS error (4 m jitter in the simulation), so nothing useful is
lost. META GNSS rides in the LSF and costs no frame, but carries no fix time and is not what M17Link firmware uses
for packet location (not verified on a radio); it stays an alternative for voice.

## 4. Addressing (SOURCE + HOST arithmetic)

- **LSF level.** Directed = LSF DST is the configured Gateway's callsign; broadcast = LSF DST BROADCAST. Costs no
  payload byte. Today's automatic POSREP uses BROADCAST; directing it is firmware work (not done).
- **VD level.** D1 must **not** set `M17L_VD_F_DST`: 6 more bytes make 29 B payload → 2 frames (HOST test
  `test_d1_one_frame_and_distinct_length`). The receive rule already falls back to the LSF DST.
- A receiver with own address 0 accepts everything (`for_us`): addressing is a display filter, not access control.

## 5. Compatibility

- Today's firmware and the v1 SDK decoder refuse a 12-byte body (`body_ok`, `legacy_accepts`): a legacy radio drops
  D1 cleanly instead of misreading it. Same for B on non-LOC_V2 builds.
- So D1 is sent only to a peer that announced `location_d1` (DT1 caps bit) or is configured so; broadcast and voice
  stay v1 until every radio in the group decodes D1.
- The Gateway decoder accepts v1 and D1 by length; v1 records keep `fix_valid`/`fix_time` unknown.

## 6. Policy simulation (SIMULATION, `policysim.study`, seed 7, 3720 s route)

Handheld reports to the Gateway. Route: stationary 600 s, walking 900 s, vehicle 1200 s at 14 m/s, GPS loss 120 s,
vehicle 300 s, stationary 600 s; GNSS jitter σ 4 m. Synthetic traffic per hour: handheld 6 voice × 10 s + 6 texts,
Gateway 3 voice × 10 s + 6 texts, each text acknowledged (1 frame). Error = receiver's estimate vs true position,
every second.

| Policy | DT1 | Loc. reports | Max / rolling h | Report frames | Report airtime | Mean err | P95 err | Max age | HH TX/h | HH air s/h | Occupancy |
|---|---|---|---|---|---|---|---|---|---|---|---|
| POSREP rules | 5 min | 167 | 167 | 716 | 28.6 s | 66 m | 126 m | 299 s | 197 | 90.8 | 3.42 % |
| POSREP rules | 10 min | 167 | 167 | 692 | 27.7 s | 66 m | 126 m | 299 s | 191 | 89.8 | 3.39 % |
| fixed 60 s | 5 min | 60 | 58 | 288 | 11.5 s | 226 m | 783 m | 179 s | 88 | 73.4 | 2.93 % |
| fixed 60 s | 10 min | 60 | 58 | 264 | 10.6 s | 226 m | 783 m | 179 s | 82 | 72.4 | 2.90 % |
| adaptive (v1) | 5 min | 178 | 178 | 760 | 30.4 s | 63 m | 126 m | 299 s | 208 | 92.6 | 3.46 % |
| adaptive (v1) | 10 min | 178 | 178 | 736 | 29.4 s | 63 m | 126 m | 299 s | 202 | 91.6 | 3.44 % |
| **adaptive + DR (D1)** | 5 min | 30 | 30 | 168 | 6.7 s | **10 m** | **39 m** | 299 s | 60 | 68.9 | 2.81 % |
| **adaptive + DR (D1)** | **10 min** | 30 | 30 | 144 | 5.8 s | **10 m** | **39 m** | 299 s | 54 | 67.9 | 2.78 % |

Gateway in every row: 15 TX/h, 32.2 s/h, within its unchanged limits (120 TX/h, 360 s/h, 10 % urgent reserve).

Findings:
- Voice dominates airtime (60 of ~70-90 s/h). Location + telemetry are 0.16-0.84 % of the channel.
- Today's POSREP handheld defaults (min 10 s, 100 m) send up to ~167 reports/h in a vehicle. The handheld has **no
  hourly TX budget** in firmware; 167/h would exceed the Gateway's own 120/h limit if that limit applied to it. Not
  changed; reported for the owner.
- Dead reckoning with D1's speed and course cuts reports ~5× and error ~6×. **Optimistic**: the synthetic route is
  straight segments with four sharp turns; real roads curve. Speed/course get σ 0.3 m/s / 3° noise and D1
  quantization.
- Max age 299 s is the stationary cap (POSREP periodic 300 s); fixed 60 s shows 179 s = GPS loss + interval.
- Not modelled: channel-busy deferrals, retries, key-up/tail time, collisions, real voice/text volumes.

## 7. Not verified

Any on-air behaviour, RF-tree `position_fix_t` fields (header not in this repo), D1 on a radio, real HDOP-to-error
relation, real traffic volumes.

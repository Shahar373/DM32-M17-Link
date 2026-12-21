# Device telemetry proposal "DT1" (RC2.2 round 3, DESIGN + OFFLINE VALIDATION)

Status: **proposal only.** No firmware change, nothing on air, no default changed. Reference codec:
`host/sdk/python/m17link/telemetry/devtel.py` (not connected to any transmit path). Tests:
`tests/sdk/test_location_v2_design.py`. The owner decision table is in
[LOCATION_V2_PROPOSAL.md](LOCATION_V2_PROPOSAL.md) (row 5).

A low-rate report from the handheld to its configured Gateway: battery, GPS state, the RSSI it measured from the
Gateway, role and capabilities. Rule: **every field has an "unknown" code and an encoder sends it when there is no
measurement.** No value is invented.

## 1. What exists in firmware (SOURCE: read, not run)

| Measurement | In firmware today? | Where | Work needed for DT1 |
|---|---|---|---|
| Battery voltage (mV) | **yes** | `ui_view()->battery_mv`, `g_battery` (`m17l_rf_glue.c:233`) | send path only |
| Battery % | **yes**, 0 means "not known" | `battery_pct`, `p_battery` | send path; map 0 → unknown |
| Charging | **no**: `g_battery` hard-codes `charging = 0` | `m17l_rf_glue.c:241` | a charger input, if the hardware has one; DT1 sends "unknown" |
| GPS fix present / source | **yes** (none, GNSS, other) | `position_report` in `p_fix` | glue read |
| 2D / 3D | in the RF tree's `position_gps_t.mode` (per the earlier proposal; header not in this repo, **not verified**) | — | glue read |
| Satellites | same, `position_gps_t.sats`; **not read** by M17Link | — | glue read |
| HDOP | **read** (for the accuracy estimate only) | `p_fix` | none (D1 carries the estimate) |
| RSSI per heard station | **yes**: `rssi_last`, `rssi_avg` (1/4 weight), `heard_ms`, lookup by source address | `m17l_lq.h`, `m17l_lq_station()` | select the configured Gateway's entry, compute age = now − heard_ms |
| Configured Gateway address on the radio | not established in this read | — | firmware work / setting (not verified) |
| Role, capabilities | host interface DEVICE_STATUS (capability bit 13); not on air | — | build-time caps in DT1 |

Finding (not changed): the existing VD BATTERY report (type 3, sent at voice start when `share_battery` is on) always
says "not charging", which is not a measurement.

## 2. Recommended body DT1 (proposed new VD type 9, 12 B, one frame)

VD 20 B, payload 23 B, 1 data frame, **160 ms** on air. Type 9 is unassigned; today's `body_ok` refuses unknown
types, so legacy radios drop it cleanly. 96 bits, most significant first:

| Bits | Field | Encoding | Unknown | Malformed |
|---|---|---|---|---|
| 2 | version | 0 | — | 1-3 |
| 2 | role | 1 handheld, 2 gateway, 3 other | 0 | — |
| 12 | battery mV | 10 mV steps, 0-40.94 V | 4095 | — |
| 7 | battery % | 0-100 | 127 | 101-126 |
| 2 | charging | 0 no, 1 yes | 3 | 2 |
| 2 | GPS | 0 no fix, 1 fix (2D / not reported), 2 3D | 3 (or no receiver) | — |
| 5 | satellites | 0-30 used | 31 | — |
| 8 | RSSI | −v dBm, v 0-254 | 255 | value without tag |
| 2 | RSSI kind | 0 last packet, 1 running average | 3 none | 2 |
| 8 | RSSI age | 4 s steps 0-1012 s; 254 = older | 255 | — |
| 16 | RSSI source tag | CRC-16/CCITT-FALSE of the measured station's 6-byte M17 address | 0 with kind none | 0 with a measurement |
| 16 | capabilities | bits: location_v1, location_d1, posrep_auto, devtel_dt1, text, ack, voice, gnss_receiver | — | unknown bits ignored |
| 14 | reserved | sent 0 | ignored | — |

RSSI source identity: the tag is a **check**, not an identity (1 in 65536 false match). The Gateway shows the RSSI as
"the handheld's reception of this Gateway" only when the tag equals the tag of its own address; otherwise "measured
from another station". Age tells how old the measurement is; with kind "none" no value is shown.

Golden vectors (HOST): all unknown `0fffffffffffc00000000000`; handheld, 7.42 V, 63 %, 3D, 9 sats, −97 dBm average,
42 s (sent as 40 s), tag of N0GATE, all caps `12e67fc96142b183003fc000`. Malformed tests: lengths 0/11/13, version,
battery % 101, charging 2, RSSI kind 2, tag without a measurement, measurement without a tag.

## 3. Alternatives

| Option | Frames | Legacy radios | Fields | Verdict |
|---|---|---|---|---|
| **DT1 (type 9)** | 1 | drop cleanly | all, with unknowns | **recommended** |
| Existing BATTERY (type 3) only | 1 (4 B body) | decode it today | mV, %, (false) charging | interim: works with no protocol change, battery only |
| TELEMETRY (type 5) channels | 1 for ≤2 channels (5 B each), 2 frames for 3-4 | **display raw channel numbers** (receiver keeps up to 4) | needs a channel registry | not recommended: legacy screens show meaningless numbers |
| Fold into D1 | — | — | — | no: D1 is full at 12 B and location must stay 1 frame |

## 4. Rate

| Interval | Reports / h | Airtime / h | Channel share |
|---|---|---|---|
| 5 min | 12 | 1.92 s | 0.053 % |
| **10 min (recommended)** | 6 | 0.96 s | 0.027 % |

Combined with location policies: [LOCATION_V2_PROPOSAL.md §6](LOCATION_V2_PROPOSAL.md) (SIMULATION). Battery and RSSI
change slowly; 10 min halves the cost for little loss. A DT1 can also go out once when sharing is turned on.

## 5. Reporting policies and privacy (applies to location and DT1)

M17Link sends these reports **unencrypted** in every mode. Amateur-radio use does not permit obscuring the content,
and the LSF carries the sender's callsign in clear.

| Mode | What goes on air | Who can read it | What it is **not** |
|---|---|---|---|
| OFF (power-up default for location sharing) | no report. Voice, text and ACKs still carry the callsign (LSF SRC) | — | not invisibility: transmissions still reveal the station and its approximate area to direction finding |
| Directed to the configured Gateway (LSF DST = Gateway) | full report, in clear | **any M17 receiver or SDR in range** decodes it; M17Link radios with an own address other than the Gateway hide it; a radio with own address 0 shows it | **not encryption, not access control** — a display filter |
| Broadcast (LSF DST BROADCAST, today's POSREP) | full report, in clear | the same receivers; every M17Link radio displays it | — |

The real difference between directed and broadcast is **who displays it by default**, not who can receive it. After
reception, the Gateway may forward positions to the Station Map or Telegram according to its own settings: a second
exposure path, out of scope here and unchanged.

## 6. Not verified

DT1 on a radio, the RF-tree GPS fields, a configured-Gateway setting on the radio, charger detection hardware, real
RSSI behaviour.

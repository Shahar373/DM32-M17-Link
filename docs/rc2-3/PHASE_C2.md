<!-- SPDX-License-Identifier: MIT -->

# RC2.3 Phase C2: experimental D1 / DT1 transmission, validated offline

**Status: EXPERIMENTAL. HOST and SIMULATION only.** Nothing in this phase was flashed, transmitted or run on a radio.
The simulated radio is the only transmit backend used. The profile `m17link-rc23-c2` is a development image and is not
for release.

Branch `integration/rc23-telemetry-c2`, built on `integration/rc23-telemetry-ui` at `b88dc02` (Phase C1). The
reference implementation is PR #66 (`feature/rc2-2-telemetry`, `f47b676`) and the contract is
`docs/rc2-2/RC23_FIRMWARE_HANDOFF.md` on that branch.

## What was added

| Piece | Where |
|---|---|
| Transmit stage: policy → encoder → existing packet path → commit only on SENT | `firmware/apps/m17l_rtx.{c,h}` (built only with `M17L_RC23_TX`) |
| `m17l_rpol_charge`: a sent report whose recommendation a configuration change had cleared | `firmware/apps/m17l_rpol.{c,h}` |
| Binding into the apps service (arming, results, legacy exclusion) | `firmware/apps/m17l_apps.{c,h}` |
| `rc23_tx_able` (M17 channel, not RX only, no TX inhibit, own address) | `firmware/rf_tree/m17link_apps/m17l_rf_glue.c` |
| Confirmation pages, states, last report, Home indicator | `firmware/rf_tree/core/m17link/m17link_rc23_ui.c` (all under `CONFIG_M17LINK_RC23_TX`) |
| Switch `CONFIG_M17LINK_RC23_TX`, simulator op and 24 scenes, 20 Hebrew strings | overlay `1697-m17link-rc23-tx.patch` |
| Profile `m17link-rc23-c2` = `m17link-rc23-field` + `CONFIG_M17LINK_RC23_TX=y` | `firmware/scripts/build_profiles.sh`, `firmware/stack_floors.json` |
| Unit and endurance test on a simulated radio | `tests/unit/test_m17l_rtx.c` (`ctest -R m17l_rtx_unit`) |
| Byte-for-byte check against the PR #66 Python reference | `tools/rc23/verify_c2_packets.py` |
| Golden packets, endurance data | `docs/rc2-3/golden/c2_golden_packets.json`, `docs/rc2-3/data/c2_endurance*.json*` |

Unchanged:
- Field Preview 1 (`integration/rc21-field-preview-1`, `5240e8f`): the branch and its binary.
- The profiles `m17link-rc23-field`, `m17link-rc23-telemetry` and every production or preview profile. Their variables
  are the same; `tests/preview` checks that no profile but `m17link-rc23-c2` carries `CONFIG_M17LINK_RC23_TX`.
- The build check of the dry-run images: still no commit and no encoder, and now also no `m17l_rpol_charge` and no
  `m17l_rtx_*`.

## Integration architecture

```
rc23_tick (1 s, UI task) ── m17l_rsrc_rpol_in ──► m17l_rtx_step
                                                   │ busy = !able || radio busy || busy at the previous check
                                                   │       || our report in the slot || ack / message / manual report / VD queue
                                                   ├─ m17l_rpol_check (Phase B policy, budgets)  → recommendation
                                                   ├─ not armed for this destination → cancel, nothing sent
                                                   ├─ m17l_rtx_build (fix of this moment)        → v1 / D1 / DT1 bytes
                                                   └─ ops.send_packet(dst, 0x00, …)  ── existing path ──►
                                                        g_send → radio_req_m17_packet_send (TX guard, CSMA, one slot)
packet_result ◄─ g_result: sent = (reason == RADIO_M17_MSG_TX_SENT)
   └─ m17l_rtx_result: SENT → m17l_rpol_commit (or _charge); anything else → m17l_rpol_cancel
```

- **No new scheduler.** The stage is called from the existing 1-second `rc23_tick` and sends through the existing
  `send_packet` op. The firmware binding is `g_send` → `radio_req_m17_packet_send`. Every report passes the radio core's
  own TX guard, regulatory and channel checks, CSMA and single message slot. Nothing is bypassed.
- **Proof of transmission.** `radio_sm.c` reports `RADIO_M17_MSG_TX_SENT` only when the transmitter was keyed and the
  packet queue drained (`radio_m17_packet_tx_status() == RADIO_M17_PACKET_TX_DRAINED`). `g_result` maps exactly that
  reason to `sent`. Only then is the allowance used. BUSY (CSMA deadline), GUARD, CONTEXT, ADDRESS and FAILED use
  nothing, and neither does a refused `send_packet` (slot taken). Queue acceptance is not counted.
- **One report at a time.** While a report is in the slot the policy sees "busy". There is no queue of reports. A
  deferred report is rebuilt from the fix of the moment it can go, so a backlog of old positions cannot exist.
- **Priorities.**
  - An acknowledgement owed, a reliable message in flight, the operator's manual report and the VD queue all count as
    busy, so they go first.
  - Local PTT, a received call, scan and hotspot make the radio not free (`p_tx_ok`).
  - The channel must have been free at the previous check too: a gap between two overs is not used.
  - A user message that meets our report in the slot is refused with SLOT_BUSY. Reliable messaging then keeps it queued
    and retries; it is never dropped. The endurance run checks this: 115 submitted, all on air.
- **Legacy reporting.** While RC2.3 sharing is chosen, the legacy automatic position report (`pr_tick`) is paused, so
  there is never a duplicate position path. The operator's manual "send my position" stays as before.

## Configuration and safety behavior

| Rule | How |
|---|---|
| Off at start and after every restart | RAM only; `m17l_rtx_init` disarms, the policy starts with sharing Off |
| Opt-in by an explicit local action | Location › Location sharing › Directed / Broadcast opens a confirmation page; only **Start sharing** / **Share with everyone** arms the stage |
| Armed for one destination | `m17l_rtx_arm(dst)`; any change of Gateway or mode disarms it ("Not confirmed", Home "Sharing: confirm") |
| Peer change invalidates pending reports | the policy forgets its recommendation (`forget_reports`); the stage disarms; DT1 RSSI tag follows the new peer |
| No fallback to broadcast | Directed without a Gateway is refused ("Choose a Gateway first"); clearing the Gateway turns sharing Off |
| Broadcast is explicit | its own confirmation page: "every station … Location v1 … not encrypted" |
| Not called private | both pages say the reports are not encrypted; directed only means LSF DST = the Gateway |
| No invented values | D1 only from the radio's own receiver (`receiver`); typed-in or host positions, no fix and stale fixes send nothing; DT1 charging always unknown; TX power only from the 5-level table; satellites 0 or > 30 unknown |
| Dry-run images cannot send | link check in `build_profiles.sh` (no commit, no encoder, no charge, no `m17l_rtx_*`) |

**States shown** (Location row 4, Statistics "Transmission", Home):

| State | Location / Statistics | Home |
|---|---|---|
| Sharing disabled | Off | (nothing) |
| Dry run (`m17link-rc23-field`) | Off (dry run) | Telemetry dry run |
| Directed, confirmed | Directed | Sharing to Gateway |
| Broadcast, confirmed | Broadcast | Sharing to all |
| Configured, not confirmed | Not confirmed | Sharing: confirm |
| Waiting for a valid GPS fix | Waiting for GPS | Sharing: no GPS |
| Deferred by channel activity | Deferred: channel | Sharing to … |
| Deferred by budget | Deferred: limit | Sharing to … |
| Reporting unavailable | Unavailable | Sharing unavailable |
| Last successful report | "Last report sent: D1 / v1 / DT1, age" | |

Screens: [C2 contact sheet](screens/C2_CONTACT_SHEET.png), single frames in [screens/c2](screens/c2/).

## Packets and compatibility

| Mode | Position format | LSF DST | VD | Legacy (v1-only) radio |
|---|---|---|---|---|
| Directed, format v1 | Location v1, 11 bytes, lat/lon only | Gateway | type 2, flags 0 | decodes it |
| Directed, format D1 | D1, 12 bytes | Gateway | type 2, flags 0 | drops it (length 12 is not v1) |
| Broadcast (any format setting) | **always** Location v1 | BROADCAST | type 2, flags 0 | decodes it |
| DT1 (Directed only) | DT1, 12 bytes | Gateway | type 9 (proposed), flags 0 | drops it (unknown type) |

- M17 packet type `0x00`.
- The VD id comes from the messenger's counter (`msgr.next_wire`), shared with user messages, so ids never collide.
- No message ever carries the destination flag (`M17L_VD_F_DST`).
- The v1 body is built exactly as the legacy report builds it (`m17l_vd_set_location`, altitude 0, flags 0).
- In the dry-run images DT1 keeps the Phase B model (recommended in Broadcast too). With `M17L_RC23_TX` it goes to the
  configured Gateway only.

Examples generated by the firmware code (host build) and confirmed by the reference decoder:

| Kind | LSF DST | Bytes | Reference reading |
|---|---|---|---|
| D1 2D, standing | 4X1ABC | `d1020000140c12da1e68c5deaa0083807ff04c28` | fix gnss, 32.0852977, 34.7817975, age 0 s, alt 26 m, speed 0, course unknown |
| D1 3D, walking | 4X1ABC | `d1020000190c22da1e78c5dec000828110f05220` | fix gnss_3d, alt 22 m, 1.0 m/s, 80° |
| v1 | 4X1ABC | `d1020000040b131fd40814bb4810000000e4c5` | 32.0853, 34.7818, alt none |
| DT1 | 4X1ABC | `d1090000080c12cd63c66903f7b9003fd004b6bf` | handheld, 7170 mV, 49 %, charging unknown, fix_3d, 6 sats, RSSI −105 dBm 60 s (tag 57060), caps 8, power high, up 240 s |

The full set (19 packets, one per case, with the firmware inputs and the reference reading) is in
[golden/c2_golden_packets.json](golden/c2_golden_packets.json).

## Validation

### Unit scenarios (`tests/unit/test_m17l_rtx.c`, real apps service, simulated radio; HOST, SIMULATION)

73 checks, 0 failed. The cases:

- sharing Off after start: 10 min with a fix, nothing;
- configured but not confirmed: nothing;
- confirmed: the first report after the bucket's first token;
- v1 bytes and the legacy id counter;
- stop sharing;
- D1 3D and DT1 contents (RSSI tag of the Gateway, charging unknown, power class);
- DT1 at most 12 per hour, the first one 300 s after start;
- Broadcast with D1 configured sends v1 to everyone;
- failed packets and refusals use nothing; recovery;
- a configuration change while a report is in the slot (`sent_after_change`, accounting exact);
- a 2-minute call: deferred, then the report carries the fix of the moment (no backlog);
- GPS lost, stale, recovered; a typed-in position is never sent;
- unavailable channel;
- Gateway change disarms; reconfirmation; no broadcast fallback;
- reboot clears everything;
- FIXED 10 s asked: the rolling hour held to ≤ 120, then recovery;
- legacy automatic reporting paused while RC2.3 sharing runs; 20 user messages all reach the air;
- malformed inputs (99 satellites, 50 V, 140 %, latitude 91°): unknown or not sent, never clamped;
- a 6-hour endurance run with its own checks.

A mutation check (the arming test removed from the stage) made the run fail with 7 transmissions while sharing was
disabled.

### Accelerated endurance (`--endurance`, deterministic, 50 ms ticks; SIMULATION)

The drive:
- movement: a 110-minute cycle of stationary, walking and vehicle;
- GPS: losses, stale periods, 2D periods, malformed satellite counts;
- channel: calls and PTT about 10 % of the time, crowded-channel bursts with 60 % failed packets;
- operator: user messages; reboots every 3 to 7 h, after which the operator re-confirms (or not); configuration
  rotation (format, FIXED 10 s, intervals, Gateway change, Broadcast).

| Measure | 24 h | 72 h |
|---|---|---|
| Recommended (positions / DT1) | 2,303 / 302 | 5,480 / 566 |
| Sent, radio reported SENT (positions / DT1) | 1,651 / 200 | 3,706 / 436 |
| Failed on air (nothing consumed) | 163 | 395 |
| Deferred checks: channel / budget | 11,727 / 4,927 | 27,016 / 9,867 |
| Cancelled (not confirmed, no data) | 591 | 1,509 |
| Max positions in any rolling hour (limit 120) | 119 | 119 |
| Max DT1 in any rolling hour (limit 12) | 12 | 12 |
| Duplicate reports (VD id repeated) | 0 | 0 |
| Budget accounting errors / commit ≠ sent | 0 / 0 | 0 / 0 |
| Transmissions while sharing was disabled | 0 | 0 |
| Transmissions while the radio was busy | 0 | 0 |
| Destination flag / bad frame | 0 / 0 | 0 / 0 |
| Reboots / configuration changes | 5 / 25 | 15 / 57 |

"Recommended" is higher than "sent" because a recommendation that meets an unconfirmed destination, a failure or a
competing report is cancelled and recommended again. Data: [c2_endurance.json](data/c2_endurance.json),
[c2_endurance_24h.jsonl.gz](data/c2_endurance_24h.jsonl.gz).

### Byte-for-byte against the PR #66 reference (SIMULATION)

`tools/rc23/verify_c2_packets.py` rebuilds every packet of the endurance log from its logged firmware inputs. It uses
`m17link.vdata`, `m17link.telemetry.locv2d` and `m17link.telemetry.devtel` from PR #66 (`f47b676`). The
value-to-field mapping is written again from the handoff document, not from the C source. It also checks stream
properties.

| Run | D1 | v1 | DT1 | Mismatches | Max rolling hour (pos / DT1) |
|---|---|---|---|---|---|
| 24 h | 957 | 694 | 200 | **0** | 119 / 12 |
| 72 h | 2,176 | 1,530 | 436 | **0** | 119 / 12 |

The legacy decoder (`vdata.decode`) accepts every v1 packet and rejects every D1 body (`legacy_v1_accepts` false).

### Simulator (`make -C tests/host run-m17l-rc23tx`; SIMULATION, SYNTHETIC)

19 checked English scenes and 5 Hebrew renders. The C1 dry-run flow (`run-m17l-rc23`, 35 + 9) passes unchanged.

| Case | Scene |
|---|---|
| Off at start, 10 min, nothing sent | `tx_off` |
| Sharing page text, confirmation, cancel | `tx_share`, `tx_confirm_dir`, `tx_cancel` |
| Directed without a Gateway refused | `tx_need_gw` |
| Directed on: v1 to the Gateway, Home, Statistics, Location | `tx_dir_on`, `tx_home_dir`, `tx_stats`, `tx_loc` |
| D1 directed | `tx_d1` |
| Broadcast confirmation; Broadcast with D1 set sends v1 to ALL | `tx_confirm_bc`, `tx_bc_on` |
| No GPS, busy channel (PTT), unavailable (no M17 / no address) | `tx_no_gps`, `tx_busy`, `tx_unavail` |
| Gateway change disarms; reconfirm | `tx_gw_change`, `tx_reconfirm` |
| Stop sharing; reboot | `tx_stop`, `tx_reboot` |

## Capability matrix (C2)

| Capability | State | Label |
|---|---|---|
| D1 directed to the configured Gateway | Done | HOST, SIMULATION |
| Location v1 directed / broadcast | Done (byte-identical to legacy) | HOST, SIMULATION |
| DT1 to the configured Gateway (≤ 12 / h, 300 s default) | Done | HOST, SIMULATION |
| Allowance only on SENT; failures free | Done | HOST, SIMULATION |
| Rolling-hour limits, bucket 20 / 100 h⁻¹ starting empty | Done | HOST, SIMULATION |
| Opt-in confirmation, disarm on destination change, Off after restart | Done | HOST, SIMULATION |
| Busy channel, PTT, incoming voice, ack, user messages first | Done (simulated radio) | SIMULATION |
| Real CSMA / TX guard behavior with reports | **Not verified** (no hardware) | n/a |
| RF decode by a Gateway / SDR | **Not verified** (Gateway phase) | n/a |
| Recall of a packet already in the radio slot | Not possible (no API); counted as sent if SENT | documented |
| Persistent settings | Not available by design (RAM only) | n/a |
| Charging state, measured TX power | Not available (no source); sent as unknown / configured class | n/a |

## Resources (BUILD, pinned C-SKY GCC, `dm32`)

| Image | Flash | RAM | Heap (`ucHeap`) | UI free stack | Other tasks |
|---|---|---|---|---|---|
| C1 baseline `m17link-rc23-field` (b88dc02) | 744,504 B | 179,688 B | 33,696 B | 640 B | baseline |
| This branch `m17link-rc23-field` | 744,592 B (+88) | 179,688 B (0) | 33,696 B | 640 B | identical |
| This branch `m17link-preview-rc21` | 723,468 B (+56 vs C1 branch) | 178,544 B (0) | 33,696 B | 640 B | identical |
| **This branch `m17link-rc23-c2`** | **750,084 B (+5,580)** | **179,944 B (+256)** | **33,696 B (0)** | **640 B** | **identical to rc23-field** |

- The stack gate passes for all three images with the floors unchanged (`m17link-rc23-c2` uses the `m17link-rc23-field`
  floors). Free stack per task is the same in `rc23-c2` as in `rc23-field`, for example ui 640, radio 716, start 676,
  idle 120.
- No allocation and no floating point were added. The new objects reference no allocator, and the image links the same
  7 floating-point helpers as `rc23-field`.
- The +88 B and +56 B in the images without the switch are translation-table slots for the 20 new string keys, which
  every image carries (as in C1), plus alignment. No new code is linked there (link check).

Major new consumers in `m17link-rc23-c2` (flash):

| Consumer | Bytes |
|---|---|
| `m17l_rtx.o` (step 712, build 210, result 146) | 1,110 |
| UI states and confirmation (`m17link_rc23_ui.o`) and strings | +875 |
| D1 / DT1 encoders (`m17l_d1_encode` 464, `m17l_dt1_encode` 480) | 944 |
| Apps binding (`m17l_apps.o`) | +552 |
| `m17l_rpol_commit` 306 + `m17l_rpol_charge` 190 | 496 |
| `m17l_rsrc_d1` 128 + `m17l_rsrc_dt1` 218 | 346 |
| Glue `rc23_tx_able` | 48 |

RAM: the stage's state inside the apps service is 132 B. The confirmation text buffer grew by 121 B, from 120 to 240,
plus the mode byte.

## Firmware-to-Gateway integration contract

For the Gateway phase (receive side; the Gateway and SDR code were not changed here):

1. **Frames.**
   - M17 packet mode, packet type `0x00`, VD envelope `D1 type flags id_hi id_lo len body crc_hi crc_lo`.
   - CRC-16 as `vdata.crc16`. Flags are always 0.
2. **Addressing.**
   - Directed reports carry the Gateway's address in the LSF DST. Broadcast reports carry BROADCAST.
   - The sender is the LSF SRC. There is no in-body address.
3. **Position.**
   - Type 2 with an 11-byte body is v1 (`vdata`). Type 2 with a 12-byte body is D1 (`locv2d.decode`).
   - Accept D1 only from a directed frame. Broadcast frames are v1.
4. **Telemetry.**
   - Type 9 with a 12-byte body is DT1 (`devtel.decode`).
   - `rssi_tag` equals `addr_tag(gateway_callsign)` when the RSSI is the radio's measurement of the Gateway itself.
   - Unknown fields decode as `None`. Charging is always `None` from this firmware.
5. **Rates the Gateway can expect from one radio.**
   - Positions: at most 120 in any rolling hour, after a start-up allowance of 0. Typical rates: 60 s walking, 300 s
     standing (defaults). The bucket starts empty at power-up and gains a token every 36 s, so no position goes out in
     the first 36 s after a start.
   - DT1: at most 12 per hour, the first one 300 s after start.
6. **Ordering and duplicates.**
   - Ids increase by one per packet the radio took. Ids are shared with user messages, so gaps are normal.
   - A position is never resent. Treat a repeated id within a few minutes from the same source as a duplicate.
7. **Freshness.** D1 carries the fix age (0–62 s) at build time. v1 carries none; take the reception time.
8. **Not encrypted.** Anyone can decode these frames. The Gateway must not present them as private.

Golden vectors for the Gateway's tests: [golden/c2_golden_packets.json](golden/c2_golden_packets.json). Each entry
has the bytes, the LSF DST, the VD id, the firmware inputs and the reference reading.

## Remaining physical validation (not done; needs hardware and an authorized operator)

1. On a radio running `m17link-rc23-c2`, check that a report goes through the real CSMA and TX guard, and that
   `RADIO_M17_MSG_TX_SENT` arrives only after the transmitter drained the packet.
2. Check the timing against voice:
   - PTT pressed while a report is in the slot: the report must not delay or truncate voice.
   - A received call during a report.
3. Run 24 h on a real GPS:
   - fix age and 2D / 3D;
   - the 120 / h and 12 / h limits measured on air;
   - battery drain with reporting on vs off.
4. Gateway / SDR decode of D1, v1 and DT1 from the real radio. Compare with the golden packets.
5. Behavior on a busy repeater channel: deferrals, no starvation of user messages.
6. Hebrew rendering of the new pages on the real display.

## Reproduce

```bash
cmake -S . -B build && cmake --build build --target test_m17l_rtx && ctest --test-dir build -R m17l_rtx_unit
build/tests/unit/test_m17l_rtx --endurance /tmp/c2.jsonl 24
git worktree add /tmp/pr66 f47b676
python tools/rc23/verify_c2_packets.py --ref /tmp/pr66/host/sdk/python /tmp/c2.jsonl --golden /tmp/golden.json
M17LINK_FW_WORK=<work> bash firmware/scripts/build_profiles.sh m17link-rc23-c2    # builds only; never flash
make -C <work>/pr/tests/host run-m17l-rc23tx
```

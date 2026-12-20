# DM32 field handheld position through the KISS connection (Round 11, P4)

Labels: **SIMULATION** (the handheld is `SimStation.send_location`; nothing was received from a real DM32). Tests:
`tests/integration/test_dm32_location.py`.

## Contract

* Source: a **VD location packet** (type 2, 11-byte body `lat_e7:i32 lon_e7:i32 alt_m:i16 flags:u8`) from the field handheld,
  forwarded by the radio on KISS port 1 (firmware F2, "already in place"). The radio's own GPS fix is **not** reported over KISS.
* Gateway adapter: `Dm32Backend._on_vd_location`, fed by the SDK's `on_vd` hook (native) or `HostMessenger._handle_vd` (workaround);
  both now also emit locations (`body` in the `vd_in` event). It needs **no host role**: a position is received like any broadcast.
* One field handheld: only the station configured in `[field] station` is a source. Another callsign is counted (`loc_other`) and
  dropped.
* Decoding is `m17link.location.decode_vd_location` (v1 only; format B is not accepted). Out-of-range, wrong length or non-hex bodies
  are counted (`loc_bad`); a repeat of the same packet is counted (`loc_dup`). Counters are in the DM32 status `role.counters`.
* The frame enters the existing `Gateway.location.ingest` as `RxFrame("location")`: station touch, `positions` table (history and
  exports), map, the station list and Telegram live location (MockTransport in tests; no real Telegram) all follow from that.

## What is never invented

| Field | Value |
|---|---|
| Fix time | **unknown** (v1 has none): `fix_known = false`, the age counts from the moment the Gateway received the packet; the page shows "time of reception" next to the freshness chip |
| Accuracy, speed, course | absent (`null`) |
| Altitude | only when the body's flag says valid |
| Source | `m17-vd-location-v1`; "fixed" (typed-in) positions exist only in format B, which is refused |
| RSSI / SNR | empty: RX_META is not tied to a message (see K43) |

## Statuses

`valid` (age < `stale_after_s`), `stale`, `lost` (age >= `lost_after_s`), `missing` (nothing received: unavailable). An invalid body
is never stored, so "invalid" shows only in the counters and the log, never as a position. Round 12: the web map now draws the track of a DM32 station as one continuous **dashed** line ordered by *reception* time
(legend `map.trackByRx`), because the fix time is unknown. The panel shows the Gateway receive time (`pos-rx-time`) and the fix
time (`pos-fix-time`, "not carried" for v1) separately. Several reports from one radio form one track (browser test, EN desktop /
HE mobile).

## Native path (PR #59, `m17link.position_rx`)

When the SDK has `PositionReceiver`, `HostMessenger` feeds every event to it and the adapter receives a `position` event
(`Dm32Backend._on_position`); `fix_valid=False` gives no coordinates; no fix time, validity or accuracy is invented. Without it
the VD v1 adapter above is used. Both paths pass `tests/integration/test_dm32_location.py` (native: PR #56 + #59 merged in a scratch
worktree; legacy: this branch). Labels: SIMULATION.

## Open

* The handheld sends a location only when its operator enabled sharing; "no packet" cannot be told apart from "sharing off".
* The firmware may add a fix time later (format B); the adapter would then need `accept_v2` and the "fixed" source handling.

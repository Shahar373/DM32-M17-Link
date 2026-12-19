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
is never stored, so "invalid" shows only in the counters and the log, never as a position. The track line on the map keeps its
existing rule of drawing only points with a known fix time, so a DM32 position shows as a marker and in the history table but does
not extend the polyline: reception time is not the time the position was measured.

## Open

* The handheld sends a location only when its operator enabled sharing; "no packet" cannot be told apart from "sharing off".
* The firmware may add a fix time later (format B); the adapter would then need `accept_v2` and the "fixed" source handling.

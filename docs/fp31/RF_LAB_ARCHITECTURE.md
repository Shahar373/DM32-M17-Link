<!-- SPDX-License-Identifier: MIT -->
# RF laboratory architecture

2026-12-24. Owner of the implementation: S6. Design only. Every metric follows
[C11](SHARED_CONTRACTS.md#c11-link-quality-and-freshness--fp31linkq-v1): `measured`, `estimated`, `derived` or `unavailable`.

## Levels and what can really be had

| Level | Metric | Source today | Kind | Limit |
|---|---|---|---|---|
| 1 | RSSI | `SignalReport.rssi_dbm` (DM32, SDR) | estimated unless `rssi_basis = calibrated` | no calibrated DM32 level is established |
| 1 | packet / frame loss | stream and packet counters | derived | a fully missed call is invisible to the receiver |
| 1 | delivery success, latency | message states and receipts | measured | latency includes queue and channel wait; record them apart |
| 1 | directional quality | peer report | measured by the peer | `unavailable` without a report; **never** copied from our RSSI |
| 2 | CRC errors, sync failures | decoder counters (SDR); radio counters where exposed | measured / unavailable | the radio's false syncs are only partly counted |
| 2 | FEC-corrected bits | `fec_corrected` | derived | **not BER** |
| 2 | BER | only with a known test pattern (`CAP_BERT` exists; whether the installed image does BERT is **not verified**) | measured or unavailable | never derived from voice traffic |
| 2 | frequency error | SDR receiver only | estimated | needs the receiver's own frequency calibration |
| 2 | codec times, stack, heap, CPU | debug link `m17link` and `tasks` views | measured on the radio | needs the debug link; polling it can disturb the line during traffic |
| 2 | link state transitions | events | measured | |
| 3 | recorded experiments, coverage maps, routes, comparisons, CSV/GPX, reports | station tracks, telemetry, MBTiles | derived | |
| 4 | independent SDR (RSP1B) | `sdr/m17link_sdr` (SDRconnect, SoapySDR), `vgw` `rsp1b` backend | measured (relative level), estimated (absolute) | uncalibrated: no absolute dBm claim |

## Provider interface

```
MeasurementProvider: info() → {id, kind, capabilities, calibration}
                     start(experiment_id) / stop() / samples() → fp31.linkq metrics with timestamps
                     optional: spectrum(), record_iq(limit)        # passive only; there is no transmit method
```

Providers: `dm32` (through the gateway), `rsp1b` (wraps `m17link_sdr`), `synthetic` (tests). Normal operation needs none but the radio.
The receiver is lent and taken back through the existing `rsp1b/{action}` route and `devlock` key.

**Pi 5 and Windows:** the code paths exist for both (`sdr/pi`, `sdr/windows`). One DM32 → RSP1A → Telegram run is recorded on
`main`; RSP1B on the Pi 5 and performance beside the gateway are **not verified**.

## Experiment record

`experiment_id`, start/end, operator note, both radios' `device_id`, firmware SHA-256, mode, frequency, power setting (as set, not
measured), antennas (free text), provider list, clock source and offset, samples, positions with their age. Without positions of
both ends no distance is computed. Reports state seeds or raw files so they can be regenerated. IQ files are large and local:
size cap, never in git, never in a diagnostic bundle. CSV and GPX exports follow the location privacy switches (C13).

A coverage map draws measured points. Interpolation is labelled `derived`. **No range claim is made from a map of one run.**

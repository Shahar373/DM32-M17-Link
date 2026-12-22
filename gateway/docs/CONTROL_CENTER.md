# Radio control center (web application)

What the gateway's web application shows, what it deliberately does not claim, and what it would need from the
backend. Everything below was verified in **SIMULATION** (Chromium, simulated radio, the receive-only backend on its
synthetic source, mock Telegram). No Raspberry Pi, SDR, radio, real phone, Safari, Firefox or real map provider was
used.

## What changed

- **Dashboard**: one card for the field station (the configured `[field] station`, otherwise the last one heard), a
  map beside it, then the gateway's own status, last message, alerts, TX queue, stations, host figures and recent
  events. The full telemetry list is under *All telemetry fields*.
- **Map**: the offline map is enlarged at most two zoom levels past its data and says so; scale bar; *Fit track*;
  a basemap choice for online streets when the gateway offers them (not today, see below).
- **Telemetry history**: battery voltage and percentage, RSSI / SNR / level measured by this gateway, the RSSI the
  station reports for this gateway, time between reports, GPS fix age; 1 h / 6 h / 24 h / all. Lines break where
  reports are missing. A graph with no values says so.
- **Telemetry diagnostics** (`/telemetry`): accepted D1 / DT1 / v1 counters, rejection reasons, recent rejections,
  last accepted report per station. Counters restart with the service.
- **Messages and voice**: the station's state above a thread, a station filter for voice. On the receive-only backend
  there is no composer, recorder, outgoing queue, retry or cancel.

## Four separate states

| State | Source | Values |
|---|---|---|
| Last heard | the station's last reception of anything | never; recent (< `location.stale_after_s`); quiet (< `location.lost_after_s`); not heard for long |
| Position | position status from the gateway | none received; current; old; very old; the device reports no fix |
| Device GPS | the `gps` field of the last DT1 | not reported; no fix; fix; 3D fix (with the time it was reported) |
| Device telemetry | age of the last DT1 | none; fresh (< `telemetry.stale_after_s`); stale |

A radio has no session, so there is no "connected" state. Without a position there is no marker and no coordinates.
*This gateway measures the station* (local RSSI / SNR / level) and *The station measures this gateway* (remote RSSI)
are separate rows. Nothing says "delivered" without a receipt.

"Position reports" counts D1 / v1 only. DT1 reports are counted separately, so a station that sends only DT1 shows
0 position reports and a non-zero device telemetry count.

## Maps

### Better offline map (works today)

Put a street-level raster MBTiles file in `<data_dir>/maps` and restart the gateway. A file of your own is preferred
over the bundled demonstration map (Natural Earth, detail to zoom 10), which cannot show streets at any setting.
Use tiles whose licence allows offline use; the OpenStreetMap tile server's policy forbids bulk download.

### Online streets (needs a backend change)

The application cannot show online tiles yet: `GET /maps` offers none, and the Content-Security-Policy
(`img-src 'self' data: blob:`) blocks them. The contract the frontend already implements:

1. Configuration, off by default, e.g. `[maps] online = false`.
2. When on, `GET /api/v1/maps` adds:

   ```json
   "online_sources": [{"id": "osm", "name": "OpenStreetMap", "url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
                       "attribution": "© OpenStreetMap contributors", "maxzoom": 19, "kind": "streets", "builtin": true}]
   ```

3. The hosts of those URLs, and only those, are added to the CSP `img-src`. Validate each host.

`feature/fp2-station-map-redesign` (`e23da8c`) has this logic for the standalone station map (`_online_sources`,
`_online_img_src`). The operator still chooses the source in the browser; the offline map stays underneath; a failed
or blocked provider is reported. Tile requests send only the origin as referrer. The provider learns the viewer's IP
address and the viewed area. Follow the provider's usage policy (for OSM:
<https://operations.osmfoundation.org/policies/tiles/>).

## Other backend requests (not blocking)

- A stable `code` and parameters on alerts and events, so their text can be translated. Today the headline is
  translated by alert code and the server's English sentence is shown as detail.
- `GET /stations/{id}/telemetry`: separate `dt1_reports` next to `reports`, and the time of the last DT1, so the
  dashboard needs two requests fewer.

## Deployment

From a checkout (the receive-only RSP1B setup, `docs/hardware/RSP1B_RX_ONLY.md`), with Node 20+:

```bash
git fetch origin feature/fp21-gateway-control-center
```
```bash
git switch feature/fp21-gateway-control-center
```
```bash
bash gateway/scripts/build_frontend.sh
```

Then restart the gateway: Ctrl+C and the same `run` command, or, with the optional user unit,

```bash
systemctl --user restart m17link-rsp1b-rx
```

Reload the page in the browser. No database, configuration or API change. To go back, switch to the previous branch,
build again and restart. An installation under `/opt/m17link-gateway` is upgraded from a release built with this
frontend (`deployment/raspberry-pi/upgrade.sh`).

## Tests and screenshots

```bash
gateway/tests/browser/run.sh
```
```bash
node gateway/tests/browser/control_center_screens.mjs after
```

Screenshots (SIMULATION) are in `docs/screenshots/control-center/`; `before-*` were taken from `ee7e340`.

| Before | After |
|---|---|
| ![](screenshots/control-center/before-dashboard-he-1920.png) | ![](screenshots/control-center/after-dashboard-he-1920.png) |
| ![](screenshots/control-center/before-dashboard-he-mobile.png) | ![](screenshots/control-center/after-dashboard-he-mobile.png) |
| ![](screenshots/control-center/before-map-he-1920.png) | ![](screenshots/control-center/after-map-he-1920.png) |

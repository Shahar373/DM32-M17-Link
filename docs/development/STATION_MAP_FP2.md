# Station Map: FP2 redesign, online maps and the Gateway

Status: HOST and SIMULATION only. Tile providers were mocked; the page has not been run on the Raspberry Pi.

## What changed

- **Layout defect.** `.app` was a grid with rows `48px auto 1fr 30px`. With the simulation banner hidden
  (`display: none`), `main` moved into the `auto` row and the footer took `1fr`: at 1366x768 the map was 198 px high,
  on a phone 0 px. It is now a flex column.
- **Vector lines.** A global `svg { width: 18px }` rule also sized Leaflet's vector layer, which hid the selected
  station's track and the measuring lines.
- **Online streets (opt-in).** Layers button, then "Enable online streets". The setting `online_maps` is off by
  default; while it is off the content policy allows no external host. Offline MBTiles stays underneath and shows
  when tiles fail. A warning appears when offline tiles are enlarged beyond their detail.
- **Dashboard.** Map first, collapsible station list, selected-station card with a position history, Fit track,
  data-kind badges (live, stale, recorded, simulated).

## Privacy of online tiles

No station name, coordinate field, message or telemetry is put into a tile request. The provider still receives the
viewer's IP address, the page's origin (for example `http://127.0.0.1:8417/`; OpenStreetMap requires a referrer) and
the **tile numbers in view, which show roughly where the map is looking**. "Follow" and "Fit track" centre the view on
stations. Keep the layer off where that matters. OpenStreetMap's [tile usage
policy](https://operations.osmfoundation.org/policies/tiles/) applies: attribution is shown, the browser cache is
used, nothing is prefetched or stored by the Station Map.

## Satellite and terrain

None is bundled; each needs a provider whose terms you accept. In `<data>/config.json`:

```json
{"online_tile_sources": [{"id": "satellite", "name": "Satellite", "kind": "satellite", "maxzoom": 19,
  "url": "https://tiles.example.com/{z}/{x}/{y}.jpg?key=YOUR_KEY", "attribution": "as the provider requires"}]}
```

An entry here is its own opt-in: the layer is offered without the switch. The key is visible to anyone who can open
the page.

## Gateway `MapView`: what can be shared

Compared with `integration/vehicle-gateway-rsp1b` at `ee7e340`. Nothing in the Gateway was changed.

| Piece | Reuse in the Gateway |
|---|---|
| `web/tiles.js` (offline + online stack, fallback, retry, enlargement warning) | As is. No DOM ids, strings or globals. Needs a type declaration for TypeScript and a CSS rule for `.raw-tiles`. |
| `OSM_SOURCE`, `_online_sources`, `_online_img_src` in `server.py` | Same logic; move into a small module next to `mbtiles.py`, which the Gateway already imports. The Gateway's CSP (`img-src 'self' data: blob:`) blocks online tiles until it does the same. |
| `web/geo.js` (distance, bearing, coordinate formats) | As is (ES module). |
| Breadcrumbs, fit track, data-kind rules in `web/app.js` | Port as React code; they are tied to this page's state. |
| `web/layers.js`, `index.html`, `styles.css`, `i18n.js` | Do not share: the Gateway has its own components, theme, translations and layout. |

`MapView` already has offline tiles with `maxNativeZoom`, station markers and track lines. It lacks online layers,
the fallback and the enlargement warning.

## Recommended navigation

1. The Gateway web UI is the one operational dashboard; its Map page is the place for new map features.
2. Share `tiles.js` first. Import it from the repository (a Vite alias), do not copy it.
3. Keep the Station Map for what runs without a gateway (file replay, standalone SDR import, Studio, Home Station),
   and add no more dashboard features to it.
4. Do not embed one page in the other: the Gateway forbids framing and foreign frames, and the Station Map uses
   root-relative paths, so it cannot sit under a sub-path proxy unchanged.
5. Decide separately whether the two position stores should become one. That is a data change, not a UI change.

## Limitations

- Breadcrumbs from before the page was opened need "Keep history of real stations" (off by default).
- "Recorded" means source `file-replay` or replay mode. A file imported through Settings keeps its original source
  and is labelled by age.
- A provider that answers a refusal with a picture looks like a successful tile to the browser.
- Dark theme inverts street tiles by CSS filter; it is not a designed dark map.
- Not verified: real tile providers, Safari, Firefox, a real phone, the Raspberry Pi.

## Screenshots

Synthetic data, mocked or refused tile requests: [`ui-previews/station-map/fp2/`](ui-previews/station-map/fp2/).
The older pictures one folder up show the previous design.

## Checks

```bash
python -m pytest -q tests/station_map
```

```bash
NODE_PATH=$(npm root -g) node tools/station_map/layout_check.js
```

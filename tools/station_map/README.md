# Station Map tools (Phase 13A, Session 2)

| Tool | What it does | Needs |
|---|---|---|
| `perf_run.py` | starts a map with a simulated scenario and measures server CPU, memory, database size and ingest-to-live latency; `--minutes 30` is the endurance run | Python, the map's runtime packages |
| `ui_check.js` | starts the map per scenario, checks the page in headless Chromium (one marker per station, Hebrew RTL, no page errors, mobile overflow), measures render metrics and writes the screenshots to `docs/development/ui-previews/station-map/` | Node.js, Playwright with Chromium |
| `make_gallery.py` | builds `gallery.html` (self-contained) and `gallery.pdf` from the screenshots | Pillow, reportlab |
| `ws_producer.py` | streams simulated reports to a running map over the authenticated WebSocket ingest, as a radio-side producer would | the map's runtime packages |
| `make_demo_map.py` | renders the bundled demonstration MBTiles from Natural Earth (public domain) vector data | Pillow, NumPy, a Natural Earth download |

Commands used for the figures in `docs/station-map/PERFORMANCE.md`:

```bash
python tools/station_map/perf_run.py --scenario hundred --minutes 30 --sample-every 10 --out endurance.json
```

```bash
NODE_PATH=$(npm root -g) node tools/station_map/ui_check.js --metrics ui-metrics.json
```

```bash
python tools/station_map/make_gallery.py --metrics ui-metrics.json
```

None of these tools contacts a service on the internet, transmits on a radio, or uses real operator data.

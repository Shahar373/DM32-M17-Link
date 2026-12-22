# Offline maps

Phase 13A · Session 2 · code: `station_map/m17link_station_map/mbtiles.py` · tests: `tests/station_map/test_mbtiles.py`

The Station Map works with **no internet connection**. Base maps are raster **MBTiles** files on the local
disk. The application never downloads tiles, and it does not contain or suggest any way to scrape a public tile
server.

## 1. What ships with the application

`station_map/m17link_station_map/data/demo-natural-earth.mbtiles` (2.4 MB, 554 PNG tiles):

* the whole world at zoom 0–4, and the region 29.2–33.6 °N, 33.6–36.4 °E at zoom 5–10;
* drawn by `tools/station_map/make_demo_map.py` from **Natural Earth** 1:10m vector data (coastlines, land,
  lakes, rivers, country borders, major roads, populated places). Natural Earth is in the **public domain**
  (<https://www.naturalearthdata.com/about/terms-of-use/>); the map credits it as
  "Made with Natural Earth (public domain)";
* a **demonstration map, not for navigation**: 1:10m data has no streets or terrain. Borders are Natural
  Earth's de-facto lines and do not express any position on disputed territory.

The map shows this file only when no other map is available, or when the operator selects it.

## 2. Loading your own MBTiles

You need a raster MBTiles file (PNG, JPEG or WebP tiles) that you are **licensed to use offline**. Typical
legal sources: tiles you render yourself from OpenStreetMap data with your own tools (respecting the ODbL and
the attribution "© OpenStreetMap contributors"), national mapping agencies' open-data products, or a commercial
licence that allows offline use. Bulk-downloading tiles from tile.openstreetmap.org or any other public tile
server is against their usage policies and is **not** a legal source.

Three ways to add a file:

1. **In the page:** Settings → Maps → *Import .mbtiles…*. The file is uploaded to the local server, checked and
   copied into the map folder.
2. **Copy it** into the map folder and press *Rescan* (Settings → Maps), or restart. Open the folder with
   `OPEN_MAP_DATA.bat` → `maps\`. Default map folder: `%LOCALAPPDATA%\M17Link\StationMap\maps` on Windows,
   `~/.local/share/m17link-station-map/maps` on Linux.
3. **Command line:**

```bash
python -m m17link_station_map maps import path/to/region.mbtiles
```

```bash
python -m m17link_station_map maps list
```

Several map folders can be configured in `config.json` → `map_dirs` (for example a USB disk). Each `.mbtiles`
file in them becomes one selectable map; the drop-down in the top bar switches between them. The page remembers
the choice. A file that is broken, empty, vector (`pbf`) or not MBTiles is listed as unavailable with the
reason, and never stops the program.

### Packing a folder of tiles (XYZ or TMS)

If you have a legally obtained folder of tiles laid out as `z/x/y.png`, pack it into one MBTiles file:

```bash
python -m m17link_station_map maps convert path/to/tiles --out region.mbtiles --scheme xyz --name "My region" --attribution "© licence holder"
```

`--scheme xyz` means row 0 is the northernmost row (the usual "slippy map" folder layout); `--scheme tms` means
row 0 is the southernmost. MBTiles always stores TMS rows (`tile_row = 2^z − 1 − y`); the converter flips the
rows as needed, computes `minzoom`, `maxzoom` and `bounds`, and refuses mixed or non-image tiles. Nothing is
downloaded.

## 3. How tiles are served

| Topic | Behaviour |
|---|---|
| URL | `GET /tiles/<map id>/<z>/<x>/<y>.<ext>`, XYZ numbering as Leaflet uses |
| TMS / XYZ | rows are flipped for files with `scheme` absent or `tms` (the MBTiles standard). Files whose metadata says `scheme=xyz` (some tools write that) are read without the flip |
| Missing tile | `404`, the page draws a transparent tile and, where a lower zoom exists, the **fallback layer** shows through |
| Fallback layer | under the detail layer the page always draws the deepest zoom that covers the whole map (`full_zoom`, e.g. z4 for the demo map), scaled up, so leaving the detailed area shows a coarse map instead of a blank |
| Zoom beyond the file | the deepest available zoom is scaled up ("overzoom"), so the map never goes blank when zooming in |
| Cache | an in-memory LRU of tiles bounded by bytes (`tile_cache_mb`, default 32 MB), plus normal browser caching (`Cache-Control: max-age=86400`) |
| Coverage | `bounds`, `minzoom`, `maxzoom`, tile count and the zoom of full coverage come from the file and are shown in Settings → Maps; *Show coverage* zooms to the file's bounds |
| Attribution | the file's `attribution` metadata is shown in the map corner. A file without attribution shows its name; adding the attribution the licence requires is the operator's responsibility |
| Concurrency | each file has one read-only SQLite connection with a lock; the cache is shared |

## 4. Online tile sources (off by default)

No online tile source is active by default. OpenStreetMap streets can be enabled on the page
([FP2 notes](../development/STATION_MAP_FP2.md)). An operator who has a tile service that allows their
use (for example a self-hosted tile server on the local network, or a commercial key) can add it in
`config.json`:

```json
"online_tile_sources": [
  {"id": "lan-tiles", "name": "LAN tile server", "url": "https://tiles.example.lan/{z}/{x}/{y}.png",
   "attribution": "© the licence holder", "maxzoom": 18}
]
```

Only `https://` URLs are accepted. The page's Content-Security-Policy is extended with exactly those hosts. The
operator is responsible for the provider's licence and usage policy.

## 5. Known limits

* Raster only. Vector MBTiles (`pbf`) are listed as unavailable: rendering them would need a style and a vector
  renderer (MapLibre GL) and is a possible later phase.
* No elevation data: altitude is shown only when a station reports it. The map draws no terrain, and makes no
  radio coverage or line-of-sight claims.
* Very large files (many GB) work, since tiles are read on demand, but the import in the page copies the file
  through the browser; for such files copy the file into the map folder instead.

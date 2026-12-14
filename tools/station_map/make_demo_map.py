#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Render the bundled demonstration map from Natural Earth (public domain) into an MBTiles file.

Natural Earth: "All versions of Natural Earth raster + vector map data ... are in the public domain."
(https://www.naturalearthdata.com/about/terms-of-use/). No tile server is contacted; the input is the GeoJSON
release of Natural Earth (https://github.com/nvkelso/natural-earth-vector, ``geojson/``).

Coverage: the whole world at zoom 0-5 and a demonstration region (default: lat 29.2..33.6, lon 33.6..36.4) at
zoom 6-10. Natural Earth is a 1:10 million data set: coastlines, borders, major roads and towns only. It is a
demonstration base map, not a navigation map.

Usage (needs Pillow and NumPy, tools only, not the application):
    python tools/station_map/make_demo_map.py --ne-dir <dir with ne_*.geojson> \
        --out station_map/m17link_station_map/data/demo-natural-earth.mbtiles
"""
from __future__ import annotations

import argparse
import io
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "station_map"))
from m17link_station_map.mbtiles import write_mbtiles  # noqa: E402

SS = 2  # supersampling
T = 256
STYLE = {
    "ocean": (166, 196, 214), "land": (240, 237, 229), "lake": (166, 196, 214), "river": (132, 172, 204),
    "border": (150, 120, 150), "road_major": (214, 160, 96), "road": (196, 180, 150), "label": (40, 44, 52),
    "halo": (250, 250, 246), "place": (60, 60, 70),
}
FONT_PATHS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/segoeui.ttf"]


def font(size: int):
    for p in FONT_PATHS:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def merc_y(lat):
    lat = np.clip(lat, -85.05112878, 85.05112878)
    r = np.radians(lat)
    return (1 - np.log(np.tan(r) + 1 / np.cos(r)) / math.pi) / 2


def load_parts(path: Path, kind: str, filt=None):
    """Return a list of (bbox, coords Nx2 array, props). Polygons: each ring separately (outer first)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for f in data["features"]:
        props = f.get("properties") or {}
        if filt and not filt(props):
            continue
        g = f.get("geometry")
        if not g:
            continue
        t, c = g["type"], g["coordinates"]
        if t == "Polygon":
            polys = [c]
        elif t == "MultiPolygon":
            polys = c
        elif t == "LineString":
            polys = [[c]]
        elif t == "MultiLineString":
            polys = [[ln] for ln in c]
        elif t == "Point":
            out.append(((c[0], c[1], c[0], c[1]), np.array([c], dtype=float), props, 0))
            continue
        else:
            continue
        for poly in polys:
            for ri, ring in enumerate(poly):
                a = np.array(ring, dtype=float)
                if len(a) < 2:
                    continue
                bb = (a[:, 0].min(), a[:, 1].min(), a[:, 0].max(), a[:, 1].max())
                out.append((bb, a, props, ri))
    return out


def tile_bbox(z, x, y):
    n = 1 << z

    def lat(yy):
        return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * yy / n))))

    return (x / n * 360 - 180, lat(y + 1), (x + 1) / n * 360 - 180, lat(y))


def project(a, z, x, y):
    n = (1 << z) * T * SS
    px = (a[:, 0] + 180) / 360 * n - x * T * SS
    py = merc_y(a[:, 1]) * n - y * T * SS
    return list(zip(px.tolist(), py.tolist()))


def hits(bb, tb, pad):
    return not (bb[2] < tb[0] - pad or bb[0] > tb[2] + pad or bb[3] < tb[1] - pad or bb[1] > tb[3] + pad)


def render_tile(z, x, y, L):
    tb = tile_bbox(z, x, y)
    pad = (tb[2] - tb[0]) * 0.05
    img = Image.new("RGB", (T * SS, T * SS), STYLE["ocean"])
    d = ImageDraw.Draw(img)
    for bb, a, _, ri in L["land"]:
        if hits(bb, tb, pad):
            d.polygon(project(a, z, x, y), fill=STYLE["ocean"] if ri > 0 else STYLE["land"])
    if z >= 2:
        for bb, a, _, ri in L["lakes"]:
            if hits(bb, tb, pad):
                d.polygon(project(a, z, x, y), fill=STYLE["land"] if ri > 0 else STYLE["lake"])
    if z >= 4:
        w = SS * (1 if z < 7 else 2)
        for bb, a, _, _ in L["rivers"]:
            if hits(bb, tb, pad):
                d.line(project(a, z, x, y), fill=STYLE["river"], width=w)
    if z >= 6:
        for bb, a, p, _ in L["roads"]:
            if hits(bb, tb, pad):
                major = p.get("type") in ("Major Highway", "Beltway", "Bypass")
                if not major and z < 7:
                    continue
                d.line(project(a, z, x, y), fill=STYLE["road_major" if major else "road"],
                       width=SS * (3 if major and z >= 8 else 2 if major else 1))
    if z >= 1:
        for bb, a, _, _ in L["borders"]:
            if hits(bb, tb, pad):
                d.line(project(a, z, x, y), fill=STYLE["border"], width=SS * (1 if z < 5 else 2))
    # places: dot + label; label drawn even if the anchor is in a neighbour tile, so labels continue across seams
    if z >= 3:
        fnt = font(SS * (10 if z < 7 else 12))
        lpad = (tb[2] - tb[0]) * 0.6
        for bb, a, p, _ in L["places"]:
            if p.get("min_zoom", 10) > z + 0.5 and not (z >= 8 and p.get("scalerank", 10) <= 10):
                continue
            if not hits(bb, tb, lpad):
                continue
            (px, py), = project(a, z, x, y)
            r = SS * 3
            d.ellipse([px - r, py - r, px + r, py + r], fill=STYLE["place"], outline=STYLE["halo"], width=SS)
            d.text((px + r + SS * 2, py), p.get("name", ""), font=fnt, fill=STYLE["label"], anchor="lm",
                   stroke_width=SS * 2, stroke_fill=STYLE["halo"])
    out = img.resize((T, T), Image.LANCZOS).quantize(colors=48, method=Image.Quantize.MEDIANCUT)
    buf = io.BytesIO()
    out.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def tiles_for(z, bounds):
    w, s, e, n = bounds
    N = 1 << z
    x0 = int((w + 180) / 360 * N)
    x1 = int((e + 180) / 360 * N)

    def ty(lat):
        return int(float(merc_y(np.array([lat]))[0]) * N)

    return [(x, y) for x in range(max(0, x0), min(N - 1, x1) + 1) for y in range(max(0, ty(n)), min(N - 1, ty(s)) + 1)]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ne-dir", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--world-max", type=int, default=5)
    ap.add_argument("--region", default="33.6,29.2,36.4,33.6", help="west,south,east,north")
    ap.add_argument("--region-max", type=int, default=10)
    a = ap.parse_args(argv)
    region = tuple(float(v) for v in a.region.split(","))
    t0 = time.time()
    L = {
        "land_low": load_parts(a.ne_dir / "ne_50m_land.geojson", "poly"),
        "land_hi": load_parts(a.ne_dir / "ne_10m_land.geojson", "poly"),
        "lakes": load_parts(a.ne_dir / "ne_10m_lakes.geojson", "poly", lambda p: p.get("scalerank", 10) <= 6),
        "rivers": load_parts(a.ne_dir / "ne_10m_rivers_lake_centerlines.geojson", "line",
                             lambda p: p.get("scalerank", 10) <= 8),
        "roads": load_parts(a.ne_dir / "ne_10m_roads.geojson", "line",
                            lambda p: p.get("continent") in ("Asia", "Africa")
                            and p.get("type") not in ("Ferry Route", "Ferry, seasonal")),
        "borders": load_parts(a.ne_dir / "ne_10m_admin_0_boundary_lines_land.geojson", "line"),
        "places": load_parts(a.ne_dir / "ne_10m_populated_places_simple.geojson", "point"),
    }
    print(f"loaded in {time.time() - t0:.1f}s", flush=True)
    jobs = []
    for z in range(a.world_max + 1):
        jobs += [(z, x, y) for x in range(1 << z) for y in range(1 << z)]
    for z in range(a.world_max + 1, a.region_max + 1):
        jobs += [(z, x, y) for x, y in tiles_for(z, region)]

    def gen():
        for i, (z, x, y) in enumerate(jobs):
            L["land"] = L["land_low"] if z <= 4 else L["land_hi"]
            yield z, x, y, render_tile(z, x, y, L)
            if i % 200 == 0:
                print(f"{i}/{len(jobs)} z{z}", flush=True)

    meta = {
        "name": "Demonstration map (Natural Earth)",
        "format": "png", "type": "baselayer", "version": "1", "minzoom": 0, "maxzoom": a.region_max,
        "bounds": "-180,-85.0511,180,85.0511",
        "center": f"{(region[0] + region[2]) / 2:.4f},{(region[1] + region[3]) / 2:.4f},7",
        "attribution": "Made with Natural Earth (public domain)",
        "description": (f"World z0-{a.world_max}; region {a.region} z{a.world_max + 1}-{a.region_max}. 1:10m data: "
                        "coastlines, borders, major roads and towns only. Demonstration map, not for navigation."),
    }
    n = write_mbtiles(a.out, meta, gen())
    print(f"{n} tiles -> {a.out} ({a.out.stat().st_size / 1e6:.2f} MB) in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()

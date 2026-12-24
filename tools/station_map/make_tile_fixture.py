#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""A SYNTHETIC raster MBTiles package for testing the offline map path: a grid with its own tile address written on
every tile. It shows no geography. Needs Pillow. Nothing is downloaded.

    python tools/station_map/make_tile_fixture.py <data>/maps/synthetic-fixture.mbtiles [--holes]
"""
from __future__ import annotations

import argparse
import io
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "station_map"))

from m17link_station_map.mbtiles import write_mbtiles                  # noqa: E402

BOUNDS = (34.80, 31.70, 35.45, 32.15)          # around the artificial demo origin
MAXZOOM = 12


def tiles(holes: bool):
    from PIL import Image, ImageDraw
    w, s, e, n = BOUNDS
    for z in range(MAXZOOM + 1):
        size = 1 << z

        def tx(lon):
            return int((lon + 180) / 360 * size)

        def ty(lat):
            return int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * size)

        for x in range(tx(w), tx(e) + 1):
            for y in range(ty(n), ty(s) + 1):
                if holes and z >= 10 and (x + y) % 5 == 0:
                    continue
                im = Image.new("RGB", (256, 256), (222, 226, 214) if (x + y) % 2 else (206, 213, 222))
                d = ImageDraw.Draw(im)
                for k in range(0, 257, 64):
                    d.line([(k, 0), (k, 255)], fill=(170, 176, 182))
                    d.line([(0, k), (255, k)], fill=(170, 176, 182))
                d.rectangle([0, 0, 255, 255], outline=(100, 110, 125), width=2)
                d.text((12, 12), f"SYNTHETIC TEST TILE - NOT A MAP\n{z}/{x}/{y}", fill=(40, 45, 60))
                buf = io.BytesIO()
                im.save(buf, "PNG", optimize=True)
                yield z, x, y, buf.getvalue()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path)
    ap.add_argument("--holes", action="store_true", help="leave some detailed tiles out, to test missing tiles")
    a = ap.parse_args(argv)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    n = write_mbtiles(a.out, {
        "name": "SYNTHETIC test grid (not a map)", "format": "png", "minzoom": 0, "maxzoom": MAXZOOM,
        "bounds": ",".join(str(v) for v in BOUNDS), "attribution": "SYNTHETIC test fixture, no geography",
        "license": "CC0 (generated test data)", "type": "baselayer", "version": "1"}, tiles(a.holes))
    print(f"{a.out}: {n} synthetic tiles, {a.out.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())

# SPDX-License-Identifier: MIT
"""A deterministic synthetic raster map, pure Python (no imaging library).

Each tile is a 256x256 PNG with a flat background tinted by zoom level, a grid of 32-pixel cells and a border, so
tile seams, the XYZ/TMS orientation and zoom changes are visible. It shows no real geography and needs no licence.
Used by the tests, by ``tools/station_map/make_synthetic_map.py`` and as the last-resort fallback map.
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

from .mbtiles import write_mbtiles


def png_rgb(width: int, height: int, rows: list[bytes]) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + r for r in rows)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def synthetic_tile(z: int, x: int, y: int) -> bytes:
    # Background varies with (x + y) parity and zoom; the northern-most row (y == 0) gets a darker top band so a
    # flipped TMS/XYZ conversion is obvious in a screenshot.
    base = (36 + 6 * (z % 4), 44 + 4 * ((x + y) % 2), 52 + 3 * (z % 5))
    grid = (70, 84, 98)
    border = (110, 130, 150)
    band = (24, 30, 38)
    rows = []
    for py in range(256):
        row = bytearray()
        for px in range(256):
            if px == 0 or py == 0:
                c = border
            elif y == 0 and py < 12:
                c = band
            elif px % 32 == 0 or py % 32 == 0:
                c = grid
            else:
                c = base
            row += bytes(c)
        rows.append(bytes(row))
    return png_rgb(256, 256, rows)


def build(path: Path, maxzoom: int = 4, bounds: tuple[float, float, float, float] | None = None) -> int:
    meta = {"name": "Synthetic grid (no geography)", "format": "png", "type": "baselayer", "version": "1",
            "minzoom": 0, "maxzoom": maxzoom, "bounds": "-180,-85.0511,180,85.0511",
            "attribution": "Synthetic test grid, M17Link", "description": "Deterministic synthetic tiles"}
    cache: dict[tuple, bytes] = {}

    def tiles():
        for z in range(maxzoom + 1):
            n = 1 << z
            for x in range(n):
                for y in range(n):
                    key = (z % 4, (x + y) % 2, z % 5, y == 0)
                    if key not in cache:
                        cache[key] = synthetic_tile(z, x, y)
                    yield z, x, y, cache[key]

    return write_mbtiles(path, meta, tiles())

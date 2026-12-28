# SPDX-License-Identifier: MIT
"""Offline raster maps in MBTiles files (https://github.com/mapbox/mbtiles-spec, 1.3).

* Files are opened read-only. A file that is not SQLite, has no ``tiles`` table or view, or holds vector tiles is
  listed as unavailable with the reason; it never stops the application.
* MBTiles rows are TMS (``tile_row`` counts from the south). The web map asks for XYZ (``y`` counts from the north),
  so ``tile_row = 2**z - 1 - y``. A file whose metadata says ``scheme = xyz`` (a common non-standard variant) is read
  without the flip.
* A small in-memory LRU cache (bounded in bytes) sits in front of every source.
* No tile server is contacted: online sources exist only if the operator configures one.
"""
from __future__ import annotations

import math
import os
import re
import shutil
import sqlite3
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

RASTER_FORMATS = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}
MAX_ZOOM = 24
MAX_TILE_BYTES = 4 * 1024 * 1024        # a 256 px tile is tens of kilobytes
MAX_VERIFY_BYTES = 4 * 1024 ** 3        # a full check reads the whole file
TOO_MUCH = "its tables or views ask for far more work than a map of this size needs"
_VALID_ZOOM = f"typeof(zoom_level) = 'integer' AND zoom_level BETWEEN 0 AND {MAX_ZOOM}"


class MBTilesError(Exception):
    pass


class _Work:
    """What one question to a map file may cost, in steps of the database engine and not in time: a slow disk is no reason to refuse a large map.
    A row of a real package takes tens of bytes and a few dozen steps; a view that multiplies its tables needs far more than its file is long (S8-76)."""
    BASE, PER_BYTE, EVERY = 10_000_000, 20, 100_000

    def __init__(self, conn: sqlite3.Connection, size: int):
        self.limit = self.BASE + self.PER_BYTE * size
        self.renew()
        conn.set_progress_handler(self._more, self.EVERY)

    def renew(self) -> None:
        self.used, self.over = 0, False

    def _more(self) -> bool:
        self.used += self.EVERY
        self.over = self.used > self.limit
        return self.over


def xyz_to_tms(z: int, y: int) -> int:
    return (1 << z) - 1 - y


def tile_in_range(z: int, x: int, y: int) -> bool:
    if not 0 <= z <= MAX_ZOOM:
        return False
    n = 1 << z
    return 0 <= x < n and 0 <= y < n


def sniff_format(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data.startswith(b"\x1f\x8b"):
        return "pbf"
    return None


@dataclass
class MBTilesSource:
    id: str
    path: Path
    name: str = ""
    format: str = "png"
    minzoom: int = 0
    maxzoom: int = 0
    bounds: list[float] | None = None  # west, south, east, north
    center: list[float] | None = None
    attribution: str = ""
    license: str = ""                # MBTiles metadata "license"/"licence", when the package states one
    description: str = ""
    scheme: str = "tms"
    tile_count: int = 0
    full_zoom: int | None = None  # highest zoom at which the file covers the whole world (fallback layer)
    available: bool = True
    reason: str = ""
    bundled: bool = False
    problems: list = field(default_factory=list)    # wrong but survivable: what was ignored, for a check to report
    _conn: sqlite3.Connection | None = field(default=None, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _work: _Work | None = field(default=None, repr=False)

    def info(self) -> dict:
        return {"id": self.id, "name": self.name or self.id, "format": self.format, "minzoom": self.minzoom,
                "maxzoom": self.maxzoom, "bounds": self.bounds, "center": self.center,
                "attribution": self.attribution, "license": self.license, "description": self.description, "scheme": self.scheme,
                "tile_count": self.tile_count, "full_zoom": self.full_zoom, "available": self.available, "reason": self.reason,
                "bundled": self.bundled, "file": self.path.name, "size_bytes": _size(self.path)}

    def tile(self, z: int, x: int, y: int) -> bytes | None:
        if not self.available or self._conn is None or not tile_in_range(z, x, y):
            return None
        row = y if self.scheme == "xyz" else xyz_to_tms(z, y)
        with self._lock:
            self._work.renew()
            try:
                r = self._conn.execute(
                    "SELECT tile_data FROM tiles WHERE zoom_level=? AND tile_column=? AND tile_row=?",
                    (z, x, row)).fetchone()
            except sqlite3.OperationalError:
                if not self._work.over:
                    raise
                r = None
        data = r[0] if r else None                       # text or a number in tile_data is not a tile
        return data if isinstance(data, bytes) and len(data) <= MAX_TILE_BYTES else None

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None


def _size(p: Path) -> int | None:
    try:
        return p.stat().st_size
    except OSError:
        return None


def _parse_floats(text: str | None, n: int) -> list[float] | None:
    if not text:
        return None
    try:
        vals = [float(v) for v in text.split(",")]
    except ValueError:
        return None
    return vals if len(vals) == n and all(math.isfinite(v) for v in vals) else None


def _bounds(text: str | None) -> list[float] | None:
    v = _parse_floats(text, 4)
    ok = v is not None and -180 <= v[0] < v[2] <= 180 and -90 <= v[1] < v[3] <= 90
    return v if ok else None


def _zoom(text: str | None) -> int | None:
    try:
        z = int(text or "")
    except ValueError:
        return None
    return z if 0 <= z <= MAX_ZOOM else None


def open_source(path: Path, source_id: str | None = None, bundled: bool = False) -> MBTilesSource:
    """Open one file. Never raises for a bad file: the source comes back ``available = False`` with a reason."""
    path = Path(path)
    sid = source_id or safe_id(path.stem)
    src = MBTilesSource(id=sid, path=path, bundled=bundled)
    work = None
    try:
        conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, check_same_thread=False)
        conn.execute("PRAGMA query_only=ON")
        work = _Work(conn, _size(path) or 0)
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')")}
        if "tiles" not in names:
            raise MBTilesError("no tiles table")
        for name in sorted({"tiles", "metadata"} & names):
            _refuse_recursion(conn, name)
        meta = {}
        if "metadata" in names:
            meta = {str(k): (str(v) if v is not None else "") for k, v in
                    conn.execute("SELECT name, value FROM metadata")}
        total = conn.execute("SELECT COUNT(*) FROM tiles").fetchone()[0]
        zr = conn.execute(f"SELECT MIN(zoom_level), MAX(zoom_level), COUNT(*) FROM tiles WHERE {_VALID_ZOOM}").fetchone()
        if not zr or zr[2] == 0:
            raise MBTilesError("the file holds no tiles" if not total else "no tile has a usable zoom level")
        src.tile_count = int(zr[2])
        if total > zr[2]:
            src.problems.append(f"{total - zr[2]} tiles have an impossible zoom level")
        per_zoom = dict(conn.execute("SELECT zoom_level, COUNT(*) FROM tiles WHERE zoom_level <= 8 GROUP BY zoom_level"))
        full = [z for z, n in per_zoom.items() if n == 4 ** z]
        z = 0
        while z in full:
            z += 1
        src.full_zoom = z - 1 if z > 0 else None
        src.minzoom, src.maxzoom = int(zr[0]), int(zr[1])
        low, high = _zoom(meta.get("minzoom")), _zoom(meta.get("maxzoom"))
        for name, value in (("minzoom", low), ("maxzoom", high)):
            if meta.get(name) and value is None:
                src.problems.append(f"metadata {name} is not a zoom level; taken from the tiles")
        low = src.minzoom if low is None else low
        high = src.maxzoom if high is None else high
        if low <= high:
            src.minzoom, src.maxzoom = low, high
        else:
            src.problems.append("metadata minzoom is above maxzoom; taken from the tiles")
        fmt = (meta.get("format") or "").lower()
        if not fmt:
            first = conn.execute("SELECT tile_data FROM tiles LIMIT 1").fetchone()
            sniffed = sniff_format(first[0]) if first and isinstance(first[0], bytes) else None
            fmt = sniffed or "png"
        if fmt in ("pbf", "mvt"):
            raise MBTilesError("vector tiles (pbf) are not supported; use a raster MBTiles file")
        if fmt not in RASTER_FORMATS:
            raise MBTilesError(f"unsupported tile format {fmt!r}")
        src.format = "jpg" if fmt == "jpeg" else fmt
        src.name = meta.get("name", "")[:128]
        src.attribution = meta.get("attribution", "")[:512]
        src.license = (meta.get("license") or meta.get("licence") or "")[:512]
        src.description = meta.get("description", "")[:512]
        src.scheme = "xyz" if meta.get("scheme", "").lower() == "xyz" else "tms"
        src.bounds = _bounds(meta.get("bounds"))
        src.center = _parse_floats(meta.get("center"), 3)
        if meta.get("bounds") and src.bounds is None:
            src.problems.append("metadata bounds are not a west,south,east,north box; ignored")
        if meta.get("center") and src.center is None:
            src.problems.append("metadata center is not three finite numbers; ignored")
        if src.bounds is None:
            src.bounds = _bounds_from_tiles(conn, src.minzoom, src.scheme)
        src._conn, src._work = conn, work
    except (sqlite3.Error, MBTilesError, ValueError, TypeError, OverflowError, OSError) as e:
        src.available = False
        src.reason = str(e) if isinstance(e, MBTilesError) else TOO_MUCH if work and work.over else f"cannot read: {e.__class__.__name__}: {e}"
        try:
            conn.close()  # type: ignore[possibly-undefined]
        except Exception:
            pass
    return src


def _refuse_recursion(conn: sqlite3.Connection, name: str) -> None:
    """A map package never needs a recursive view, and one without an end would hold the start of the program (S8-71)."""
    if any("RECURSIVE" in str(r[3]).upper() for r in conn.execute(f"EXPLAIN QUERY PLAN SELECT * FROM {name}")):
        raise MBTilesError(f"{name} is a recursive view, which is not supported")


def _bounds_from_tiles(conn: sqlite3.Connection, z: int, scheme: str) -> list[float] | None:
    import math
    r = conn.execute("SELECT MIN(tile_column), MAX(tile_column), MIN(tile_row), MAX(tile_row) FROM tiles "
                     "WHERE zoom_level=?", (z,)).fetchone()
    if not r or not all(isinstance(v, int) for v in r):
        return None
    n = 1 << z

    def lat(yxyz: float) -> float:
        return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * yxyz / n))))

    if scheme == "tms":
        ymin, ymax = n - 1 - r[3], n - 1 - r[2]
    else:
        ymin, ymax = r[2], r[3]
    return [r[0] / n * 360 - 180, lat(ymax + 1), (r[1] + 1) / n * 360 - 180, lat(ymin)]


_SAFE = re.compile(r"[^a-z0-9_-]+")


def safe_id(stem: str) -> str:
    s = _SAFE.sub("-", stem.lower()).strip("-")[:48]
    return s or "map"


class TileCache:
    def __init__(self, max_bytes: int):
        self.max_bytes = max_bytes
        self._d: OrderedDict[tuple, bytes | None] = OrderedDict()
        self.bytes = 0
        self.hits = 0
        self.misses = 0
        self._lock = threading.Lock()

    def get(self, key: tuple) -> tuple[bool, bytes | None]:
        with self._lock:
            if key in self._d:
                self._d.move_to_end(key)
                self.hits += 1
                return True, self._d[key]
            self.misses += 1
            return False, None

    def put(self, key: tuple, data: bytes | None) -> None:
        size = len(data) if data else 16
        if size > self.max_bytes:
            return
        with self._lock:
            if key in self._d:
                return
            self._d[key] = data
            self.bytes += size
            while self.bytes > self.max_bytes and self._d:
                _, old = self._d.popitem(last=False)
                self.bytes -= len(old) if old else 16

    def clear(self) -> None:
        with self._lock:
            self._d.clear()
            self.bytes = 0

    def stats(self) -> dict:
        return {"entries": len(self._d), "bytes": self.bytes, "max_bytes": self.max_bytes, "hits": self.hits,
                "misses": self.misses}


class MapRegistry:
    def __init__(self, dirs: Iterable[Path], cache_mb: int = 32, bundled_dir: Path | None = None):
        self.dirs = [Path(d) for d in dirs]
        self.bundled_dir = bundled_dir
        self.cache = TileCache(cache_mb * 1024 * 1024)
        self.sources: dict[str, MBTilesSource] = {}
        self._lock = threading.Lock()
        self.rescan()

    def rescan(self) -> list[dict]:
        with self._lock:
            for s in self.sources.values():
                s.close()
            self.sources = {}
            self.cache.clear()
            for d in self.dirs:
                if not d.is_dir():
                    continue
                for p in sorted(d.glob("*.mbtiles")):
                    sid = safe_id(p.stem)
                    base, i = sid, 2
                    while sid in self.sources:
                        sid = f"{base}-{i}"
                        i += 1
                    bundled = self.bundled_dir is not None and d.resolve() == self.bundled_dir.resolve()
                    self.sources[sid] = open_source(p, sid, bundled=bundled)
        return self.list()

    def list(self) -> list[dict]:
        return [s.info() for s in self.sources.values()]

    def default_id(self) -> str | None:
        avail = [s for s in self.sources.values() if s.available]
        own = [s for s in avail if not s.bundled]
        pick = own or avail
        return pick[0].id if pick else None

    def tile(self, source_id: str, z: int, x: int, y: int) -> tuple[bytes | None, str | None]:
        src = self.sources.get(source_id)
        if src is None or not src.available:
            return None, None
        key = (source_id, z, x, y)
        hit, data = self.cache.get(key)
        if not hit:
            data = src.tile(z, x, y)
            self.cache.put(key, data)
        return data, RASTER_FORMATS.get(src.format, "application/octet-stream")


MAX_EXPECTED = 2_000_000       # tiles: beyond this a coverage count is not worth a Pi's time


_verify_lock = threading.Lock()
_verified: dict = {}
_PASSING = tuple(f"cannot {w}: {e}" for w in ("read", "check") for e in ("OperationalError", "PermissionError", "OSError", "MemoryError"))


def verify(path: Path) -> dict:
    """A full check of one package, for an operator or a status page: it reads the whole file, so it is not done on
    every start, and its answer is kept until the file changes (size or time). Callers at the same moment share one
    scan. ``expected``/``missing`` count the tiles inside the declared bounds and zooms that are absent. Never raises."""
    path = Path(path)
    with _verify_lock:
        try:
            st = path.stat()
            key = (str(path.resolve()), st.st_size, st.st_mtime_ns)
        except OSError:
            key = None
        out = _verified.get(key) if key else None
        if out is None:
            try:
                out = _scan(path)
            except Exception as e:  # noqa: BLE001 - a package must not take the program with it
                out = {"file": path.name, "size_bytes": _size(path), "available": False, "tiles": 0, "full_zoom": None,
                       "expected": None, "missing": None, "bad_tiles": 0,
                       "problems": [f"cannot check: {e.__class__.__name__}"]}
            # not kept: a file that could not be read this time (rights, a lock, too many open files) may be readable the next (S8-71)
            if key and not any(p.startswith(_PASSING) for p in out["problems"]):
                if len(_verified) >= 64:
                    _verified.clear()
                _verified[key] = out
        return {**out, "problems": list(out["problems"])}


def _scan(path: Path) -> dict:
    src = open_source(path)
    out = {"file": path.name, "size_bytes": _size(path), "available": src.available, "problems": [],
           "tiles": src.tile_count, "full_zoom": src.full_zoom, "expected": None, "missing": None, "bad_tiles": 0}
    if not src.available:
        out["problems"].append(src.reason)
        return out
    out["problems"] += src.problems
    conn = src._conn
    try:
        if (_size(path) or 0) > MAX_VERIFY_BYTES:
            out["problems"].append("too large to check in full")
            return out
        src._work.renew()
        check = conn.execute("PRAGMA quick_check").fetchone()[0]
        if check != "ok":
            out["problems"].append(f"database damaged: {str(check)[:200]}")
        bad = 0
        src._work.renew()
        for (head,) in conn.execute("SELECT substr(tile_data, 1, 16) FROM tiles"):
            fmt = sniff_format(head) if isinstance(head, bytes) else None
            bad += fmt != src.format
        src._work.renew()
        big = conn.execute("SELECT COUNT(*) FROM tiles WHERE length(tile_data) > ?", (MAX_TILE_BYTES,)).fetchone()[0]
        if big:
            out["problems"].append(f"{big} tiles are larger than {MAX_TILE_BYTES} bytes and are not served")
        out["bad_tiles"] = bad
        if bad:
            out["problems"].append(f"{bad} tiles are empty or not {src.format}")
        if src.bounds:
            out["expected"], out["missing"] = _coverage(conn, src)
    except sqlite3.Error as e:
        out["problems"].append(TOO_MUCH if src._work.over else f"cannot read: {e.__class__.__name__}: {e}"[:200])
    finally:
        src.close()
    if not src.attribution:
        out["problems"].append("no attribution stated")
    if not src.license:
        out["problems"].append("no licence stated")
    return out


def _coverage(conn: sqlite3.Connection, src: MBTilesSource) -> tuple[int | None, int | None]:
    import math
    w, s, e, n = src.bounds
    expected = present = 0
    for z in range(max(0, src.minzoom), min(MAX_ZOOM, src.maxzoom) + 1):
        size = 1 << z

        def tx(lon: float) -> int:
            return min(size - 1, max(0, int((lon + 180) / 360 * size)))

        def ty(lat: float) -> int:
            r = math.radians(min(85.0511, max(-85.0511, lat)))
            return min(size - 1, max(0, int((1 - math.asinh(math.tan(r)) / math.pi) / 2 * size)))

        x0, x1 = tx(w), tx(e - 1e-9)
        y0, y1 = ty(n - 1e-9), ty(s + 1e-9)
        expected += max(0, x1 - x0 + 1) * max(0, y1 - y0 + 1)
        if expected > MAX_EXPECTED:
            return None, None
        r0, r1 = (y0, y1) if src.scheme == "xyz" else (size - 1 - y1, size - 1 - y0)
        src._work.renew()
        present += conn.execute("SELECT COUNT(*) FROM tiles WHERE zoom_level=? AND tile_column BETWEEN ? AND ?"
                                " AND tile_row BETWEEN ? AND ?", (z, x0, x1, r0, r1)).fetchone()[0]
    return expected, max(0, expected - present)


def import_file(src_path: Path, map_dir: Path, name: str | None = None) -> MBTilesSource:
    """Validate an MBTiles file and copy it into ``map_dir``. The original is not modified."""
    src_path = Path(src_path)
    if not src_path.is_file():
        raise MBTilesError(f"{src_path} is not a file")
    if src_path.suffix.lower() != ".mbtiles" and name is None:
        raise MBTilesError("the file name must end in .mbtiles")
    with open(src_path, "rb") as f:
        if f.read(16) != b"SQLite format 3\x00":
            raise MBTilesError("not an SQLite / MBTiles file")
    probe = open_source(src_path)
    probe.close()
    if not probe.available:
        raise MBTilesError(probe.reason)
    map_dir.mkdir(parents=True, exist_ok=True)
    dst = map_dir / (safe_id(name or src_path.stem) + ".mbtiles")
    if dst.exists():
        raise MBTilesError(f"{dst.name} already exists in the map folder")
    tmp = dst.with_suffix(".mbtiles.part")
    shutil.copyfile(src_path, tmp)
    os.replace(tmp, dst)
    return open_source(dst)


def write_mbtiles(path: Path, metadata: dict, tiles: Iterable[tuple[int, int, int, bytes]],
                  scheme_xyz_input: bool = True) -> int:
    """Create an MBTiles file. ``tiles`` yields (z, x, y, data); y is XYZ unless ``scheme_xyz_input`` is False."""
    if path.exists():
        path.unlink()
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE metadata (name TEXT, value TEXT);
        CREATE TABLE tiles (zoom_level INTEGER, tile_column INTEGER, tile_row INTEGER, tile_data BLOB);
        CREATE UNIQUE INDEX tile_index ON tiles (zoom_level, tile_column, tile_row);
        CREATE UNIQUE INDEX name ON metadata (name);
    """)
    conn.executemany("INSERT INTO metadata VALUES (?, ?)", [(k, str(v)) for k, v in metadata.items()])
    n = 0
    for z, x, y, data in tiles:
        row = xyz_to_tms(z, y) if scheme_xyz_input else y
        conn.execute("INSERT INTO tiles VALUES (?,?,?,?)", (z, x, row, sqlite3.Binary(data)))
        n += 1
    conn.commit()
    conn.execute("VACUUM")
    conn.close()
    return n


def _tile_bounds(z: int, x: int, y: int) -> tuple[float, float, float, float]:
    """West, south, east, north (degrees) of an XYZ tile."""
    import math
    n = 1 << z

    def lat(yy: int) -> float:
        return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * yy / n))))
    return x / n * 360 - 180, lat(y + 1), (x + 1) / n * 360 - 180, lat(y)


def from_tile_dir(src_dir: Path, out: Path, scheme: str = "xyz", name: str | None = None,
                  attribution: str = "", overwrite: bool = False) -> MBTilesSource:
    """Pack a ``z/x/y.<ext>`` folder of raster tiles into an MBTiles file (stored with TMS rows, as MBTiles requires).

    ``scheme`` says how the folder counts rows: ``xyz`` (row 0 at the north, as in most tile folders) or ``tms``
    (row 0 at the south). Only PNG, JPEG and WebP tiles are accepted, and all must have the same format.
    Nothing is downloaded: the folder must already hold tiles that you are licensed to use offline.
    """
    src_dir, out = Path(src_dir), Path(out)
    if scheme not in ("xyz", "tms"):
        raise MBTilesError("scheme must be xyz or tms")
    if not src_dir.is_dir():
        raise MBTilesError(f"{src_dir} is not a folder")
    if out.exists() and not overwrite:
        raise MBTilesError(f"{out} already exists")
    found: list[tuple[int, int, int, Path]] = []
    for zd in src_dir.iterdir():
        if not (zd.is_dir() and zd.name.isdigit()):
            continue
        z = int(zd.name)
        for xd in zd.iterdir():
            if not (xd.is_dir() and xd.name.isdigit()):
                continue
            x = int(xd.name)
            for f in xd.iterdir():
                stem = f.name.split(".", 1)[0]
                if f.is_file() and stem.isdigit() and f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                    y = int(stem)
                    yx = y if scheme == "xyz" else xyz_to_tms(z, y)  # TMS -> XYZ is the same flip
                    if tile_in_range(z, x, yx):
                        found.append((z, x, yx, f))
    if not found:
        raise MBTilesError("no z/x/y tiles (.png, .jpg, .webp) found in the folder")
    fmt = None
    for _, _, _, f in found[:50]:
        with open(f, "rb") as fh:
            s = sniff_format(fh.read(16))
        if s not in ("png", "jpg", "webp"):
            raise MBTilesError(f"{f.name}: not a PNG, JPEG or WebP image")
        if fmt and s != fmt:
            raise MBTilesError("mixed tile formats in one folder")
        fmt = s
    zooms = sorted({z for z, *_ in found})
    zmax = zooms[-1]
    w = s_ = 180.0
    e = n = -180.0
    for z, x, y, _ in found:
        if z == zmax:
            bw, bs, be, bn = _tile_bounds(z, x, y)
            w, s_, e, n = min(w, bw), min(s_, bs), max(e, be), max(n, bn)
    meta = {"name": name or src_dir.name, "format": fmt, "type": "baselayer", "version": "1",
            "minzoom": zooms[0], "maxzoom": zmax, "bounds": f"{w:.6f},{s_:.6f},{e:.6f},{n:.6f}",
            "attribution": attribution, "description": f"packed from a {scheme.upper()} tile folder"}
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".mbtiles.part")
    write_mbtiles(tmp, meta, ((z, x, y, f.read_bytes()) for z, x, y, f in sorted(found)), scheme_xyz_input=True)
    os.replace(tmp, out)
    return open_source(out)

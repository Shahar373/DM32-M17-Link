# SPDX-License-Identifier: MIT
import sqlite3

import pytest

from m17link_station_map import mbtiles, synthetic_tiles
from m17link_station_map.mbtiles import MapRegistry, MBTilesError, import_file, open_source, write_mbtiles, xyz_to_tms


def test_xyz_tms_conversion():
    assert xyz_to_tms(0, 0) == 0
    assert xyz_to_tms(1, 0) == 1 and xyz_to_tms(1, 1) == 0
    assert xyz_to_tms(10, 0) == 1023 and xyz_to_tms(10, 1023) == 0


def _make(path, scheme=None, fmt="png"):
    meta = {"name": "t", "format": fmt, "minzoom": 0, "maxzoom": 2, "attribution": "test (c)"}
    if scheme:
        meta["scheme"] = scheme
    tiles = []
    for z in range(3):
        for x in range(1 << z):
            for y in range(1 << z):
                tiles.append((z, x, y, f"{z}/{x}/{y}".encode() if fmt != "png" else b"\x89PNG\r\n\x1a\n" + f"{z}/{x}/{y}".encode()))
    write_mbtiles(path, meta, tiles, scheme_xyz_input=scheme != "xyz")
    if scheme == "xyz":  # rows written as given: XYZ rows
        pass
    return path


def test_lookup_uses_tms_rows(tmp_path):
    s = open_source(_make(tmp_path / "a.mbtiles"))
    assert s.available and s.minzoom == 0 and s.maxzoom == 2 and s.tile_count == 21
    assert s.tile(2, 1, 0).endswith(b"2/1/0")   # XYZ y=0 (north) -> TMS row 3
    assert s.tile(2, 3, 3).endswith(b"2/3/3")
    with sqlite3.connect(tmp_path / "a.mbtiles") as c:
        rows = c.execute("SELECT tile_row, tile_data FROM tiles WHERE zoom_level=2 AND tile_column=1").fetchall()
    assert [r for r, d in rows if bytes(d).endswith(b"2/1/0")] == [3]
    assert s.attribution == "test (c)"
    assert s.full_zoom == 2


def test_xyz_scheme_metadata(tmp_path):
    s = open_source(_make(tmp_path / "x.mbtiles", scheme="xyz"))
    assert s.scheme == "xyz" and s.tile(2, 1, 0).endswith(b"2/1/0")


def test_missing_tile_and_out_of_range(tmp_path):
    s = open_source(_make(tmp_path / "a.mbtiles"))
    assert s.tile(5, 0, 0) is None
    assert s.tile(2, 4, 0) is None and s.tile(-1, 0, 0) is None and s.tile(2, 0, -1) is None


def test_bad_files_are_unavailable_not_fatal(tmp_path):
    (tmp_path / "junk.mbtiles").write_bytes(b"not sqlite at all")
    c = sqlite3.connect(tmp_path / "notiles.mbtiles")
    c.execute("CREATE TABLE x (a)")
    c.commit()
    c.close()
    vec = tmp_path / "vector.mbtiles"
    write_mbtiles(vec, {"format": "pbf"}, [(0, 0, 0, b"\x1f\x8bxx")])
    for name, why in [("junk", "cannot read"), ("notiles", "no tiles table"), ("vector", "vector tiles")]:
        s = open_source(tmp_path / f"{name}.mbtiles")
        assert not s.available and why in s.reason
    reg = MapRegistry([tmp_path], 1)
    assert len(reg.list()) == 3 and reg.default_id() is None
    assert reg.tile("junk", 0, 0, 0) == (None, None)


def test_registry_cache_and_default(tmp_path):
    _make(tmp_path / "Own Map.mbtiles")
    reg = MapRegistry([tmp_path], 1)
    assert reg.default_id() == "own-map"
    d1, mime = reg.tile("own-map", 1, 0, 0)
    d2, _ = reg.tile("own-map", 1, 0, 0)
    assert d1 == d2 and mime == "image/png"
    assert reg.cache.hits == 1 and reg.cache.misses == 1
    reg.tile("own-map", 9, 0, 0)  # missing tiles are cached too
    reg.tile("own-map", 9, 0, 0)
    assert reg.cache.hits == 2


def test_cache_is_bounded():
    c = mbtiles.TileCache(1000)
    for i in range(100):
        c.put(("s", i), b"x" * 100)
    assert c.bytes <= 1000 and len(c._d) <= 10


def test_import_validates_and_copies(tmp_path):
    src = _make(tmp_path / "Upload.mbtiles")
    out = tmp_path / "maps"
    s = import_file(src, out)
    assert s.available and (out / "upload.mbtiles").exists() and src.exists()
    with pytest.raises(MBTilesError):
        import_file(src, out)  # exists already
    bad = tmp_path / "bad.mbtiles"
    bad.write_bytes(b"SQLite format 3\x00" + b"\x00" * 100)
    with pytest.raises(MBTilesError):
        import_file(bad, out)
    with pytest.raises(MBTilesError):
        import_file(tmp_path / "missing.mbtiles", out)


def test_synthetic_map(tmp_path):
    p = tmp_path / "syn.mbtiles"
    n = synthetic_tiles.build(p, maxzoom=2)
    s = open_source(p)
    assert n == 21 and s.available and s.format == "png"
    assert s.tile(2, 0, 0)[:8] == b"\x89PNG\r\n\x1a\n"


def test_bundled_demo_map_present_and_valid():
    from m17link_station_map.config import BUNDLED_MAP_DIR
    s = open_source(BUNDLED_MAP_DIR / "demo-natural-earth.mbtiles")
    assert s.available, s.reason
    assert "Natural Earth" in s.attribution and s.full_zoom is not None and s.maxzoom >= 9


@pytest.mark.parametrize("scheme", ["xyz", "tms"])
def test_tile_folder_conversion(tmp_path, scheme):
    from m17link_station_map.mbtiles import from_tile_dir, xyz_to_tms
    from m17link_station_map.synthetic_tiles import synthetic_tile as png_tile
    d = tmp_path / "tiles"
    for z, x, y in [(0, 0, 0), (1, 0, 0), (1, 1, 1), (2, 2, 1)]:
        fy = y if scheme == "xyz" else xyz_to_tms(z, y)
        (d / str(z) / str(x)).mkdir(parents=True, exist_ok=True)
        (d / str(z) / str(x) / f"{fy}.png").write_bytes(png_tile(z, x, y))
    (d / "README.txt").write_text("ignored")
    s = from_tile_dir(d, tmp_path / "out.mbtiles", scheme=scheme, attribution="test")
    assert s.available and s.tile_count == 4 and (s.minzoom, s.maxzoom) == (0, 2) and s.format == "png"
    assert s.tile(2, 2, 1) == png_tile(2, 2, 1) and s.tile(1, 1, 1) == png_tile(1, 1, 1)
    assert s.tile(1, 1, 0) is None
    w, so, e, n = s.bounds
    assert w == pytest.approx(0) and e == pytest.approx(90) and n == pytest.approx(66.51326, abs=1e-4) and so == pytest.approx(0, abs=1e-9)


def test_tile_folder_conversion_refuses_bad_input(tmp_path):
    from m17link_station_map.mbtiles import MBTilesError, from_tile_dir
    with pytest.raises(MBTilesError):
        from_tile_dir(tmp_path, tmp_path / "o.mbtiles")
    (tmp_path / "0" / "0").mkdir(parents=True)
    (tmp_path / "0" / "0" / "0.png").write_bytes(b"not an image")
    with pytest.raises(MBTilesError):
        from_tile_dir(tmp_path, tmp_path / "o.mbtiles")


def test_license_metadata_is_reported_and_absence_stays_empty(tmp_path):
    png = synthetic_tiles.make_tile(0, 0, 0) if hasattr(synthetic_tiles, "make_tile") else b"\x89PNG\r\n\x1a\n"
    for name, extra, want in (("l", {"license": "ODbL-1.0"}, "ODbL-1.0"), ("c", {"licence": "CC0"}, "CC0"),
                              ("n", {}, "")):
        write_mbtiles(tmp_path / f"{name}.mbtiles", {"name": name, "format": "png", **extra}, [(0, 0, 0, png)])
        assert open_source(tmp_path / f"{name}.mbtiles").info()["license"] == want


def test_verify_reports_missing_bad_and_corrupt_packages(tmp_path):
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 20
    meta = {"name": "t", "format": "png", "bounds": "-180,-85,180,85", "attribution": "a", "license": "CC0"}
    good = tmp_path / "good.mbtiles"
    mbtiles.write_mbtiles(good, meta, [(0, 0, 0, png)] + [(1, x, y, png) for x in (0, 1) for y in (0, 1)])
    out = mbtiles.verify(good)
    assert (out["expected"], out["missing"], out["bad_tiles"], out["problems"]) == (5, 0, 0, [])
    holes = tmp_path / "holes.mbtiles"
    mbtiles.write_mbtiles(holes, {"name": "t", "format": "png", "bounds": "-180,-85,180,85"},
                          [(0, 0, 0, png), (1, 0, 0, b"junk")])
    out = mbtiles.verify(holes)
    assert out["missing"] == 3 and out["bad_tiles"] == 1
    assert {"no attribution stated", "no licence stated"} <= set(out["problems"])
    cut = tmp_path / "cut.mbtiles"
    cut.write_bytes(good.read_bytes()[:700])
    out = mbtiles.verify(cut)
    assert out["available"] is False and out["problems"]

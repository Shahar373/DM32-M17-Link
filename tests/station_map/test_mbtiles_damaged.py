# SPDX-License-Identifier: MIT
"""S6-11 / S8-29: a damaged map package is reported, never raised, and many viewers cause one scan (SYNTHETIC)."""
import json
import sqlite3
import threading

import pytest

from m17link_station_map import mbtiles as T

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


def make(tmp_path, meta=None, tiles=((0, 0, 0, PNG),), name="m"):
    p = tmp_path / f"{name}.mbtiles"
    c = sqlite3.connect(p)
    c.executescript("CREATE TABLE metadata(name,value);CREATE TABLE tiles(zoom_level,tile_column,tile_row,tile_data);")
    c.executemany("INSERT INTO metadata VALUES(?,?)", {"format": "png", **(meta or {})}.items())
    c.executemany("INSERT INTO tiles VALUES(?,?,?,?)", tiles)
    c.commit()
    c.close()
    return p


CASES = {
    "nan": dict(meta={"bounds": "nan,nan,nan,nan"}), "inf": dict(meta={"bounds": "-inf,-90,inf,90"}),
    "reversed": dict(meta={"bounds": "10,10,-10,-10"}), "outside": dict(meta={"bounds": "-500,-90,500,90"}),
    "short": dict(meta={"bounds": "1,2,3"}), "maxzoom huge": dict(meta={"maxzoom": "999999"}),
    "maxzoom text": dict(meta={"maxzoom": "zzz"}), "minzoom above": dict(meta={"minzoom": "9", "maxzoom": "2"}),
    "zoom 5000": dict(tiles=((5000, 0, 0, PNG),)), "zoom text": dict(tiles=(("abc", 0, 0, PNG),)),
    "zoom negative": dict(tiles=((-3, 0, 0, PNG),)), "text tile": dict(tiles=((0, 0, 0, "hello"),)),
    "number tile": dict(tiles=((0, 0, 0, 5),)), "null tile": dict(tiles=((0, 0, 0, None),)),
    "center nan": dict(meta={"center": "nan,nan,3"}), "format": dict(meta={"format": "gif"}),
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_a_damaged_package_is_reported(tmp_path, name):
    p = make(tmp_path, **CASES[name])
    reg = T.MapRegistry([tmp_path])
    json.dumps(reg.list(), allow_nan=False)                       # what the page is sent
    data, _ = reg.tile("m", 0, 0, 0)
    assert data is None or data == PNG
    out = T.verify(p)
    assert out["problems"] and [x for x in out["problems"] if "licence" not in x and "attribution" not in x], out
    json.dumps(out, allow_nan=False)


def test_not_a_database_and_too_large(tmp_path, monkeypatch):
    bad = tmp_path / "junk.mbtiles"
    bad.write_bytes(b"SQLite format 3\x00" + b"\xff" * 4000)
    assert T.verify(bad)["problems"]
    p = make(tmp_path, meta={"attribution": "a", "license": "l"})
    monkeypatch.setattr(T, "MAX_VERIFY_BYTES", 10, raising=False)
    assert any("too large" in x for x in T.verify(p)["problems"])


def test_many_viewers_cause_one_scan_and_a_changed_file_another(tmp_path, monkeypatch):
    p = make(tmp_path)
    scans = []
    real = T.sniff_format

    def counting(data):
        scans.append(1)
        return real(data)
    monkeypatch.setattr(T, "sniff_format", counting)
    threads = [threading.Thread(target=T.verify, args=(p,)) for _ in range(20)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    first = len(scans)
    for _ in range(20):
        T.verify(p)
    assert first == len(scans) == 1
    c = sqlite3.connect(p)
    c.execute("INSERT INTO tiles VALUES(1,0,0,'hello')")
    c.commit()
    c.close()
    assert T.verify(p)["bad_tiles"] == 1

# SPDX-License-Identifier: MIT
"""S8-71 and the map part of S8-72, written by S7 in S6's place (SYNTHETIC)."""
import multiprocessing
import sqlite3

from m17link_station_map import mbtiles as T

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20

ENDLESS = "WITH RECURSIVE t(n) AS (SELECT 0 UNION ALL SELECT n+1 FROM t) SELECT "


def make(tmp_path):
    p = tmp_path / "m.mbtiles"
    c = sqlite3.connect(p)
    c.executescript("CREATE TABLE metadata(name,value);CREATE TABLE tiles(zoom_level,tile_column,tile_row,tile_data);")
    c.execute("INSERT INTO tiles VALUES(0,0,0,?)", (PNG,))
    c.commit()
    c.close()
    return p


def with_views(tmp_path, tiles, metadata=None):
    p = tmp_path / "v.mbtiles"
    c = sqlite3.connect(p)
    c.executescript("CREATE TABLE map(zoom_level,tile_column,tile_row,tile_data);"
                    + (f"CREATE VIEW metadata AS {metadata};" if metadata else "CREATE TABLE metadata(name,value);") + f"CREATE VIEW tiles AS {tiles};")
    c.execute("INSERT INTO map VALUES(0,0,0,?)", (PNG,))
    c.commit()
    c.close()
    return p


def _start(folder, q):
    q.put([(s["available"], s["reason"]) for s in T.MapRegistry([folder]).list()])


def start(folder):
    """In a process of its own, because a wrong answer here is no answer."""
    q = multiprocessing.get_context("spawn").Queue()
    p = multiprocessing.get_context("spawn").Process(target=_start, args=(folder, q))
    p.start()
    try:
        return q.get(timeout=20)
    finally:
        p.kill()
        p.join()


def test_an_ordinary_view_is_a_map(tmp_path):
    with_views(tmp_path, "SELECT * FROM map")
    assert start(tmp_path)[0][0] is True


def test_an_endless_view_does_not_hold_the_start(tmp_path):
    with_views(tmp_path, ENDLESS + "0 AS zoom_level, n AS tile_column, 0 AS tile_row, x'89504E47' AS tile_data FROM t")
    available, reason = start(tmp_path)[0]
    assert not available and "recursive" in reason


def test_nor_does_an_endless_table_of_names(tmp_path):
    with_views(tmp_path, "SELECT * FROM map", ENDLESS + "'k' || n AS name, 'v' AS value FROM t")
    available, reason = start(tmp_path)[0]
    assert not available and "recursive" in reason


CROSS = "FROM n a,n b,n c,n d,n e"


def crossed(tmp_path, tiles, metadata=None):
    """No recursion, and yet practically no end (S8-76): 24 kB that multiply to 10^15 rows."""
    p = with_views(tmp_path, tiles, metadata)
    c = sqlite3.connect(p)
    c.execute("CREATE TABLE n(i INT)")
    c.executemany("INSERT INTO n VALUES(?)", [(i,) for i in range(1000)])
    c.commit()
    c.close()
    return p


def test_a_view_that_multiplies_its_tables_does_not_hold_the_start(tmp_path):
    crossed(tmp_path, f"SELECT a.i zoom_level,b.i tile_column,c.i tile_row,x'89504E47' tile_data {CROSS}")
    assert start(tmp_path) == [(False, T.TOO_MUCH)]


def test_nor_do_multiplied_names(tmp_path):
    crossed(tmp_path, "SELECT * FROM map", f"SELECT 'k' name,'v' value {CROSS} WHERE a.i<0 OR e.i<0")
    assert start(tmp_path) == [(False, T.TOO_MUCH)]


def test_one_costly_tile_is_no_tile_and_the_next_one_is_served(tmp_path):
    p = with_views(tmp_path, "SELECT * FROM map")
    s = T.open_source(p)
    s._work.limit = 0
    s._work.EVERY = 1
    s._conn.set_progress_handler(s._work._more, 1)
    assert s.tile(0, 0, 0) is None
    s._work.limit = 10 ** 6
    assert s.tile(0, 0, 0) == PNG


def test_a_large_real_package_stays_far_below_the_limit(tmp_path):
    """The usual two tables behind a view, small tiles, nothing indexed: the most steps for each byte that a real package may need."""
    p = tmp_path / "big.mbtiles"
    c = sqlite3.connect(p)
    c.executescript("CREATE TABLE metadata(name,value);CREATE TABLE map(zoom_level INTEGER,tile_column INTEGER,tile_row INTEGER,tile_id TEXT);"
                    "CREATE TABLE images(tile_id TEXT PRIMARY KEY,tile_data BLOB);"
                    "CREATE VIEW tiles AS SELECT zoom_level,tile_column,tile_row,tile_data FROM map JOIN images ON images.tile_id=map.tile_id;")
    c.execute("INSERT INTO images VALUES('0',?)", (PNG,))
    c.executemany("INSERT INTO map VALUES(9,?,?,'0')", [(i % 512, i // 512) for i in range(4 ** 9)])
    c.commit()
    c.close()
    s = T.open_source(p)
    assert s.available and s.tile_count == 4 ** 9
    assert s._work.used < T._Work.PER_BYTE * p.stat().st_size, "the part for the size alone is enough"
    s.close()
    assert T.TOO_MUCH not in T.verify(p)["problems"]


def test_a_file_that_could_not_be_read_once_is_asked_again(tmp_path, monkeypatch):
    p = make(tmp_path)
    real = sqlite3.connect

    def refuse(*a, **k):
        raise sqlite3.OperationalError("unable to open database file")
    monkeypatch.setattr(T.sqlite3, "connect", refuse)
    assert T.verify(p)["available"] is False
    monkeypatch.setattr(T.sqlite3, "connect", real)
    assert T.verify(p)["available"] is True


def test_a_file_that_is_no_map_is_asked_once(tmp_path, monkeypatch):
    p = tmp_path / "junk.mbtiles"
    p.write_bytes(b"no database at all" * 100)
    n = []
    real = T._scan
    monkeypatch.setattr(T, "_scan", lambda x: n.append(1) or real(x))
    assert T.verify(p)["available"] is False and T.verify(p)["available"] is False
    assert len(n) == 1


def test_a_tile_over_the_limit_is_not_served(tmp_path, monkeypatch):
    p = make(tmp_path)
    monkeypatch.setattr(T, "MAX_TILE_BYTES", len(PNG))
    assert T.open_source(p).tile(0, 0, 0) == PNG
    monkeypatch.setattr(T, "MAX_TILE_BYTES", len(PNG) - 1)
    assert T.open_source(p).tile(0, 0, 0) is None

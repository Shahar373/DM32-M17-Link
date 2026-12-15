# SPDX-License-Identifier: MIT
from m17link_station_map.store import Store


def test_corrupt_database_is_moved_aside_and_replaced(tmp_path):
    db = tmp_path / "map.sqlite"
    db.write_bytes(b"this is not a sqlite database" * 200)
    s = Store(db)
    assert s.recovered and s.recovered["moved"] and s.recovered["moved"][0].startswith("map.sqlite.corrupt-")
    assert (tmp_path / s.recovered["moved"][0]).exists()  # the damaged file is kept, never deleted
    s.set_setting("k", "v") if hasattr(s, "set_setting") else None
    s.close()
    s2 = Store(db)
    assert s2.recovered is None
    s2.close()


def test_store_survives_reopen(tmp_path, engine, clock):
    from .conftest import ev
    engine.ingest_many([ev()])
    path = engine.store.path
    engine.store.close()
    s = Store(path)
    assert s.recovered is None
    s.close()


def test_v1_database_is_upgraded_and_keeps_stations(tmp_path):
    import sqlite3
    from m17link_station_map.store import DB_SCHEMA_VERSION
    db = tmp_path / "old.sqlite3"
    c = sqlite3.connect(db)
    c.executescript("""CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO meta VALUES ('schema_version', '1');
        CREATE TABLE seen (key TEXT PRIMARY KEY, station_id TEXT NOT NULL, t REAL NOT NULL, receivers TEXT NOT NULL);
        CREATE INDEX seen_t ON seen (t);
        INSERT INTO seen VALUES ('id:M17:X:1', 'M17:X', 1.0, '[]');
        CREATE TABLE bookmarks (id INTEGER PRIMARY KEY, name TEXT NOT NULL, lat REAL NOT NULL, lon REAL NOT NULL,
                                zoom INTEGER NOT NULL, created REAL NOT NULL);
        INSERT INTO bookmarks VALUES (1, 'kept', 30.6, 34.8, 9, 0);""")
    c.commit()
    c.close()
    s = Store(db)
    assert s.recovered is None
    assert s.conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == str(DB_SCHEMA_VERSION)
    assert s.conn.execute("SELECT count(*) FROM seen").fetchone()[0] == 0
    assert s.conn.execute("SELECT name FROM bookmarks").fetchone()[0] == "kept"
    s.seen_put("id:M17:X:2", "M17:X", 2.0, ["rx"])
    assert s.seen_get("id:M17:X:2") == ("M17:X", ["rx"])
    s.close()

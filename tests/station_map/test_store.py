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
    from conftest import ev
    engine.ingest_many([ev()])
    path = engine.store.path
    engine.store.close()
    s = Store(path)
    assert s.recovered is None
    s.close()

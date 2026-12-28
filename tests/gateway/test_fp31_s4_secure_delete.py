# SPDX-License-Identifier: MIT
"""SIMULATION. Phase 10: what is emptied in the database is overwritten, however SQLite was built."""
import sqlite3

from m17link_gateway.db import Database


def test_the_database_asks_for_it_itself(tmp_path, monkeypatch):
    real = sqlite3.connect

    def like_a_build_without_it(*a, **k):
        conn = real(*a, **k)
        conn.execute("PRAGMA secure_delete=OFF")
        return conn
    monkeypatch.setattr(sqlite3, "connect", like_a_build_without_it)
    db = Database(str(tmp_path / "g.sqlite3"))
    assert db.conn.execute("PRAGMA secure_delete").fetchone()[0] == 1
    db.conn.close()

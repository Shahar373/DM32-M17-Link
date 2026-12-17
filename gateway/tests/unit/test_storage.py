# SPDX-License-Identifier: MIT
"""SQLite storage (m17link_vgw.storage): migrations, refusal of a newer schema, corruption recovery, kv, backup.
"""
from __future__ import annotations

import os
import sqlite3

import pytest

from m17link_vgw.storage import MIGRATIONS, SCHEMA_VERSION, Database, SchemaTooNew


def test_fresh_database_migrates_to_current_schema(tmp_path):
    p = str(tmp_path / "a.sqlite3")
    db = Database(p)
    assert db.version() == SCHEMA_VERSION == max(MIGRATIONS)
    tables = {r["name"] for r in db.all("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"messages", "positions", "voice", "tg_outbox", "live_locations", "kv", "events", "connectivity",
            "metrics", "stations"} <= tables
    cols = {r["name"] for r in db.all("PRAGMA table_info(stations)")}
    assert "last_message_at" in cols                       # migration 3
    assert db.scalar("PRAGMA journal_mode") == "wal"
    assert db.recovered_from is None
    db.close()
    db2 = Database(p)                                       # reopening runs nothing again
    assert db2.migrate() == []
    assert db2.version() == SCHEMA_VERSION
    db2.close()


def test_migration_from_older_schema(tmp_path):
    p = str(tmp_path / "old.sqlite3")
    conn = sqlite3.connect(p)
    for sql in MIGRATIONS[1]:
        conn.execute(sql)
    conn.execute("INSERT INTO meta(key,value) VALUES('schema_version','1')")
    conn.execute("INSERT INTO stations(id, callsign) VALUES('4X1ABC','4X1ABC')")
    conn.commit()
    conn.close()
    db = Database(p)
    assert db.version() == SCHEMA_VERSION
    assert db.one("SELECT * FROM stations WHERE id='4X1ABC'")["last_message_at"] is None   # data kept
    db.close()


def test_newer_schema_is_refused_not_altered(tmp_path):
    p = str(tmp_path / "new.sqlite3")
    db = Database(p)
    db.execute("UPDATE meta SET value=? WHERE key='schema_version'", (str(SCHEMA_VERSION + 1),))
    db.close()
    with pytest.raises(SchemaTooNew):
        Database(p)
    conn = sqlite3.connect(p)
    assert conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == str(SCHEMA_VERSION + 1)
    conn.close()


def test_corrupt_file_is_moved_aside_and_fresh_db_created(tmp_path):
    p = str(tmp_path / "c.sqlite3")
    garbage = b"this is not an SQLite database\x00" * 200
    with open(p, "wb") as f:
        f.write(garbage)
    db = Database(p)
    assert db.recovered_from and db.recovered_from.startswith(p + ".corrupt-")
    assert os.path.exists(db.recovered_from)
    with open(db.recovered_from, "rb") as f:
        assert f.read() == garbage                           # never deleted silently
    assert db.version() == SCHEMA_VERSION
    db.kv_set("x", 1)
    assert db.kv_get("x") == 1
    db.close()


def test_kv_roundtrip(tmp_path):
    db = Database(str(tmp_path / "kv.sqlite3"))
    assert db.kv_get("missing") is None
    assert db.kv_get("missing", 7) == 7
    db.kv_set("v", {"a": [1, 2], "he": "שלום"})
    assert db.kv_get("v") == {"a": [1, 2], "he": "שלום"}
    db.kv_set("v", False)
    assert db.kv_get("v", True) is False
    db.close()


def test_backup_is_a_valid_database(tmp_path):
    db = Database(str(tmp_path / "src.sqlite3"))
    db.insert("stations", {"id": "4X1ABC", "callsign": "4X1ABC", "display_name": "יוסי"})
    db.kv_set("k", "v")
    out = db.backup(str(tmp_path / "backup.sqlite3"))
    db.close()
    conn = sqlite3.connect(out)
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert conn.execute("SELECT display_name FROM stations").fetchone()[0] == "יוסי"
    assert conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == str(SCHEMA_VERSION)
    conn.close()
    db2 = Database(out)                                      # and it opens as a gateway database
    assert db2.kv_get("k") == "v"
    db2.close()


def test_tx_rolls_back_on_error(tmp_path):
    db = Database(str(tmp_path / "t.sqlite3"))
    with pytest.raises(RuntimeError):
        with db.tx():
            db.conn.execute("INSERT INTO kv(key,value) VALUES('a','1')")
            raise RuntimeError("boom")
    assert db.kv_get("a") is None
    db.close()

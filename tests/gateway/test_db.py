# SPDX-License-Identifier: MIT
import os
import sqlite3

import pytest

from m17link_gateway import db as D


def test_empty_init_and_version(tmp_path):
    db = D.Database(str(tmp_path / "g.sqlite3"))
    assert db.version() == D.SCHEMA_VERSION
    names = {r["name"] for r in db.query("SELECT name FROM sqlite_master WHERE type = 'table'")}
    for t in ("devices", "contacts", "users", "callsign_mappings", "telegram_accounts", "messages", "message_attempts",
              "delivery_receipts", "message_queue", "file_transfers", "voice_messages", "link_metrics", "radio_events",
              "connection_events", "system_events", "audit_events", "settings", "telemetry", "quick_reply_profiles"):
        assert t in names, t
    assert db.scalar("PRAGMA journal_mode") == "wal"
    assert db.integrity() == "ok"
    db.close()


def test_migration_from_v1_keeps_data(tmp_path):
    p = str(tmp_path / "g.sqlite3")
    # build a v1 database by hand, then open it with the current code
    con = sqlite3.connect(p)
    for st in D._split(D.MIGRATIONS[0][1]):
        con.execute(st)
    con.execute("PRAGMA user_version = 1")
    con.execute("INSERT INTO settings (key, value, updated_at) VALUES ('x', '\"שלום\"', '2026-01-01T00:00:00Z')")
    con.commit()
    con.close()
    db = D.Database(p)
    assert db.version() == D.SCHEMA_VERSION
    assert db.get_setting("x") == "שלום"
    db.close()


def test_restart_keeps_data(tmp_path):
    p = str(tmp_path / "g.sqlite3")
    db = D.Database(p)
    db.set_setting("k", {"a": 1})
    db.close()
    db = D.Database(p)
    assert db.get_setting("k") == {"a": 1}
    db.close()


def test_interrupted_transaction_rolls_back(tmp_path):
    db = D.Database(str(tmp_path / "g.sqlite3"))
    with pytest.raises(RuntimeError):
        with db.tx() as c:
            c.execute("INSERT INTO system_events (at, level, kind, text) VALUES ('t', 'info', 'k', 'one')")
            raise RuntimeError("power cut")
    assert db.scalar("SELECT COUNT(*) FROM system_events WHERE text = 'one'") == 0
    db.close()


def test_nested_tx_is_one_transaction(tmp_path):
    db = D.Database(str(tmp_path / "g.sqlite3"))
    with pytest.raises(ValueError):
        with db.tx():
            db.execute("INSERT INTO system_events (at, level, kind, text) VALUES ('t', 'info', 'k', 'outer')")
            with db.tx():
                db.execute("INSERT INTO system_events (at, level, kind, text) VALUES ('t', 'info', 'k', 'inner')")
            raise ValueError
    assert db.scalar("SELECT COUNT(*) FROM system_events WHERE kind = 'k'") == 0
    db.close()


def test_backup_restore_roundtrip(tmp_path):
    p = str(tmp_path / "g.sqlite3")
    db = D.Database(p)
    db.set_setting("before", "עברית")
    info = db.backup(str(tmp_path / "b.sqlite3"))
    assert info["integrity"] == "ok"
    db.set_setting("after", 1)
    db.close()
    for ext in ("-wal", "-shm"):
        if os.path.exists(p + ext):
            os.remove(p + ext)
    D.restore(str(tmp_path / "b.sqlite3"), p)
    db = D.Database(p)
    assert db.get_setting("before") == "עברית"
    assert db.get_setting("after") is None
    assert os.path.exists(p + ".before-restore")
    db.close()


def test_restore_refuses_corrupt_backup(tmp_path):
    bad = tmp_path / "bad.sqlite3"
    bad.write_bytes(b"not a database" * 100)
    with pytest.raises(Exception):
        D.restore(str(bad), str(tmp_path / "g.sqlite3"))


def test_retention_and_row_cap(tmp_path):
    db = D.Database(str(tmp_path / "g.sqlite3"))
    old = D.utc_before(40 * 86400)
    with db.tx() as c:
        for i in range(50):
            c.execute("INSERT INTO radio_events (at, kind, data) VALUES (?, 'x', '{}')", (old,))
        for i in range(300):
            c.execute("INSERT INTO link_metrics (at, callsign, source) VALUES (?, 'A', 'kiss')", (D.utcnow(),))
    out = db.retention({"radio_events": 30, "link_metrics": 30}, link_metrics_max_rows=100)
    assert db.scalar("SELECT COUNT(*) FROM radio_events") == 0
    assert db.scalar("SELECT COUNT(*) FROM link_metrics") == 100
    assert out
    db.close()


def test_large_data_paging(tmp_path):
    db = D.Database(str(tmp_path / "g.sqlite3"))
    with db.tx() as c:
        for i in range(10000):
            c.execute("INSERT INTO audit_events (at, actor, action) VALUES (?, 'a', 'x')", (f"2026-01-01T00:{i:05d}",))
    assert db.scalar("SELECT COUNT(*) FROM audit_events") >= 10000
    page = db.query("SELECT id FROM audit_events ORDER BY id DESC LIMIT 50 OFFSET 9000")
    assert len(page) == 50
    db.close()

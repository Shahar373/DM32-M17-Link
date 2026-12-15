# SPDX-License-Identifier: MIT
"""Phase 16.2 K12: tokens made before tokens had an expiry no longer stay valid without limit.

Schema v5 gives every active token without expires_at a grace deadline (D.LEGACY_TOKEN_GRACE_DAYS) and marks it
legacy_grace. Covered here: the migration, a restart (no extension), expiry with a recovery message, revocation,
restoring a pre-v5 backup, the operator notice (log, system event, status, `token list`)."""
import datetime as dt
import os
import secrets
import sqlite3
import subprocess
import sys

import pytest

from m17link_gateway import auth as A
from m17link_gateway import db as D

from .conftest import ROOT


def _v4_database(path: str, tokens: dict[str, bool]) -> dict[str, str]:
    """A database as a Phase 16 gateway (schema v4) left it, with tokens without expiry. tokens: name -> revoked."""
    raw = sqlite3.connect(path)
    for n, sql in D.MIGRATIONS:
        if n <= 4:
            for stmt in D._split(sql):
                raw.execute(stmt)
            raw.execute(f"PRAGMA user_version = {n}")
    out = {}
    for i, (name, revoked) in enumerate(tokens.items()):
        prefix = f"{i:08x}"
        tok = f"m17gw_{prefix}_{secrets.token_urlsafe(24)}"
        salt = os.urandom(16)
        raw.execute("INSERT INTO users (id, name, role, created_at) VALUES (?, ?, 'admin', '2025-01-01')",
                    (f"u{i}", name))
        raw.execute("INSERT INTO api_tokens (id, user_id, salt, hash, prefix, created_at, revoked) "
                    "VALUES (?,?,?,?,?,?,?)", (f"t{i}", f"u{i}", salt, A._hash(tok, salt), prefix, "2025-01-01",
                                               int(revoked)))
        out[name] = tok
    raw.commit()
    raw.close()
    return out


def _expiry(db, tok):
    r = db.one("SELECT expires_at, legacy_grace FROM api_tokens WHERE prefix = ?", (tok.split("_")[1],))
    return r["expires_at"], r["legacy_grace"]


def _left(at: str) -> dt.timedelta:
    return dt.datetime.fromisoformat(at.replace("Z", "+00:00")) - dt.datetime.now(dt.timezone.utc)


def test_migration_gives_legacy_tokens_a_deadline(tmp_path):
    path = str(tmp_path / "gw.sqlite3")
    toks = _v4_database(path, {"old-admin": False, "old-revoked": True})
    db = D.Database(path)
    assert db.version() == 5
    at, legacy = _expiry(db, toks["old-admin"])
    assert legacy == 1 and dt.timedelta(days=D.LEGACY_TOKEN_GRACE_DAYS - 1) < _left(at) <= \
        dt.timedelta(days=D.LEGACY_TOKEN_GRACE_DAYS)
    assert A.TokenCache(db).check(toks["old-admin"], 0.0)["name"] == "old-admin"   # still works during the grace
    with pytest.raises(A.AuthError, match="revoked"):
        A.TokenCache(db).check(toks["old-revoked"], 0.0)                          # revoked stays revoked
    note = A.legacy_notice(db)
    assert note and "token create" in note and "old-admin" in note and "old-revoked" not in note
    db.close()


def test_restart_does_not_extend_the_grace(tmp_path):
    path = str(tmp_path / "gw.sqlite3")
    toks = _v4_database(path, {"a": False})
    db = D.Database(path)
    first = _expiry(db, toks["a"])[0]
    db.close()
    db = D.Database(path)                    # a restart: no migration runs again
    assert _expiry(db, toks["a"])[0] == first
    db.close()


def test_expired_legacy_token_is_refused_with_recovery_steps(tmp_path):
    path = str(tmp_path / "gw.sqlite3")
    toks = _v4_database(path, {"a": False})
    db = D.Database(path)
    cache = A.TokenCache(db)
    assert cache.check(toks["a"], 0.0)                 # cached as verified
    db.execute("UPDATE api_tokens SET expires_at = '2020-01-01T00:00:00.000Z'")
    with pytest.raises(A.AuthError) as e:
        cache.check(toks["a"], 1.0)                    # the cache keeps the hash, never the decision
    assert "grace" in str(e.value) and "token create" in str(e.value)
    assert A.legacy_notice(db) is None                 # nothing active left to warn about
    new = A.create_token(db, "replacement", "admin", ttl_days=90, max_ttl_days=365)   # the recovery step
    assert cache.check(new, 2.0)["name"] == "replacement" and _expiry(db, new)[1] == 0
    db.close()


def test_restoring_a_pre_v5_backup_applies_the_grace(tmp_path):
    old = str(tmp_path / "backup-v4.sqlite3")
    toks = _v4_database(old, {"a": False})
    live = str(tmp_path / "data" / "gateway.sqlite3")
    db = D.Database(live)
    db.close()
    D.restore(old, live)
    db = D.Database(live)                    # opened after the restore: migrated, grace from now
    at, legacy = _expiry(db, toks["a"])
    assert db.version() == 5 and legacy == 1 and _left(at) > dt.timedelta(days=D.LEGACY_TOKEN_GRACE_DAYS - 1)
    db.close()


def test_gateway_warns_and_status_lists_legacy_tokens(tmp_path):
    from fastapi.testclient import TestClient

    from m17link_gateway.app import Gateway
    from m17link_gateway.web.server import create_app

    from .conftest import make_cfg
    cfg = make_cfg(tmp_path)
    db_path = os.path.join(cfg.gateway.data_dir, "gateway.sqlite3")      # where GatewayCore keeps it
    toks = _v4_database(db_path, {"old": False})
    gw = Gateway(cfg, start=False)
    try:
        assert os.path.abspath(gw.db.path) == os.path.abspath(db_path)
        assert gw.legacy_token_notice and "old" in gw.legacy_token_notice
        ev = gw.db.query("SELECT kind, text FROM system_events WHERE kind = 'auth.legacy_tokens'")
        assert ev and "token create" in ev[0]["text"]
        c = TestClient(create_app(gw), base_url="http://127.0.0.1")
        r = c.get("/api/v1/status", headers={"Authorization": f"Bearer {toks['old']}"})
        assert r.status_code == 200 and [t["prefix"] for t in r.json()["legacy_tokens"]] == [toks["old"].split("_")[1]]
    finally:
        gw.stop()


def test_token_list_marks_legacy_tokens(tmp_path):
    path = str(tmp_path / "gateway.sqlite3")
    _v4_database(path, {"old": False})
    cfg = tmp_path / "gw.toml"
    cfg.write_text(f'[gateway]\ndata_dir = "{tmp_path.as_posix()}"\ncallsign = "4X1GW"\n')
    D.Database(path).close()
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([os.path.join(ROOT, "gateway"),
                                                       os.path.join(ROOT, "host", "sdk", "python")]))
    r = subprocess.run([sys.executable, "-m", "m17link_gateway", "--config", str(cfg), "token", "list"],
                       capture_output=True, text=True, env=env, cwd=str(tmp_path))
    assert r.returncode == 0, r.stderr
    assert "LEGACY" in r.stdout and "replace" in r.stdout, r.stdout

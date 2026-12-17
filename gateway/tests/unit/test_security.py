# SPDX-License-Identifier: MIT
"""Authentication primitives (m17link_vgw.security): token store (hashes only, mode 600), sessions, rate limits.
(Redaction is covered in test_telegram_service.py, the API's use of all of these in integration/test_api_auth.py.)
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
import time

import pytest

from m17link_vgw.security import RateLimit, Sessions, TokenStore


def test_token_store_keeps_only_hashes(tmp_path):
    p = str(tmp_path / "sub" / "tokens.json")
    ts = TokenStore(p)
    tok = ts.create("alice", "admin")
    assert len(tok) >= 40
    raw = open(p, encoding="utf-8").read()
    assert tok not in raw
    assert hashlib.sha256(tok.encode()).hexdigest() in raw
    assert set(json.loads(raw)["tokens"][0]) == {"name", "role", "sha256", "created"}
    assert stat.S_IMODE(os.stat(p).st_mode) == 0o600
    assert ts.check(tok) == {"name": "alice", "role": "admin"}
    assert ts.check(tok + "x") is None
    assert ts.check("") is None and ts.check("x" * 500) is None


def test_token_roles_list_replace_and_revoke(tmp_path):
    ts = TokenStore(str(tmp_path / "t.json"))
    with pytest.raises(ValueError):
        ts.create("bob", "root")
    v = ts.create("bob", "viewer")
    assert ts.check(v)["role"] == "viewer"
    v2 = ts.create("bob", "admin")                    # same name: replaces the old token
    assert ts.check(v) is None and ts.check(v2)["role"] == "admin"
    ts.create("carol", "viewer")
    assert [(t["name"], t["role"]) for t in ts.list()] == [("bob", "admin"), ("carol", "viewer")]
    assert "sha256" not in ts.list()[0]
    assert ts.revoke("bob") is True
    assert ts.check(v2) is None
    assert ts.revoke("bob") is False
    assert [t["name"] for t in ts.list()] == ["carol"]


def test_missing_token_file_means_no_tokens(tmp_path):
    ts = TokenStore(str(tmp_path / "none.json"))
    assert ts.list() == [] and ts.check("anything") is None


def test_sessions_expiry_and_drop():
    s = Sessions(ttl_s=300)
    sid, sess = s.create({"name": "alice", "role": "admin"})
    assert s.get(sid)["role"] == "admin" and len(sess["csrf"]) >= 20
    assert s.get(None) is None and s.get("nope") is None
    sess["expires"] = time.time() - 1
    assert s.get(sid) is None
    assert s.get(sid) is None                          # removed
    sid2, _ = s.create({"name": "bob", "role": "viewer"})
    s.drop(sid2)
    assert s.get(sid2) is None
    sid3, s3 = s.create({"name": "x", "role": "viewer"})
    sid4, s4 = s.create({"name": "x", "role": "viewer"})
    assert sid3 != sid4 and s3["csrf"] != s4["csrf"]


def test_sessions_are_bounded():
    s = Sessions(ttl_s=300)
    for i in range(1100):
        s.create({"name": f"u{i}", "role": "viewer"})
    assert len(s._s) <= 1001


def test_rate_limit():
    rl = RateLimit(3)
    assert [rl.allow("1.2.3.4") for _ in range(5)] == [True, True, True, False, False]
    assert rl.allow("5.6.7.8") is True                 # per client
    q = rl._h["1.2.3.4"]
    for i in range(len(q)):
        q[i] -= 61                                     # a minute later
    assert rl.allow("1.2.3.4") is True

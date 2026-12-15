# SPDX-License-Identifier: MIT
"""Configuration validation, the database (migrations, retention, integrity, read-only on a full disk), secrets."""
import os
import sqlite3

import pytest
from .conftest import make_cfg

from m17link_home import config as C
from m17link_home import redact
from m17link_home.db import SCHEMA_VERSION, Database, DatabaseError


# ---- configuration ----------------------------------------------------------------------------------------------
def test_defaults_are_receive_only_and_loopback(tmp_path):
    c = make_cfg(tmp_path)
    assert c.station.profile == "receive-only"
    assert c.dashboard.bind == "127.0.0.1"
    assert not c.integrations.station_map


def test_example_config_is_valid_and_has_no_secrets():
    import tomllib
    raw = tomllib.loads(C.EXAMPLE)
    c = C.from_dict(raw)
    assert c.dashboard.bind == "127.0.0.1"
    assert "token =" not in C.EXAMPLE and "password" not in C.EXAMPLE.lower()


@pytest.mark.parametrize("bind", ["0.0.0.0", "::"])
def test_every_interface_bind_is_refused(tmp_path, bind):
    with pytest.raises(C.ConfigError, match="every interface"):
        make_cfg(tmp_path, dashboard={"bind": bind, "allow_private_bind": True, "allowed_hosts": [bind]})


def test_public_address_is_refused(tmp_path):
    with pytest.raises(C.ConfigError, match="private"):
        make_cfg(tmp_path, dashboard={"bind": "8.8.8.8", "allow_private_bind": True, "allowed_hosts": ["8.8.8.8"]})


def test_private_bind_needs_explicit_opt_in_and_host(tmp_path):
    with pytest.raises(C.ConfigError, match="allow_private_bind"):
        make_cfg(tmp_path, dashboard={"bind": "192.168.1.20"})
    with pytest.raises(C.ConfigError, match="allowed_hosts"):
        make_cfg(tmp_path, dashboard={"bind": "192.168.1.20", "allow_private_bind": True})
    c = make_cfg(tmp_path, dashboard={"bind": "100.101.102.103", "allow_private_bind": True,
                                      "allowed_hosts": ["100.101.102.103", "pi.tailnet.ts.net"]})
    assert c.dashboard.bind == "100.101.102.103"     # Tailscale's CGNAT range counts as private


def test_wildcard_hosts_refused(tmp_path):
    with pytest.raises(C.ConfigError):
        make_cfg(tmp_path, dashboard={"allowed_hosts": ["*.example.com"]})


@pytest.mark.parametrize("section,over,msg", [
    ("station", {"profile": "transmitter"}, "profile"),
    ("receiver", {"adapter": "rtl"}, "adapter"),
    ("integrations", {"station_map_url": "http://user:pw@host/"}, "station_map_url"),
    ("integrations", {"location_fresh_s": 5}, "location_fresh_s"),
    ("disk", {"warn_pct": 99, "critical_pct": 90}, "warn_pct"),
    ("retention", {"health_interval_s": 1}, "health_interval_s"),
    ("services", {"watch": ["evil; rm -rf /"]}, "unit name"),
])
def test_invalid_values_rejected(tmp_path, section, over, msg):
    with pytest.raises(C.ConfigError, match=msg):
        make_cfg(tmp_path, **{section: over})


def test_gateway_profile_cannot_own_the_sdr(tmp_path):
    with pytest.raises(C.ConfigError, match="sdr-worker"):
        make_cfg(tmp_path, station={"profile": "gateway"})
    c = make_cfg(tmp_path, station={"profile": "gateway"}, receiver={"adapter": "none"},
                 gateway={"url": "http://127.0.0.1:8017"})
    assert c.station.profile == "gateway"


def test_load_reports_unknown_keys_and_bad_toml(tmp_path):
    p = tmp_path / "h.toml"
    p.write_text('[station]\nname = "x"\ndata_dir = "/tmp/x"\nbogus = 1\n')
    with pytest.raises(C.ConfigError):
        C.load(str(p))
    p.write_text("[station\n")
    with pytest.raises(C.ConfigError):
        C.load(str(p))


def test_secret_file_permissions(tmp_path):
    p = tmp_path / "s.token"
    p.write_text("m17gw_secret_value\n")
    os.chmod(p, 0o644)
    with pytest.raises(C.ConfigError, match="readable by others"):
        C.read_secret_file(str(p))
    os.chmod(p, 0o600)
    assert C.read_secret_file(str(p)) == "m17gw_secret_value"


def test_public_dict_never_contains_secret_values(tmp_path):
    p = tmp_path / "gw.token"
    p.write_text("m17gw_abcdef_SUPERSECRET\n")
    os.chmod(p, 0o600)
    c = make_cfg(tmp_path, station={"profile": "gateway"}, receiver={"adapter": "none"},
                 gateway={"url": "http://127.0.0.1:8017", "token_file": str(p)})
    s = repr(c.public_dict())
    assert "SUPERSECRET" not in s


# ---- redaction ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("secret", ["123456789:AAEhBOweik6ad9r_QWERTYUIOPASDFGHJKLZX", "m17gw_ab12cd34_xyzSECRETxyz",
                                    "m17hs_ab12cd34_xyzSECRETxyz"])
def test_redact_text(secret):
    out = redact.text(f"error calling https://api.telegram.org/bot{secret}/sendMessage token={secret}")
    assert secret not in out


def test_redact_obj_keys():
    out = redact.obj({"token": "x", "nested": {"chat_id": 5, "password": "p", "ok": 1}, "list": [{"api_key": "k"}]})
    s = repr(out)
    assert "'x'" not in s and "'p'" not in s and "'k'" not in s and "5" not in s
    assert out["nested"]["ok"] == 1


# ---- database ----------------------------------------------------------------------------------------------------
def test_migrate_and_wal(tmp_path):
    db = Database(str(tmp_path / "h.sqlite3"))
    assert db.version() == SCHEMA_VERSION
    assert db.scalar("PRAGMA journal_mode").lower() == "wal"
    assert db.integrity() == "ok"
    db.close()


def test_newer_schema_is_refused(tmp_path):
    p = str(tmp_path / "h.sqlite3")
    Database(p).close()
    c = sqlite3.connect(p)
    c.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 5}")
    c.commit()
    c.close()
    with pytest.raises(DatabaseError, match="newer"):
        Database(p)


def test_event_never_raises_and_audit(tmp_path):
    db = Database(str(tmp_path / "h.sqlite3"))
    db.close()
    db.event("error", "x", "y", "after close")      # must not raise
    db2 = Database(str(tmp_path / "h.sqlite3"))
    db2.audit("cli:test", "token.create", "t1", {"role": "admin"})
    assert db2.scalar("SELECT COUNT(*) FROM audit") == 1
    db2.close()


def test_retention_prunes_old_rows(tmp_path):
    db = Database(str(tmp_path / "h.sqlite3"))
    now = "2026-12-14T00:00:00.000Z"
    for i, at in enumerate(["2020-01-01T00:00:00.000Z", now]):
        db.insert("messages", {"id": f"m{i}", "source": "sdr", "ext_id": f"e{i}", "src": "4X1ABC", "text": "t",
                               "label": "LIVE", "received_at": at, "created_at": at, "updated_at": at})
        db.insert("events", {"at": at, "level": "info", "component": "c", "kind": "k", "text": "t"})
    r = db.retention(messages_days=30, events_days=30, health_days=7, max_messages=1000)
    assert db.scalar("SELECT COUNT(*) FROM messages") == 1
    assert db.scalar("SELECT COUNT(*) FROM events") >= 1
    assert isinstance(r, dict)
    db.close()


def test_read_only_reason_blocks_writes_but_reads_work(tmp_path):
    db = Database(str(tmp_path / "h.sqlite3"))
    db.read_only_reason = "the disk is full"
    with pytest.raises(DatabaseError):
        db.insert("settings", {"key": "a", "value": "1"})
    assert db.scalar("SELECT COUNT(*) FROM settings") is not None
    db.event("info", "x", "y", "dropped quietly")
    db.read_only_reason = ""
    db.set_setting("a", 1)
    assert db.get_setting("a") == 1
    db.close()

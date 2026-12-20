# SPDX-License-Identifier: MIT
"""Command line (m17link_vgw.cli.main): check-config on the shipped example and demo files (0), a warning for a
physical backend with TX enabled, an invalid file (2); token create / list / revoke (printed once, only the hash is
stored); migrate and backup.
"""
from __future__ import annotations

import os
import sqlite3

from m17link_vgw.cli import demo_config_path, main
from m17link_vgw.security import TokenStore
from m17link_vgw.storage import SCHEMA_VERSION


def test_check_config_example(example_toml, capsys):
    assert main(["check-config", "--config", example_toml]) == 0
    out, err = capsys.readouterr()
    assert '"backend": "simulator"' in out and '"tx_enabled": false' in out
    assert '"token_file": true' in out and "tokens.json" not in out          # paths shown only as set / not set
    assert "OK" in err


def test_check_config_demo_and_warning(tmp_path, capsys):
    assert main(["check-config", "--config", demo_config_path()]) == 0
    p = tmp_path / "phys.toml"
    p.write_text('[radio]\nbackend = "pluto"\ntx_enabled = true\n')
    assert main(["check-config", "--config", str(p)]) == 0
    assert "WARNING: radio.tx_enabled = true" in capsys.readouterr().err


def test_check_config_invalid(tmp_path, capsys):
    p = tmp_path / "bad.toml"
    p.write_text('[server]\nhost = "0.0.0.0"\n[security]\nauth_required = false\n')
    assert main(["check-config", "--config", str(p)]) == 2
    assert "INVALID" in capsys.readouterr().err


def _cfg(tmp_path) -> str:
    p = tmp_path / "gw.toml"
    p.write_text(f'[gateway]\ndata_dir = "{tmp_path / "data"}"\n')
    return str(p)


def test_token_create_list_revoke(tmp_path, capsys):
    cfg = _cfg(tmp_path)
    assert main(["token", "create", "alice", "--role", "admin", "--config", cfg]) == 0
    tok = capsys.readouterr().out.strip().splitlines()[0]
    path = tmp_path / "data" / "tokens.json"
    assert tok not in path.read_text()
    assert TokenStore(str(path)).check(tok) == {"name": "alice", "role": "admin"}
    assert main(["token", "list", "--config", cfg]) == 0
    assert capsys.readouterr().out.strip() == "alice\tadmin"
    assert main(["token", "revoke", "alice", "--config", cfg]) == 0
    assert capsys.readouterr().out.strip() == "revoked"
    assert TokenStore(str(path)).check(tok) is None
    assert main(["token", "revoke", "alice", "--config", cfg]) == 0
    assert capsys.readouterr().out.strip() == "no such token"


def test_migrate_and_backup(tmp_path, capsys):
    cfg = _cfg(tmp_path)
    assert main(["migrate", "--config", cfg]) == 0
    assert capsys.readouterr().out.strip() == f"schema {SCHEMA_VERSION}"
    out = str(tmp_path / "b.sqlite3")
    assert main(["backup", "--config", cfg, "--out", out]) == 0
    c = sqlite3.connect(out)
    assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    c.close()
    assert os.path.exists(out)

# SPDX-License-Identifier: MIT
"""HOST. gateway/deployment/oldsdr/m17gw (gw): what `rollback --start --database` does to a service that runs. systemd is a list here, nothing is installed."""
import importlib.machinery
import importlib.util
import json
import sqlite3

import pytest

UNIT = "m17link-gateway@dm32.service"


@pytest.fixture
def world(tree, tmp_path, monkeypatch):
    src = tree("gw") / "gateway/deployment/oldsdr/m17gw"
    if not src.exists():
        pytest.skip("no m17gw at this commit")
    monkeypatch.setenv("HOME", str(tmp_path))            # the tool keeps everything in ~/m17link
    tmp_path = tmp_path / "m17link"
    tmp_path.mkdir()
    monkeypatch.setattr("sys.dont_write_bytecode", True)
    ld = importlib.machinery.SourceFileLoader("m17gw_under_test", str(src))
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader("m17gw_under_test", ld))
    ld.exec_module(m)
    running, replaced = {UNIT}, []

    def sd(*a, timeout=60):
        if a[0] == "stop":
            running.discard(a[1])
        if a[0] in ("start", "restart"):
            running.add(a[1])
        return m.subprocess.CompletedProcess(a, 0 if a[0] != "is-active" or a[1] in running else 3, "active" if a[0] == "is-active" and a[1] in running else "", "")
    copy = m.shutil.copy2

    def copy2(a, b, **k):
        if str(b).endswith(".restoring"):
            replaced.append(sorted(running))
        return copy(a, b, **k)
    if hasattr(m, "refuses"):
        monkeypatch.setattr(m, "refuses", lambda *a: ("", None))       # there is no earlier program here that could be asked
    monkeypatch.setattr(m, "sd", sd)
    monkeypatch.setattr(m.shutil, "copy2", copy2)
    monkeypatch.setattr(m, "health", lambda *a: {"ok": True, "version": "x"})
    data = tmp_path / "data"
    data.mkdir()
    (tmp_path / "dm32-gateway.toml").write_text(f'[gateway]\ndata_dir = "{data}"\n')
    for n in ("one", "two"):
        (tmp_path / "releases" / f"m17link-vgw-{n}" / "lib").mkdir(parents=True)
    saved = tmp_path / "backups/b"
    saved.mkdir(parents=True)
    for f in (data / "gateway.sqlite3", saved / "gateway.sqlite3"):
        c = sqlite3.connect(f)
        c.executescript("CREATE TABLE messages(x); CREATE TABLE meta(key, value);")
        c.close()

    def go(before):
        m.point("m17link-vgw-two")
        m.STATE.write_text(json.dumps({"profile": "dm32", "release": "m17link-vgw-two",
                                       "before": {"release": before, "units": [UNIT], "backup": str(saved), "profile": "dm32"}}))
        m.rollback(*(True, True, False)[:m.rollback.__code__.co_argcount])
        return replaced
    return go


def test_the_database_is_restored_with_the_service_stopped(world):
    """The control: back to another release."""
    assert world("m17link-vgw-one") == [[]]


def test_the_database_is_restored_with_the_service_stopped_when_the_release_stays(world):
    """The same release was activated again (after a rollback, or as the first `activate --start` over it), then `rollback --start --database`. GW-12."""
    assert world("m17link-vgw-two") == [[]]

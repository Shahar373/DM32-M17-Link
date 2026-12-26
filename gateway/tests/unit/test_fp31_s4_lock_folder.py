# SPDX-License-Identifier: MIT
"""HOST. The gateway run as a user (the oldsdr unit) and the updater's service meet in one lock folder (S8-37)."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from m17link import devlock

pytestmark = pytest.mark.skipif(os.name != "posix", reason="/run")
DEPLOY = Path(__file__).parents[2] / "deployment"


def test_a_user_who_may_write_the_shared_folder_uses_it(tmp_path, monkeypatch):
    shared = tmp_path / "m17link"
    shared.mkdir()
    monkeypatch.delenv("M17LINK_RUN_DIR", raising=False)
    monkeypatch.setattr(devlock, "SHARED_RUN_DIR", str(shared))
    access = os.access
    monkeypatch.setattr(os, "access", lambda p, m, **k: False if str(p) == "/run" else access(p, m, **k))   # not root
    assert devlock.default_run_dir() == str(shared)
    monkeypatch.setattr(os, "access", lambda p, m, **k: False)                       # not in its group
    assert devlock.default_run_dir() != str(shared)
    shared.rmdir()
    monkeypatch.setattr(os, "access", lambda p, m, **k: False if str(p) == "/run" else access(p, m, **k))
    assert devlock.default_run_dir() != str(shared)                                  # not there, and not ours to make


def test_the_two_units_name_the_same_folder():
    """The updater's service has a /tmp of its own: it sees the gateway's locks only in the shared folder."""
    updater = (DEPLOY / "updater" / "m17link-updater.service").read_text()
    user = (DEPLOY / "oldsdr" / "m17link-gateway@.service").read_text()
    assert "PrivateTmp=yes" in updater and f"M17LINK_RUN_DIR={devlock.SHARED_RUN_DIR}" in updater
    assert not [x for x in user.splitlines() if x.startswith("Environment=M17LINK_RUN_DIR")]   # no other folder forced
    assert devlock.SHARED_RUN_DIR in user                                            # and what it takes is written there

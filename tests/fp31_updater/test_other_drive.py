# SPDX-License-Identifier: MIT
"""The program and its data on two Windows drives (S7-C4-1). ``ntpath`` stands in for Windows: HOST, not run on Windows."""
import ntpath
import os
from types import SimpleNamespace

import pytest

from m17link_updater import build, paths, service
from m17link_updater.errors import UpdateError

PROGRAM = "D:\\tools\\m17link\\updater\\m17link_updater\\service.py"
DATA = "C:\\Users\\x\\AppData\\Local\\M17Link"


def windows(monkeypatch, *modules):
    """These modules see Windows paths; nothing else does."""
    path = SimpleNamespace(**{n: getattr(ntpath, n) for n in ("join", "dirname", "commonpath", "normcase", "exists")})
    path.abspath = ntpath.normpath
    fake = SimpleNamespace(path=path, environ=os.environ)
    for m in modules:
        monkeypatch.setattr(m, "os", fake)


class Tool:
    pass


def test_the_updater_starts_with_its_data_on_another_drive(monkeypatch):
    windows(monkeypatch, service, paths)
    monkeypatch.setattr(service, "__file__", PROGRAM)
    monkeypatch.setattr(service.Controller, "_config", lambda self: {})
    for name in ("Store", "Registry", "Journal", "LocalLease", "Engine"):
        if hasattr(service, name):
            monkeypatch.setattr(service, name, lambda *a, **k: SimpleNamespace(recover_jobs=lambda: []))
    monkeypatch.setattr(service.lease, "LocalLease", lambda *a, **k: None) if hasattr(service, "lease") else None
    assert service.Controller(DATA, tool=Tool()).data_dir == DATA


def test_a_build_folder_on_another_drive_is_outside_the_repository(monkeypatch):
    windows(monkeypatch, build, paths)
    asked = []

    def run(args, cwd, env=None):
        asked.append(args[1])
        raise UpdateError("build_failed", "far enough")
    with pytest.raises(UpdateError, match="build_failed"):
        build.build("D:\\repo", "HEAD", "m17link-dedicated", "C:\\work", None, run=run)
    assert asked == ["rev-parse"]
    with pytest.raises(UpdateError, match="outside the repository"):
        build.build("D:\\repo", "HEAD", "m17link-dedicated", "D:\\repo\\work", None, run=run)


def test_the_same_folder_in_another_case_is_still_inside(monkeypatch):
    windows(monkeypatch, paths)
    assert paths.inside("d:\\REPO\\work", "D:\\repo") and not paths.inside("D:\\repository", "D:\\repo")

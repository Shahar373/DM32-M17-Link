# SPDX-License-Identifier: MIT
"""Independent FP3 review tests. They read the reviewed commits from worktrees made by setup.sh, never this branch's own files.

A test marked `finding("F-xx")` states the behaviour the reviewer expects and is a strict xfail: it documents an open defect,
and fails the run (XPASS) as soon as the defect is gone, so the finding can be closed. `on=("base",)`: only that commit has it, the others must pass."""
import os
import pathlib

import pytest

HERE = pathlib.Path(__file__).resolve().parent
WT = pathlib.Path(os.environ.get("FP3_WT", HERE / "_wt"))


@pytest.fixture(scope="session")
def tree():
    def get(name):
        p = WT / name
        if not (p / ".git").exists():
            pytest.skip(f"worktree {p} missing: run review/fp3/setup.sh")
        return p
    return get


def pytest_configure(config):
    config.addinivalue_line("markers", "finding(id, on=None): expected behaviour that a reviewed commit does not have")


def pytest_collection_modifyitems(items):
    for it in items:
        m = it.get_closest_marker("finding")
        on = m and m.kwargs.get("on")                    # the commits that still have it: elsewhere the same test must pass
        if m and (on is None or set(on) & set(map(str, getattr(it, "callspec", it).params.values()))):
            it.add_marker(pytest.mark.xfail(strict=True, raises=(AssertionError, pytest.fail.Exception), reason=f"open finding {m.args[0]}"))

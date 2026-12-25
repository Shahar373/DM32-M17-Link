# SPDX-License-Identifier: MIT
"""The SDK's package list covers every sub-package in the tree: an installed SDK is not smaller than the checkout."""
import fnmatch
from pathlib import Path

import pytest

SDK = Path(__file__).resolve().parents[2] / "host/sdk/python"


def test_every_sub_package_is_packaged():
    tomllib = pytest.importorskip("tomllib", reason="Python 3.11 and newer")
    conf = tomllib.loads((SDK / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["setuptools"]
    rules = conf["packages"]["find"]["include"]
    here = {".".join(p.parent.relative_to(SDK).parts) for p in (SDK / "m17link").rglob("__init__.py")}
    assert "m17link.domain" in here
    assert not [p for p in here if not any(fnmatch.fnmatch(p, r) for r in rules)]

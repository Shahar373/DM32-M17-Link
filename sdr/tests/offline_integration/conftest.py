# SPDX-License-Identifier: MIT
"""Make the real Gateway and DATA ONLY packages importable (read only) so the ``test_real_*`` tests run in the SDR CI
instead of being skipped for want of a path. A package that is genuinely missing still skips its tests (never a
substitute)."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
for p in (ROOT / "host" / "sdk" / "python", ROOT / "gateway", ROOT / "datavoice"):
    if p.is_dir() and str(p) not in sys.path:
        sys.path.append(str(p))


def pytest_collection_modifyitems(config, items):
    """``M17LINK_REQUIRE_REAL=1`` (set by the composite integration environment): tests of this package may not be skipped."""
    import os
    if os.environ.get("M17LINK_REQUIRE_REAL") == "1":
        import pytest
        for it in items:
            for m in list(it.iter_markers("skip")) + list(it.iter_markers("skipif")):
                if "offline_integration" in str(it.fspath):
                    raise pytest.UsageError(f"{it.nodeid}: skip marker present while M17LINK_REQUIRE_REAL=1")


def pytest_runtest_makereport(item, call):
    import os
    if os.environ.get("M17LINK_REQUIRE_REAL") == "1" and call.when in ("setup", "call") and call.excinfo is not None:
        import pytest
        if call.excinfo.errisinstance(pytest.skip.Exception):
            raise AssertionError(f"{item.nodeid} was skipped while M17LINK_REQUIRE_REAL=1: {call.excinfo.value}")


def _install_no_silent_skip():
    """With ``M17LINK_REQUIRE_REAL=1`` a missing real package is an ImportError at collection (a failure), never a skip."""
    import os
    if os.environ.get("M17LINK_REQUIRE_REAL") != "1":
        return
    import importlib
    import pytest

    def strict_importorskip(modname, *a, **k):
        return importlib.import_module(modname)
    pytest.importorskip = strict_importorskip


_install_no_silent_skip()

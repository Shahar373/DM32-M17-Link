# SPDX-License-Identifier: MIT
"""Locate the repository's sibling packages when they are not installed.

From a checkout the gateway reuses ``sdr/m17link_sdr``, ``station_map/m17link_station_map``,
``gateway/m17link_gateway`` and ``host/sdk/python/m17link`` in place. An installed gateway (deployment/) ships them
under ``/opt/m17link-gateway/current/vendor``; ``M17LINK_VGW_VENDOR`` can name another directory. Nothing is
downloaded and nothing is copied at run time.
"""
from __future__ import annotations

import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))

_CANDIDATES = {
    "m17link": [os.path.join(REPO, "host", "sdk", "python")],
    "m17link_sdr": [os.path.join(REPO, "sdr")],
    "m17link_station_map": [os.path.join(REPO, "station_map")],
    "m17link_gateway": [os.path.join(REPO, "gateway")],
    # Session 4 voice / DATA ONLY modules (PR #39): present in a checkout once merged; the engine stays optional
    "m17link_dv": [os.path.join(REPO, "datavoice")],
    # HD DATA prototype (simulation only, optional, not shipped in a deployment)
    "m17link_hd": [os.path.join(REPO, "hddata")],
}


def _add(pkg: str) -> None:
    if importlib.util.find_spec(pkg) is not None:
        return
    dirs = list(_CANDIDATES.get(pkg, []))
    vendor = os.environ.get("M17LINK_VGW_VENDOR")
    if vendor:
        dirs.insert(0, vendor)
    for d in dirs:
        if os.path.isdir(os.path.join(d, pkg)):
            sys.path.append(d)
            return


for _p in _CANDIDATES:
    _add(_p)

# the native core library built in the repository (cmake --build build --target m17link_core)
if "M17LINK_LIB" not in os.environ:
    for _c in ("build/core/libm17link.so", "build/libm17link.so"):
        _f = os.path.join(REPO, _c)
        if os.path.exists(_f):
            os.environ["M17LINK_LIB"] = _f
            break


def have(pkg: str) -> bool:
    try:
        return importlib.util.find_spec(pkg) is not None
    except (ImportError, ValueError):
        return False


def copies(pkg: str, path: list[str] | None = None) -> list[str]:
    """Every directory on ``path`` (default ``sys.path``) that holds a ``pkg`` package. SDR handoff G7: exactly one
    m17link_sdr may be installed, vendored or pip, never both, or the copy that wins depends on sys.path order."""
    found: list[str] = []
    for d in path if path is not None else sys.path:
        d = os.path.realpath(d or os.getcwd())
        if os.path.isfile(os.path.join(d, pkg, "__init__.py")) and d not in found:
            found.append(d)
    return found

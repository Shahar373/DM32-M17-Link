# SPDX-License-Identifier: MIT
"""Shared fixtures for the vehicle gateway (m17link_vgw) test suite.

Every test runs without hardware, RF, Telegram or Internet:

* ``_no_network`` (autouse): the Internet reachability probe is replaced by a fake that reports "online", and any
  attempt to resolve or connect to a non-loopback address raises, so a test can never reach the Internet.
* ``make_cfg``: a validated :class:`~m17link_vgw.config.Config` with a ``tmp_path`` data directory and test-friendly
  timings (no 1 s TX gap, simulator time scale 100).
* ``helpers`` live in ``fixtures/vgw_fakes.py`` (fake radio backends, fake ``adi`` module, waiting helpers).
"""
from __future__ import annotations

import logging
import os
import socket
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "fixtures"))

import m17link_vgw  # noqa: E402,F401  (puts the repository's sibling packages on sys.path)
from m17link_vgw.config import load  # noqa: E402

GATEWAY_DIR = os.path.dirname(HERE)
EXAMPLE_TOML = os.path.join(GATEWAY_DIR, "vgw", "m17link_vgw", "config", "example.toml")

_LOCAL = {"localhost", "127.0.0.1", "::1", "testserver", None, ""}


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    from m17link_vgw.services import system

    async def fake_probe(host, port, timeout=3.0):
        return True, 1.0, "fake probe (tests never use the network)"

    monkeypatch.setattr(system, "tcp_probe", fake_probe)

    real_connect, real_connect_ex, real_gai = socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo

    def _check(addr):
        if isinstance(addr, tuple) and addr and addr[0] not in _LOCAL:
            raise OSError(f"network access is disabled in the gateway tests ({addr[0]})")

    def connect(self, addr):
        _check(addr)
        return real_connect(self, addr)

    def connect_ex(self, addr):
        _check(addr)
        return real_connect_ex(self, addr)

    def getaddrinfo(host, *a, **kw):
        if host not in _LOCAL:
            raise socket.gaierror(f"name resolution is disabled in the gateway tests ({host})")
        return real_gai(host, *a, **kw)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    yield


@pytest.fixture(autouse=True)
def _private_lock_dir(tmp_path, monkeypatch):
    """Device locks (m17link.devlock) go to a per-test directory, never /run/m17link (K17)."""
    monkeypatch.setenv("M17LINK_RUN_DIR", str(tmp_path / "run-locks"))


@pytest.fixture(autouse=True, scope="session")
def _quiet_logs():
    logging.getLogger("m17link_vgw").setLevel(logging.CRITICAL)
    yield


def _merge(a: dict, b: dict) -> dict:
    out = dict(a)
    for k, v in b.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


@pytest.fixture
def make_cfg(tmp_path):
    """``make_cfg(**sections)`` -> Config. Sections are merged over the test defaults."""
    def _make(sub: str = "gw", **sections):
        base = {"gateway": {"data_dir": str(tmp_path / sub), "callsign": "GW1TST",
                            "latitude": 31.8969, "longitude": 35.0095},
                "radio": {"min_tx_gap_s": 0.1},
                "simulation": {"time_scale": 100.0},
                "telegram": {"enabled": False}}
        return load(None, _merge(base, sections))
    return _make


@pytest.fixture
def example_toml():
    return EXAMPLE_TOML

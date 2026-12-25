# SPDX-License-Identifier: MIT
"""FP3.1 S4-6: a broken link is not an absent lock directory. HOST: real links and lock files; no port is opened."""
from __future__ import annotations

import os

import pytest

from m17link import lease, portlock
from m17link.devlock import DeviceBusy, holder, key_for, lock_path
from m17link_vgw.core.radio_lease import RadioLease
from m17link_vgw.radio import devlocks

pytestmark = [pytest.mark.integration, pytest.mark.skipif(os.name != "posix", reason="symbolic links")]
PORT, KEY = "/dev/ttyFAKE0", key_for("/dev/ttyFAKE0")


@pytest.fixture(params=["the_folder", "a_parent"])
def broken(request, tmp_path):
    link = tmp_path / "dangling"
    link.symlink_to(tmp_path / "nowhere")
    return str(link if request.param == "the_folder" else link / "run")


@pytest.fixture
def shared(tmp_path, monkeypatch):
    d = tmp_path / "shared"
    d.mkdir()
    monkeypatch.setenv("M17LINK_RUN_DIR", str(d))
    monkeypatch.setattr(portlock, "GATEWAY_LOCK_DIRS", ())
    return str(d)


def unchanged(shared, tmp_path):
    return holder(lock_path(shared, KEY)) is None and not (tmp_path / "nowhere").exists()


def test_it_counts_as_there_and_a_plain_absence_does_not(broken, tmp_path):
    assert portlock.present(broken)
    assert not portlock.present(str(tmp_path / "nothing")) and not portlock.present(str(tmp_path / "nothing" / "run"))


def test_a_known_folder(broken, shared, tmp_path, monkeypatch):
    monkeypatch.setattr(portlock, "GATEWAY_LOCK_DIRS", (broken,))
    with pytest.raises(DeviceBusy, match="dangling"):
        portlock.take_port(PORT)
    with pytest.raises(DeviceBusy, match="dangling"):
        with lease.hold_port(PORT, "manual", "x", wait_s=0):
            raise AssertionError("got the port")
    assert unchanged(shared, tmp_path)


def test_a_managed_folder(broken, shared, tmp_path):
    for kw in ({"run_dir": broken, "generation": 2}, {"run_dir": shared, "extra_lock_dirs": [broken], "generation": 2}):
        with pytest.raises(DeviceBusy, match="dangling"):
            with lease.hold_port(PORT, "updater", "u", wait_s=0, **kw):
                raise AssertionError("got the port")
    assert unchanged(shared, tmp_path)


def test_a_configured_folder_of_the_gateway(broken, shared, tmp_path, make_cfg):
    cfg = make_cfg("link", radio={"backend": "dm32", "extra_lock_dirs": [broken],
                                  "dm32": {"port": PORT, "lock_dir": shared}})
    claim = devlocks.Claim(cfg)
    assert "dangling" in claim.take() and claim.held == []
    lending = RadioLease.__new__(RadioLease)                      # only what _extra_dirs reads
    lending.cfg, lending.info = cfg, {"lock_dir": shared}
    assert lending._extra_dirs() == [broken]                      # the requester is told of it, and refuses in turn
    assert unchanged(shared, tmp_path)

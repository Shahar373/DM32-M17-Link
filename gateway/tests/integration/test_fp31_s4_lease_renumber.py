# SPDX-License-Identifier: MIT
"""SIMULATION. The cable comes back under another device number while a lease is open: the lease follows it when
nobody holds the old or the new lock, and stays where it is when that is not certain (S8-36)."""
from __future__ import annotations

import asyncio
import os

import pytest
from vgw_fakes import wait_for

from m17link import lease as sidecar
from m17link.devlock import DeviceLock, key_for
from test_fp31_s4_lease import Rig

pytestmark = [pytest.mark.integration, pytest.mark.skipif(os.name != "posix", reason="a link to a device name")]


class Linked(Rig):
    """The configured port is a name under by-id that points at ttyUSB<n>."""

    def __init__(self, make_cfg, tmp_path):
        self.devices = tmp_path
        for n in (0, 1):
            (tmp_path / f"ttyUSB{n}").write_text("")
        self.port = str(tmp_path / "usb-radio")
        os.symlink(tmp_path / "ttyUSB0", self.port)
        super().__init__(make_cfg, tmp_path, radio={"backend": "dm32", "tx_enabled": True, "min_tx_gap_s": 0.1,
                                                    "extra_lock_dirs": [],
                                                    "dm32": {"port": self.port, "lock_dir": str(tmp_path / "locks")}})

    def replug(self, n):
        if os.path.lexists(self.port):
            os.remove(self.port)
        if n is not None:
            os.symlink(self.devices / f"ttyUSB{n}", self.port)


async def test_a_returned_lease_follows_the_cable_to_its_new_number(make_cfg, tmp_path):
    async with Linked(make_cfg, tmp_path) as r:
        lease = r.gw.lease
        await lease.release("updater", "firmware update", by="a")
        with sidecar.hold_port(r.port, "updater", "write", run_dir=r.dir, wait_s=2.0):
            await wait_for(lambda: lease.state == "held", timeout=5, what="held")
        await wait_for(lambda: lease.state == "returned", timeout=5, what="returned")
        r.replug(1)
        await wait_for(lambda: lease.snapshot()["key"] == "ttyUSB1", timeout=5, what="the new key")
        assert lease.snapshot()["key"] == key_for(r.port) and lease.state == "returned"
        with sidecar.hold_port(r.port, "updater", "recover", run_dir=r.dir, wait_s=2.0):   # the recovery job
            await wait_for(lambda: lease.state == "held", timeout=5, what="held again")
        await wait_for(lambda: lease.state == "returned", timeout=5, what="returned again")
        await lease.resume(1, by="a")
        assert lease.state == "gateway"


async def test_an_unclear_case_stays_as_it_was(make_cfg, tmp_path):
    async with Linked(make_cfg, tmp_path) as r:
        lease = r.gw.lease
        await lease.release("updater", "u", by="a")
        holder = DeviceLock(r.dir, "ttyUSB0", "m17link-updater").acquire()
        await wait_for(lambda: lease.state == "held", timeout=5, what="held")
        r.replug(1)                                            # replugged while the old lock is still held
        await asyncio.sleep(1.5)
        assert (lease.snapshot()["key"], lease.state) == ("ttyUSB0", "held")
        r.replug(None)                                         # no cable at all
        holder.release()
        await asyncio.sleep(1.5)
        assert (lease.snapshot()["key"], lease.state) == ("ttyUSB0", "returned")
        other = DeviceLock(r.dir, "ttyUSB1", "m17link-sdr").acquire()
        r.replug(1)                                            # somebody else has the new number
        await asyncio.sleep(1.5)
        assert lease.snapshot()["key"] == "ttyUSB0"
        other.release()


async def test_the_lease_does_not_follow_while_the_old_lock_is_held(make_cfg, tmp_path):
    """The holder is seen at the old number before the watcher has noticed it (S8-72): asked in that moment."""
    async with Linked(make_cfg, tmp_path) as r:
        lease = r.gw.lease
        await lease.release("updater", "u", by="a")
        holder = DeviceLock(r.dir, "ttyUSB0", "m17link-updater").acquire()
        r.replug(1)
        assert lease.state != "held"                           # not observed yet: only the lock itself can say
        lease._follow_the_port()
        assert lease.snapshot()["key"] == "ttyUSB0"
        holder.release()
        lease._follow_the_port()
        assert lease.snapshot()["key"] == "ttyUSB1"            # the check above could fail


async def test_a_lease_nobody_claimed_does_not_resume_on_another_number(make_cfg, tmp_path):
    async with Linked(make_cfg, tmp_path) as r:
        lease = r.gw.lease
        await lease.release("updater", "u", by="a", claim_within_s=2, resume_if_unclaimed=True)
        r.replug(1)
        await asyncio.sleep(3.0)
        assert lease.state == "returned" and r.be.state == "stopped"        # what happened there is not known

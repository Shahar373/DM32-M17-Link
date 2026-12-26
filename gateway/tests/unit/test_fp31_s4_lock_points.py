# SPDX-License-Identifier: MIT
"""HOST / SIMULATION (a pty, never a radio). S8-38: a lock folder that could not be made is tried again, and a lease
change is on the disk before it is answered."""
from __future__ import annotations

import asyncio
import os

import pytest
from vgw_fakes import wait_for

from m17link import devlock, portlock
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.storage import Database

pytest.importorskip("serial")
pytestmark = pytest.mark.skipif(os.name != "posix", reason="a pty")


async def test_a_lock_folder_that_failed_at_start_is_tried_again(make_cfg, tmp_path):
    import pty
    import tty
    m, s = pty.openpty()
    tty.setraw(s)
    port, folder = os.ttyname(s), tmp_path / "locks"
    folder.write_text("in the way")
    cfg = make_cfg("folder", radio={"backend": "dm32", "extra_lock_dirs": [],
                                    "dm32": {"port": port, "lock_dir": str(folder)}}, field={"station": "4X1ABC"})
    gw = Gateway(cfg)
    await gw.start()
    try:
        await asyncio.sleep(1.0)
        folder.unlink()
        path = devlock.lock_path(str(folder), portlock.port_key(port))
        await wait_for(lambda: devlock.holder(path), timeout=20, what="the port opened and locked")
    finally:
        await gw.stop()
        os.close(m)
        os.close(s)


async def test_a_lease_change_is_written_through(make_cfg, tmp_path, monkeypatch):
    seen = []
    real = Database.kv_set

    def kv_set(self, key, value):
        seen.append((key, self.conn.execute("PRAGMA synchronous").fetchone()[0]))
        real(self, key, value)

    monkeypatch.setattr(Database, "kv_set", kv_set)
    gw = Gateway(make_cfg("sync"))
    gw.lease._persist()
    assert [v for k, v in seen if k == "radio.lease"][-1] == 2                  # FULL
    assert gw.db.conn.execute("PRAGMA synchronous").fetchone()[0] == 1          # and NORMAL again for the rest
    gw.db.close()

# SPDX-License-Identifier: MIT
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for p in (os.path.join(ROOT, "gateway"), os.path.join(ROOT, "host", "sdk", "python")):
    if p not in sys.path:
        sys.path.insert(0, p)

from m17link_gateway import config as C  # noqa: E402
from m17link_gateway.core import GatewayCore, wait_until  # noqa: E402


def make_cfg(tmp, **over):
    d = {"gateway": {"data_dir": str(tmp), "callsign": "4X1GW"},
         "simulation": {"stations": ["4X1AAA", "4X1BBB"], "seed": 7}}
    for k, v in over.items():
        d.setdefault(k, {}).update(v)
    return C.from_dict(d)


class Harness:
    """A gateway driven step by step (no pump thread): deterministic order, bounded waits."""

    def __init__(self, tmp, **over):
        self.tmp = tmp
        self.cfg = make_cfg(tmp, **over)
        self.core = GatewayCore(self.cfg)

    def until(self, fn, timeout=5.0):
        return wait_until(fn, timeout, step=self.core.step, interval=0.002)

    def connected(self):
        assert self.until(lambda: self.core.radio.connected), "simulated radio did not connect"

    def state(self, mid):
        return self.core.get_message(mid)["state"]

    def restart(self, **over):
        """Stop and start again on the same data directory (a new simulated world: the stations start afresh)."""
        self.core.stop()
        if over:
            self.cfg = make_cfg(self.tmp, **over)
        self.core = GatewayCore(self.cfg)
        return self.core

    def close(self):
        try:
            self.core.stop()
        except Exception:  # noqa: BLE001
            pass


@pytest.fixture
def gw(tmp_path):
    h = Harness(tmp_path)
    yield h
    h.close()

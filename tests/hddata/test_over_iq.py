# SPDX-License-Identifier: MIT
"""SYNTHETIC. The whole stack with real samples in the middle: station - raw interface - modulator - noise - DM32 receiver model - 4-bit soft
values - raw interface - station."""
import sys

import numpy as np
import pytest
from conftest import ROOT

pytest.importorskip("scipy")
sys.path.insert(0, str(ROOT / "hddata/bench"))
from iqmodel import quantise, soft  # noqa: E402
from m17link_hd import objects as O  # noqa: E402
from m17link_hd import sim  # noqa: E402
from m17link_hd import wire as W  # noqa: E402


class IqWorld(sim.World):
    """No loss table: every burst goes through IQ samples at self.cn0."""
    cn0 = 60.0

    def _reach(self, a, b, token, frames):
        s = soft(frames, self.cn0, self.np_rng)
        rid = b.rx_start()
        for i, (kind, L) in enumerate(s):
            self.at(.04 * (i + 2), lambda i=i, k=kind, L=L: b.rx_frame(rid, i, k, quantise(L, 4)))
        self.at(token[1] - self.now, lambda: b.rx_end(rid, len(frames)))


@pytest.mark.parametrize("mcs,cn0,size", [(1, 45.5, 600), (2, 46.5, 1500), (3, 47.0, 3000), (3, 60.0, 3000)])
def test_transfer(mcs, cn0, size):
    w = IqWorld(seed=mcs)
    w.cn0 = cn0
    a, b = w.station(11, mcs=mcs), w.station(22)
    w.run(60)
    o = O.file("x.bin", np.random.default_rng(1).bytes(size))
    a.send(22, o)
    w.settle(a, b)
    t = a.transfers()[0]
    assert t["state"] == "DELIVERED" and O.unpack(b.inbox()[0]["data"]) == o
    assert (t["repeats"] == 0) if cn0 == 60 else True


def test_limiting_soft_values_helps():
    """Measured in results/soft_bits.json: FM clicks give large soft values that are wrong."""
    m = W.Data(1, 2, 9, 1, 0, 88, 88 * 18, 7, {i: bytes([i] * 18) for i in range(88)})
    s = soft(W.encode(m), 45, np.random.default_rng(3))
    head = [(1, W.hard_llr(f.coded)) for f in W.encode(m)[:2]]
    plain, limited = (len(W.decode_burst(head + [(k, quantise(x, *q)) for k, x in s[2:]], 2).frames) for q in ((0, 0), (4, .5)))
    assert limited > 80 and limited > plain + 10, (plain, limited)

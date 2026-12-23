# SPDX-License-Identifier: MIT
"""A whole HD DATA transfer through modulated samples, noise and the DM32 receiver model, in both directions."""
import random

import numpy as np
import pytest
from hdlab import airlink, arq, hdrx
from hdlab.wave import Wave, add_noise, modulate

W = Wave("chip", 4800, 4, 2400, "rrc", .2, osr=10)
A, B, WHO = 0x1111, 0x2222, {0x1111: "A", 0x2222: "B"}


def air(m, dst, src, cn0, g):
    z = np.concatenate([np.zeros(2000), modulate(airlink.to_symbols(m, dst, src), W), np.zeros(2000)])
    return airlink.from_events(hdrx.Receiver(rx="dm32").decode(add_noise(z, 48000, cn0, g)), dst, WHO)


@pytest.mark.parametrize("mcs,cn0,size", [(1, 47.0, 700), (2, 47.5, 2700), (3, 60.0, 3100)])
def test_transfer_over_iq(mcs, cn0, size):
    g, d = np.random.default_rng(mcs), random.Random(3).randbytes(size)
    t, r, now = arq.Sender("A", d, 0x1234, mcs), arq.Receiver("B"), 0.
    while (m := t.next(now)) is not None:
        now += m.air + .15
        q = air(m, B, A, cn0, g)
        a = r.on(q, now) if q else None
        if a:
            now += a.air + .15
            if (q := air(a, A, B, cn0, g)):
                t.on_ack(q, now)
    assert t.state == arq.DELIVERED and r.delivered == [d]
    if mcs == 2:
        assert 0 < t.stats["repeats"] < len(t.chunks)               # noise lost some frames and only those were sent again


def test_a_burst_for_someone_else_is_ignored():
    m = arq.Sender("A", b"hello", 1).next(0)
    g = np.random.default_rng(1)
    z = add_noise(np.concatenate([np.zeros(2000), modulate(airlink.to_symbols(m, 0x3333, A), W), np.zeros(2000)]), 48000, 60, g)
    ev = hdrx.Receiver().decode(z)
    assert ev and airlink.from_events(ev, B, WHO) is None

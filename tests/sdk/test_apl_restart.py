# SPDX-License-Identifier: MIT
"""HOST, SIMULATION. APL: a sender that starts again with a number that the receiver remembers (finding APL-01 of the FP3 review)."""
import struct

import pytest

from m17link import apl as A
from m17link import bearer as B

KW = {"ack_timeout": 0.1, "tick": 0.001}


def inbox(ep):
    out = []
    while (m := ep.receive(0.2)) is not None:
        out.append(m.data)
    return out


@pytest.mark.parametrize("lose_first", [False, True])
@pytest.mark.parametrize("texts", [("before", "after!"), ("b" * 400, "a" * 400), ("b" * 400, "a" * 90), ("same" * 90, "same" * 90)])
def test_never_delivered_for_a_message_that_was_dropped(texts, lose_first):
    a, b = B.SimBearer.pair("AB1CD", "N0PEER", mtu=120)
    a.open(), b.open()
    eb = A.Endpoint(b, "N0PEER", **KW)
    eb.recent = 0                                                   # as if a minute had passed
    e1 = A.Endpoint(a, "AB1CD", seed=5, **KW)
    m = e1.send("N0PEER", texts[0].encode())
    assert m.wait(3) and m.state.value == "delivered"
    e1.close()
    if lose_first:                                                  # the first fragment, the only one with the checksum, is lost once
        deliver, lost = b._deliver, []

        def gate(d):
            p = d.payload
            if not lost and p[0] & 15 == A.T_DATA and struct.unpack(">H", p[4:6])[0] == 0:
                lost.append(1)
                return
            deliver(d)
        b._deliver = gate
    e2 = A.Endpoint(a, "AB1CD", seed=5, **KW)
    m = e2.send("N0PEER", texts[1].encode())
    m.wait(5)
    got = inbox(eb)
    for x in (e2, eb, a, b):
        x.close()
    assert m.state.value == "delivered"
    assert got == [t.encode() for t in dict.fromkeys(texts)]        # the same bytes under the same number are one message, shown once

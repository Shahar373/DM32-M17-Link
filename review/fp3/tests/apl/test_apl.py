# SPDX-License-Identifier: MIT
"""HOST, SIMULATION: APL, the acknowledged messages of the SDK (m17link.apl), and its handheld subset (firmware/apps/m17l_aplmin.c), both ways."""
import ctypes
import random
import subprocess
import sys
import time

import pytest

HERE = __file__.rsplit("/", 1)[0]


@pytest.fixture(scope="module", params=["hdlab", "cand"])
def sdk(tree, request):
    p = str(tree(request.param) / "host/sdk/python")
    for m in [m for m in sys.modules if m.split(".")[0] == "m17link"]:
        del sys.modules[m]
    sys.path.insert(0, p)
    from m17link import apl, bearer
    sys.path.remove(p)
    assert apl.__file__.startswith(p)
    yield apl, bearer


@pytest.fixture
def pair(sdk):
    A, B = sdk
    made = []

    def make(channel=None, own="AB1CD", peer="N0PEER", mtu=120, **kw):
        a, b = B.SimBearer.pair(own, peer, B.SimChannel(**(channel or {})), mtu=mtu)
        a.open(), b.open()
        kw = {"ack_timeout": 0.06, "max_retries": 4, "tick": 0.001, **kw}
        made.extend((A.Endpoint(a, own, seed=1, **kw), A.Endpoint(b, peer, seed=2, **kw), a, b))
        return made[-4:]
    yield make
    for x in made:
        x.close()


def inbox(ep):
    out = []
    while (m := ep.receive(0.05)) is not None:
        out.append(m)
    return out


@pytest.mark.parametrize("seed", range(6))
def test_both_ways_at_once_through_a_bad_channel(pair, seed):
    """25 % lost, 10 % twice, 10 % damaged. Each message arrives whole and once, and DELIVERED is only said of one that did."""
    ea, eb, _, _ = pair({"loss": .25, "duplicate": .1, "corrupt": .1, "seed": 100 + seed}, max_retries=25)
    r = random.Random(seed)
    want = {}
    for i in range(12):
        for ep, dst in ((ea, "N0PEER"), (eb, "AB1CD")):
            d = r.randbytes(r.choice((1, 90, 300, 1500)))
            want[ep, i] = (d, ep.send(dst, d))
    for d, m in want.values():
        m.wait(20)
    got = {ea: [m.data for m in inbox(eb)], eb: [m.data for m in inbox(ea)]}
    for (ep, _), (d, m) in want.items():
        assert got[ep].count(d) <= 1 or len(d) == 1
        if m.state.value == "delivered":
            assert d in got[ep]
    assert sum(m.state.value == "delivered" for _, m in want.values()) >= 22


@pytest.mark.finding("APL-01", on=("hdlab",))
def test_a_restarted_sender_is_never_told_delivered_for_a_lost_message(sdk):
    """A program that starts again draws a new first id (16 bits). If it falls among the last 256 ids of that peer, the receiver takes the new
    messages for repeats: it drops them and answers COMPLETE. The handheld's version compares the CRC-32 and does not (next test)."""
    A, B = sdk
    a, b = B.SimBearer.pair("AB1CD", "N0PEER", mtu=120)
    a.open(), b.open()
    kw = {"ack_timeout": 0.1, "tick": 0.001}
    eb = A.Endpoint(b, "N0PEER", **kw)
    e1 = A.Endpoint(a, "AB1CD", seed=5, **kw)
    first = e1.send_text("N0PEER", "before the restart")
    assert first.wait(3) and first.state.value == "delivered"
    e1.close()
    e2 = A.Endpoint(a, "AB1CD", seed=5, **kw)            # the same id again: 1 in 65,536 for one id, about 1 in 128 for a used range
    second = e2.send_text("N0PEER", "after the restart")
    second.wait(3)
    texts = [m.text for m in inbox(eb)]
    for x in (e2, eb, a, b):
        x.close()
    assert "after the restart" in texts or second.state.value != "delivered"


def test_a_transfer_that_makes_no_progress_ends(pair):
    """One fragment never gets through (its length, an interferer, a damaged decoder), its neighbours do. The sender must not repeat
    itself for as long as the far end answers its questions."""
    ea, eb, a, b = pair(max_retries=4)
    deliver = b._deliver
    b._deliver = lambda d: None if d.payload[0] & 15 == 1 and d.payload[4:6] == b"\0\1" else deliver(d)
    m = ea.send("N0PEER", bytes(300))
    m.wait(3)
    n = ea.stats.wire_packets_sent
    print("transmissions in 3 s:", n, m.state)
    assert m.state.value == "failed" and n < 20


def test_receive_only_and_never_do_not_transmit(pair):
    for kw in ({"rx_only": True}, {"ack_mode": "never"}):
        ea, eb, a, b = pair(max_retries=2)
        eb.rx_only, eb.ack_mode = kw.get("rx_only", False), kw.get("ack_mode", "auto")
        m = ea.send_text("N0PEER", "hello")
        assert m.wait(5) and m.state.value == "failed"      # not DELIVERED: nobody said so
        assert [x.text for x in inbox(eb)] == ["hello"] and b.stats.submitted == 0


# ---- the handheld's C code against the computer's Python code -----------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def c(tree, tmp_path_factory):
    out = tmp_path_factory.mktemp("apl") / "apl.so"
    f = tree("fulldx") / "firmware/apps"
    subprocess.run(["gcc", "-O1", "-g", "-shared", "-fPIC", "-Wall", "-Werror", "-DM17L_DATAONLY=1", f"-I{f}", f"{HERE}/apl_shim.c", str(f / "m17l_aplmin.c"), "-o", str(out)], check=True)
    return ctypes.CDLL(str(out))


class Handheld:
    """Drives the C module as its caller must: fragments, then a query after silence."""
    def __init__(self, c, slot):
        self.c, self.i, self.now, self.got = c, slot, 1000, []
        c.s_rx_init(slot)

    def rx(self, p):
        self.now += 10
        ack, msg = ctypes.create_string_buffer(64), ctypes.create_string_buffer(2048)
        al, ml = ctypes.c_int(), ctypes.c_int()
        r = self.c.s_rx(self.i, 0x1234, self.now, bytes(p), len(p), ack, ctypes.byref(al), msg, ctypes.byref(ml))
        if r == 2:
            self.got.append(msg.raw[:ml.value])
        return ack.raw[:al.value]


@pytest.mark.parametrize("seed", range(4))
def test_computer_to_handheld(sdk, c, seed):
    """Python sends, C receives, 25 % of everything is lost in both directions."""
    A, B = sdk
    r = random.Random(seed)
    a, b = B.SimBearer.pair("AB1CD", "DM32A", mtu=120)
    a.open(), b.open()
    h = Handheld(c, 0)

    def rx(d):
        if r.random() < .25:
            return
        ack = h.rx(d.payload)
        if ack and r.random() >= .25:
            b.submit("AB1CD", ack)
    b._deliver = rx
    ep = A.Endpoint(a, "AB1CD", ack_timeout=0.05, tick=0.001, max_retries=30)
    sent = [r.randbytes(r.randrange(1, 1000)) for _ in range(15)]
    ms = [ep.send("DM32A", d) for d in sent]
    assert all(m.wait(15) and m.state.value == "delivered" for m in ms)
    for x in (ep, a, b):
        x.close()
    assert sorted(h.got) == sorted(sent)            # each once; the sender starts the next message while it waits for an answer


@pytest.mark.parametrize("seed", range(4))
def test_handheld_to_computer(sdk, c, seed):
    A, B = sdk
    r = random.Random(seed)
    a, b = B.SimBearer.pair("DM32A", "N0PEER", mtu=120)
    a.open(), b.open()
    acks = []
    a._deliver = lambda d: acks.append(d.payload)
    ep = A.Endpoint(b, "N0PEER", tick=0.001)
    sent = []
    for mid in range(15):
        d = r.randbytes(r.randrange(1, 1000))
        sent.append(d)
        n = c.s_tx(1, mid, d, len(d), 112)
        assert n > 0
        for _ in range(60):
            idx = (ctypes.c_uint16 * 64)()
            miss = c.s_missing(1, idx)
            if miss == 0:
                break
            for k in range(miss):
                buf = ctypes.create_string_buffer(900)
                ln = c.s_frag(1, idx[k], 1 | (2 if k == miss - 1 else 0), buf)
                if r.random() >= .25:
                    a.submit("N0PEER", buf.raw[:ln])
            time.sleep(0.03)
            while acks:
                p = acks.pop(0)
                if r.random() >= .25:
                    c.s_on_ack(1, p, len(p))
        assert c.s_missing(1, (ctypes.c_uint16 * 64)()) == 0
    got = [m.data for m in inbox(ep)]
    for x in (ep, a, b):
        x.close()
    assert got == sent


def test_the_handheld_tells_a_restarted_sender_from_a_repeat(c):
    h = Handheld(c, 0)
    for text in (b"before the restart", b"after the restart!"):
        n = c.s_tx(1, 77, text, len(text), 112)
        assert n == 1
        buf = ctypes.create_string_buffer(900)
        ln = c.s_frag(1, 0, 3, buf)
        h.rx(buf.raw[:ln])
    assert h.got == [b"before the restart", b"after the restart!"]


def test_random_bytes_do_no_harm(c):
    r = random.Random(3)
    h = Handheld(c, 0)
    for _ in range(100_000):
        p = bytearray(r.randbytes(r.randrange(0, 130)))
        if p and r.random() < .9:
            p[0] = 0x10 | r.randrange(1, 5)
        if len(p) > 8 and r.random() < .8:
            p[4:8] = bytes((0, r.randrange(4), 0, r.randrange(5)))
        h.rx(p)

# SPDX-License-Identifier: MIT
"""S8-22: with storing off, no position reaches the HD DATA store's files. SIMULATION, synthetic coordinates."""
import pytest
from m17link_hd import objects as O
from m17link_hd import sim
from m17link_hd.arq import DELIVERED
from m17link_hd.store import SMALL, Store

A, B = 11, 22
POS = O.position(31.951234, 35.054321, fix_time=1700000000, alt_m=812)
BODY = POS.pack()[-12:]


def files(folder):
    return b"".join(p.read_bytes() for p in folder.iterdir())


def stations(tmp_path, keep, link="strong"):
    w = sim.World(link, 1)
    sa, sb = (Store(tmp_path / f"{n}.sqlite", keep_positions=lambda src=None: keep[0]) for n in "ab")
    return w, w.station(A, sa), w.station(B, sb), sa, sb


@pytest.mark.parametrize("link", ["strong", "weak"])
def test_nothing_on_disk_and_everything_works(tmp_path, link):
    assert len(POS.pack()) <= SMALL
    w, a, b, sa, sb = stations(tmp_path, [False], link)
    w.run(60)
    a.send(B, POS)
    a.send(B, O.text("kept"))
    w.run(1)
    assert BODY not in files(tmp_path)                                           # also while it is on its way
    w.settle(a, b)
    assert [t["state"] for t in a.transfers()] == [DELIVERED] * 2
    got = b.inbox()
    assert [O.unpack(r["data"]) for r in got] == [POS, O.text("kept", object_id=got[1]["object_id"])]
    assert BODY not in files(tmp_path)
    a.send(B, POS)                                                               # the same object: still known, not shown twice
    w.settle(a, b)
    assert len(b.inbox()) == 2 and BODY not in files(tmp_path)
    sa.close(), sb.close()
    again = Store(tmp_path / "b.sqlite", keep_positions=lambda src=None: False)
    assert [O.unpack(r["data"]).kind_name for r in again.inbox()] == ["text"]    # gone, not invented
    again.close()
    w2 = sim.World("strong", 2)
    s = w2.station(A, Store(tmp_path / "a.sqlite", keep_positions=lambda src=None: False))
    assert [t["kind"] for t in s.transfers()] == ["text"]
    s.store.close()


def test_the_test_can_see_it_and_switching_off_deletes_nothing(tmp_path):
    keep = [True]
    w, a, b, sa, sb = stations(tmp_path, keep)
    w.run(60)
    a.send(B, POS)
    w.settle(a, b)
    assert BODY in files(tmp_path)
    keep[0] = False
    a.send(B, O.position(1.5, 2.5))
    w.settle(a, b)
    assert len(b.inbox()) == 2
    one = b.inbox()[1]["id"]
    assert sb.inbox_delete(one) and not sb.inbox_delete(one)
    sa.close(), sb.close()
    again = Store(tmp_path / "b.sqlite", keep_positions=lambda src=None: False)
    assert [O.unpack(r["data"]) for r in again.inbox()] == [POS]                 # what was stored before stays
    again.close()


def test_one_station_says_no_for_itself(tmp_path):
    asked = []
    w = sim.World("strong", 1)
    a = w.station(A, Store(tmp_path / "a.sqlite", keep_positions=lambda src=None: False))
    b = w.station(B, Store(tmp_path / "b.sqlite", keep_positions=lambda src=None: asked.append(src) or src != A))
    w.run(60)
    a.send(B, POS)
    w.settle(a, b)
    assert [O.unpack(r["data"]) for r in b.inbox()] == [POS] and BODY not in files(tmp_path)
    assert asked and set(asked) == {A}
    mine = O.position(1.5, 2.5)
    b.send(A, mine)                                                              # its own position: asked without a sender
    assert asked[-1] is None and mine.pack()[-12:] in files(tmp_path)
    a.store.close(), b.store.close()

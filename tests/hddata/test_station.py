# SPDX-License-Identifier: MIT
"""SIMULATION. Whole stations over the simulated raw interface and air: delivery, duplicates, restarts, refusals, contention."""
import json
import random

import pytest
from m17link_hd import objects as O
from m17link_hd import sim
from m17link_hd import wire as W
from m17link_hd.arq import CANCELLED, DELIVERED, INTERRUPTED, REJECTED, UNKNOWN, Limits
from m17link_hd.store import HELD, QUEUED, Store, StoreError

A, B, C = 11, 22, 33


def pair(link="strong", seed=1, sa=None, sb=None, **k):
    w = sim.World(link, seed)
    return w, w.station(A, sa, **k), w.station(B, sb)


def one(s):
    return s.transfers()[-1]


def blob(n, seed=1):
    return O.file("x.bin", random.Random(seed).randbytes(n))


@pytest.mark.parametrize("link", list(sim.LINKS))
def test_every_kind_over_every_link(link):
    from m17link.telemetry import devtel
    from m17link_hd import voice as V
    w, a, b = pair(link)
    w.run(60)                                                               # a receiver that has just started cannot prove what it did not hear
    objs = [O.text("שלום"), O.position(32, 34, fix_time=1700000000), O.telemetry(devtel.DT1(battery_pct=50)), blob(6000),
            O.voice_message(V.Recording(V.IMBE, tuple(bytes([i % 256] * 11) for i in range(250)), True)),
            O.voice_message(V.Recording(V.OPUS_8, tuple(bytes([i % 256] * 20) for i in range(150)), True))]
    for o in objs:
        a.send(B, o)
    w.settle(a, b)
    assert [t["state"] for t in a.transfers()] == [DELIVERED] * 6
    assert [O.unpack(r["data"]) for r in b.inbox()] == objs


def test_both_directions_at_once():
    w, a, b = pair("medium")
    for i in range(3):
        a.send(B, blob(4000, i))
        b.send(A, blob(4000, 10 + i))
    w.settle(a, b)
    assert {t["state"] for s in (a, b) for t in s.transfers()} == {DELIVERED} and len(a.inbox()) == len(b.inbox()) == 3


def test_three_stations_share_the_channel():
    w, a, b = pair()
    c = w.station(C)
    a.send(C, blob(8000, 1))
    b.send(C, blob(8000, 2))
    c.send(A, O.text("x"))
    w.settle(a, b, c)
    assert {t["state"] for s in (a, b, c) for t in s.transfers()} == {DELIVERED} and len(c.inbox()) == 2


def test_long_fade_in_the_middle_then_resume():
    w, a, b = pair()
    i = a.send(B, blob(20000))
    w.default.outages.append((9.0, 60.0))
    w.settle(a, b)
    t = one(a)
    assert t["state"] == INTERRUPTED and t["can_resume"] and 0 < t["confirmed"] < t["frames"] and b.inbox() == []
    w.run(70)
    a.resume(i)
    w.settle(a, b)
    t = one(a)
    assert t["state"] == DELIVERED and len(b.inbox()) == 1
    assert a.jobs[i].sender.stats["data_frames"] <= t["frames"] + 90 and t["restarts"] == 0   # not from the beginning


@pytest.mark.parametrize("who", ["sender", "receiver", "both"])
@pytest.mark.parametrize("when", [2.0, 6.0, 11.0])
def test_program_restart_during_a_transfer(tmp_path, who, when):
    fa, fb = tmp_path / "a.db", tmp_path / "b.db"
    w, a, b = pair(sa=Store(fa), sb=Store(fb))
    i = a.send(B, blob(9000))
    w.run(when)
    if who != "receiver":
        w.remove(a)
        a.store.close()
    if who != "sender":
        w.remove(b)
        b.store.close()
    w.run(w.now + 3)
    if who != "receiver":
        a = w.station(A, Store(fa))
        assert one(a)["state"] in (INTERRUPTED, UNKNOWN) and one(a)["reason"] == "program_restarted"
        n = a.stats["tx_air_s"]
        w.run(w.now + 60)
        assert a.stats["tx_air_s"] == n == 0                               # nothing goes on air by itself
    if who != "sender":
        b = w.station(B, Store(fb))
    w.settle(a, b)
    if one(a)["state"] != DELIVERED:
        a.resume(i)
        w.settle(a, b)
    assert one(a)["state"] == DELIVERED and len(b.inbox()) == 1
    assert a.jobs[i].sender.stats["repeats"] <= 88 * 2


def test_restart_after_the_first_burst_was_lost(tmp_path):
    """The receiver never heard anything. After the sender's restart the age is unknown, so this ends UNKNOWN; "send again" is safe."""
    w, a, b = pair(sa=Store(tmp_path / "a.db"))
    w.default.outages.append((0, 5))
    i = a.send(B, O.text("hello"))
    w.run(.5)
    w.remove(a)
    a = w.station(A, Store(tmp_path / "a.db"))
    w.run(20)
    a.resume(i)
    w.settle(a, b)
    assert one(a)["state"] == UNKNOWN and one(a)["reason"] == "receiver_forgot"
    a.send_again(i)
    w.settle(a, b)
    assert one(a)["state"] == DELIVERED and len(b.inbox()) == 1


def test_send_again_after_unknown_shows_the_object_once():
    w, a, b = pair()
    b.rx.answer = False
    i = a.send(B, O.text("once"))
    w.settle(a, b)
    assert one(a)["state"] == UNKNOWN and len(b.inbox()) == 1
    b.rx.answer = True
    a.send_again(i)
    w.settle(a, b)
    assert one(a)["state"] == DELIVERED and len(b.inbox()) == 1 and b.inbox()[0]["copies"] == 2 and b.stats["duplicates"] == 1
    b.store.inbox_delete(b.inbox()[0]["id"])
    a.jobs[i].state = UNKNOWN
    a.send_again(i)
    w.settle(a, b)
    assert one(a)["state"] == DELIVERED and b.inbox() == []                 # read and deleted: a repeat does not come back


def test_the_same_text_twice_is_two_messages():
    w, a, b = pair()
    a.send(B, O.text("ok"))
    a.send(B, O.text("ok"))
    w.settle(a, b)
    assert len(b.inbox()) == 2


def test_receiver_restart_keeps_what_it_delivered(tmp_path):
    w, a, b = pair(sb=Store(tmp_path / "b.db"))
    i = a.send(B, O.text("hello"))
    w.default.outages.append((.45, 30))                                      # the object arrives, every answer is lost
    w.settle(a, b)
    assert one(a)["state"] == UNKNOWN and len(b.inbox()) == 1
    w.remove(b)
    b.store.close()
    b = w.station(B, Store(tmp_path / "b.db"))
    w.run(40)
    a.resume(i)
    w.settle(a, b)
    assert one(a)["state"] == DELIVERED and len(b.inbox()) == 1 and one(a)["repeats"] == 0


def test_queued_messages_wait_for_the_operator_after_a_restart(tmp_path):
    w, a, b = pair(sa=Store(tmp_path / "a.db"))
    a.send(B, blob(9000))
    j = a.send(B, O.text("second"))
    w.run(1)
    w.remove(a)
    a = w.station(A, Store(tmp_path / "a.db"))
    w.run(60)
    assert a.jobs[j].state == HELD and b.inbox() == []
    a.release(j)
    w.settle(a, b)
    assert a.jobs[j].state == DELIVERED


def test_cancel():
    w, a, b = pair()
    i, j = a.send(B, blob(20000)), a.send(B, O.text("next"))
    w.run(6)
    a.cancel(i)
    w.settle(a, b)
    assert [t["state"] for t in a.transfers()] == [CANCELLED, DELIVERED] and b.rx.partials == {}
    with pytest.raises(ValueError):
        a.cancel(i)
    with pytest.raises(KeyError):
        a.cancel(99)
    assert j


def test_refused_objects():
    w = sim.World()
    a, b = w.station(A), w.station(B, limits=sim.HANDHELD)
    a.send(B, blob(3000))
    a.send(B, O.text("fits"))
    bad = O.Object(O.TEXT, 1, 0, b"\xff\xfe")
    a._enqueue(B, bad, bad.pack(), 3)
    w.settle(a, b)
    t = a.transfers()
    assert [x["state"] for x in t] == [REJECTED, DELIVERED, REJECTED] and [x["reason"] for x in t] == ["too_large", "", "not_accepted"] and len(b.inbox()) == 1


def test_disk_error_is_not_confirmed():
    w, a, b = pair()
    import sqlite3
    ok, b.store.deliver = b.store.deliver, lambda *x: (_ for _ in ()).throw(sqlite3.OperationalError("disk full"))
    i = a.send(B, O.text("x"))
    w.settle(a, b)
    assert one(a)["state"] == UNKNOWN and b.inbox() == [] and b.stats["store_errors"]
    b.store.deliver = ok
    a.resume(i)
    w.settle(a, b)
    assert one(a)["state"] in (UNKNOWN, INTERRUPTED, DELIVERED)
    if one(a)["state"] != DELIVERED:
        a.send_again(i)
        w.settle(a, b)
    assert one(a)["state"] == DELIVERED and len(b.inbox()) == 1


def test_permit_is_asked_for_every_burst_and_also_for_answers():
    asked = []
    w = sim.World()
    a, b = w.station(A, permit=lambda s: asked.append(s) or ""), w.station(B, permit=lambda s: "transmit is off")
    a.send(B, blob(6000))
    w.settle(a, b)
    assert one(a)["state"] == INTERRUPTED and b.stats["tx_air_s"] == 0 and b.stats["answers_dropped"] >= 1 and len(asked) >= 4
    b.send(A, O.text("x"))
    w.run(w.now + 30)
    assert one(b)["blocked"] == "transmit is off" and one(b)["state"] in ("SENDING", QUEUED) and b.stats["tx_air_s"] == 0
    b.permit = lambda s: ""
    w.settle(a, b)
    assert one(b)["state"] == DELIVERED


def test_not_armed():
    w = sim.World()
    a, b = w.station(A, armed=False), w.station(B)
    a.send(B, O.text("x"))
    w.run(20)
    assert one(a)["blocked"] == "not_armed" and not one(a)["final"]
    a.sim_radio.armed = True
    w.settle(a, b)
    assert one(a)["state"] == DELIVERED


def test_operator_takes_the_radio():
    w, a, b = pair()
    a.send(B, blob(6000))
    w.run(2)
    a.sim_radio.disarm()
    w.run(12)
    assert one(a)["blocked"] and b.inbox() == []
    a.sim_radio.armed = True
    w.settle(a, b)
    assert one(a)["state"] == DELIVERED and len(b.inbox()) == 1


def test_radio_that_never_reports():
    w, a, b = pair()
    a.pipe.radio.fault = lambda x: b"" if len(x) == 14 or len(x) == 15 else x    # every TX_STATE is lost on the host link
    a.send(B, O.text("x"))
    w.settle(a, b)
    assert one(a)["final"] and len(b.inbox()) == 1


def test_link_noise_on_usb():
    w, a, b = pair()
    r = random.Random(4)

    def noisy(x):
        if r.random() < .1:
            k = r.randrange(len(x))
            return x[:k] + bytes([x[k] ^ 1 << r.randrange(8)]) + x[k + 1:]
        return x
    a.pipe.host.fault = a.pipe.radio.fault = b.pipe.host.fault = b.pipe.radio.fault = noisy
    for i in range(4):
        a.send(B, blob(3000, i))
    w.settle(a, b)
    got = [r_["object_id"] for r_ in b.inbox()]
    assert len(set(got)) == len(got)
    for t in a.transfers():
        assert t["final"] and (t["state"] != DELIVERED or t["object_id"] in got) and (t["state"] != INTERRUPTED or t["object_id"] not in got)


def test_no_broadcast_and_no_self():
    w, a, b = pair()
    for to in (A, 0, 0xFFFFFFFFFFFF):
        with pytest.raises(ValueError):
            a.send(to, O.text("x"))
    with pytest.raises(ValueError):
        a.send(B, O.Object(O.FILE, 1, 0, bytes(88 * 256 * 34)))


def test_store_refuses_a_newer_schema(tmp_path):
    p = tmp_path / "x.db"
    s = Store(p)
    s.db.execute("PRAGMA user_version=9")
    s.close()
    with pytest.raises(StoreError):
        Store(p)


def test_uptime_goes_on_after_a_restart_and_memory_is_honest(tmp_path):
    w = sim.World()
    b = w.station(B, Store(tmp_path / "b.db"), limits=Limits(remember=3))
    a = w.station(A)
    for i in range(6):
        a.send(B, O.text(str(i)))
    w.settle(a, b)
    before, mem = b.now, b.rx.memory_from
    assert mem > 0 and len(b.rx.done) == 3
    b.store.close()
    c = Store(tmp_path / "b.db")
    w.remove(b)
    b = w.station(B, c, limits=Limits(remember=3))
    assert b.rx.memory_from == mem and len(b.rx.done) == 3 and b.now <= before + 1


@pytest.mark.parametrize("seed", range(12))
def test_chaos(tmp_path, seed):
    """Random link, outages, and restarts of both programs: whatever happens, the states are true and nothing is shown twice."""
    r = random.Random(seed)
    w = sim.World(sim.Trace(r.choice([47, 50, 56]), r.choice([0, 0, 2]), seed), seed)
    t = 0
    for _ in range(4):
        t += r.uniform(3, 25)
        w.default.outages.append((t, t + r.uniform(1, 15)))
    files, st = [tmp_path / "a.db", tmp_path / "b.db"], []
    for me, f in zip((A, B), files):
        st.append(w.station(me, Store(f)))
    sent = {}
    for i in range(4):
        o = blob(r.randrange(1, 7000), seed * 100 + i)
        st[0].send(B, o)
        sent[o.object_id] = o.pack()
    for _ in range(3):
        w.run(w.now + r.uniform(1, 20))
        k = r.randrange(2)
        w.remove(st[k])
        st[k].store.close()
        w.run(w.now + r.uniform(0, 3))
        st[k] = w.station((A, B)[k], Store(files[k]))
        for x in st[0].transfers():
            if x["state"] == HELD:
                st[0].release(x["id"])
            elif x["can_resume"]:
                st[0].resume(x["id"])
    w.settle(*st)
    a, b = st
    got = {x["object_id"]: x["data"] for x in b.inbox()}
    assert len(got) == len(b.inbox()) and all(sent[k] == v for k, v in got.items())
    for x in a.transfers():
        if x["state"] == DELIVERED:
            assert x["object_id"] in got
        if x["state"] == INTERRUPTED:
            assert x["object_id"] not in got
    w.default.outages.clear()
    w.default.mean, w.default.doppler = 56, 0
    for x in a.transfers():
        if x["state"] in (INTERRUPTED, UNKNOWN):
            a.send_again(x["id"])
    w.settle(a, b)
    assert {x["object_id"] for x in b.inbox()} == set(sent) and len(b.inbox()) == len(sent)


def test_snapshot_is_json():
    w, a, b = pair()
    a.send(B, O.text("x"))
    json.dumps(a.transfers())
    assert W.VERSION == 1

# SPDX-License-Identifier: MIT
"""HOST/SIMULATION. HD DATA's state machines (hddata/m17link_hd) under input that the branch's own tests do not give. Run against both the
prototype (data) and the integration branches (hdlab, fulldx), each in its own process because the package has one name."""
import json
import subprocess
import sys

import pytest

BOTH = pytest.mark.parametrize("name", ["data", "hdlab", "fulldx", "cand"])
PRE = "from m17link_hd import arq as A, objects as O, sim, wire as W\nfrom m17link_hd import station as S\nimport json, random\n"


def run(tree, name, code):
    r = tree(name)
    env = {"PYTHONPATH": f"{r}/hddata:{r}/host/sdk/python", "PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1"}
    p = subprocess.run([sys.executable, "-c", PRE + code], capture_output=True, text=True, env=env, timeout=120)
    if p.returncode:
        raise RuntimeError(p.stderr[-2000:])      # a broken harness is not a finding
    return json.loads(p.stdout.splitlines()[-1])


SLOTS = """
big = random.Random(1).randbytes(2000)
got = []
r = A.Receiver(22, lambda k, b: got.append(k) or True, S.COMPUTER, True, 0.0)
import zlib
for i in range(8):      # eight headers whose data frames were all lost (or were never sent): nothing of any object is held
    m = W.Data(100 + i, 22, i, 3, 0, W.frame_count(2000, 3), 2000, zlib.crc32(big) ^ i, {})
    m2 = W.decode_burst([(f[0] if isinstance(f, tuple) else f.kind, W.hard_llr(f.coded)) for f in W.encode(m)[:2]], 22); assert m2 is not None
    r.on(m2, 10.0 + i)
held = sum(p.held for p in r.partials.values())
def offer(t):
    s = A.Sender(11, 22, big, 7); return r.on(s.next(t), t)
def show(a): return [int(a.flags), int(getattr(a, 'reason', 0) or 0)]
print(json.dumps(dict(held=held, slots=len(r.partials), after_1h=show(offer(3600.0)), busy=[int(W.REFUSED), int(W.R_BUSY)], got=len(got))))
"""


@BOTH
@pytest.mark.finding("HD-01", on=("data", "hdlab"))
def test_transfers_that_brought_nothing_do_not_shut_out_a_real_one(tree, name):
    """Eight bursts with a readable header and no readable frame fill all eight places of a computer station for 24 h."""
    v = run(tree, name, SLOTS)
    assert v["held"] == 0
    assert v["after_1h"] != v["busy"], v


STALE = """
w = sim.World("strong", 1)
closed = [True]
a = w.station(11, permit=lambda s: "transmit is off" if closed[0] else ""); b = w.station(22)
a.send(22, O.position(32.0, 34.0, fix_time=1700000000))
w.run(6 * 3600)
before = len(b.inbox()); state = a.transfers()[0]["state"]
closed[0] = False
w.run(6 * 3600 + 60)
print(json.dumps(dict(before=before, state=state, after=len(b.inbox()), final=a.transfers()[0]["state"])))
"""


@BOTH
@pytest.mark.finding("HD-02", on=("data", "hdlab"))
def test_a_position_that_waited_six_hours_for_the_permit_is_not_sent_by_itself(tree, name):
    """The gate opens after six hours; the old position goes on air at once, without the operator. (After a program restart the same job is HELD.)"""
    v = run(tree, name, STALE)
    assert v["before"] == 0
    assert v["after"] == 0, v


WRONG = """
s = A.Sender(11, 22, b"x" * 5000, 7)
t, n = 0.0, 0
while n < 500:
    m = s.next(t)
    if m is None: break
    n += 1; t += 10
    s.on_ack(W.Ack(22, 11, 7, 3, 1, got=frozenset()), t)      # an answer for block 1 while block 0 is being sent
print(json.dumps(dict(bursts=n, state=s.state)))
"""


@BOTH
@pytest.mark.finding("HD-03", on=("data", "hdlab"))
def test_answers_for_another_block_do_not_keep_a_sender_transmitting(tree, name):
    """on_ack() clears the question counter before it looks at the block number."""
    v = run(tree, name, WRONG)
    assert v["bursts"] < 50, v


FUZZ = """
import zlib
res = dict(delivered=0, runs=0, bad=0, twice=0, unended=0)
for seed in range(400):
    q = random.Random(seed)
    data = q.randbytes(q.choice([1, 34, 35, 700, 2992, 2993, 9000]))
    got = []
    r = A.Receiver(22, lambda k, b: got.append(b) or True, A.Limits(max_partials=q.choice([1, 8])), True, 0.0)
    r.memory_from = 0.0
    s = A.Sender(11, 22, data, q.randrange(65536), q.choice([1, 2, 3]))
    t, loss, old = 1000.0, q.random() * .7, []
    for _ in range(3000):
        m = s.next(t)
        if m is None: break
        t += W.air_s(2 + (len(m.frames) if isinstance(m, W.Data) else 0))
        copies = [m] * q.choice([1, 1, 1, 2]) + ([q.choice(old)] if old and q.random() < .1 else [])   # repeated and late bursts
        old.append(m); q.shuffle(copies)
        for c in copies:
            if q.random() < loss * .5: continue
            if isinstance(c, W.Data): c = A.with_frames(c, [i for i in c.frames if q.random() > loss])
            a = r.on(c, t)
            if a and q.random() > loss * .5: s.on_ack(a, t + .2)
        t += 1 + s.wait_s()
        if q.random() < .01: r = A.Receiver(22, r.accept, r.limits, True, t)                              # the receiver restarted
    else: res["unended"] += 1
    res["runs"] += 1
    res["delivered"] += s.state == A.DELIVERED
    res["bad"] += any(g != data for g in got) + (s.state == A.DELIVERED and not got) + (s.state == A.INTERRUPTED and len(got) > 0)
    res["twice"] += len(got) > 1
print(json.dumps(res))
"""


@BOTH
def test_random_loss_repeats_reordering_and_restarts_keep_every_promise(tree, name):
    """400 random transfers: never a damaged object, never DELIVERED without one, never INTERRUPTED with one, always an end, never twice."""
    v = run(tree, name, FUZZ)
    assert (v["bad"], v["unended"], v["twice"]) == (0, 0, 0) and v["delivered"] > 100, v

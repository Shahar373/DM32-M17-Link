# SPDX-License-Identifier: MIT
"""FP3 review: acknowledgements, duplicates, queues and position sharing between real apps services on a simulated
channel, with the switches of m17link-preview-rc2-fp21. HOST / SIMULATION only."""
import ctypes
import pathlib
import random
import subprocess
import sys

import pytest

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))
import fwapps  # noqa: E402

A, B, C, ALL = 0x1111, 0x2222, 0x3333, 0xFFFFFFFFFFFF
QUEUED, SENDING, SENT, DELIVERED, FAILED, AWAITING, REJECTED, UNKNOWN, EXPIRED = range(9)
FINAL = (SENT, DELIVERED, FAILED, REJECTED, UNKNOWN, EXPIRED)
TEXT, LOC, ACK = 1, 2, 6


class Log(ctypes.Structure):
    _fields_ = [("t", ctypes.c_uint32), ("sender", ctypes.c_int), ("dst", ctypes.c_uint64), ("type", ctypes.c_uint8),
                ("n", ctypes.c_uint16), ("d", ctypes.c_uint8 * 200)]


@pytest.fixture(scope="session")
def simlib(tree, cc):
    src, inc = fwapps.sources(tree("base"))
    lib = cc("apps", [*src, HERE / "apps_sim.c"], inc, fwapps.DEFS)
    for f in ("sx_text", "sx_boot", "sx_raw", "sx_share"):
        getattr(lib, f).argtypes = None
    lib.sx_text.restype = ctypes.c_uint32
    lib.sx_log.restype = ctypes.POINTER(Log)
    return lib


class Sim:
    def __init__(self, lib, seed=1, t0=1000):
        self.l = lib
        lib.sx_reset(ctypes.c_uint32(t0), ctypes.c_uint32(seed))

    def boot(self, i, own, seed=None, receipts=1, ask=1):
        self.l.sx_boot(i, ctypes.c_uint64(own), ctypes.c_uint32(random.Random(own * 7 + i).randrange(65536) if seed is None else seed))
        self.l.sx_set(i, receipts, ask)

    def run(self, ms):
        self.l.sx_run(ctypes.c_uint32(ms))

    def text(self, i, dst, s):
        return self.l.sx_text(i, ctypes.c_uint64(dst), s.encode())

    def log(self, sender=None, vd=None):
        out = []
        for i in range(self.l.sx_nlog()):
            e = self.l.sx_log(i).contents
            d = bytes(e.d[:e.n])
            if (sender is None or e.sender == sender) and (vd is None or (e.type == 0 and d[1] == vd)):
                out.append((e.t, e.sender, e.dst, e.type, d))
        return out

    def share(self, i, mode, gw=0, fmt=1, arm=1):
        self.l.sx_share(i, mode, ctypes.c_uint64(gw), fmt, arm)

    def fix(self, i, lat=320794000, lon=347890000, age=0, have=1, receiver=1):
        self.l.sx_fix(i, have, receiver, lat, lon, ctypes.c_uint32(age))

    def keep_fix(self, i, seconds, **kw):
        for _ in range(seconds):
            self.fix(i, **kw)
            self.run(1000)


@pytest.fixture
def sim(simlib):
    return Sim(simlib)


# ---- acknowledgements and duplicates ----
@pytest.mark.parametrize("seed", range(6))
def test_lossy_channel_never_reports_a_false_delivery_or_a_double(simlib, seed):
    """Three radios, 0-60 % loss per direction, 40 texts, restarts of the receiver and of a sender in between."""
    r = random.Random(seed)
    s = Sim(simlib, seed * 991 + 7)
    for i, own in enumerate((A, B, C)):
        s.boot(i, own, r.randrange(65536))
    for i in range(3):
        for j in range(3):
            simlib.sx_loss(i, j, r.choice((0, 10, 30, 60)))
    for k in range(40):
        i = r.choice((0, 2))
        loc = s.text(i, B, f"message {k}")
        before = simlib.sx_notifies(1)
        for _ in range(90):
            s.run(1000)
            if simlib.sx_state(i, loc) in FINAL and simlib.sx_state(i, loc) != SENT:
                break
        s.run(3000)
        st, got = simlib.sx_state(i, loc), simlib.sx_notifies(1) - before
        assert got <= 1, "shown twice"
        assert st in (DELIVERED, UNKNOWN), st
        assert st != DELIVERED or got == 1, "DELIVERED but never shown"
        assert simlib.sx_tries(i, loc) <= 3
        if r.random() < .15:
            j = r.choice((0, 1, 2))
            s.boot(j, (A, B, C)[j], r.randrange(65536))
    texts, acks = s.log(vd=TEXT), s.log(vd=ACK)
    assert len(texts) <= 3 * 40 and len(acks) <= len(texts)     # one answer at most per transmission heard: no storm


def test_all_acks_lost_ends_unknown_and_stops(simlib, sim):
    sim.boot(0, A); sim.boot(1, B)
    simlib.sx_drop_acks(1)
    m = sim.text(0, B, "hello")
    sim.run(120000)
    assert simlib.sx_state(0, m) == UNKNOWN
    assert len(sim.log(0)) == 3 and len(sim.log(1)) == 3 and simlib.sx_inbox(1) == 1
    n = simlib.sx_nlog()
    sim.run(600000)
    assert simlib.sx_nlog() == n


def test_broadcast_and_overheard_messages_are_never_acknowledged(simlib, sim):
    for i, own in enumerate((A, B, C)):
        sim.boot(i, own)
    m = sim.text(0, ALL, "all")
    sim.run(60000)
    assert simlib.sx_state(0, m) == SENT and len(sim.log(0)) == 1 and not sim.log(vd=ACK)
    sim.text(0, B, "only b")
    sim.run(60000)
    assert {e[1] for e in sim.log(vd=ACK)} == {1} and simlib.sx_inbox(2) == 1


def test_an_ack_for_another_id_peer_or_radio_changes_nothing(simlib, sim):
    sim.boot(0, A); sim.boot(1, B)
    simlib.sx_drop_acks(1)
    m = sim.text(0, B, "x")
    sim.run(1000)
    wid = simlib.sx_wire(0, m)

    def ack(src, dst, acked):
        b = bytes([0xD1, ACK, 0, 0x77, src & 0xFF, 3]) + acked.to_bytes(2, "big") + b"\0"
        c = 0xFFFF
        for v in b:
            c ^= v << 8
            for _ in range(8):
                c = ((c << 1) ^ 0x5935 if c & 0x8000 else c << 1) & 0xFFFF
        return b + c.to_bytes(2, "big")
    for src, dst, acked in ((C, A, wid), (B, C, wid), (B, A, wid ^ 1)):
        raw = ack(src, dst, acked)
        simlib.sx_raw(0, ctypes.c_uint64(src), ctypes.c_uint64(dst), 0, raw, ctypes.c_size_t(len(raw)))
        sim.run(100)
        assert simlib.sx_state(0, m) != DELIVERED, (src, dst, acked)


def test_restarted_sender_does_not_take_the_old_answer(simlib):
    for seed in range(40):
        s = Sim(simlib, seed + 1)
        s.boot(0, A, 1000 + seed); s.boot(1, B)
        s.text(0, B, "before")
        while not s.log(0):
            s.run(20)
        s.boot(0, A, 40000 + seed)      # power cycle while B's answer is on its way; ids start elsewhere
        m = s.text(0, C, "after")       # C is off
        s.run(60000)
        assert simlib.sx_state(0, m) == UNKNOWN


def test_channel_change_drops_retries_and_answers(simlib, sim):
    sim.boot(0, A); sim.boot(1, B)
    simlib.sx_drop_acks(1)
    m = sim.text(0, B, "x")
    while not sim.log(0):
        sim.run(20)
    simlib.sx_ctx(0, 2); simlib.sx_ctx(1, 2)
    n = simlib.sx_nlog()
    sim.run(120000)
    assert simlib.sx_nlog() == n and simlib.sx_state(0, m) == UNKNOWN


def test_tx_inhibit_blocks_answers_and_bounds_a_waiting_message(simlib, sim):
    sim.boot(0, A); sim.boot(1, B)
    simlib.sx_able(1, 0)
    sim.text(0, B, "x")
    sim.run(100000)
    assert not sim.log(1) and simlib.sx_inbox(1) == 1
    simlib.sx_able(1, 1)
    sim.run(300000)
    assert not sim.log(1), "an old answer went out after the inhibit was lifted"


def test_receipts_off_is_the_default_and_sends_nothing(simlib, sim):
    sim.boot(0, A)
    simlib.sx_boot(1, ctypes.c_uint64(B), 5)        # no settings touched
    m = sim.text(0, B, "x")
    sim.run(120000)
    assert not sim.log(1) and simlib.sx_state(0, m) == UNKNOWN and simlib.sx_inbox(1) == 1


@pytest.mark.parametrize("after_ms", [0, 5000, 11000, 17000, 24000, 29000])
def test_dead_gateway_leaves_messages_unacknowledged(simlib, sim, after_ms):
    """Measures FW-04: the host died but its session (30 s) still owns the receipts. Texts of the first seconds, which
    the radio heard and shows, end UNKNOWN at the sender (retries at about 6 and 18 s)."""
    sim.boot(0, A); sim.boot(1, B)
    simlib.sx_host(1, 1)
    sim.run(after_ms + 20)
    m = sim.text(0, B, "x")
    sim.run(30000 - after_ms)
    simlib.sx_host(1, 0)                # the session ends 30 s after the host's last frame
    sim.run(120000)
    st = simlib.sx_state(0, m)
    assert simlib.sx_inbox(1) == 1
    assert st == (UNKNOWN if after_ms <= 5000 else DELIVERED)


def test_clock_wrap_during_a_retry(simlib):
    s = Sim(simlib, 3)
    s.boot(0, A); s.boot(1, B)
    for i in (0, 1):
        simlib.sx_clock(i, ctypes.c_uint32((1 << 32) - 3000))
    simlib.sx_drop_acks(1)
    m = s.text(0, B, "wrap")
    s.run(9000)
    simlib.sx_drop_acks(-1)
    s.run(20000)
    assert simlib.sx_state(0, m) == DELIVERED and simlib.sx_inbox(1) == 1


# ---- position ----
def test_no_position_without_the_operators_yes(simlib, sim):
    sim.boot(0, A); sim.boot(1, B)
    sim.keep_fix(0, 900)
    assert sim.log(0) == []
    simlib.sx_oldshare(0)                       # the older switch and its timer
    sim.keep_fix(0, 300)
    sim.share(0, 1, B, arm=0)                   # configured, not confirmed
    sim.keep_fix(0, 900)
    simlib.sx_manual(0)
    sim.run(5000)
    assert sim.log(0) == []


def test_sharing_goes_only_to_the_confirmed_station_and_stops(simlib, sim):
    sim.boot(0, A); sim.boot(1, B)
    sim.share(0, 1, B)
    sim.keep_fix(0, 600)
    assert sim.log(0) and {e[2] for e in sim.log(0)} == {B}
    simlib.sx_unshare(0)
    sim.run(3000); n = simlib.sx_nlog()
    sim.keep_fix(0, 600)
    assert simlib.sx_nlog() == n


@pytest.mark.parametrize("what", ["restart", "channel", "destination"])
def test_the_yes_ends_with_restart_channel_or_destination(simlib, sim, what):
    sim.boot(0, A); sim.boot(1, B)
    sim.share(0, 1, B)
    sim.keep_fix(0, 120)
    assert sim.log(0)
    if what == "restart": sim.boot(0, A)
    if what == "channel": simlib.sx_ctx(0, 9)
    if what == "destination": sim.share(0, 1, C, arm=0)
    sim.run(1500); n = simlib.sx_nlog()
    sim.keep_fix(0, 600)
    assert simlib.sx_nlog() == n


def test_old_typed_in_or_lost_fix_is_not_sent(simlib, sim):
    sim.boot(0, A); sim.boot(1, B)
    sim.share(0, 1, B)
    sim.run(20000)
    for kw in ({"age": 11500}, {"receiver": 0}, {"have": 0}):
        sim.keep_fix(0, 200, **kw)
    assert sim.log(0, LOC) == []
    sim.fix(0, age=0); sim.run(400000)          # one fix, then the receiver goes quiet
    assert len(sim.log(0, LOC)) <= 1


def test_no_automatic_report_into_a_busy_channel(simlib, sim):
    sim.boot(0, A); sim.boot(1, B)
    sim.share(0, 1, B); simlib.sx_busy(0, 1)
    sim.keep_fix(0, 300)
    assert sim.log(0) == []


@pytest.mark.parametrize("seed", [1, 2])
def test_apps_fuzz_asan_ubsan(tree, cc, seed):
    src, inc = fwapps.sources(tree("base"))
    exe = cc("apps_fuzz", [*src, HERE / "apps_fuzz.c"], inc, fwapps.DEFS, shared=False, sanitize=True)
    r = subprocess.run([str(exe), "600000", str(seed)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, (r.stdout + r.stderr)[-3000:]
    v = dict(kv.split("=") for kv in r.stdout.split())
    assert int(v["tx"]) > 100 and int(v["acks"]) > 20

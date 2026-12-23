# SPDX-License-Identifier: MIT
"""FP3 review: host transmit permission, KISS link recovery and the port's buffers, on the real C sources. HOST only."""
import ctypes
import pathlib
import subprocess

import pytest

HERE = pathlib.Path(__file__).parent
OWN, PEER, ALL = 0x9FDD51, 0x123456, 0xFFFFFFFFFFFF
ARMED, PENDING, SESSION, ROLE, SUBMITS, BEGINS, FRAMES, ENDS, ABORTS, DROPS, REFUSED = range(11)
PING, INFO, STATUS, DISARM, ARM, _POL, ABORT, _G, _S, DEVICE = range(1, 11)
FEND, FESC = 0xC0, 0xDB


def sources(base):
    fi = base / "firmware/host_interface"
    return ([fi / "m17link_port.c", fi / "m17_tnc.c", fi / "m17link_role.c", base / "host/kiss/src/kiss.c"],
            [fi, base / "host/kiss/include"])


def crc(b):
    c = 0xFFFF
    for x in b:
        c ^= x << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x5935 if c & 0x8000 else c << 1) & 0xFFFF
    return c.to_bytes(2, "big")


def lsf(dst=ALL, src=OWN, typ=2):
    b = dst.to_bytes(6, "big") + src.to_bytes(6, "big") + typ.to_bytes(2, "big") + bytes(14)
    return b + crc(b)


def kiss(port, payload, cmd=0):
    raw = bytes([port << 4 | cmd]) + payload
    return bytes([FEND]) + raw.replace(b"\xdb", b"\xdb\xdd").replace(b"\xc0", b"\xdb\xdc") + bytes([FEND])


def unkiss(b):
    return [f.replace(b"\xdb\xdc", b"\xc0").replace(b"\xdb\xdd", b"\xdb") for f in b.split(b"\xc0") if f]


class Port:
    def __init__(self, lib):
        self.l = lib
        self.t = 1000

    def boot(self, t=1000):
        self.t = t
        self.l.fx_init(ctypes.c_uint64(OWN), ctypes.c_uint32(t))
        self.l.fx_poll()

    def g(self, k):
        return self.l.fx_get(k)

    def raw(self, b, chunk=64):
        for i in range(0, len(b), chunk):
            c = b[i:i + chunk]
            self.l.fx_feed(c, ctypes.c_size_t(len(c)))

    def ctl(self, op, args=b"", seq=1):
        self.raw(kiss(0, b"M17L\x01" + bytes([op, seq]) + args, cmd=6))

    def out(self):
        b, buf = b"", ctypes.create_string_buffer(64)
        while n := self.l.fx_out(buf, ctypes.c_size_t(64)):
            b += buf.raw[:n]
        return b

    def run(self, ms, step=5):
        for _ in range(0, ms, step):
            self.t += step
            self.l.fx_time(ctypes.c_uint32(self.t & 0xFFFFFFFF))
            self.l.fx_poll()

    def arm(self):
        self.ctl(ARM)
        self.l.fx_poll()
        self.l.fx_confirm(1)
        self.l.fx_poll()
        assert self.g(ARMED)

    def packet(self, data=b"\x05hello\x00"):
        self.raw(kiss(1, lsf() + data + crc(data)))

    def stream_start(self):
        self.raw(kiss(2, lsf(typ=5)))

    def stream_frame(self, fn):
        b = bytes([0] * 6) + fn.to_bytes(2, "big") + bytes(16)
        self.raw(kiss(2, b + crc(b[6:])))


@pytest.fixture(scope="session", params=["base", "fulldx"])
def portlib(tree, cc, request):
    """The port of FP2.1 (and of the hdlab image, which has the same files), and of the branch that transmits HD."""
    src, inc = sources(tree(request.param))
    lib = cc("port_" + request.param, [*src, HERE / "port_shim.c"], inc)
    lib.fx_get.restype = ctypes.c_uint32
    lib.fx_out.restype = ctypes.c_size_t
    lib.name = request.param
    return lib


@pytest.fixture
def p(portlib):
    x = Port(portlib)
    x.boot()
    return x


# ---- permission ----
def test_no_host_tx_after_boot_without_the_operator(p):
    p.packet()
    p.stream_start()
    p.ctl(ARM)
    p.run(5000)
    p.packet()
    assert (p.g(ARMED), p.g(SUBMITS), p.g(BEGINS)) == (0, 0, 0)


def test_the_yes_does_not_survive_its_question(p):
    p.ctl(ARM); p.l.fx_poll()
    p.l.fx_confirm(1)
    p.ctl(DISARM)
    p.run(50)
    p.ctl(ARM)
    p.run(50)
    assert not p.g(ARMED) and p.g(PENDING)


@pytest.mark.parametrize("how", ["ui", "host", "role", "generation", "callsign", "session"])
def test_every_withdrawal_ends_the_permission_and_a_stream(p, how):
    p.arm()
    p.stream_start(); p.stream_frame(0)
    assert p.g(BEGINS) == 1
    if how == "ui": p.l.fx_disarm()
    if how == "host": p.ctl(DISARM)
    if how == "role": p.l.fx_role(1)
    if how == "generation": p.l.fx_ctx(ctypes.c_uint64(OWN), 2)
    if how == "callsign": p.l.fx_ctx(ctypes.c_uint64(OWN + 1), 1)
    if how == "session": p.run(30100, 50)
    p.run(10)
    assert (p.g(ARMED), p.g(ENDS), p.g(ABORTS)) == (0, 1, 1)
    p.packet(); p.stream_start()
    assert (p.g(SUBMITS), p.g(BEGINS)) == (0, 1)


def test_a_dead_host_ends_its_stream_within_100_ms(p):
    p.arm()
    p.stream_start()
    for i in range(20):
        p.stream_frame(i); p.run(40)
    assert p.g(ENDS) == 0
    p.run(100)
    assert p.g(ABORTS) == 1


def test_a_live_host_cannot_stream_past_ten_seconds(p):
    p.arm()
    p.stream_start()
    for i in range(300):
        p.stream_frame(i); p.run(40)
        if p.g(ENDS):
            break
    assert p.g(ABORTS) == 1 and i * 40 <= 10400


@pytest.mark.parametrize("how", ["abort", "disarm", "ui", "role"])
@pytest.mark.finding("FW-01", on=("base",))
def test_a_waiting_packet_is_taken_back(p, how):
    """KISS_INTERFACE.md: ABORT 'cancels TX and flushes queues'. The radio keeps a packet up to 5 s for a clear channel."""
    p.arm()
    p.packet()
    assert p.g(SUBMITS) == 1
    p.out()
    if how == "abort": p.ctl(ABORT)
    if how == "disarm": p.ctl(DISARM)
    if how == "ui": p.l.fx_disarm()
    if how == "role": p.l.fx_role(1)
    p.run(20)
    assert p.l.fx_radio_calls_after_submit() > 0, "the radio was never told to drop the packet"


@pytest.mark.finding("FW-02", on=("base",))
def test_a_new_program_on_the_port_does_not_inherit_the_permission(p):
    """Cable pulled or program killed, another program opens the port within 30 s and says hello."""
    p.arm()
    p.run(20000, 50)
    p.ctl(INFO)             # what every host sends first
    p.run(20)
    p.packet()
    assert p.g(SUBMITS) == 0


def test_the_same_program_may_ask_again(p):
    """The control for the test above: a Gateway that counts its requests keeps its permission, also when a few of them are lost."""
    n = 0
    for op, lost in ((INFO, 0), (ARM, 0), (STATUS, 0), (INFO, 0), (STATUS, 5), (INFO, 2)) * 60:
        n += 1 + lost
        p.ctl(op, seq=n & 255)
        p.run(20)
        if op == ARM and p.g(PENDING):
            p.l.fx_confirm(1)
            p.run(10)
        assert p.g(ARMED) or n == 1, n


@pytest.mark.finding("FW-09", on=("base",))
@pytest.mark.parametrize("hello", ["none", "a number that follows"])
def test_the_rest_of_FW_02(p, hello):
    """The next program sends a packet and no control request (any plain KISS program), or its GET_INFO happens to continue the count (8 of 256)."""
    p.ctl(INFO, seq=254)
    p.ctl(ARM, seq=255); p.l.fx_poll(); p.l.fx_confirm(1); p.l.fx_poll()
    assert p.g(ARMED)
    p.run(5000, 50)
    if hello != "none":
        p.ctl(INFO, seq=1)
    p.packet()
    assert p.g(SUBMITS) == 0


# ---- KISS link ----
def test_partial_frame_then_reconnect(p):
    p.raw(kiss(1, lsf() + b"\x05cut")[:-9])
    p.ctl(PING, b"ab")
    first = unkiss(p.out())
    p.ctl(PING, b"cd")
    assert any(f.endswith(b"cd") for f in unkiss(p.out())), first


def test_oversize_frame_is_dropped_whole(p):
    p.arm()
    p.raw(b"\xc0\x10" + bytes(5000))
    p.packet()              # shares the FEND with the oversize one
    p.packet()
    assert p.g(SUBMITS) >= 1
    p.ctl(PING, b"zz")
    assert unkiss(p.out())[-1].endswith(b"zz")


def test_session_and_watchdogs_across_the_millisecond_wrap(p):
    p.boot((1 << 32) - 2000)
    p.arm()
    p.stream_start()
    for i in range(100):
        p.stream_frame(i); p.run(40)
    assert p.g(ENDS) == 0 and p.g(SESSION)
    p.run(100)
    assert p.g(ABORTS) == 1
    p.run(30100, 50)
    assert not p.g(SESSION) and not p.g(ARMED)


def burst(p, n):
    p.raw(b"".join(kiss(0, b"M17L\x01" + bytes([DEVICE, i]), cmd=6) for i in range(n)))
    return p.out()


def test_a_reasonable_burst_is_answered_in_full(p):
    assert len(unkiss(burst(p, 15))) == 15


@pytest.mark.finding("FW-03", on=("base",))
def test_the_control_link_recovers_after_a_burst(p):
    burst(p, 25)            # 250 bytes in, more than 1800 out
    p.run(100)
    p.ctl(PING, b"still there")
    assert any(b"still there" in f for f in unkiss(p.out()))


def test_burst_latch_persists_until_a_reception_and_eats_it(p):
    """Measures FW-03 where it exists: how long the link stays mute, and what ends it."""
    if p.l.name != "base":
        pytest.skip("FW-03 is fixed here")
    burst(p, 25)
    for _ in range(20):
        p.run(31000, 500)       # even a new session does not help
        p.ctl(INFO, b"\x01")
        assert p.out() == b""
    d = b"\x05first\x00"
    p.l.fx_rx_packet(lsf(OWN, PEER), d, ctypes.c_size_t(len(d)))
    assert b"first" not in p.out()
    d = b"\x05second\x00"
    p.l.fx_rx_packet(lsf(OWN, PEER), d, ctypes.c_size_t(len(d)))
    assert b"second" in p.out()


def test_ack_ownership_after_a_dead_gateway(p):
    """The radio takes receipts back only when the 30 s session ends (FW-04; its effect on a sender is in test_fp3_fw_apps.py)."""
    p.ctl(INFO, b"\x01")
    assert p.g(ROLE) == 1 and not p.g(ARMED)
    p.run(29900, 50)
    assert p.g(ROLE) == 1
    p.run(300, 50)
    assert p.g(ROLE) == 0


# ---- fuzz ----
@pytest.mark.parametrize("name", ["base", "fulldx"])
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_port_fuzz_asan_ubsan(tree, cc, seed, name):
    src, inc = sources(tree(name))
    exe = cc("port_fuzz_" + name, [*src, HERE / "port_fuzz.c"], inc, shared=False, sanitize=True)
    r = subprocess.run([str(exe), "250000", str(seed)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, (r.stdout + r.stderr)[-3000:]
    v = dict(kv.split("=") for kv in r.stdout.split())
    assert int(v["submits"]) > 50 and int(v["begins"]) > 50      # the transmit paths were really reached

# SPDX-License-Identifier: MIT
"""HOST + SIMULATION. The raw-frame interface, its simulated radio, and the switch that keeps real radios silent."""
import ast
import struct
import subprocess
import sys

import numpy as np
import pytest
from conftest import ROOT
from m17link import kiss
from m17link_hd import rawif as I
from m17link_hd import sim
from m17link_hd import wire as W

FR = W.encode(W.Data(11, 22, 5, 3, 0, 60, 60 * 34, 1, {i: bytes([i]) * 34 for i in range(60)}))


class Bench:
    def __init__(self, **k):
        self.w = sim.World()
        self.tx, self.rx = [], []
        pipe = sim.Pipe(self.w)
        self.pipe = pipe
        self.radio = I.SimRadio(self.w, pipe.radio, **k)
        other = sim.Pipe(self.w)
        self.ears = I.SimRadio(self.w, other.radio)
        self.w.radios += [self.radio, self.ears]
        self.host = I.RawHost(pipe.host, lambda b, s, r, t: self.tx.append((b, I.TX_NAMES[s], r)), first_burst=0)
        self.far = I.RawHost(other.host, None, lambda f, t: self.rx.append((f, t)))
        self.host.open()
        self.far.open()
        self.w.run(.1)

    def run(self):
        self.w.run()
        return [s for _, s, _ in self.tx]


# ---- no real transmission ----
def test_real_transmission_is_off():
    assert I.HOST_RADIO_TX_ENABLED is False
    b = Bench()
    for spoil in ("transport", "radio"):
        b = Bench()
        if spoil == "transport":
            b.pipe.host.simulated = False
        else:
            b.host.info["flags"] &= ~I.CAP_SIMULATED
        with pytest.raises(I.TransmitDisabled):
            b.host.transmit(FR)
        assert b.run() == [] and b.radio.stats["bursts"] == 0
    h = I.RawHost(type("T", (), {"write": lambda s, x: None})())
    with pytest.raises(I.TransmitDisabled):
        h.transmit(FR)


def test_a_real_radio_only_when_the_program_says_so():
    log = []
    port = type("Port", (), {"write": lambda s, x: log.append(x)})()       # no `simulated`: a real line
    real = {"version": 1, "flags": I.CAP_TX | I.CAP_ARMED | I.CAP_STATUS, "max_frames": 64, "soft_bits": 4}
    for allow in (False, 1, "yes"):                                        # nothing but True itself
        h = I.RawHost(port, radio_tx=allow)
        h.info = dict(real)
        with pytest.raises(I.TransmitDisabled):
            h.transmit(FR)
    h = I.RawHost(port, radio_tx=True)
    with pytest.raises(I.TransmitDisabled):                                # before its HELLO
        h.transmit(FR)
    h.info = real | {"flags": 0}
    with pytest.raises(I.TransmitDisabled):                                # the receive-only laboratory image
        h.transmit(FR)
    h.info = dict(real)
    with pytest.raises(ValueError):                                        # its limit is 64
        h.transmit(FR + FR[2:6])
    assert not log
    h.transmit(FR)
    assert log


def test_one_request_is_sent_once():
    b = Bench()
    n = b.host.transmit(FR)
    b.run()
    b.host.burst -= 1
    assert b.host.transmit(FR) == n                                        # a program that lost the answer asks again
    b.run()
    assert b.tx[-1] == (n, "done", "") and b.radio.stats["bursts"] == 1
    b.host.burst -= 1
    b.host.transmit(FR[:-1])                                               # another content is another burst
    b.run()
    assert b.radio.stats["bursts"] == 2


def test_status():
    b = Bench()
    b.host.transmit(FR)
    b.w.run(1)
    b.host.status()
    b.w.run(1.1)
    s = b.host.last_status
    assert s["on_air"] and s["armed"] and not s["free"] and s["last"] is None and s["mode"] == "hd_data"
    b.run()
    b.host.status()
    b.run()
    assert b.host.last_status["free"] and b.host.last_status["last"] == (1, I.DONE, "")
    b.radio.inhibit = True
    b.host.transmit(FR)
    b.run()
    assert b.tx[-1] == (2, "refused", "tx_inhibited")


def test_nothing_in_the_package_can_open_a_port():
    """No import of a serial, USB, socket or process module, in the package or through it."""
    bad = {"serial", "usb", "socket", "subprocess", "os.open", "m17link.session", "m17link.devices"}
    for f in (ROOT / "hddata").rglob("*.py"):
        for n in ast.walk(ast.parse(f.read_text())):
            names = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""] if isinstance(n, ast.ImportFrom) else []
            if f.parent.name == "m17link_hd":
                assert not bad & set(names), (f, names)
    code = "import sys, m17link_hd.session as s; print('serial' in sys.modules or 'usb' in sys.modules)"
    env = {"PYTHONPATH": f"{ROOT / 'hddata'}:{ROOT / 'host/sdk/python'}", "PATH": "/usr/bin:/bin"}
    assert subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True).stdout.strip() == "False"


# ---- format ----
def test_soft_values():
    x = np.array([-9, -7, -1.4, 0, .6, 3, 7, 100] * 46)
    assert I.soft_unpack(I.soft_pack(x))[:8].tolist() == [-7, -7, -1, 0, 1, 3, 7, 7] and len(I.soft_pack(x)) == 184


def test_golden_messages():
    assert I.pack(I.HELLO, b"\1").hex() == "c0300101" + kiss.crc16(b"\1\1").to_bytes(2, "big").hex() + "c0"
    d = kiss.Decoder()
    f, = d.feed(I.pack(I.TX_COMMIT, b"\xc0\xdb"))                          # KISS escaping
    assert f.port == 3 and I.unpack(f.payload) == (I.TX_COMMIT, b"\xc0\xdb")
    assert I.unpack(f.payload[:-1] + bytes([f.payload[-1] ^ 1])) is None


def test_every_message_fits_kiss():
    n = 3 + I.FRAMES_PER_WRITE * 47 + 3
    assert n + 1 <= kiss.MAX_FRAME and I.MAX_FRAMES == 90


# ---- behaviour ----
def test_a_burst_crosses():
    b = Bench()
    b.host.transmit(FR)
    assert b.run() == ["accepted", "on_air", "done"]
    (f, t), = b.rx
    assert len(f) == 62 and W.decode_burst(f, 22).frames[59] == bytes([59]) * 34


@pytest.mark.parametrize("k,why", [({"armed": False}, "not_armed"), ({"tx_built_in": False}, "tx_not_in_this_firmware")])
def test_refusals(k, why):
    b = Bench(**k)
    b.host.info["flags"] |= I.CAP_TX                                       # a program that did not look: the radio decides
    b.host.transmit(FR)
    b.run()
    assert b.tx == [(1, "refused", why)] and b.radio.stats["bursts"] == 0 and b.rx == []


def test_a_damaged_or_incomplete_upload_never_keys():
    for spoil in (lambda x: x[:400] + bytes([x[400] ^ 4]) + x[401:], lambda x: x[:700] + x[1700:], lambda x: x[:-20]):
        b = Bench()
        b.pipe.host.fault = spoil
        b.host.transmit(FR)
        assert "on_air" not in b.run() and b.rx == []
        b.pipe.host.fault = None
        b.host.transmit(FR)                                                # and the next one works
        assert b.run()[-3:] == ["accepted", "on_air", "done"]


def test_expired_burst():
    b = Bench()
    b.host.transmit(FR, expires_ms=1)
    assert b.run() == ["accepted", "expired"] and b.rx == []


def test_channel_busy():
    b = Bench()
    b.far.transmit(FR)
    b.w.run(1)
    b.host.transmit(FR[:2])
    b.w.run(2)
    assert b.tx[-1] == (1, "refused", "channel_busy")


def test_second_burst_while_keyed():
    b = Bench()
    b.host.transmit(FR)
    b.w.run(1)
    b.host.transmit(FR)
    b.run()
    assert (2, "refused", "radio_busy") in b.tx and (1, "done", "") in b.tx


def test_operator_disarm_stops_at_once():
    b = Bench()
    b.host.transmit(FR)
    b.w.run(1)
    b.radio.disarm()
    assert not b.w.sending
    b.run()
    assert b.tx[-1] == (1, "aborted", "operator_took_over") and len(b.rx[0][0]) < 40


def test_host_abort():
    b = Bench()
    b.host.transmit(FR)
    b.w.run(1)
    b.host.abort()
    assert b.run()[-1] == "aborted" and b.radio.load is None


def test_lost_rx_messages():
    b = Bench()
    n = [0]

    def fault(x):
        n[0] += 1
        return b"" if n[0] in (5, 62, 63) else x                           # a frame, the last frame, and the end message
    got = []
    b.far.transport.other.fault = fault
    b.host.transmit(FR)
    b.w.run()
    assert b.rx == []
    b.host.transmit(FR)
    b.w.run()
    assert len(b.rx) == 2 and len(b.rx[0][0]) >= 60 and W.decode_burst(b.rx[0][0], 22) is not None and not got


def test_garbage_on_the_line():
    b, r = Bench(), np.random.default_rng(1)
    b.radio.feed(r.integers(0, 256, 5000, np.uint8).tobytes())
    b.host.feed(r.integers(0, 256, 5000, np.uint8).tobytes())
    for op in range(256):
        b.radio.feed(I.pack(op, bytes(7)))
        b.host.feed(I.pack(op, struct.pack(">HBI", 1, 2, 3)))
    b.host.feed(b"\xc0")
    b.radio.feed(b"\xc0")
    b.host.open()
    b.w.run(b.w.now + 1)
    assert b.host.info["flags"] & I.CAP_SIMULATED
    b.host.transmit(FR)
    assert b.run()[-1] == "done"


# ---- who answers HD DATA (contract revision 4) ----
@pytest.mark.parametrize("knows", [True, False])
def test_a_computer_says_whether_it_answers(knows):
    b = Bench()
    b.radio.knows_answers = knows
    h = I.RawHost(b.pipe.host, radio_tx=True)
    h.open()
    b.w.run()
    assert b.radio.rx_on and b.radio.host_answers == knows and b.radio.stats["bad_messages"] == 0
    for on in (False, True):
        h.answers(on)
        b.w.run()
        assert b.radio.rx_on and b.radio.host_answers == (on and knows)
    h.open()                                                               # the heartbeat repeats it
    b.w.run()
    assert b.radio.host_answers == knows and b.radio.stats["bad_messages"] == 0


def test_a_listening_computer_never_says_that_it_answers():
    b = Bench()
    h = I.RawHost(b.pipe.host)
    h.open()
    h.answers(True)
    h.open()
    b.w.run()
    assert b.radio.rx_on and not b.radio.host_answers

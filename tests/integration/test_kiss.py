# SPDX-License-Identifier: MIT
"""KISS layer tests: Python vs C codec, malformed input, simulated TNC, client.

Everything here is SYNTHETIC (simulated TNC, no radio)."""
import ctypes as C
import pathlib
import random
import sys
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host/sdk/python"))

import pytest  # noqa: E402

from m17link import core  # noqa: E402
from m17link import kiss as K  # noqa: E402
from m17link.client import KissClient, RxLoss, RxLsf, RxPacket, RxStream, ControlError  # noqa: E402
from m17link.tnc_sim import SimConfig, SimulatedTNC  # noqa: E402
from m17link.transport import SimTransport, TransportError  # noqa: E402

lib = core.lib
lib.kiss_encode.restype = C.c_size_t
lib.kiss_encode.argtypes = [C.c_uint8, C.c_uint8, C.c_char_p, C.c_size_t, C.c_char_p, C.c_size_t]
lib.m17kiss_crc16.restype = C.c_uint16
lib.m17kiss_crc16.argtypes = [C.c_char_p, C.c_size_t]


class CDecoder(C.Structure):
    _fields_ = [("frame", C.c_uint8 * 1024), ("frame_len", C.c_size_t), ("len", C.c_size_t),
                ("in_frame", C.c_bool), ("escaped", C.c_bool), ("discard", C.c_bool),
                ("frames", C.c_uint32), ("empty", C.c_uint32), ("overflow", C.c_uint32),
                ("bad_escape", C.c_uint32), ("noise_bytes", C.c_uint32)]


lib.kiss_decoder_init.argtypes = [C.POINTER(CDecoder)]
lib.kiss_decoder_feed.restype = C.c_int
lib.kiss_decoder_feed.argtypes = [C.POINTER(CDecoder), C.c_char_p, C.c_size_t, C.POINTER(C.c_size_t)]


def c_decode(data: bytes):
    d = CDecoder()
    lib.kiss_decoder_init(C.byref(d))
    out, off = [], 0
    while off < len(data):
        used = C.c_size_t()
        r = lib.kiss_decoder_feed(C.byref(d), data[off:], len(data) - off, C.byref(used))
        if r == 1:
            out.append(bytes(d.frame[:d.frame_len]))
        off += used.value
    return out, (d.frames, d.empty, d.overflow, d.bad_escape, d.noise_bytes)


def py_decode(data: bytes):
    dec = K.Decoder()
    fr = dec.feed(data)
    s = dec.stats
    return [bytes([f.type_byte]) + f.payload for f in fr], (s.frames, s.empty, s.overflow, s.bad_escape, s.noise_bytes)


def test_encode_matches_c():
    rng = random.Random(7)
    for _ in range(300):
        n = rng.randrange(0, 400)
        p = bytes(rng.choice([0xC0, 0xDB, rng.randrange(256)]) for _ in range(n))
        port = rng.randrange(3)
        out = C.create_string_buffer(2 * n + 4)
        k = lib.kiss_encode(port, 0, p, n, out, len(out))
        assert out.raw[:k] == K.encode(port, 0, p)
        assert lib.m17kiss_crc16(p, n) == K.crc16(p)


def test_decoder_matches_c_on_garbage():
    rng = random.Random(3)
    for trial in range(40):
        data = bytes(rng.choice([0xC0, 0xDB, 0xDC, 0xDD, rng.randrange(256), rng.randrange(256)])
                     for _ in range(rng.randrange(1, 5000)))
        if trial % 5 == 0:  # include a too-long frame
            data += b"\xc0" + b"\x11" * 1100 + b"\xc0"
        assert c_decode(data) == py_decode(data)


def test_truncated_and_split_frames():
    f = K.encode(2, 0, bytes(range(26)))
    dec = K.Decoder()
    got = []
    for b in f[:-1]:
        got += dec.feed(bytes([b]))
    assert got == []                       # truncated: nothing yet
    got = dec.feed(f[-1:])
    assert len(got) == 1 and got[0].payload == bytes(range(26))
    # a frame cut by a new FEND (cable glitch) is delivered short; M17 layer must reject it
    cut = f[:10] + K.encode(1, 0, b"x")
    fr = K.Decoder().feed(cut)
    with pytest.raises(ValueError):
        K.StreamFrame.parse(fr[0].payload)


def test_stream_frame_layout():
    lsf = core.lsf_bytes(core.addr_encode("@ALL"), core.addr_encode("N0CALL"), 0x05)
    fr = K.stream_frames(lsf, [bytes(16)] * 7)
    assert all(len(x) == 26 for x in fr)
    assert fr[0][:5] == lsf[:5] and fr[0][5] == 0
    assert fr[6][5] == 0 and fr[5][5] == 5 << 5 and fr[5][:5] == lsf[25:30]
    last = K.StreamFrame.parse(fr[-1])
    assert last.eos and last.fn == 6 and last.crc_ok


def _lsf(stream=True, src="N0CALL", data_type=2):
    return core.lsf_bytes(core.addr_encode("@ALL"), core.addr_encode(src), (1 if stream else 0) | (data_type << 1))


def armed_sim(**kw):
    t = [0.0]
    s = SimulatedTNC(SimConfig(**kw), clock=lambda: t[0])
    s.write(K.Control(K.OP_TX_ARM_REQUEST, 1).frame())
    s.read()
    assert s.operator_confirm()
    return s, t


def frames_of(b):
    return K.Decoder().feed(b)


def test_sim_defaults_to_no_tx():
    t = [0.0]
    s = SimulatedTNC(clock=lambda: t[0])
    s.write(K.encode(0, 0, b"hello"))
    s.write(K.encode(2, 0, _lsf()))
    for f in K.stream_frames(_lsf(), [bytes(16)] * 3):
        s.write(K.encode(2, 0, f))
    assert s.read() == b"" and s.counters.tx_bursts == 0
    assert s.counters.tx_refused >= 2
    # arm request alone does not arm; operator confirmation is required
    s.write(K.Control(K.OP_TX_ARM_REQUEST, 5).frame())
    r = K.Control.parse(frames_of(s.read())[0].payload)
    assert r.opcode == K.OP_TX_ARM_REQUEST | 0x80 and r.args == b"\x00" and not s.armed


def test_rx_only_profile_refuses_arm():
    s = SimulatedTNC(SimConfig(profile="lab-rx-only", tx_capable=False))
    s.write(K.Control(K.OP_TX_ARM_REQUEST, 9).frame())
    r = K.Control.parse(frames_of(s.read())[0].payload)
    assert r.opcode == K.OP_ERROR | 0x80 and r.args == bytes([K.OP_TX_ARM_REQUEST, K.ERR_NOT_ALLOWED])
    assert not s.operator_confirm() and not s.armed


def test_sim_basic_and_full_packet_loopback():
    s, _ = armed_sim()
    s.write(K.encode(0, 0, "שלום M17".encode()))
    fr = frames_of(s.read())
    assert [f.port for f in fr] == [1, 0]
    assert fr[1].payload == "שלום M17".encode()
    lsf = fr[0].payload[:30]
    assert K.lsf_valid(lsf) and core.addr_decode(int.from_bytes(lsf[6:12], "big"))[0] == "M17LINK"
    # full packet, SMS type 0x05: only port 1 carries it back
    p = K.full_packet(_lsf(stream=False, data_type=1), b"\x05hi\x00")
    s.write(K.encode(1, 0, p))
    fr = frames_of(s.read())
    assert [f.port for f in fr] == [1] and fr[0].payload == p
    # a full packet with a bad CRC is rejected, not transmitted
    n = s.counters.tx_bursts
    s.write(K.encode(1, 0, p[:-1] + bytes([p[-1] ^ 1])))
    assert s.read() == b"" and s.counters.tx_bursts == n and s.counters.protocol_violations == 1


def test_sim_stream_loopback_and_eos():
    s, t = armed_sim()
    lsf = _lsf()
    pays = [bytes([i] * 16) for i in range(12)]
    s.write(K.encode(2, 0, lsf))
    for f in K.stream_frames(lsf, pays):
        t[0] += 0.04
        s.write(K.encode(2, 0, f))
    fr = frames_of(s.read())
    assert fr[0].payload == lsf
    got = [K.StreamFrame.parse(f.payload) for f in fr[1:]]
    assert [g.payload for g in got] == pays
    assert [g.fn for g in got] == list(range(12)) and got[-1].eos and all(g.crc_ok for g in got)


def test_sim_underrun_sends_empty_frame():
    s, t = armed_sim()
    lsf = _lsf()
    s.write(K.encode(2, 0, lsf))
    for f in K.stream_frames(lsf, [bytes(16)] * 20)[:5]:
        t[0] += 0.04
        s.write(K.encode(2, 0, f))
    t[0] += 0.5  # host stalls
    fr = frames_of(s.read())
    assert s.counters.underruns == 1
    assert any(f.port == 2 and f.payload == b"" for f in fr)


def test_sim_max_tx_duration():
    s, t = armed_sim(max_tx_seconds=0.4)
    lsf = _lsf()
    s.write(K.encode(2, 0, lsf))
    for f in K.stream_frames(lsf, [bytes(16)] * 30):
        t[0] += 0.04
        s.write(K.encode(2, 0, f))
    assert s.counters.max_duration_stops == 1
    # longer packets than the limit are refused outright
    s.write(K.encode(0, 0, b"x" * 800))
    assert s.counters.max_duration_stops == 2


def test_sim_violation_terminates_stream_and_disarm_aborts():
    s, t = armed_sim()
    lsf = _lsf()
    s.write(K.encode(2, 0, lsf))
    s.write(K.encode(2, 0, K.stream_frames(lsf, [bytes(16)] * 3)[0]))
    s.write(K.encode(0, 0, b"interleaved packet"))  # not allowed during a stream
    assert s.counters.protocol_violations == 1 and s.counters.tx_aborted == 1
    s.write(K.encode(2, 0, lsf))
    s.write(K.Control(K.OP_TX_DISARM, 2).frame())
    assert not s.armed and s.counters.tx_aborted == 2
    # stream data without an LSF first is ignored
    s.write(K.encode(2, 0, bytes(26)))
    assert s.counters.protocol_violations == 2


def test_sim_queue_saturation_is_bounded():
    s, t = armed_sim(host_queue_frames=8, rx_queue_frames=4)
    lsf = _lsf()
    s.write(K.encode(2, 0, lsf))
    for f in K.stream_frames(lsf, [bytes(16)] * 20):
        s.write(K.encode(2, 0, f))  # same timestamp: arrives faster than real time
    assert s.counters.dropped_host_frames == 12
    for i in range(10):
        s.write(K.Control(K.OP_PING, i, b"p").frame())
    assert s.counters.dropped_rx_frames == 6 and len(frames_of(s.read())) == 4


def test_sim_polarity_mismatch_and_noise():
    s, t = armed_sim(noise_hz_rms=150.0, seed=4)
    s.write(K.encode(0, 0, b"noisy but fine"))
    assert frames_of(s.read())[-1].payload == b"noisy but fine"
    s.write(K.Control(K.OP_SET_POLARITY, 3, b"\x00\x01").frame())
    s.read()
    s.write(K.encode(0, 0, b"inverted"))
    assert all(f.cmd != 0 for f in frames_of(s.read()))  # receiver does not invert: nothing decodes
    s.write(K.Control(K.OP_SET_POLARITY, 4, b"\x01\x01").frame())
    s.read()
    s.write(K.encode(0, 0, b"inverted"))
    assert frames_of(s.read())[-1].payload == b"inverted"


# ---- client over the simulated transport ------------------------------------
def test_client_control_and_packets():
    sim = SimulatedTNC(SimConfig(underrun_seconds=1.0))
    with KissClient(SimTransport(sim)) as c:
        assert c.ping(b"abc")
        info = c.get_info()
        assert info.capabilities & K.CAP_SIMULATION and info.profile == "simulation"
        assert not c.request_tx_arm()
        st = c.get_status()
        assert st["arm_pending"] and not st["armed"]
        c.send_basic_packet(b"refused while disarmed")
        time.sleep(0.05)
        assert c.get_status()["tx_refused"] == 1
        sim.operator_confirm()
        c.send_basic_packet(b"after confirm")
        evs = list(c.events(timeout=1.0, max_events=2))
        assert isinstance(evs[0], RxPacket) and evs[1].data == b"after confirm"
        lsf = _lsf()
        assert c.send_stream(lsf, [bytes([i]) * 16 for i in range(5)], interval=0.01) == 5
        evs = list(c.events(timeout=1.0, max_events=6))
        assert isinstance(evs[0], RxLsf)
        assert [e.frame.fn for e in evs[1:]] == list(range(5))
        c.disarm_tx()
        assert not c.get_status()["armed"]


def test_client_control_errors_and_timeout():
    with KissClient(SimTransport(SimulatedTNC(SimConfig(tx_capable=False)))) as c:
        with pytest.raises(ControlError) as e:
            c.request_tx_arm()
        assert e.value.code == K.ERR_NOT_ALLOWED

    class Silent(SimTransport):
        def write(self, data):  # a plain KISS TNC that ignores our extension
            pass
    with KissClient(Silent()) as c:
        with pytest.raises(TimeoutError):
            c.control(K.OP_PING, b"x", timeout=0.2)


def test_client_reconnects_after_transport_error():
    t = SimTransport(fail_after_writes=1)
    with KissClient(t, reconnect_backoff=0.01) as c:
        assert c.ping(b"1")
        assert c.ping(b"2")  # second write fails once, client reopens and retries
        assert c.stats.reconnects == 1


def test_client_rx_queue_bounded():
    sim = SimulatedTNC()
    with KissClient(SimTransport(sim), rx_queue=3) as c:
        for i in range(10):
            sim.out.append(K.encode(0, 0, bytes([i])))
        time.sleep(0.3)
        evs = list(c.events(timeout=0.1))
        assert len(evs) == 3 and c.stats.rx_dropped == 7
        assert [e.data for e in evs] == [b"\x07", b"\x08", b"\x09"]


def test_client_rejects_malformed_tnc_output():
    sim = SimulatedTNC()
    with KissClient(SimTransport(sim)) as c:
        sim.out.append(K.encode(2, 0, bytes(30)))       # LSF with bad CRC
        sim.out.append(K.encode(2, 0, bytes(25)))       # wrong length
        sim.out.append(K.encode(1, 0, b"short"))
        sim.out.append(b"\xc0\x20\xdb\x00\xc0")         # bad escape
        sim.out.append(K.encode(2, 0, b""))             # loss of signal
        evs = list(c.events(timeout=0.3))
        assert len(evs) == 1 and isinstance(evs[0], RxLoss)
        assert c.stats.rx_malformed == 3


def test_client_keepalive_keeps_firmware_session():
    # The firmware drops the host session after 30 s of silence; the client pings before that
    sim = SimulatedTNC(SimConfig())
    with KissClient(SimTransport(sim), keepalive=0.05) as c:
        time.sleep(0.3)
        assert c.stats.keepalives >= 2
        assert c.ping()                     # the fire-and-forget replies did not confuse the control channel
    with KissClient(SimTransport(SimulatedTNC(SimConfig())), keepalive=None) as c:
        time.sleep(0.1)
        assert c.stats.keepalives == 0

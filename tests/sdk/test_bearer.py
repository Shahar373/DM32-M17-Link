# SPDX-License-Identifier: MIT
"""Unified host transport (m17link.bearer). SYNTHETIC: simulated TNC, simulated links, loopback UDP, recordings."""
import pathlib
import socket
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host/sdk/python"))

import pytest  # noqa: E402

from m17link import bearer as B  # noqa: E402
from m17link import kiss as K  # noqa: E402
from m17link.client import KissClient  # noqa: E402
from m17link.tnc_sim import SimConfig, SimulatedTNC  # noqa: E402
from m17link.transport import SimTransport  # noqa: E402


def test_callsign_roundtrip_matches_c_library():
    from m17link import core
    for cs in ["N0CALL", "AB1CD-7", "4X1ABC/P", "A", "ZZZZZZZZZ"]:
        assert B.decode_callsign(B.encode_callsign(cs)) == cs
        assert B.encode_callsign(cs) == core.addr_encode(cs)
    assert B.encode_callsign("@ALL") == B.ADDR_BROADCAST
    for bad in ["", "TOOLONGCALL", "AB_C"]:
        with pytest.raises(ValueError):
            B.encode_callsign(bad)


def test_lsf_is_valid_plain_and_typed():
    lsf = B.make_lsf("AB1CD", "N0CALL", stream=True, data_type=3, can=5)
    assert K.lsf_valid(lsf) and K.lsf_is_stream(lsf)
    t = int.from_bytes(lsf[12:14], "big")
    assert (t >> 1) & 3 == 3 and (t >> 7) & 0xF == 5 and t & 0x0018 == 0 and t & 0x0800 == 0
    assert not K.lsf_is_stream(B.make_lsf("AB1CD", "N0CALL", stream=False))


def test_stream_framing_detects_damage():
    for n in [0, 1, 12, 13, 100, B.STREAM_MTU]:
        data = bytes((i * 7) & 0xFF for i in range(n))
        frames = B.stream_frame_payloads(data)
        assert all(len(f) == 16 for f in frames) and len(frames) <= B.STREAM_MAX_FRAMES
        assert B.stream_unframe(b"".join(frames)) == data
        bad = bytearray(b"".join(frames))
        bad[(4 + n) // 2] ^= 0x40   # inside length + data + CRC (padding is not covered)
        assert B.stream_unframe(bytes(bad)) is None
    with pytest.raises(B.BearerError):
        B.stream_frame_payloads(bytes(B.STREAM_MTU + 1))
    assert B.stream_unframe(b"\x00") is None


def test_sim_pair_delivery_progress_and_stats():
    a, b = B.SimBearer.pair("N0CALL", "AB1CD", B.SimChannel(bps=3200, overhead_s=0.12), time_scale=50)
    with a, b:
        got = []
        b.on_receive(got.append)
        ts = [a.submit("AB1CD", f"msg {i}".encode()) for i in range(5)]
        for t in ts:
            assert t.wait(5) and t.state == B.TransferState.SENT and t.progress == 1.0
        d = b.receive(2)
        assert d.payload == b"msg 0" and d.src == "N0CALL" and d.meta["simulated"]
        st = a.status()
        assert st.queue.sent == 5 and st.protocol == B.Protocol.SIMULATION and a.capabilities.simulated
        assert len(got) == 5


def test_sim_loss_dup_corrupt_are_counted():
    a, b = B.SimBearer.pair("N0CALL", "AB1CD", B.SimChannel(loss=0.2, duplicate=0.2, corrupt=0.1, seed=7))
    with a, b:
        ts = [a.submit("AB1CD", bytes([i])) for i in range(30)]
        for t in ts:
            t.wait(2)
        time.sleep(0.05)
        n = b.stats.rx_delivered
        assert n == 30 - a.lost - a.corrupted + a.duplicated
        assert a.lost and a.duplicated and a.corrupted and b.stats.rx_rejected == a.corrupted


def test_queue_bound_cancel_and_close():
    a, _b = B.SimBearer.pair("N0CALL", "AB1CD", B.SimChannel(overhead_s=0.5), tx_queue=3)
    a.open()
    first = a.submit("AB1CD", b"x")
    time.sleep(0.05)              # first is on the air
    q = [a.submit("AB1CD", b"y") for _ in range(3)]
    with pytest.raises(B.BearerError):
        a.submit("AB1CD", b"z")
    assert a.stats.rejected_full == 1
    first.cancel()
    assert first.wait(2) and first.state == B.TransferState.CANCELLED
    q[0].cancel()
    a.close()
    assert all(t.done and t.state == B.TransferState.CANCELLED for t in q)
    with pytest.raises(B.BearerError):
        a.submit("AB1CD", b"after close")


def test_mtu_destination_and_rx_only_refused():
    a, _ = B.SimBearer.pair("N0CALL", "AB1CD", mtu=10)
    with a:
        with pytest.raises(B.BearerError):
            a.submit("AB1CD", bytes(11))
        with pytest.raises(ValueError):
            a.submit("not a call!", b"x")
    r, _ = B.SimBearer.pair("N0CALL", "AB1CD", can_transmit=False)
    with r:
        assert r.status().state == B.LinkState.RX_ONLY
        with pytest.raises(B.BearerError):
            r.submit("AB1CD", b"x")


def _tnc(**cfg):
    sim = SimulatedTNC(SimConfig(**cfg))
    c = KissClient(SimTransport(sim), keepalive=None).start()
    return sim, c


def test_m17_packet_bearer_needs_operator_arming():
    sim, c = _tnc()
    try:
        with B.M17PacketBearer(c, "N0CALL", pace=False) as pb:
            assert pb.armed() is False
            t = pb.submit("AB1CD", b"before arming")
            t.wait(2)
            assert pb.receive(0.5) is None          # the TNC refused: not armed
            assert c.get_status()["tx_refused"] >= 1
            c.request_tx_arm()
            assert sim.operator_confirm()
            t = pb.submit("AB1CD", b"hello over M17 packet")
            assert t.wait(2) and t.state == B.TransferState.SENT
            d = pb.receive(3)                       # loopback: the simulated second radio
            assert d and d.payload == b"hello over M17 packet" and d.src == "N0CALL" and d.dst == "AB1CD"
            assert d.meta["crc_ok"] and pb.armed() is True
    finally:
        c.close()


def test_m17_stream_bearer_roundtrip():
    sim, c = _tnc()
    try:
        c.request_tx_arm()
        sim.operator_confirm()
        with B.M17StreamBearer(c, "N0CALL", pace=True) as sb:
            data = bytes(range(200))
            t = sb.submit("AB1CD", data)
            assert t.wait(5) and t.state == B.TransferState.SENT
            d = sb.receive(3)
            assert d and d.payload == data and d.protocol == B.Protocol.M17_STREAM and d.meta["data_type"] == 1
    finally:
        c.close()


def test_m17_stream_bearer_cancel_sends_early_end():
    sim, c = _tnc()
    try:
        c.request_tx_arm()
        sim.operator_confirm()
        with B.M17StreamBearer(c, "N0CALL") as sb:
            t = sb.submit("AB1CD", bytes(1500))     # 95 frames, 3.8 s
            time.sleep(0.3)
            t.cancel()
            assert t.wait(2) and t.state == B.TransferState.CANCELLED and 0 < t.progress < 1
            assert sb.receive(0.5) is None          # the receiver's CRC never completes
    finally:
        c.close()


def test_dmr_ip_addressing_and_udp_loopback():
    assert B.dmr_radio_ip(2345678) == "12.35.202.206"
    assert B.dmr_host_ip(2345678) == "13.35.202.206"
    assert B.DmrIpBearer.resolve("tg:91") == "225.0.0.91"
    assert B.DmrIpBearer.resolve("127.0.0.1") == "127.0.0.1"
    with pytest.raises(OSError):
        B.DmrIpBearer.resolve("not-an-address")
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    with B.DmrIpBearer(port=port, bind="127.0.0.1") as d:
        assert d.capabilities.mtu == 556 and not d.capabilities.simulated
        t = d.submit("127.0.0.1", b"udp through the loopback, not the radio")
        assert t.wait(2) and t.state == B.TransferState.SENT
        got = d.receive(2)
        assert got.payload == b"udp through the loopback, not the radio" and got.src == "127.0.0.1"
        with pytest.raises(B.BearerError):
            d.submit("127.0.0.1", bytes(557))


def test_replay_bearer_decodes_a_recording(tmp_path):
    cli = ROOT / "build/tools/cli/m17link"
    if not cli.exists():
        pytest.skip("CLI not built")
    out = tmp_path / "p.sym"
    subprocess.run([str(cli), "gen", "--mode", "packet", "--src", "N0CALL", "--dst", "AB1CD", "--text", "replayed",
                    "--out", str(out), "--format", "sym"], check=True, capture_output=True)
    r = B.ReplayBearer(str(out))
    assert r.run() == 1 and not r.capabilities.can_transmit
    d = r.receive(0.1)
    assert d.payload.rstrip(b"\0") == b"replayed" and d.src == "N0CALL" and d.meta["packet_type"] == 0x05


def test_throughput_meter_is_measured():
    now = [0.0]
    m = B.ThroughputMeter(window=10, clock=lambda: now[0])
    assert m.bps() == 0
    for i in range(11):
        now[0] = i
        m.add(100)
    assert abs(m.bps() - 880.0) < 1e-6      # 1100 B over 10 s

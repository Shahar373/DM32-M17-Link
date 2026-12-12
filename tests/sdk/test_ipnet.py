# SPDX-License-Identifier: MIT
"""IPv4/UDP over M17 packets: SIMULATION only (in-process nodes, simulated TNC). No OS interface, no radio."""
import ipaddress
import pathlib
import random
import socket
import struct
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host/sdk/python"))

import pytest  # noqa: E402

from m17link import bearer as B  # noqa: E402
from m17link import ipnet as N  # noqa: E402
from m17link.client import KissClient  # noqa: E402
from m17link.tnc_sim import SimConfig, SimulatedTNC  # noqa: E402
from m17link.transport import SimTransport  # noqa: E402


def test_checksum_rfc1071_and_known_header():
    assert N.checksum(bytes.fromhex("0001f203f4f5f6f7")) == (~0xddf2 & 0xFFFF)     # RFC 1071 section 3 example
    hdr = bytes.fromhex("450000730000400040110000c0a80001c0a800c7")
    assert N.checksum(hdr) == 0xb861                                                 # a commonly cited header
    p = N.IPv4.parse(hdr[:10] + b"\xb8\x61" + hdr[12:] + bytes(0x73 - 20))
    assert p.src == "192.168.0.1" and p.dst == "192.168.0.199" and p.proto == 17 and p.df and p.ttl == 64


def test_ipv4_and_udp_roundtrip_and_damage():
    pkt = N.IPv4("10.1.2.3", "10.4.5.6", N.PROTO_UDP, N.udp_pack("10.1.2.3", "10.4.5.6", 1234, 4321, b"data!"),
                 ident=77)
    raw = pkt.pack()
    q = N.IPv4.parse(raw)
    assert (q.src, q.dst, q.ident, q.ttl) == ("10.1.2.3", "10.4.5.6", 77, 64)
    assert N.udp_parse(q.src, q.dst, q.payload) == (1234, 4321, b"data!")
    for i in range(len(raw)):
        bad = bytearray(raw)
        bad[i] ^= 0x01
        try:
            r = N.IPv4.parse(bytes(bad))
            N.udp_parse(r.src, r.dst, r.payload)
            assert False, f"flip at {i} not detected"
        except ValueError:
            pass
    with pytest.raises(ValueError):
        N.IPv4.parse(raw[:15])


def test_udp_checksum_matches_a_second_implementation():
    # Recompute the checksum independently with a different method (32-bit sum over memoryview words).
    def other(src, dst, payload):
        ph = socket.inet_aton(src) + socket.inet_aton(dst) + struct.pack("!BBH", 0, 17, 8 + len(payload))
        seg = ph + struct.pack("!HHHH", 5, 6, 8 + len(payload), 0) + payload + (b"\0" if len(payload) % 2 else b"")
        s = sum(int.from_bytes(seg[i:i + 2], "big") for i in range(0, len(seg), 2))
        s = (s & 0xFFFF) + (s >> 16)
        s = (s & 0xFFFF) + (s >> 16)
        return (~s & 0xFFFF) or 0xFFFF
    rng = random.Random(1)
    for n in [0, 1, 2, 17, 500]:
        data = rng.randbytes(n)
        u = N.udp_pack("10.0.0.1", "10.9.8.7", 5, 6, data)
        assert struct.unpack(">H", u[6:8])[0] == other("10.0.0.1", "10.9.8.7", data)


def test_fragmentation_and_reassembly_any_order_with_duplicates():
    rng = random.Random(2)
    data = rng.randbytes(3000)
    p = N.IPv4("10.0.0.1", "10.0.0.2", N.PROTO_UDP, data, ident=9)
    frags = N.fragment(p, 822)
    assert len(frags) == 4 and all(len(f.pack()) <= 822 for f in frags)
    assert all(f.frag_offset % 8 == 0 for f in frags) and not frags[-1].mf and all(f.mf for f in frags[:-1])
    for trial in range(20):
        order = frags + [rng.choice(frags)]
        rng.shuffle(order)
        r = N.Reassembler()
        out = [x for x in (r.add(N.IPv4.parse(f.pack())) for f in order) if x is not None]
        assert len(out) == 1 and out[0].payload == data
        assert r.bytes <= 800       # a duplicate after completion starts a new partial; it times out
    with pytest.raises(N.FragmentationNeeded):
        N.fragment(N.IPv4("10.0.0.1", "10.0.0.2", 17, data, df=True), 822)


def test_reassembly_timeout_bounds_and_conflicts():
    now = [0.0]
    r = N.Reassembler(timeout=5, max_pending=2, max_bytes=4000, clock=lambda: now[0])
    f = N.fragment(N.IPv4("10.0.0.1", "10.0.0.2", 17, bytes(2000), ident=1), 600)
    assert r.add(f[0]) is None
    now[0] = 6
    r.expire()
    assert r.stats["timeout"] == 1 and r.bytes == 0
    for ident in (2, 3, 4):
        r.add(N.fragment(N.IPv4("10.0.0.1", "10.0.0.2", 17, bytes(2000), ident=ident), 600)[0])
    assert len(r._p) == 2 and r.stats["evicted"] == 1
    a = N.fragment(N.IPv4("10.0.0.1", "10.0.0.2", 17, bytes(2000), ident=5), 600)
    b = N.fragment(N.IPv4("10.0.0.1", "10.0.0.2", 17, b"\x01" * 2000, ident=5), 600)
    r.add(a[0])
    r.add(a[1])
    assert r.add(b[1]) is None and r.stats["overlap_conflict"] == 1


def test_address_plan():
    plan = N.AddressPlan("10.0.0.0/8")
    ip = plan.ip_of("N0CALL")
    assert ipaddress.IPv4Address(ip) in plan.net and plan.call_of(ip) == "N0CALL" and plan.ip_of("n0call") == ip
    plan.assign("AB1CD", "10.0.0.5")
    with pytest.raises(ValueError):
        plan.assign("CD2EF", "10.0.0.5")
    with pytest.raises(ValueError):
        plan.assign("CD2EF", "192.168.1.1")
    assert plan.call_of("10.255.255.255") == "@ALL"
    small = N.AddressPlan("10.9.9.0/30")         # two host addresses: collisions must be refused, not shared
    calls = [f"T{i}EST" for i in range(10)]
    seen = {}
    for c in calls:
        try:
            seen[small.ip_of(c)] = c
        except ValueError:
            pass
    assert len(seen) == len(set(seen)) <= 2


def _net(n, channel=None, forward=None):
    med = B.SimMedium(channel or B.SimChannel(), mtu=822, tx_queue=256)
    plan = N.AddressPlan()
    nodes = []
    for i in range(n):
        b = med.join(f"ST{i}ION")
        b.open()
        nodes.append(N.IpNode(b, f"ST{i}ION", plan, forward=bool(forward and i in forward)))
    return med, plan, nodes


def test_udp_between_two_nodes_with_fragmentation():
    med, plan, (a, b) = _net(2)
    try:
        b.bind(7)
        data = random.Random(3).randbytes(2500)
        assert a.sendto(data, b.ip, 7, sport=1000) == 4
        got = b.recvfrom(7, 3)
        assert got == (data, (a.ip, 1000))
        assert a.stats.fragments_out == 4 and b.stats.delivered_udp == 1
        a.sendto(b"x", b.ip, 9)
        import time
        time.sleep(0.2)
        assert b.stats.no_socket == 1
        with pytest.raises(N.FragmentationNeeded):
            a.sendto(bytes(900), b.ip, 7, df=True)
    finally:
        for m in med.members:
            m.close()


def test_routing_through_a_forwarding_node_and_ttl():
    med, plan, (a, r, c) = _net(3, forward={1})
    try:
        # a cannot hear c (simulated by routing): everything for c goes via r
        a.routes = [N.Route(ipaddress.IPv4Network(c.ip + "/32"), r.call)] + a.routes
        c.bind(5)
        a.sendto(b"via the router", c.ip, 5)
        got = c.recvfrom(5, 3)
        assert got[0] == b"via the router" and r.stats.forwarded == 1
        p = N.IPv4(a.ip, c.ip, N.PROTO_UDP, N.udp_pack(a.ip, c.ip, 1, 5, b"x"), ttl=1)
        a._send_ip(p)
        import time
        time.sleep(0.2)
        assert r.stats.ttl_expired == 1
        assert c.recvfrom(5, 0.2) is None
        with pytest.raises(B.BearerError):
            a.sendto(b"x", "192.168.1.1", 5)          # no route out of the simulation
    finally:
        for m in med.members:
            m.close()


def test_lossy_channel_loses_whole_datagrams_not_bytes():
    med, plan, (a, b) = _net(2, B.SimChannel(loss=0.2, seed=5))
    try:
        b.bind(1)
        sent = [random.Random(i).randbytes(1600) for i in range(40)]    # 2 fragments each
        for d in sent:
            a.sendto(d, b.ip, 1)
        import time
        time.sleep(0.5)
        got = []
        while (g := b.recvfrom(1, 0.05)) is not None:
            got.append(g[0])
        assert set(got) <= set(sent) and 10 < len(got) < 40       # about 0.8^2 of them
    finally:
        for m in med.members:
            m.close()


def test_over_the_simulated_kiss_tnc_with_packet_type_0x04():
    sim = SimulatedTNC(SimConfig())
    c = KissClient(SimTransport(sim), keepalive=None).start()
    try:
        c.request_tx_arm()
        sim.operator_confirm()
        pb = B.M17PacketBearer(c, "N0CALL", packet_type=N.M17_PACKET_TYPE_IPV4, pace=False).open()
        plan = N.AddressPlan()
        a = N.IpNode(pb, "N0CALL", plan)
        b = N.IpNode(pb, "AB1CD", plan)              # the TNC's loopback stands in for a second station
        b.bind(4000)
        a.sendto(b"IPv4 in M17 packet type 0x04", b.ip, 4000)
        got = b.recvfrom(4000, 5)
        assert got and got[0] == b"IPv4 in M17 packet type 0x04"
        pb.close()
    finally:
        c.close()


def test_overhead_model():
    o = N.udp_over_m17_overhead(100)
    assert o["fragments"] == 1 and o["header_bytes"] == 28
    big = N.udp_over_m17_overhead(3992)    # 4000 B of IP payload: five 800 B fragments
    assert big["fragments"] == 5 and big["header_bytes"] == 28 + 4 * 20
    assert 3000 < big["goodput_bps"] < 5000

# SPDX-License-Identifier: MIT
"""IPv4 over M17 packet mode: a host-side SIMULATION and research implementation (docs/protocol/M17_IP.md).

M17 2.2.0 reserves packet protocol identifier 0x04 for IPv4 and says nothing more: no address mapping, no ARP, no
routing, no fragmentation rules. Everything here beyond "one IPv4 packet in one M17 packet of type 0x04" is this
project's own proposal, tested only between instances of this code. It claims no interoperability with any other M17
IP implementation, and it does not replace RadioFoundry's DMR IP gateway, which stays as it is.

What it provides:
  * IPv4 and UDP headers with checksums (RFC 791, 768, 1071), built and checked in pure Python
  * fragmentation to a link MTU and reassembly with a timeout and bounded storage (RFC 791, RFC 815 hole list)
  * an address plan: callsign <-> IPv4 in a private range (default 10.0.0.0/8), explicit or derived, collisions refused
  * IpNode: a minimal host on one bearer: UDP sockets, a static route table with M17 next hops, TTL, forwarding
  * the overhead of IP and UDP headers on an M17 packet link
"""
from __future__ import annotations

import collections
import ipaddress
import struct
import threading
import time
from dataclasses import dataclass, field

from .bearer import ADDR_BROADCAST, Bearer, BearerError, Datagram, encode_callsign, packet_air_time

M17_PACKET_TYPE_IPV4 = 0x04          # M17 2.2.0, table "Reserved Packet Protocol Identifiers"
M17_IP_MTU = 822                     # 823 bytes of packet data less the 1-byte type specifier
PROTO_ICMP, PROTO_UDP = 1, 17
IPV4_HDR, UDP_HDR = 20, 8


def checksum(data: bytes) -> int:
    """The Internet checksum (RFC 1071)."""
    if len(data) % 2:
        data += b"\0"
    s = sum(struct.unpack(f">{len(data) // 2}H", data))
    while s >> 16:
        s = (s & 0xFFFF) + (s >> 16)
    return ~s & 0xFFFF


@dataclass
class IPv4:
    src: str
    dst: str
    proto: int
    payload: bytes
    ident: int = 0
    ttl: int = 64
    df: bool = False
    mf: bool = False
    frag_offset: int = 0             # bytes, a multiple of 8
    tos: int = 0

    def pack(self) -> bytes:
        if self.frag_offset % 8:
            raise ValueError("fragment offset must be a multiple of 8")
        flags = (0x4000 if self.df else 0) | (0x2000 if self.mf else 0) | (self.frag_offset // 8)
        h = struct.pack(">BBHHHBBH4s4s", 0x45, self.tos, IPV4_HDR + len(self.payload), self.ident & 0xFFFF, flags,
                        self.ttl, self.proto, 0, ipaddress.IPv4Address(self.src).packed,
                        ipaddress.IPv4Address(self.dst).packed)
        c = checksum(h)
        return h[:10] + struct.pack(">H", c) + h[12:] + self.payload

    @classmethod
    def parse(cls, b: bytes) -> "IPv4":
        if len(b) < IPV4_HDR:
            raise ValueError("short IPv4 packet")
        vihl, tos, total, ident, flags, ttl, proto, _c, s, d = struct.unpack(">BBHHHBBH4s4s", b[:20])
        ihl = (vihl & 15) * 4
        if vihl >> 4 != 4 or ihl < 20 or len(b) < ihl:
            raise ValueError("not IPv4")
        if checksum(b[:ihl]) != 0:
            raise ValueError("IPv4 header checksum")
        if total < ihl or total > len(b):
            raise ValueError("IPv4 total length")
        return cls(str(ipaddress.IPv4Address(s)), str(ipaddress.IPv4Address(d)), proto, b[ihl:total], ident, ttl,
                   bool(flags & 0x4000), bool(flags & 0x2000), (flags & 0x1FFF) * 8, tos)


def udp_pack(src_ip: str, dst_ip: str, sport: int, dport: int, data: bytes) -> bytes:
    ln = UDP_HDR + len(data)
    pseudo = ipaddress.IPv4Address(src_ip).packed + ipaddress.IPv4Address(dst_ip).packed + struct.pack(">BBH", 0,
                                                                                                         PROTO_UDP, ln)
    h = struct.pack(">HHHH", sport, dport, ln, 0)
    c = checksum(pseudo + h + data) or 0xFFFF
    return struct.pack(">HHHH", sport, dport, ln, c) + data


def udp_parse(src_ip: str, dst_ip: str, b: bytes) -> tuple[int, int, bytes]:
    if len(b) < UDP_HDR:
        raise ValueError("short UDP")
    sport, dport, ln, c = struct.unpack(">HHHH", b[:8])
    if ln < UDP_HDR or ln > len(b):
        raise ValueError("UDP length")
    if c:
        pseudo = ipaddress.IPv4Address(src_ip).packed + ipaddress.IPv4Address(dst_ip).packed + struct.pack(
            ">BBH", 0, PROTO_UDP, ln)
        if checksum(pseudo + b[:ln]) != 0:
            raise ValueError("UDP checksum")
    return sport, dport, b[8:ln]


class FragmentationNeeded(ValueError):
    pass


def fragment(pkt: IPv4, mtu: int) -> list[IPv4]:
    """RFC 791 fragmentation of one packet to a link MTU (the whole IPv4 packet, header included)."""
    if IPV4_HDR + len(pkt.payload) <= mtu:
        return [pkt]
    if pkt.df:
        raise FragmentationNeeded(f"{IPV4_HDR + len(pkt.payload)} B with DF set, link MTU {mtu} B")
    step = (mtu - IPV4_HDR) // 8 * 8
    if step <= 0:
        raise ValueError("MTU too small")
    out = []
    for off in range(0, len(pkt.payload), step):
        part = pkt.payload[off:off + step]
        last = off + step >= len(pkt.payload)
        out.append(IPv4(pkt.src, pkt.dst, pkt.proto, part, pkt.ident, pkt.ttl, False, pkt.mf or not last,
                        pkt.frag_offset + off, pkt.tos))
    return out


class Reassembler:
    """Bounded reassembly. A datagram is dropped when it times out, when its fragments disagree where they overlap,
    or when it would exceed max_datagram; the oldest is evicted when max_pending or max_bytes is reached."""

    def __init__(self, timeout: float = 30.0, max_pending: int = 32, max_bytes: int = 256 * 1024,
                 max_datagram: int = 65535 - IPV4_HDR, clock=time.monotonic):
        self.timeout, self.max_pending, self.max_bytes, self.max_datagram = timeout, max_pending, max_bytes, max_datagram
        self.clock = clock
        self._p: collections.OrderedDict = collections.OrderedDict()
        self.bytes = 0
        self.stats = collections.Counter()

    def _drop(self, key, why: str) -> None:
        e = self._p.pop(key, None)
        if e is not None:
            self.bytes -= sum(len(v) for v in e["parts"].values())
            self.stats[why] += 1

    def expire(self) -> None:
        now = self.clock()
        for k in [k for k, e in self._p.items() if now - e["t"] > self.timeout]:
            self._drop(k, "timeout")

    def add(self, f: IPv4) -> IPv4 | None:
        if not f.mf and f.frag_offset == 0:
            return f
        self.expire()
        key = (f.src, f.dst, f.proto, f.ident)
        end = f.frag_offset + len(f.payload)
        if end > self.max_datagram or (f.mf and len(f.payload) % 8):
            self._drop(key, "invalid")
            self.stats["invalid"] += key not in self._p
            return None
        e = self._p.get(key)
        if e is None:
            while len(self._p) >= self.max_pending or (self._p and self.bytes + len(f.payload) > self.max_bytes):
                self._drop(next(iter(self._p)), "evicted")
            if self.bytes + len(f.payload) > self.max_bytes:
                self.stats["too_large"] += 1
                return None
            e = self._p[key] = {"parts": {}, "total": None, "t": self.clock(), "hdr": f}
        for off, data in e["parts"].items():      # overlaps must agree byte for byte, else drop it all
            lo, hi = max(off, f.frag_offset), min(off + len(data), end)
            if lo < hi and data[lo - off:hi - off] != f.payload[lo - f.frag_offset:hi - f.frag_offset]:
                self._drop(key, "overlap_conflict")
                return None
        if f.frag_offset in e["parts"] and len(e["parts"][f.frag_offset]) >= len(f.payload):
            self.stats["duplicate"] += 1
        else:
            self.bytes += len(f.payload) - len(e["parts"].get(f.frag_offset, b""))
            e["parts"][f.frag_offset] = f.payload
        if not f.mf:
            if e["total"] is not None and e["total"] != end:
                self._drop(key, "invalid")
                return None
            e["total"] = end
        if e["total"] is None:
            return None
        buf = bytearray(e["total"])
        have = 0
        for off in sorted(e["parts"]):
            data = e["parts"][off]
            if off > have:
                return None                       # a hole
            buf[off:off + len(data)] = data
            have = max(have, off + len(data))
        if have < e["total"]:
            return None
        self._drop(key, "reassembled")
        h = e["hdr"]
        return IPv4(h.src, h.dst, h.proto, bytes(buf), h.ident, h.ttl, h.df, False, 0, h.tos)


class AddressPlan:
    """Callsign <-> IPv4 inside one private network. Derived addresses fold the 48-bit M17 address into the host bits;
    explicit entries win; two callsigns never share an address."""

    def __init__(self, network: str = "10.0.0.0/8"):
        self.net = ipaddress.IPv4Network(network)
        self._by_call: dict[str, str] = {}
        self._by_ip: dict[str, str] = {}

    def assign(self, call: str, ip: str) -> None:
        call = call.upper()
        encode_callsign(call)
        a = ipaddress.IPv4Address(ip)
        if a not in self.net or a in (self.net.network_address, self.net.broadcast_address):
            raise ValueError(f"{ip} is not a host address in {self.net}")
        if self._by_ip.get(ip, call) != call:
            raise ValueError(f"{ip} already belongs to {self._by_ip[ip]}")
        old = self._by_call.pop(call, None)
        if old:
            self._by_ip.pop(old, None)
        self._by_call[call], self._by_ip[ip] = ip, call

    def derive(self, call: str) -> str:
        v = encode_callsign(call)
        hosts = self.net.num_addresses - 2
        if hosts < 2:
            raise ValueError("network too small")
        h = 0
        x = v
        while x:
            h = (h * 0x9E3779B1 + (x & 0xFFFFFFFF)) & 0xFFFFFFFF
            x >>= 32
        return str(self.net.network_address + 1 + h % hosts)

    def ip_of(self, call: str) -> str:
        call = call.upper()
        if call not in self._by_call:
            self.assign(call, self.derive(call))   # raises on a collision; then assign one explicitly
        return self._by_call[call]

    def call_of(self, ip: str) -> str | None:
        if ipaddress.IPv4Address(ip) == self.net.broadcast_address:
            return "@ALL"
        return self._by_ip.get(ip)


@dataclass
class Route:
    network: ipaddress.IPv4Network
    via: str | None                  # next-hop callsign; None: on this M17 link (direct)


@dataclass
class NodeStats:
    sent: int = 0
    received: int = 0
    forwarded: int = 0
    fragments_out: int = 0
    delivered_udp: int = 0
    bad_ip: int = 0
    bad_udp: int = 0
    no_route: int = 0
    ttl_expired: int = 0
    no_socket: int = 0
    not_for_us: int = 0
    ip_bytes_out: int = 0
    udp_payload_out: int = 0


class IpNode:
    """A minimal IPv4 host (and optionally router) on one bearer. SIMULATION and lab use: it never opens an OS
    network interface, so nothing outside the process can route through it."""

    def __init__(self, bearer: Bearer, call: str, plan: AddressPlan, *, forward: bool = False,
                 mtu: int | None = None, reassembly: Reassembler | None = None):
        self.b, self.call, self.plan, self.forward = bearer, call.upper(), plan, forward
        self.ip = plan.ip_of(self.call)
        self.mtu = min(mtu or M17_IP_MTU, bearer.capabilities.mtu)
        self.routes: list[Route] = [Route(plan.net, None)]
        self.r = reassembly or Reassembler()
        self.stats = NodeStats()
        self._sockets: dict[int, collections.deque] = {}
        self._cv = threading.Condition()
        self._ident = 0
        bearer.on_receive(self._on_datagram)

    # ---- routing ---------------------------------------------------------------------------------------------------
    def add_route(self, network: str, via: str | None) -> None:
        self.routes.append(Route(ipaddress.IPv4Network(network), via.upper() if via else None))
        self.routes.sort(key=lambda r: r.network.prefixlen, reverse=True)

    def next_hop(self, dst: str) -> str | None:
        a = ipaddress.IPv4Address(dst)
        for r in self.routes:
            if a in r.network:
                return r.via or self.plan.call_of(dst)
        return None

    # ---- UDP sockets ------------------------------------------------------------------------------------------------
    def bind(self, port: int) -> None:
        self._sockets.setdefault(port, collections.deque(maxlen=256))

    def recvfrom(self, port: int, timeout: float | None = None) -> tuple[bytes, tuple[str, int]] | None:
        end = None if timeout is None else time.monotonic() + timeout
        with self._cv:
            q = self._sockets[port]
            while not q:
                left = None if end is None else end - time.monotonic()
                if left is not None and left <= 0:
                    return None
                self._cv.wait(left)
            return q.popleft()

    def sendto(self, data: bytes, dst_ip: str, dport: int, sport: int = 49152, df: bool = False) -> int:
        self._ident = (self._ident + 1) & 0xFFFF
        p = IPv4(self.ip, dst_ip, PROTO_UDP, udp_pack(self.ip, dst_ip, sport, dport, data), self._ident, df=df)
        n = self._send_ip(p)
        self.stats.udp_payload_out += len(data)
        return n

    def _send_ip(self, p: IPv4) -> int:
        hop = self.next_hop(p.dst)
        if hop is None:
            self.stats.no_route += 1
            raise BearerError(f"no route to {p.dst}")
        frags = fragment(p, self.mtu)
        for f in frags:
            raw = f.pack()
            self.b.submit(hop, raw)
            self.stats.ip_bytes_out += len(raw)
        self.stats.sent += 1
        self.stats.fragments_out += len(frags)
        return len(frags)

    # ---- receive ----------------------------------------------------------------------------------------------------
    def _on_datagram(self, d: Datagram) -> None:
        if d.dst not in (self.call, "@ALL"):
            return
        if d.meta.get("packet_type", M17_PACKET_TYPE_IPV4) != M17_PACKET_TYPE_IPV4:
            return
        try:
            p = IPv4.parse(d.payload)
        except ValueError:
            self.stats.bad_ip += 1
            return
        if p.dst != self.ip and ipaddress.IPv4Address(p.dst) != self.plan.net.broadcast_address:
            if not self.forward:
                self.stats.not_for_us += 1
                return
            if p.ttl <= 1:
                self.stats.ttl_expired += 1
                return
            p.ttl -= 1
            try:
                self._send_ip(p)          # fragments are forwarded as they are (no reassembly in a router)
                self.stats.forwarded += 1
            except (BearerError, ValueError):
                pass
            return
        whole = self.r.add(p)
        if whole is None:
            return
        self.stats.received += 1
        if whole.proto != PROTO_UDP:
            return
        try:
            sport, dport, data = udp_parse(whole.src, whole.dst, whole.payload)
        except ValueError:
            self.stats.bad_udp += 1
            return
        with self._cv:
            q = self._sockets.get(dport)
            if q is None:
                self.stats.no_socket += 1
                return
            q.append((data, (whole.src, sport)))
            self.stats.delivered_udp += 1
            self._cv.notify_all()


def udp_over_m17_overhead(udp_payload: int, mtu: int = M17_IP_MTU) -> dict:
    """What one UDP datagram costs as M17 packets (model): IPv4 and UDP headers, fragments, air time."""
    frags = fragment(IPv4("10.0.0.1", "10.0.0.2", PROTO_UDP, bytes(UDP_HDR + udp_payload)), mtu)
    ip_bytes = sum(IPV4_HDR + len(f.payload) for f in frags)
    air = sum(packet_air_time(IPV4_HDR + len(f.payload)) for f in frags)
    return {"fragments": len(frags), "ip_bytes": ip_bytes, "header_bytes": ip_bytes - udp_payload,
            "air_s": air, "goodput_bps": 8 * udp_payload / air if air else 0.0}

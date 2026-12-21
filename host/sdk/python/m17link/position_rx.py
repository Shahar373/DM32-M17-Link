# SPDX-License-Identifier: MIT
"""Inbound position metadata for a Gateway host (F2): READ ONLY, EXPERIMENTAL.

A DM32 on a Pi forwards every CRC-valid packet and every received stream over KISS (docs/post-rc1/GATEWAY_REQUESTS_F1_F5.md F2).
This module turns the location reports in that traffic into ``InboundPosition`` records and nothing else: it transmits
nothing, enables no position sharing, and never adds what the sender did not send.

What is preserved, and what is UNKNOWN (None), never defaulted or estimated:

* source: the sender's callsign from the LSF. destination: the LSF destination ("@ALL" for a broadcast), None when the
  LSF was not delivered with the packet.
* position: latitude, longitude, altitude (VD v1: only when its flag bit says so).
* fix validity: META GNSS carries a validity field (``fix_valid`` from it). VD v1 carries NONE: ``fix_valid`` is None and
  ``fix_basis`` says "not carried" (a station only sends after its operator opted in, which is consent, not a fix flag).
  VD v2 (host and simulation only today): source "fixed" is False, source gps/host with a 2D/3D dimension is True.
* accuracy: META GNSS radius only; VD has none: ``accuracy_m`` None.
* time provenance: ``received_time_utc`` is this host's clock at receipt (``time_basis`` says so); ``fix_time_utc`` is the
  sender's claim and exists only in VD v2; otherwise None. A v1 or META GNSS position has no fix time and must never
  be presented as current.
* radio measurements (RSSI, quality, CAN, ref) only when the radio's RX_META for that reception arrived (GATEWAY_META).
"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from typing import Optional

from . import location as L
from . import vdata as V
from .bearer import decode_callsign
from .client import RxLsf, RxPacket, RxStream
from .kiss import RxMeta, META_PACKET

SCHEMA = "m17link.inbound_position.v1"
VD_RAW = 0x00
DT_VOICE_DATA = 3
META_WAIT_S = 0.5            # how long a position waits for the radio's RX_META before it is released without one
BROADCAST_ADDR = 0xFFFFFFFFFFFF


@dataclass(frozen=True)
class InboundPosition:
    schema: str
    source: str                          # sender callsign (LSF source)
    destination: Optional[str]           # "@ALL", a callsign, or None: the LSF was not available
    via: str                             # "packet" | "voice"
    protocol: str                        # "m17-vd-location-v1" | "m17-vd-location-v2" | "m17-meta-gnss"
    latitude: float
    longitude: float
    altitude_m: Optional[float]
    fix_valid: Optional[bool]            # None: not carried by this protocol
    fix_basis: str                       # "meta_gnss_validity" | "vd_v2_source" | "not_carried"
    position_source: Optional[str]       # gps | fixed | dmr | other | host (v2), None: not carried
    fix_dimension: Optional[int]         # 2, 3, None
    accuracy_m: Optional[float]          # None unless META GNSS carried a radius
    speed_kmh: Optional[float]
    heading_deg: Optional[float]
    fix_time_utc: Optional[str]          # the SENDER's claim, VD v2 only
    time_basis: str                      # "sender_claimed_utc" | "not_carried"
    received_time_utc: str               # this host's clock at receipt
    received_basis: str = "host_clock"
    vd_id: Optional[int] = None
    can: Optional[int] = None            # from the LSF type
    rssi_dbm: Optional[int] = None       # from RX_META, None: unknown
    quality: Optional[int] = None
    radio_ref: Optional[int] = None
    radio_meta: bool = False             # RX_META for this reception was seen
    consent_state: str = "shared"        # the station sent it; nothing here switches sharing on

    def to_dict(self) -> dict:
        return asdict(self)

    def to_event(self, source: str = "dm32-gateway", receiver_id: Optional[str] = None) -> dict:
        """The existing ``m17link.location.v1`` event, for the Station Map. Its legacy rules are unchanged: a VD v1 event
        keeps ``fix_valid`` true (the map's contract), the record above says None."""
        t = _epoch(self.received_time_utc)
        if self.protocol == "m17-meta-gnss":
            g = {"validity": 8 | (4 if self.altitude_m is not None else 0) | (2 if self.speed_kmh is not None else 0)
                 | (1 if self.accuracy_m else 0), "lat_deg": self.latitude, "lon_deg": self.longitude,
                 "alt_m": self.altitude_m, "speed_kmh": self.speed_kmh, "bearing": self.heading_deg,
                 "radius_log2": (int(self.accuracy_m).bit_length() - 1) if self.accuracy_m else None}
            ev = L.meta_gnss_event(g, callsign=self.source, source=source, received_time=t, receiver_id=receiver_id)
        else:
            loc = {"latitude": self.latitude, "longitude": self.longitude, "altitude_m": self.altitude_m,
                   "fix_time": _epoch(self.fix_time_utc) if self.fix_time_utc else None,
                   "position_source": self.position_source, "version": 2 if "v2" in self.protocol else 1}
            ev = L.vd_location_event(loc, callsign=self.source, source=source, received_time=t, receiver_id=receiver_id,
                                     rssi_dbm=self.rssi_dbm, message_id=self.vd_id)
        return ev


def _epoch(iso: str) -> float:
    import datetime as dt
    return dt.datetime.strptime(iso, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=dt.timezone.utc).timestamp()


@dataclass
class PositionStats:
    positions: int = 0
    duplicates: int = 0
    rejected: int = 0                    # a location body that is not a known format, out of range
    meta_without_position: int = 0       # META GNSS whose validity says no position
    other_packets: int = 0
    meta_matched: int = 0
    meta_missing: int = 0


@dataclass
class PositionReceiver:
    """Feed it the events of a KissClient (``client.get_event()``) in order; it returns the positions they contain."""
    clock: object = time.time
    accept_v2: bool = True               # VD location format B (host and simulation only today)
    # Pair a position with the next RX_META by arrival order, as before RC2.3 C5: a guess when frames are lost. False: a
    # position is returned at once without radio measurements, and the caller attaches exact ones (rx_assoc.py)
    pair_by_order: bool = True
    stats: PositionStats = field(default_factory=PositionStats)
    _rx: V.SlotReceiver = field(default_factory=V.SlotReceiver)
    _stream_src: int = 0
    _stream_dst: Optional[int] = None
    _stream_can: Optional[int] = None
    _pending: list = field(default_factory=list)      # [InboundPosition, deadline]
    _meta_seen: dict = field(default_factory=dict)

    def __post_init__(self):
        self._rx.loc_v2 = self.accept_v2

    # ---- the public entry points -------------------------------------------------------------------------------------
    def feed(self, ev) -> list[InboundPosition]:
        out: list[InboundPosition] = []
        now = self.clock()
        out.extend(self._release(now, force=False))
        if isinstance(ev, RxMeta):
            out.extend(self._meta(ev))
            return out
        pos = self._decode(ev, now)
        if not self.pair_by_order:
            return out + self._release(now, force=True) + ([pos] if pos is not None else [])
        if pos is not None:
            self._pending.append([pos, now + META_WAIT_S])
        # a position waits for the RX_META of its reception only if the radio sends them; the next event that is not
        # that RX_META releases it without radio measurements
        if not isinstance(ev, (RxLsf,)) and pos is None:
            out.extend(self._release(now, force=True))
        return out

    def flush(self) -> list[InboundPosition]:
        """Release whatever still waits for an RX_META (call it when the link is idle, or at the end of a run)."""
        return self._release(self.clock(), force=True)

    # ---- internals --------------------------------------------------------------------------------------------------
    def _release(self, now: float, force: bool) -> list[InboundPosition]:
        out, keep = [], []
        for p, due in self._pending:
            if force or now >= due:
                if not p.radio_meta:
                    self.stats.meta_missing += 1
                out.append(p)
            else:
                keep.append([p, due])
        self._pending = keep
        return out

    def _meta(self, m: RxMeta) -> list[InboundPosition]:
        out = []
        if self.pair_by_order and m.kind == META_PACKET and self._pending and m.location_vd:
            p, _ = self._pending.pop(0)
            import dataclasses
            p = dataclasses.replace(p, rssi_dbm=m.rssi_dbm, quality=m.quality, radio_ref=m.ref, can=m.can, radio_meta=True)
            self.stats.meta_matched += 1
            out.append(p)
        return out

    @staticmethod
    def _addrs(lsf: Optional[bytes]) -> tuple[Optional[int], Optional[int]]:
        if not lsf or len(lsf) < 12:
            return None, None
        return int.from_bytes(lsf[6:12], "big"), int.from_bytes(lsf[0:6], "big")

    @staticmethod
    def _dst_name(dst: Optional[int]) -> Optional[str]:
        if dst is None:
            return None
        return "@ALL" if dst == BROADCAST_ADDR else decode_callsign(dst)

    def _decode(self, ev, now: float) -> Optional[InboundPosition]:
        now_ms = int(now * 1000) & 0xFFFFFFFF
        if isinstance(ev, RxPacket) and ev.port == 1 and ev.crc_ok and ev.data:
            src, dst = self._addrs(ev.lsf)
            self._maybe_meta_gnss(ev.lsf, src, dst)
            if ev.data[0] != VD_RAW or src is None:
                self.stats.other_packets += 1
                return None
            msg, dup = self._rx.message(src, ev.data[1:], now_ms)
            return self._vd(msg, dup, src, dst, "packet", now, ev.lsf)
        if isinstance(ev, RxLsf):
            src, dst = self._addrs(ev.lsf)
            self._rx.end()
            self._stream_src, self._stream_dst = (src or 0), dst
            t = int.from_bytes(ev.lsf[12:14], "big") if len(ev.lsf) >= 14 else 0
            self._stream_can = (t >> 7) & 0xF
            if (t >> 1) & 3 != DT_VOICE_DATA:
                self._stream_src = 0
            self._stream_meta_gnss = self._maybe_meta_gnss(ev.lsf, src, dst, now)
            return self._stream_meta_gnss
        if isinstance(ev, RxStream) and self._stream_src:
            msg, dup = self._rx.push(self._stream_src, ev.frame.payload[8:16], now_ms)
            pos = self._vd(msg, dup, self._stream_src, self._stream_dst, "voice", now, None)
            if ev.frame.eos:
                self._rx.end()
                self._stream_src = 0
            return pos
        return None

    _stream_meta_gnss = None

    def _vd(self, msg, dup, src, dst, via, now, lsf) -> Optional[InboundPosition]:
        if msg is None or msg.type != V.LOCATION:
            return None
        if dup:
            self.stats.duplicates += 1
            return None
        try:
            loc = L.decode_vd_location(msg.body, accept_v2=self.accept_v2)
        except L.LocationError:
            self.stats.rejected += 1
            return None
        v2 = loc["version"] == 2
        psrc = loc["position_source"]
        if v2:
            fix_valid = False if psrc == "fixed" else (True if psrc in L.LIVE_SOURCES and loc["fix_dimension"] else None)
            basis = "vd_v2_source" if fix_valid is not None else "not_carried"
        else:
            fix_valid, basis = None, "not_carried"
        can = None
        if lsf is not None and len(lsf) >= 14:
            can = (int.from_bytes(lsf[12:14], "big") >> 7) & 0xF
        elif self._stream_can is not None:
            can = self._stream_can
        self.stats.positions += 1
        return InboundPosition(
            schema=SCHEMA, source=decode_callsign(src), destination=self._dst_name(dst), via=via,
            protocol=f"m17-vd-location-v{loc['version']}", latitude=loc["latitude"], longitude=loc["longitude"],
            altitude_m=loc["altitude_m"], fix_valid=fix_valid, fix_basis=basis, position_source=psrc,
            fix_dimension=loc["fix_dimension"], accuracy_m=None, speed_kmh=None, heading_deg=None,
            fix_time_utc=L.iso(loc["fix_time"]) if loc["fix_time"] else None,
            time_basis="sender_claimed_utc" if loc["fix_time"] else "not_carried",
            received_time_utc=L.iso(now), vd_id=msg.id, can=can)

    def _maybe_meta_gnss(self, lsf, src, dst, now: Optional[float] = None) -> Optional[InboundPosition]:
        """LSF META of type GNSS (no encryption, subtype 1): the position of the sender in the header itself."""
        if not lsf or len(lsf) < 28 or src is None:
            return None
        t = int.from_bytes(lsf[12:14], "big")
        if (t >> 3) & 3 != 0 or (t >> 5) & 3 != 1:
            return None
        meta = bytes(lsf[14:28])
        if not any(meta):
            return None
        now = self.clock() if now is None else now
        key = (src, meta)
        self._meta_seen = {k: v for k, v in self._meta_seen.items() if now - v < 30}
        if key in self._meta_seen:
            self.stats.duplicates += 1
            return None
        self._meta_seen[key] = now
        g = L.decode_meta_gnss(meta)
        v = g["validity"]
        if not v & 8:
            self.stats.meta_without_position += 1          # counted, never shown as a position
            return None
        self.stats.positions += 1
        moving = bool(v & 2)
        pos = InboundPosition(
            schema=SCHEMA, source=decode_callsign(src), destination=self._dst_name(dst),
            via="voice" if t & 1 else "packet", protocol="m17-meta-gnss", latitude=g["lat_deg"], longitude=g["lon_deg"],
            altitude_m=g["alt_m"] if v & 4 else None, fix_valid=True, fix_basis="meta_gnss_validity", position_source=None,
            fix_dimension=None, accuracy_m=float(2 ** g["radius_log2"]) if v & 1 else None,
            speed_kmh=g["speed_kmh"] if moving else None,
            heading_deg=float(g["bearing"]) if moving and g["bearing"] < 360 else None, fix_time_utc=None,
            time_basis="not_carried", received_time_utc=L.iso(now), can=(t >> 7) & 0xF)
        if t & 1:
            return pos            # a stream's header: returned by the RxLsf branch
        self._pending.append([pos, now + META_WAIT_S])
        return None

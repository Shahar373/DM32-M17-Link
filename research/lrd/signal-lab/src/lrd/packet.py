# SPDX-License-Identifier: MIT
"""What the information bits mean. The sender's identity is not sent: the CRC is masked with the pair's number (docs/PROTOCOL.md).

position, 72 bits:  kind 2 | urgent 1 | number 5 | latitude 24 | longitude 25 | altitude 9 | battery 3 | fix age 3
text:               kind 2 | urgent 1 | number 5 | coding 1 | payload, padded with zeros          (9 bits, then the text)
kinds: 0 position from GPS, 1 position typed in by hand (never shown as a GPS fix), 2 no valid fix (no coordinates), 3 text"""
from __future__ import annotations

import dataclasses

import numpy as np

from . import text as T

GPS, MANUAL, NOFIX, TEXT = 0, 1, 2, 3
AGE_S = (5, 15, 30, 60, 300, 1800)                      # class i: younger than AGE_S[i]; 6: older; 7: unknown
ALT_LO, ALT_STEP = -500, 10
CRC, HEAD = 24, 9
CLASSES = (96, 176, 288, 448, 576)                      # information bits, CRC included; 96 also carries the position


@dataclasses.dataclass(frozen=True)
class Position:
    lat: float | None
    lon: float | None
    alt_m: int | None = None
    battery: int | None = None                          # percent
    age_s: float | None = None
    number: int = 0
    kind: int = GPS
    urgent: bool = False


def _put(*fields):
    out = []
    for v, n in fields:
        assert 0 <= v < 1 << n, (v, n)
        out += [(v >> (n - 1 - i)) & 1 for i in range(n)]
    return np.array(out, np.uint8)


def _get(b, *widths):
    out, i = [], 0
    for n in widths:
        out.append(int("".join(map(str, b[i:i + n])), 2))
        i += n
    return out


def pack_position(p: Position):
    if p.kind not in (GPS, MANUAL, NOFIX):
        raise ValueError("kind")
    la = lo = 0
    if p.kind != NOFIX:
        if p.lat is None or p.lon is None or not (-90 <= p.lat <= 90) or not (-180 <= p.lon <= 180):      # also refuses NaN
            raise ValueError("no such place")
        la = min((1 << 24) - 1, round((p.lat + 90) * (1 << 24) / 180))
        lo = round((p.lon + 180) * (1 << 25) / 360) % (1 << 25)
    alt = 511 if p.alt_m is None or p.kind == NOFIX else int(np.clip(round((p.alt_m - ALT_LO) / ALT_STEP), 0, 510))
    bat = 7 if p.battery is None else round(min(max(p.battery, 0), 100) * 6 / 100)
    age = 7 if p.age_s is None or p.age_s < 0 else next((i for i, s in enumerate(AGE_S) if p.age_s < s), 6)
    return _put((p.kind, 2), (int(p.urgent), 1), (p.number % 32, 5), (la, 24), (lo, 25), (alt, 9), (bat, 3), (age, 3))


def unpack_position(b):
    kind, urgent, number, la, lo, alt, bat, age = _get(b, 2, 1, 5, 24, 25, 9, 3, 3)
    if kind == TEXT:
        raise ValueError("not a position")
    if kind == NOFIX:
        if la or lo:
            raise ValueError("coordinates without a fix")
        la = lo = None
    return dict(kind=kind, urgent=bool(urgent), number=number, lat=None if la is None else la * 180 / (1 << 24) - 90, lon=None if lo is None else lo * 360 / (1 << 25) - 180,
                alt_m=None if alt == 511 else ALT_LO + alt * ALT_STEP, battery=None if bat == 7 else round(bat * 100 / 6),
                fix_age=None if age == 7 else ((0, *AGE_S)[age], AGE_S[age] if age < 6 else None))


def pack_short_position(p: Position):
    """55 bits: 16 + 16 bits of the same grid without their high parts, a cell of about 78 km. Right only when the receiver knows a place (its own, or
    the last one of this sender) less than half a cell away. An option, never the default."""
    b = pack_position(p)
    return np.concatenate([b[:8], b[16:32], b[41:57], b[57:]])


def unpack_short_position(b, near_lat, near_lon):
    def full(low, near, n):
        k = round((near - low) / 65536)
        return (low + k * 65536) % (1 << n)
    la, lo = _get(b[8:40], 16, 16)
    la = full(la, (near_lat + 90) * (1 << 24) / 180, 24)
    lo = full(lo, (near_lon + 180) * (1 << 25) / 360, 25)
    return unpack_position(np.concatenate([b[:8], _put((la, 24), (lo, 25)), b[40:]]))


def pack_text(s, number=0, urgent=False, model="2s"):
    """-> information bits, already padded to the smallest class that holds them, or None when the text needs more than one message."""
    a = T.encode(s, T.Model.load(model))
    u = np.unpackbits(np.frombuffer(s.encode(), np.uint8))
    a, coding = (a, 0) if len(a) <= len(u) + 8 else (np.concatenate([_put((len(u) // 8, 8)), u]) if len(u) < 2048 else a, 1)
    b = np.concatenate([_put((TEXT, 2), (int(urgent), 1), (number % 32, 5), (coding, 1)), np.asarray(a, np.uint8)])
    k = next((k for k in CLASSES if b.size + CRC <= k), None)
    return None if k is None else np.concatenate([b, np.zeros(k - CRC - b.size, np.uint8)])


def unpack_text(b, model="2s"):
    kind, urgent, number, coding = _get(b, 2, 1, 5, 1)
    if kind != TEXT:
        raise ValueError("not a text")
    s = np.packbits(b[17:17 + 8 * _get(b[9:17], 8)[0]]).tobytes().decode() if coding else T.decode(b[HEAD:], T.Model.load(model))
    return dict(kind=kind, urgent=bool(urgent), number=number, text=s)

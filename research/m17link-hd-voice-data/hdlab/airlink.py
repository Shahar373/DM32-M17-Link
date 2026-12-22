# SPDX-License-Identifier: MIT
"""The HD DATA state machines over real frames: arq.Msg -> symbols -> (samples) -> receiver events -> arq.Msg."""
from __future__ import annotations

from . import hdproto as H
from .arq import COMPLETE, NOT_SEEN, Msg


def to_symbols(m: Msg, dst: int, src: int):
    if m.kind == "data":
        return H.data_burst(dst, src, m.session, m.mcs, m.block, m.frames, m.meta, H.F_ACK_REQ, m.meta["crc"])
    if m.kind == "control":
        return H.control_burst(dst, src, m.session, m.mcs, bytes([m.block & 255]) + bytes(7) + m.meta["crc"].to_bytes(4, "big"))
    v = m.meta["crc"] if m.flags & COMPLETE else int(max(0, m.meta["memory_s"])) if m.flags & NOT_SEEN else 0
    return H.ack_burst(dst, src, m.session, m.mcs, m.block, m.meta.get("got", ()), m.flags, v)


def from_events(ev, me: int, stations: dict) -> Msg | None:
    """The burst addressed to `me`, with the frames that passed their CRC; None if its header was not received. stations: number -> name."""
    h = next((e["header"] for e in ev if e["event"] == "header"), None)
    if h is None or h.dst != me or h.src not in stations:
        return None
    src, m = stations[h.src], h.meta
    if h.kind == H.KIND_DATA:
        meta = {"block_frames": m[1], "bytes": int.from_bytes(m[2:6], "big"), "crc": int.from_bytes(m[6:10], "big")}
        n = H.MCS[h.codec]
        total = -(-meta["bytes"] // n)
        f = {}
        for e in ev:
            if e["event"] == "data" and e["block"] == m[0]:
                k = m[0] * H.WINDOW + e["index"]
                if k < total:                                       # the last frame's padding is cut by the object's length
                    f[e["index"]] = e["payload"][:meta["bytes"] - k * n] if k == total - 1 else e["payload"]
        return Msg("data", src, h.session, f, m[0], h.codec, meta)
    if h.kind == H.KIND_CONTROL:
        return Msg("control", src, h.session, block=m[0], mcs=h.codec, meta={"crc": int.from_bytes(m[8:12], "big")})
    if h.kind != H.KIND_ACK:
        return None
    v = int.from_bytes(m[1:5], "big")
    meta = {"crc": v} if h.flags & COMPLETE else {"memory_s": v} if h.flags & NOT_SEEN else {"got": H.ack_set(h)[1]}
    return Msg("ack", src, h.session, block=m[0], mcs=h.codec, meta=meta, flags=h.flags)

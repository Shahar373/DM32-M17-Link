# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""SYNTHETIC M17 IQ for offline tests: the DM32's message formats through the real M17Link Core encoder and FM
modulator. Everything made here is labelled SYNTHETIC; nothing here transmits (it only computes samples).

The payload bytes follow the firmware exactly (firmware/apps/m17l_msgr.c, docs/protocol/M17LINK_VD.md):
  sms        packet type 0x05 + UTF-8 + one NUL                 (Messages -> Write message, broadcast)
  vd_packet  packet type 0x00 + VD message (0xD1, CRC-16)       (a message to a named station, receipts asked)
  vd_stream  VD slots in the data half of Codec 2 1600 frames   (Deliver: "With my next PTT", 1600 codec)
"""
from __future__ import annotations

import ctypes as C

import numpy as np

from m17link import core, vdata  # noqa: E402

BROADCAST = 0xFFFFFFFFFFFF
DEV_SCALE = 1.0


def addr(cs: str) -> int:
    if cs.upper() in ("@ALL", "ALL", "BROADCAST"):
        return BROADCAST
    a = core.addr_encode(cs)
    if a is None:
        raise ValueError(f"not an M17 callsign: {cs!r}")
    return a


def lsf(src: str, dst: str = "@ALL", can: int = 0, stream_type: int | None = None,
        meta_gnss: bytes | None = None) -> bytes:
    """LSF as the DM32 builds it (m17_engine.c): DST, SRC, TYPE = CAN<<7 (packet) or 0x0007|CAN<<7 (1600).
    meta_gnss (simulation only): a META GNSS field, encryption subtype 1, as other M17 equipment sends it."""
    t = (can & 0xF) << 7
    if stream_type is not None:
        t |= 1 | (stream_type << 1)
    if meta_gnss is not None:
        return core.lsf_bytes(addr(dst), addr(src), t | (1 << 5), meta_gnss)
    return core.lsf_bytes(addr(dst), addr(src), t)


def _loc_args(text: str) -> dict:
    """Synthetic location items (Phase 16): "lat,lon" (v1) or "lat,lon;fix=<UTC s>;src=gps|fixed|host|dmr|other"
    (format B). Synthetic coordinates only."""
    head, *opts = text.split(";")
    lat, lon = (float(x) for x in head.split(","))
    kv = dict(o.split("=", 1) for o in opts if "=" in o)
    return {"lat": lat, "lon": lon, "fix": float(kv["fix"]) if "fix" in kv else None, "src": kv.get("src")}


def location_message(text: str, msg_id: int = 1) -> vdata.Message:
    from m17link import location as m17loc
    a = _loc_args(text)
    if a["src"] is None and a["fix"] is None:
        return vdata.Message.location(a["lat"], a["lon"], id=msg_id)
    body = m17loc.encode_vd_location_v2(a["lat"], a["lon"], fix_time=a["fix"], source=a["src"] or "gps")
    return vdata.Message(vdata.LOCATION, body, msg_id)


def sms_payload(text: str) -> bytes:
    return b"\x05" + text.encode("utf-8") + b"\x00"


def vd_packet_payload(text: str, msg_id: int = 1, ack: bool = True) -> bytes:
    return b"\x00" + vdata.Message.text(text, id=msg_id, ack=ack).encode()


def baseband(kind: str, text: str, src: str, dst: str = "@ALL", can: int = 0, msg_id: int = 1) -> np.ndarray:
    """48 kHz FM deviation baseband (Hz) of one transmission."""
    if kind == "sms":
        bb = core.synth_packet_baseband(lsf(src, dst, can), sms_payload(text))
    elif kind == "vd_packet":
        bb = core.synth_packet_baseband(lsf(src, dst, can), vd_packet_payload(text, msg_id, dst != "@ALL"))
    elif kind == "vd_stream":
        m = vdata.Message.text(text, id=msg_id, dst=0 if dst == "@ALL" else addr(dst))
        slots = list(vdata.slot_stream([m.encode()], repeats=2))       # the firmware queues it twice
        slots = [bytes(8)] * 2 + slots + [bytes(8)] * 2
        pay = b"".join(bytes(8) + s for s in slots)                    # codec half silent (zeros) in the test
        bb = core.synth_stream_baseband(lsf(src, dst, can, stream_type=3), pay, len(slots))
    elif kind == "raw":
        bb = core.synth_packet_baseband(lsf(src, dst, can), text.encode("latin-1"))
    elif kind == "location":
        # a VD location in a packet (text: see _loc_args), as m17l_msgr's packet route would carry it
        bb = core.synth_packet_baseband(lsf(src, dst, can), b"\x00" + location_message(text, msg_id).encode(loc_v2=True))
    elif kind == "location_stream":
        # a VD location riding on a 1600 voice+data transmission, as the radio sends it with "Share my position" on
        slots = list(vdata.slot_stream([location_message(text, msg_id).encode(loc_v2=True)], repeats=1))
        slots = [bytes(8)] * 2 + slots + [bytes(8)] * 2
        pay = b"".join(bytes(8) + s for s in slots)
        bb = core.synth_stream_baseband(lsf(src, dst, can, stream_type=3), pay, len(slots))
    elif kind == "meta_gnss":
        # an SMS whose LSF carries META GNSS (text "lat,lon|message"); validity 8 = position valid
        from m17link import location as m17loc
        pos, _, msg = text.partition("|")
        a = _loc_args(pos)
        meta = m17loc.encode_meta_gnss(a["lat"], a["lon"], validity=8 if a["src"] != "none" else 0)
        bb = core.synth_packet_baseband(lsf(src, dst, can, meta_gnss=meta), sms_payload(msg or "gnss"))
    elif kind == "sms_lost_lsf":
        # an SMS whose LSF frame is destroyed (40 ms of noise after the 40 ms preamble), its packet frames intact:
        # the receiver must not name a sender for it (Phase 12.3 attribution case). Seeded by the text
        x = np.frombuffer(core.synth_packet_baseband(lsf(src, dst, can), sms_payload(text)), np.float32).copy()
        rng = np.random.default_rng(sum(text.encode("utf-8")))
        x[1920:3840] = rng.normal(0, 800, 1920).astype(np.float32)
        return x
    else:
        raise ValueError(kind)
    return np.frombuffer(bb, dtype=np.float32).copy()


def to_iq(bb48: np.ndarray, rate: float, offset_hz: float) -> np.ndarray:
    """Resample the 48 kHz deviation to `rate` and FM-modulate it at `offset_hz` (unit amplitude, complex64)."""
    if rate != 48000.0:
        t_in = np.arange(len(bb48)) / 48000.0
        t_out = np.arange(int(len(bb48) * rate / 48000.0)) / rate
        x = np.interp(t_out, t_in, bb48).astype(np.float32)
    else:
        x = bb48.astype(np.float32)
    x = np.ascontiguousarray(x)
    out = np.empty(2 * len(x), dtype=np.float32)
    ph = C.c_double(0.0)
    core.lib.m17_fm_iq(x.ctypes.data_as(C.POINTER(C.c_float)), len(x), float(rate), float(offset_hz), C.byref(ph),
                       out.ctypes.data_as(C.POINTER(C.c_float)))
    return out.view(np.complex64)


def scene(items: list[dict], rate: float, offset_hz: float, *, amplitude: float = 0.3, noise: float = 0.003,
          gap_s: float = 0.4, seed: int = 1, cfo_hz: float = 0.0) -> np.ndarray:
    """Several transmissions with silence between them, in noise. items: dicts for baseband() (kind, text, src...).

    amplitude is the signal's |z| (0.3 = -10.5 dBFS); noise is the per-component standard deviation."""
    rng = np.random.default_rng(seed)
    gap = np.zeros(int(gap_s * rate), dtype=np.complex64)
    parts = [gap]
    for it in items:
        if it.get("kind") == "silence":                       # extra silence of it["seconds"]
            parts.append(np.zeros(int(it["seconds"] * rate), dtype=np.complex64))
            continue
        bb = baseband(it.get("kind", "sms"), it["text"], it.get("src", "4Z5ABC"), it.get("dst", "@ALL"),
                      it.get("can", 0), it.get("msg_id", 1))
        parts += [to_iq(bb, rate, offset_hz + cfo_hz) * np.float32(amplitude), gap]
    z = np.concatenate(parts)
    if noise:
        z = z + (rng.normal(0, noise, len(z)) + 1j * rng.normal(0, noise, len(z))).astype(np.complex64)
    return z.astype(np.complex64)


def to_int16(z: np.ndarray) -> np.ndarray:
    """As SDRconnect delivers IQ: interleaved signed 16-bit, full scale 32768 (clips like a real ADC would)."""
    return np.clip(np.round(z.view(np.float32) * 32768.0), -32768, 32767).astype("<i2")


def from_int16(q: np.ndarray) -> np.ndarray:
    return (q.astype(np.float32) / 32768.0).view(np.complex64)


# The ten field-test messages (Phase 12 brief, A3), in logical UTF-8 order.
FIELD_MESSAGES = ["TEST 001", "TEST 002", "Hello Shahar", "בדיקת קשר", "בדיקת קשר מספר 1", "אני מחוץ לבית",
                  "הודעה מהרדיו לטלגרם", "TEST 008 בדיקה בעברית", "שלום 4Z5ABC", "הודעה מספר 10 בשעה 18:30"]

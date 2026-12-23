# SPDX-License-Identifier: MIT
"""What one HD DATA transfer carries: an envelope of 10 bytes and a typed body. All integers big-endian.

    0  0xD1        envelope, version 1
    1  kind        1 text, 2 position, 3 telemetry, 4 file, 5 voice message
    2  object id   u32, random; the SAME when the operator sends an object again, so the receiving station shows it once
    6  created     u32, UTC seconds, 0 = the sending station does not know the time
   10  body

    text       UTF-8, 1..4000 B, no NUL
    position   VD location body v1 (11 B) or format B with fix time and source (16 B): m17link.location;
               or D1 (12 B), what a radio sends of itself: m17link.telemetry.locv2d
    telemetry  DT1 (12 B): m17link.telemetry.devtel
    file       name length u8, name UTF-8, first 8 bytes of SHA-256(content), content
    voice      voice.py

Existing body formats are reused; nothing new is invented for position or telemetry. A receiver checks the whole object before it confirms
it. An object that is not one of these is refused (REJECTED at the sender), never stored and never guessed at."""
from __future__ import annotations

import hashlib
import secrets
import struct
from dataclasses import dataclass

from m17link import location as LOC
from m17link.payloads import safe_name
from m17link.telemetry import devtel, locv2d

from . import voice

MAGIC = 0xD1
HDR = struct.Struct(">BBII")
TEXT, POSITION, TELEMETRY, FILE, VOICE = 1, 2, 3, 4, 5
KINDS = {TEXT: "text", POSITION: "position", TELEMETRY: "telemetry", FILE: "file", VOICE: "voice"}
MAX_TEXT, MAX_NAME = 4000, 64


class ObjectError(ValueError):
    pass


@dataclass(frozen=True)
class Object:
    kind: int
    object_id: int
    created: int
    body: bytes

    @property
    def kind_name(self):
        return KINDS[self.kind]

    def pack(self) -> bytes:
        return HDR.pack(MAGIC, self.kind, self.object_id, self.created) + self.body

    def value(self) -> dict:
        """The checked content as plain values."""
        return _CHECK[self.kind](self.body)


def new_id() -> int:
    return secrets.randbits(32)


def _make(kind, body, created, object_id):
    o = Object(kind, new_id() if object_id is None else object_id, int(created or 0) & 0xFFFFFFFF, bytes(body))
    o.value()
    return o


def text(s: str, created=0, object_id=None) -> Object:
    try:
        b = s.encode("utf-8")
    except UnicodeEncodeError as e:
        raise ObjectError(f"text cannot be sent as UTF-8: {e.reason}") from None
    return _make(TEXT, b, created, object_id)


def position(lat, lon, *, alt_m=None, fix_time=None, source="gps", fix_dimension=None, created=0, object_id=None) -> Object:
    """Format B: with fix time and source, so an old or typed-in position can never look like a current fix."""
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (alt_m is not None and not -32768 <= alt_m <= 32767):
        raise ObjectError("position out of range")
    if source not in LOC.SRC_NAMES.values():
        raise ObjectError(f"unknown position source {source!r}")
    return _make(POSITION, LOC.encode_vd_location_v2(lat, lon, fix_time=fix_time, source=source, alt_m=None if alt_m is None else round(alt_m),
                                                     fix_dimension=fix_dimension), created, object_id)


def telemetry(t: devtel.DT1, created=0, object_id=None) -> Object:
    return _make(TELEMETRY, devtel.encode(t), created, object_id)


def file(name: str, content: bytes, created=0, object_id=None) -> Object:
    n = safe_name(name).encode()
    if len(n) > MAX_NAME:                                       # keep the ending, cut on a character
        stem, dot, ext = n.rpartition(b".")
        ext = dot + ext if stem and len(ext) <= 10 else b""
        n = n[:MAX_NAME - len(ext)].decode("utf-8", "ignore").encode() + ext
    return _make(FILE, bytes([len(n)]) + n + hashlib.sha256(content).digest()[:8] + content, created, object_id)


def voice_message(v: "voice.Recording", created=0, object_id=None) -> Object:
    return _make(VOICE, v.pack(), created, object_id)


def _text(b):
    if not 1 <= len(b) <= MAX_TEXT:
        raise ObjectError(f"text of {len(b)} bytes (1 to {MAX_TEXT})")
    try:
        s = b.decode("utf-8")
    except UnicodeDecodeError:
        raise ObjectError("text is not UTF-8") from None
    if "\0" in s:
        raise ObjectError("text with a NUL")
    return {"text": s}


def position_d1(body: bytes, created=0, object_id=None) -> Object:
    """A position with its age and accuracy, as a radio's own report has it: body from locv2d.encode."""
    return _make(POSITION, body, created, object_id)


def _position(b):
    if len(b) == locv2d.LEN:
        try:
            d = locv2d.decode(b)
        except locv2d.D1Error as e:
            raise ObjectError(str(e)) from None
        if d.lat is None:
            raise ObjectError("a position without a fix")
        return {"latitude": d.lat, "longitude": d.lon, "altitude_m": None if d.alt_m is None else float(d.alt_m), "fix_time": None,
                "position_source": "gps" if d.fix_valid else None, "fix_dimension": 3 if d.fix == locv2d.FIX_3D else None, "version": "D1",
                "age_s": d.age_s, "age_older": d.age_older, "accuracy_m": d.acc_max_m, "speed_mps": d.speed_mps, "course_deg": d.course_deg}
    try:
        return LOC.decode_vd_location(b, accept_v2=True)
    except LOC.LocationError as e:
        raise ObjectError(str(e)) from None


def _telemetry(b):
    try:
        t = devtel.decode(b)
    except devtel.DT1Error as e:
        raise ObjectError(str(e)) from None
    return {k: sorted(v) if isinstance(v, frozenset) else v for k, v in vars(t).items()}


def _file(b):
    n = b[0] if b else 0
    if not 1 <= n <= MAX_NAME or len(b) < 9 + n:
        raise ObjectError("file header")
    try:
        name = b[1:1 + n].decode("utf-8")
    except UnicodeDecodeError:
        raise ObjectError("file name is not UTF-8") from None
    if safe_name(name) != name:
        raise ObjectError("unsafe file name")
    data = b[9 + n:]
    if hashlib.sha256(data).digest()[:8] != b[1 + n:9 + n]:
        raise ObjectError("file digest does not match")
    return {"name": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "content": data}


def _voice(b):
    try:
        r = voice.Recording.unpack(b)
    except voice.VoiceError as e:
        raise ObjectError(str(e)) from None
    return {"codec": r.codec.name, "duration_s": r.duration_s, "frames": len(r.frames), "bytes": len(b)}


_CHECK = {TEXT: _text, POSITION: _position, TELEMETRY: _telemetry, FILE: _file, VOICE: _voice}


def unpack(data: bytes) -> Object:
    """A received object, checked whole. Raises ObjectError."""
    if len(data) < HDR.size:
        raise ObjectError("too short")
    magic, kind, oid, created = HDR.unpack_from(data)
    if magic != MAGIC:
        raise ObjectError(f"unknown envelope 0x{magic:02x}")
    if kind not in KINDS:
        raise ObjectError(f"unknown kind {kind}")
    o = Object(kind, oid, created, bytes(data[HDR.size:]))
    o.value()
    return o

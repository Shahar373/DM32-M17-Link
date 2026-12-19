# SPDX-License-Identifier: MIT
"""Application envelope for structured DATA ONLY / APL binary payloads (proposal `m17link.app.v1`, HOST only).

APL already has kinds 1 text, 2 binary, 3 file. Structured messages are APL kind 2 whose first two bytes say what
they are, so a receiver can route them to an existing screen or reject them safely without parsing the body:

    0xA1 | app:u8 | body            (A = application, 1 = version)

Known apps and their bodies reuse existing formats; nothing new is invented for position or battery:
    1 EXT_TEXT   UTF-8, 1..800 B, no NUL                 -> Messenger
    2 POSITION   VD location body v1 (11 B) or format B (16 B)   [`vdata`, `location`]  -> position screen / Station Map
    3 TELEMETRY  n x (channel:u8, value:i32), 1..32      -> status / telemetry view
    4 STATUS     code:u8 [UTF-8 <= 40 B]                 -> status line
    5 BATTERY    mv:u16 percent:u8 charging:u8           -> battery view
Anything else (unknown version, unknown app, bad length, bad UTF-8) is rejected with a reason and never reaches a UI.
"""
from __future__ import annotations

import dataclasses
import struct

MAGIC = 0xA1
APP_EXT_TEXT, APP_POSITION, APP_TELEMETRY, APP_STATUS, APP_BATTERY = 1, 2, 3, 4, 5
TARGET = {APP_EXT_TEXT: "messenger", APP_POSITION: "position", APP_TELEMETRY: "telemetry", APP_STATUS: "status",
          APP_BATTERY: "battery"}
MAX_TEXT, MAX_STATUS_TEXT, MAX_TELEMETRY = 800, 40, 32


class Rejected(ValueError):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclasses.dataclass
class AppMessage:
    app: int
    body: bytes
    target: str
    value: object


def _utf8(b: bytes, lo: int, hi: int, what: str) -> str:
    if not lo <= len(b) <= hi:
        raise Rejected(f"{what}_length")
    try:
        s = b.decode("utf-8")
    except UnicodeDecodeError:
        raise Rejected(f"{what}_utf8") from None
    if "\x00" in s:
        raise Rejected(f"{what}_nul")
    return s


def encode(app: int, value) -> bytes:
    if app == APP_EXT_TEXT:
        body = _utf8(value.encode(), 1, MAX_TEXT, "text").encode()
    elif app == APP_POSITION:
        lat, lon, alt = value
        body = struct.pack(">iihB", round(lat * 1e7), round(lon * 1e7), int(alt), 1)
    elif app == APP_TELEMETRY:
        if not 1 <= len(value) <= MAX_TELEMETRY:
            raise Rejected("telemetry_count")
        body = b"".join(struct.pack(">Bi", c, v) for c, v in value)
    elif app == APP_STATUS:
        code, text = value
        body = bytes([code]) + _utf8(text.encode(), 0, MAX_STATUS_TEXT, "status").encode()
    elif app == APP_BATTERY:
        body = struct.pack(">HBB", *value)
    else:
        raise Rejected("unknown_app")
    return bytes([MAGIC, app]) + body


def decode(p: bytes) -> AppMessage:
    if len(p) < 3 or p[0] != MAGIC:
        raise Rejected("not_an_app_message")
    app, body = p[1], p[2:]
    if app == APP_EXT_TEXT:
        v = _utf8(body, 1, MAX_TEXT, "text")
    elif app == APP_POSITION:
        if len(body) not in (11, 16):
            raise Rejected("position_length")
        lat, lon, alt, fl = struct.unpack(">iihB", body[:11])
        if not (-900000000 <= lat <= 900000000 and -1800000000 <= lon <= 1800000000):
            raise Rejected("position_range")
        if fl & ~1:
            raise Rejected("position_flags")
        v = (lat / 1e7, lon / 1e7, alt if fl & 1 else None, "format_b" if len(body) == 16 else "v1")
    elif app == APP_TELEMETRY:
        if len(body) % 5 or not 1 <= len(body) // 5 <= MAX_TELEMETRY:
            raise Rejected("telemetry_length")
        v = [struct.unpack(">Bi", body[i:i + 5]) for i in range(0, len(body), 5)]
    elif app == APP_STATUS:
        if not body:
            raise Rejected("status_length")
        v = (body[0], _utf8(body[1:], 0, MAX_STATUS_TEXT, "status"))
    elif app == APP_BATTERY:
        if len(body) != 4:
            raise Rejected("battery_length")
        mv, pct, chg = struct.unpack(">HBB", body)
        if pct > 100 and pct != 255:
            raise Rejected("battery_percent")
        v = (mv, pct, chg)
    else:
        raise Rejected("unknown_app")
    return AppMessage(app, body, TARGET[app], v)

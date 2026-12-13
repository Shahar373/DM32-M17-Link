# SPDX-License-Identifier: MIT
"""Quick replies in the `m17link.quick_replies` v1 format (Q-3; Session 3, docs/architecture/HEBREW_SUPPORT.md on
claude/radio-ui-hebrew), validated against what the radio's firmware actually accepts.

The radio stores each reply in `m17l_msgr_t.quick[M17L_MSGR_QUICK][M17L_MSGR_QUICK_LEN + 1]` and refuses a text
whole (never cuts it) when `m17l_msgr_set_quick` fails: more than M17L_MSGR_QUICK_LEN UTF-8 bytes, empty, a NUL, or
UTF-8 that `m17l_vd.c utf8_ok` rejects (overlong, surrogate, out of range, cut). The document format adds: NFC, no
control characters, no bidi marks, ids 1-99, unique.

Limits are in bytes, not characters: a Hebrew letter is 2 bytes, the sheqel sign 3.

FIRMWARE: the default build's values in firmware/apps/m17l_msgr.h (24 bytes, 8 replies). PROPOSED: the experimental
long store (CONFIG_M17LINK_MSG_LONG, 48 bytes, 12 replies; S2-2). A radio that offers QR_GET reports its own limits
in the record (radio_limits); until one has been read, Studio validates against FIRMWARE, so a document that passes
here is one every radio stores. The record codec and the QR_GET / QR_SET parser are at the end of this module; the
transfer itself is KissClient.quick_replies_get / quick_replies_set (Phase 9.5). Nothing here transmits on the air.
"""
from __future__ import annotations

import json
import unicodedata
from dataclasses import dataclass

FORMAT = "m17link.quick_replies"
VERSION = 1


@dataclass(frozen=True)
class Limits:
    max_bytes: int          # UTF-8 bytes of one reply (M17L_MSGR_QUICK_LEN)
    max_replies: int        # M17L_MSGR_QUICK
    source: str


FIRMWARE = Limits(24, 8, "firmware/apps/m17l_msgr.h: M17L_MSGR_QUICK_LEN 24, M17L_MSGR_QUICK 8")
PROPOSED = Limits(48, 12, "CONFIG_M17LINK_MSG_LONG (experimental msg-long profile): M17L_MSGR_QUICK_LEN 48, M17L_MSGR_QUICK 12")
MESSAGE_TEXT_MAX = 80       # M17L_VD_TEXT_MAX: UTF-8 bytes of one text message

BIDI_MARKS = {"\u200e", "\u200f", "\u061c", "\u202a", "\u202b", "\u202c", "\u202d", "\u202e", "\u2066", "\u2067",
              "\u2068", "\u2069"}


def firmware_utf8_ok(b: bytes) -> bool:
    """m17l_vd.c utf8_ok: strict UTF-8, no NUL."""
    if b"\x00" in b:
        return False
    try:
        b.decode("utf-8", errors="strict")       # Python rejects overlong, surrogates and > U+10FFFF as the C does
    except UnicodeDecodeError:
        return False
    return True


def text_problems(text: str, limits: Limits = FIRMWARE) -> list[str]:
    """Why the radio (or the format) would refuse this reply; empty if it is fine."""
    out = []
    if not text:
        return ["empty"]
    b = text.encode("utf-8", errors="surrogatepass")
    if not firmware_utf8_ok(b):
        out.append("not valid UTF-8 for the radio")
    if len(b) > limits.max_bytes:
        out.append(f"{len(b)} bytes, the radio holds {limits.max_bytes} (refused whole, never cut)")
    if unicodedata.normalize("NFC", text) != text:
        out.append("not NFC")
    if any(unicodedata.category(c) == "Cc" for c in text):
        out.append("control character")
    if any(c in BIDI_MARKS for c in text):
        out.append("bidi mark (the radio drops them)")
    return out


def byte_count(text: str) -> int:
    return len(text.encode("utf-8", errors="surrogatepass"))


def build(texts: list[str], limits: Limits = FIRMWARE, ids: list[int] | None = None) -> dict:
    """A v1 document. Texts are NFC-normalized; nothing is cut: validate() reports what does not fit."""
    ids = ids or list(range(1, len(texts) + 1))
    return {"format": FORMAT, "version": VERSION, "max_bytes": limits.max_bytes,
            "replies": [{"id": i, "text": unicodedata.normalize("NFC", t)} for i, t in zip(ids, texts)]}


def validate(doc: dict, limits: Limits = FIRMWARE) -> list[str]:
    """Every reason the document would not be stored whole on a radio with these limits (empty = fine). A reader
    takes any version up to the one it knows and ignores unknown keys; a higher version is refused."""
    errs = []
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        return [f"not a {FORMAT} document"]
    v = doc.get("version")
    if not isinstance(v, int) or v < 1:
        errs.append("version missing or invalid")
    elif v > VERSION:
        return [f"version {v} is newer than this reader ({VERSION}): refused, not guessed at"]
    mb = doc.get("max_bytes")
    if not isinstance(mb, int) or mb < 1:
        errs.append("max_bytes missing or invalid")
    elif mb > limits.max_bytes:
        errs.append(f"max_bytes {mb} is more than the radio holds ({limits.max_bytes})")
    cap = min(mb, limits.max_bytes) if isinstance(mb, int) and mb > 0 else limits.max_bytes
    reps = doc.get("replies")
    if not isinstance(reps, list):
        return errs + ["replies missing"]
    if len(reps) > limits.max_replies:
        errs.append(f"{len(reps)} replies, the radio holds {limits.max_replies}")
    seen = set()
    for k, r in enumerate(reps, 1):
        if not isinstance(r, dict) or not isinstance(r.get("text"), str):
            errs.append(f"reply {k}: no text")
            continue
        i = r.get("id")
        if not isinstance(i, int) or not 1 <= i <= 99:
            errs.append(f"reply {k}: id must be 1-99")
        elif i in seen:
            errs.append(f"reply {k}: id {i} repeated")
        seen.add(i)
        for p in text_problems(r["text"], Limits(cap, limits.max_replies, limits.source)):
            errs.append(f"reply {k} ({r['text']!r}): {p}")
    return errs


def dumps(doc: dict) -> str:
    return json.dumps(doc, ensure_ascii=False, indent=1) + "\n"


def loads(s: str | bytes) -> dict:
    if isinstance(s, bytes):
        s = s.decode("utf-8")
    return json.loads(s)


# ---- the radio's compact record and QR_GET / QR_SET (Phase 9.5; firmware/apps/m17l_quick.h, m17l_qsync.h) ---------
# The same bytes tools/quick_replies.py writes; kept here so the SDK and Studio need nothing from tools/.
RECORD_MAGIC = b"QR"
RECORD_VERSION = 1
RECORD_HDR = 6
ID_MAX = 99
# m17l_quick_status_t, in order (QR_SET's status byte, QR_GET's set_status)
STATUS_NAMES = ("ok", "format", "crc", "version", "count", "long", "text", "id", "dup_id")
STATUS_NONE = 0xFF
QSYNC_VERSION = 1
QSYNC_HDR = 4
F_PERSISTENT, F_PENDING, F_NO_SNAPSHOT = 0x01, 0x02, 0x04


class RecordError(ValueError):
    """A record or document the radio would refuse: code is one of STATUS_NAMES, or "invalid" (validate() errors)."""

    def __init__(self, code: str, msg: str):
        super().__init__(f"{code}: {msg}")
        self.code = code


def crc16(data: bytes) -> int:
    """CRC-16/CCITT-FALSE, as m17l_quick_crc16."""
    crc = 0xFFFF
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def _radio_text_ok(raw: bytes, max_bytes: int) -> bool:
    """m17l_quick_text_ok: 1..max bytes, strict UTF-8, no C0/C1 control, DEL or bidi mark."""
    if not raw or len(raw) > max_bytes or not firmware_utf8_ok(raw):
        return False
    t = raw.decode("utf-8")
    return not any(ord(c) < 0x20 or 0x7F <= ord(c) <= 0x9F or c in BIDI_MARKS for c in t)


def to_record(doc: dict, limits: Limits = FIRMWARE) -> bytes:
    """A SET record for a document that validate() accepts for these limits; RecordError otherwise (never cut)."""
    errs = validate(doc, limits)
    if errs:
        raise RecordError("invalid", "; ".join(errs))
    body = bytearray(RECORD_MAGIC + bytes([RECORD_VERSION, len(doc["replies"]), limits.max_bytes & 0xFF, 0]))
    for r in doc["replies"]:
        raw = r["text"].encode("utf-8")
        body += bytes([r["id"], len(raw)]) + raw
    return bytes(body) + crc16(bytes(body)).to_bytes(2, "big")


def check_record(rec: bytes, slots: int, max_bytes: int) -> int:
    """m17l_quick_check for a radio with these limits: the status code (0 ok, see STATUS_NAMES)."""
    if len(rec) < RECORD_HDR + 2 or rec[:2] != RECORD_MAGIC:
        return 1
    if crc16(rec[:-2]) != int.from_bytes(rec[-2:], "big"):
        return 2
    if rec[2] != RECORD_VERSION:
        return 3
    at, end, seen = RECORD_HDR, len(rec) - 2, set()
    for k in range(rec[3]):
        if at + 2 > end:
            return 1
        rid, n = rec[at], rec[at + 1]
        at += 2
        if n > end - at:
            return 1
        if k >= slots:
            return 4
        if rid == 0 or rid > ID_MAX:
            return 7
        if rid in seen:
            return 8
        seen.add(rid)
        if n > max_bytes:
            return 5
        if not _radio_text_ok(rec[at:at + n], max_bytes):
            return 6
        at += n
    return 0 if at == end else 1


def from_record(rec: bytes) -> dict:
    """A radio's record -> a v1 document, with the radio's own limits under "radio" (slots 0: a SET record)."""
    st = check_record(rec, 32, 255)
    if st:
        raise RecordError(STATUS_NAMES[st], "not a valid quick reply record")
    count, max_bytes, slots = rec[3], rec[4], rec[5]
    at, replies = RECORD_HDR, []
    for _ in range(count):
        rid, n = rec[at], rec[at + 1]
        replies.append({"id": rid, "text": rec[at + 2:at + 2 + n].decode("utf-8")})
        at += 2 + n
    doc = {"format": FORMAT, "version": VERSION, "max_bytes": max_bytes, "replies": replies}
    if slots:
        doc["radio"] = {"slots": slots, "max_bytes": max_bytes}
    return doc


def radio_limits(doc: dict) -> Limits:
    """The limits a radio's GET record reports."""
    r = doc.get("radio") or {}
    return Limits(int(r.get("max_bytes", doc["max_bytes"])), int(r.get("slots", 0)), "reported by the radio (QR_GET)")


@dataclass(frozen=True)
class QrState:
    """A QR_GET answer (m17l_qsync_get): the last SET's sequence and status, and the list when not pending."""
    version: int
    persistent: bool          # False on every firmware today: the list is RAM only, lost at power-off
    pending: bool             # a SET waits for the radio's UI task: ask again
    no_snapshot: bool         # the radio's messenger has not started yet: ask again
    set_seq: int
    set_status: int           # STATUS_NONE before the first SET
    record: bytes

    @property
    def set_status_name(self) -> str:
        return "none" if self.set_status == STATUS_NONE else (
            STATUS_NAMES[self.set_status] if self.set_status < len(STATUS_NAMES) else f"unknown({self.set_status})")

    @property
    def document(self) -> dict | None:
        return from_record(self.record) if self.record else None


def parse_qr_get(args: bytes) -> QrState:
    if len(args) < QSYNC_HDR:
        raise RecordError("format", f"QR_GET answer of {len(args)} bytes")
    if args[0] != QSYNC_VERSION:
        raise RecordError("version", f"QR_GET answer version {args[0]}: this reader knows {QSYNC_VERSION}")
    f = args[1]
    return QrState(args[0], bool(f & F_PERSISTENT), bool(f & F_PENDING), bool(f & F_NO_SNAPSHOT), args[2], args[3],
                   bytes(args[QSYNC_HDR:]))


def same_list(a: dict, b: dict) -> bool:
    """Readback check: the same replies (id and text) in the same order."""
    return [(r["id"], r["text"]) for r in a["replies"]] == [(r["id"], r["text"]) for r in b["replies"]]

#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""quick_replies: convert M17Link quick replies between the desktop's JSON document (m17link.quick_replies v1,
docs/architecture/HEBREW_SUPPORT.md Q-3) and the radio's compact record (firmware/apps/m17l_quick.h).

  quick_replies.py to-record replies.json [--slots 8 --max-bytes 24]   JSON -> record (hex on stdout)
  quick_replies.py to-json RECORD_HEX                                  record (e.g. a radio's GET) -> JSON
  quick_replies.py check replies.json [--slots 12 --max-bytes 48]      validate against a radio's limits

The rules are the radio's (m17l_quick_check), plus NFC, which the firmware cannot check without Unicode tables: a
reply that does not fit is refused, whole, never cut. Nothing here talks to a radio. Docs:
docs/architecture/QUICK_REPLY_BACKEND.md
"""
import argparse
import json
import sys
import unicodedata

FORMAT = "m17link.quick_replies"
VERSION = 1
MAGIC = b"QR"
ID_MAX = 99
# the radio's defaults (firmware/apps/m17l_msgr.h): 8 slots of 24 bytes; CONFIG_M17LINK_MSG_LONG: 12 of 48
DEFAULT_SLOTS = 8
DEFAULT_MAX_BYTES = 24
BIDI_MARKS = {0x061C, 0x200E, 0x200F, 0x202A, 0x202B, 0x202C, 0x202D, 0x202E, 0x2066, 0x2067, 0x2068, 0x2069}


class QuickError(ValueError):
    """A document or record the radio would refuse. code: the firmware's m17l_quick_status_name."""

    def __init__(self, code, msg):
        super().__init__(f"{code}: {msg}")
        self.code = code


def crc16(data: bytes) -> int:
    """CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF), as m17l_quick_crc16"""
    crc = 0xFFFF
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def check_text(text: str, max_bytes: int, where: str) -> bytes:
    if not isinstance(text, str) or text == "":
        raise QuickError("text", f"{where}: empty or not a string")
    if unicodedata.normalize("NFC", text) != text:
        raise QuickError("text", f"{where}: not NFC")
    for ch in text:
        cp = ord(ch)
        if cp < 0x20 or cp == 0x7F or 0x80 <= cp <= 0x9F:
            raise QuickError("text", f"{where}: control character U+{cp:04X}")
        if cp in BIDI_MARKS:
            raise QuickError("text", f"{where}: bidi mark U+{cp:04X}")
        if 0xD800 <= cp <= 0xDFFF:
            raise QuickError("text", f"{where}: surrogate")
    raw = text.encode("utf-8")
    if len(raw) > max_bytes:
        raise QuickError("long", f"{where}: {len(raw)} UTF-8 bytes, the radio holds {max_bytes}")
    return raw


def check_doc(doc: dict, slots: int = DEFAULT_SLOTS, max_bytes: int = DEFAULT_MAX_BYTES) -> list:
    """The document's replies as [(id, utf8 bytes)], or QuickError. Unknown keys are ignored"""
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise QuickError("format", f"not a {FORMAT} document")
    ver = doc.get("version")
    if not isinstance(ver, int) or ver < 1:
        raise QuickError("format", "no version")
    if ver > VERSION:
        raise QuickError("version", f"version {ver}: this reader knows {VERSION}")
    replies = doc.get("replies")
    if not isinstance(replies, list):
        raise QuickError("format", "no replies list")
    if len(replies) > slots:
        raise QuickError("count", f"{len(replies)} replies, the radio has {slots} slots")
    out, seen = [], set()
    for k, r in enumerate(replies):
        if not isinstance(r, dict):
            raise QuickError("format", f"reply {k + 1} is not an object")
        rid = r.get("id")
        if not isinstance(rid, int) or isinstance(rid, bool) or not 1 <= rid <= ID_MAX:
            raise QuickError("id", f"reply {k + 1}: id must be 1..{ID_MAX}")
        if rid in seen:
            raise QuickError("dup_id", f"reply {k + 1}: id {rid} twice")
        seen.add(rid)
        out.append((rid, check_text(r.get("text"), max_bytes, f"reply {k + 1} (id {rid})")))
    return out


def encode(replies: list, max_bytes: int = DEFAULT_MAX_BYTES) -> bytes:
    """A SET record: [(id, utf8 bytes)] in display order"""
    body = bytearray(MAGIC + bytes([VERSION, len(replies), max_bytes & 0xFF, 0]))
    for rid, raw in replies:
        body += bytes([rid, len(raw)]) + raw
    return bytes(body) + crc16(bytes(body)).to_bytes(2, "big")


def decode(rec: bytes) -> dict:
    """A record (a radio's GET answer) -> the JSON document, with the radio's limits under "radio" """
    if len(rec) < 8 or rec[:2] != MAGIC:
        raise QuickError("format", "not a quick reply record")
    if crc16(rec[:-2]) != int.from_bytes(rec[-2:], "big"):
        raise QuickError("crc", "CRC mismatch")
    if rec[2] != VERSION:
        raise QuickError("version", f"record version {rec[2]}")
    count, max_bytes, slots = rec[3], rec[4], rec[5]
    at, end, replies = 6, len(rec) - 2, []
    for k in range(count):
        if at + 2 > end or at + 2 + rec[at + 1] > end:
            raise QuickError("format", f"reply {k + 1} runs past the end")
        rid, n = rec[at], rec[at + 1]
        try:
            text = rec[at + 2:at + 2 + n].decode("utf-8")
        except UnicodeDecodeError as e:
            raise QuickError("text", f"reply {k + 1}: {e}") from None
        replies.append({"id": rid, "text": text})
        at += 2 + n
    if at != end:
        raise QuickError("format", "bytes after the last reply")
    doc = {"format": FORMAT, "version": VERSION, "max_bytes": max_bytes, "replies": replies}
    if slots:
        doc["radio"] = {"slots": slots, "max_bytes": max_bytes}
    return doc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("to-record", "check"):
        p = sub.add_parser(name)
        p.add_argument("json")
        p.add_argument("--slots", type=int, default=DEFAULT_SLOTS)
        p.add_argument("--max-bytes", type=int, default=DEFAULT_MAX_BYTES)
    p = sub.add_parser("to-json")
    p.add_argument("record_hex")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "to-json":
            print(json.dumps(decode(bytes.fromhex(a.record_hex)), ensure_ascii=False, indent=2))
            return 0
        with open(a.json, encoding="utf-8") as f:
            doc = json.load(f)
        replies = check_doc(doc, a.slots, a.max_bytes)
        if a.cmd == "check":
            print(f"ok: {len(replies)} replies fit {a.slots} slots of {a.max_bytes} bytes")
        else:
            print(encode(replies, a.max_bytes).hex())
        return 0
    except QuickError as e:
        print(f"refused ({e})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

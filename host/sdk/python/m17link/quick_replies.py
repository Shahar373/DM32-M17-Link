# SPDX-License-Identifier: MIT
"""Quick replies in the `m17link.quick_replies` v1 format (Q-3; Session 3, docs/architecture/HEBREW_SUPPORT.md on
claude/radio-ui-hebrew), validated against what the radio's firmware actually accepts.

The radio stores each reply in `m17l_msgr_t.quick[M17L_MSGR_QUICK][M17L_MSGR_QUICK_LEN + 1]` and refuses a text
whole (never cuts it) when `m17l_msgr_set_quick` fails: more than M17L_MSGR_QUICK_LEN UTF-8 bytes, empty, a NUL, or
UTF-8 that `m17l_vd.c utf8_ok` rejects (overlong, surrogate, out of range, cut). The document format adds: NFC, no
control characters, no bidi marks, ids 1-99, unique.

Limits are in bytes, not characters: a Hebrew letter is 2 bytes, the sheqel sign 3.

FIRMWARE: the values in firmware/apps/m17l_msgr.h today (24 bytes, 8 replies). Session 3 asked Session 2 to raise
them to 48 bytes and 12+ replies (S2-2); until a radio reports bigger limits, Studio validates against these, so a
document that passes here is one today's radio stores. The transport that carries the document to the radio is
Session 2's (S2-3); nothing here transmits anything.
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
PROPOSED = Limits(48, 12, "requested from Session 2 (S2-2), not in any firmware yet")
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

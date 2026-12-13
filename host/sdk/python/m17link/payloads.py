# SPDX-License-Identifier: MIT
"""Payload kinds for DATA ONLY and file transfer: text, Hebrew text, text file, binary file, HEX, JSON, CSV.

Every kind becomes plain bytes that go through the same transport (m17link.data_only / m17link.filexfer). The kind is
local information for validation and preview only: nothing here adds a per-kind wire protocol. A receiver classifies
what it got with ``classify()``; the file-transfer layer carries the content type explicitly when one is needed.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

KINDS = ("text", "hebrew", "text-file", "binary-file", "hex", "json", "csv")
_HEB = re.compile("[֐-׿יִ-ﭏ]")
_RTL = re.compile("[֐-ࣿיִ-﷿ﹰ-﻿]")


class PayloadError(ValueError):
    pass


@dataclass
class Payload:
    kind: str
    data: bytes
    name: str = ""            # file name for file kinds
    content_type: str = "application/octet-stream"

    @property
    def size(self) -> int:
        return len(self.data)


def has_hebrew(text: str) -> bool:
    return bool(_HEB.search(text))


def is_rtl(text: str) -> bool:
    """True when the first strong directional character is right-to-left (Unicode bidi rule P2)."""
    for ch in text:
        d = unicodedata.bidirectional(ch)
        if d in ("R", "AL"):
            return True
        if d == "L":
            return False
    return False


def parse_hex(text: str) -> bytes:
    """Accepts "01 02 ff", "0x01,0x02", "0102ff", line breaks; rejects anything else."""
    t = re.sub(r"0[xX]", "", text)
    t = re.sub(r"[\s,:;-]", "", t)
    if len(t) % 2:
        raise PayloadError("HEX: odd number of digits")
    try:
        return bytes.fromhex(t)
    except ValueError:
        raise PayloadError("HEX: only 0-9, a-f, spaces, commas and 0x prefixes are allowed") from None


def make(kind: str, value: str, *, minify_json: bool = True, max_file: int = 1 << 20) -> Payload:
    """Build a payload. value is the text the user typed, or a file path for the file kinds."""
    if kind not in KINDS:
        raise PayloadError(f"unknown payload kind {kind!r}")
    if kind in ("text", "hebrew"):
        if "\x00" in value:
            raise PayloadError("text contains a NUL character")
        return Payload(kind, value.encode("utf-8"), content_type="text/plain; charset=utf-8")
    if kind == "hex":
        return Payload(kind, parse_hex(value))
    if kind == "json":
        try:
            obj = json.loads(value)
        except json.JSONDecodeError as e:
            raise PayloadError(f"JSON: {e.msg} at line {e.lineno} column {e.colno}") from None
        text = json.dumps(obj, ensure_ascii=False, separators=(",", ":")) if minify_json else value
        return Payload(kind, text.encode("utf-8"), content_type="application/json")
    if kind == "csv":
        try:
            rows = list(csv.reader(io.StringIO(value, newline="")))
        except csv.Error as e:
            raise PayloadError(f"CSV: {e}") from None
        if not rows:
            raise PayloadError("CSV: no rows")
        return Payload(kind, value.encode("utf-8"), content_type="text/csv; charset=utf-8")
    p = Path(value)
    if not p.is_file():
        raise PayloadError(f"no such file: {value}")
    size = p.stat().st_size
    if size > max_file:
        raise PayloadError(f"file is {size} bytes, more than {max_file}")
    data = p.read_bytes()
    if kind == "text-file":
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as e:
            raise PayloadError(f"not UTF-8 text (byte {e.start}); send it as a binary file") from None
        return Payload(kind, data, name=p.name, content_type="text/plain; charset=utf-8")
    return Payload(kind, data, name=p.name)


def classify(data: bytes) -> dict:
    """What a received payload looks like, for preview. Never trusts the content."""
    out = {"size": len(data), "kind": "binary", "text": None, "rtl": False, "hex": data[:64].hex(" ")}
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return out
    if any(ord(c) < 32 and c not in "\t\r\n" for c in text):
        return out
    out["text"] = text
    out["rtl"] = is_rtl(text)
    out["kind"] = "hebrew" if has_hebrew(text) else "text"
    s = text.strip()
    if s[:1] in "{[":
        try:
            json.loads(s)
            out["kind"] = "json"
        except ValueError:
            pass
    return out


_UNSAFE = re.compile(r'[\x00-\x1f<>:"/\\|?*]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def safe_name(name: str, default: str = "received.bin") -> str:
    """A file name that is safe on Windows and Linux: no path parts, no reserved names, at most 100 characters."""
    base = os.path.basename(name.replace("\\", "/")).strip().strip(".")
    base = _UNSAFE.sub("_", base)[:100]
    if not base or base.split(".")[0].upper() in _RESERVED:
        base = default if not base else "_" + base
    return base


def unique_path(folder: str | Path, name: str) -> Path:
    """folder/name, or folder/name (2) ... when it exists: never overwrites."""
    folder = Path(folder)
    p = folder / safe_name(name)
    stem, suf = p.stem, p.suffix
    i = 2
    while p.exists():
        p = folder / f"{stem} ({i}){suf}"
        i += 1
    return p


def write_new(folder: str | Path, name: str, data: bytes) -> Path:
    """Write data to a new file in folder (created if needed). Exclusive create: an existing file is never touched."""
    Path(folder).mkdir(parents=True, exist_ok=True)
    while True:
        p = unique_path(folder, name)
        try:
            with open(p, "xb") as f:
                f.write(data)
            return p
        except FileExistsError:   # raced with another writer: pick the next name
            continue

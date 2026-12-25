# SPDX-License-Identifier: MIT
"""Configuration revisions (contract C8, `fp31.config` v1) and their store.

A save names the revision it was based on. If the head moved meanwhile the save is refused with `conflict`:
there is no silent last-writer-wins. Writes are atomic (temporary file, then rename) under an OS lock.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import uuid

from .. import cps
from ..devlock import DeviceBusy, DeviceLock
from .model import Document, DocumentError, make_backup

ORIGINS = ("read_from_radio", "edited", "imported", "restored")
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


class Conflict(RuntimeError):
    code = "conflict"

    def __init__(self, expected, head):
        super().__init__(f"the configuration changed meanwhile (expected {expected}, head is {head})")
        self.expected, self.head = expected, head


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def envelope(doc: Document, *, parent_id: str | None, origin: str, device_id: str | None = None,
             note: str = "") -> dict:
    if origin not in ORIGINS:
        raise ValueError(f"unknown origin {origin}")
    return {"schema": "fp31.config", "version": 1, "revision_id": str(uuid.uuid4()), "parent_id": parent_id,
            "digest": doc.codeplug.digest(), "ext_digest": doc.ext_digest(), "device_id": device_id,
            "origin": origin, "created": now(), "note": note, **doc.to_dict()}


def _atomic(path: str, text: str) -> None:
    tmp = f"{path}.{uuid.uuid4().hex}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def safe_id(value: str) -> str:
    """A file name part from a caller: never a path."""
    if not isinstance(value, str) or not _ID.match(value) or ".." in value:
        raise DocumentError("id_invalid", "invalid identifier")
    return value


def verify(rev) -> None:
    """A revision is used whole or not at all. Anything a newer program added, which this one would drop on the way
    to the radio, is `version_newer`; content that does not match its digests is `revision_corrupt`."""
    if not isinstance(rev, dict) or rev.get("schema") != "fp31.config" or not isinstance(rev.get("version"), int):
        raise DocumentError("revision_corrupt", "not a configuration revision")
    if rev["version"] > 1:
        raise DocumentError("version_newer", "a newer configuration revision format")
    doc = Document.from_dict(rev)
    if set(rev["codeplug"]) - set(doc.codeplug_dict()) or rev.get("ext") != doc.ext_dict():
        raise DocumentError("version_newer", "the revision holds settings this program does not know")
    if doc.codeplug.digest() != rev.get("digest") or doc.ext_digest() != rev.get("ext_digest"):
        raise DocumentError("revision_corrupt", "digest mismatch")


class RevisionStore:
    """One directory per configuration target (for example radio `a` and radio `b`)."""

    def __init__(self, root: str):
        self.root = root

    def _dir(self, target: str, *sub: str) -> str:
        d = os.path.join(self.root, safe_id(target), *sub)
        os.makedirs(d, exist_ok=True)
        return d

    def _lock(self, target: str) -> DeviceLock:
        try:
            return DeviceLock(self._dir(target), "store", "cps").acquire(wait_s=5.0)
        except DeviceBusy as e:
            raise Conflict(None, "locked") from e

    def head_id(self, target: str) -> str | None:
        try:
            with open(os.path.join(self._dir(target), "HEAD"), encoding="utf-8") as f:
                return f.read().strip() or None
        except FileNotFoundError:
            return None

    def get(self, target: str, revision_id: str) -> dict:
        path = os.path.join(self._dir(target, "revisions"), safe_id(revision_id) + ".json")
        try:
            with open(path, encoding="utf-8") as f:
                rev = json.load(f)
        except FileNotFoundError:
            raise DocumentError("not_found", "no such revision") from None
        except (OSError, ValueError, RecursionError) as e:
            raise DocumentError("revision_corrupt", str(e)) from e
        verify(rev)
        return rev

    def head(self, target: str) -> dict | None:
        h = self.head_id(target)
        return self.get(target, h) if h else None

    def commit(self, target: str, doc: Document, *, parent_id: str | None, origin: str,
               device_id: str | None = None, note: str = "", synthetic: bool = False) -> dict:
        lock = self._lock(target)
        try:
            head = self.head_id(target)
            if head != parent_id:
                raise Conflict(parent_id, head)
            rev = envelope(doc, parent_id=parent_id, origin=origin, device_id=device_id, note=note)
            if synthetic:
                rev["synthetic"] = True
            _atomic(os.path.join(self._dir(target, "revisions"), rev["revision_id"] + ".json"),
                    json.dumps(rev, ensure_ascii=False))
            _atomic(os.path.join(self._dir(target), "HEAD"), rev["revision_id"])
            return rev
        finally:
            lock.release()

    def history(self, target: str, limit: int = 50) -> list[dict]:
        out, rid = [], self.head_id(target)
        while rid and len(out) < limit:
            rev = self.get(target, rid)
            out.append({k: rev.get(k) for k in ("revision_id", "parent_id", "digest", "device_id", "origin",
                                                 "created", "note")})
            rid = rev.get("parent_id")
        return out

    # ---- backups -----------------------------------------------------------------------------------------------
    def backup(self, target: str, doc: Document, note: str = "") -> dict:
        when = now()
        name = f"{when.replace(':', '').replace('-', '')}-{uuid.uuid4().hex[:6]}.m17bak.json"
        path = os.path.join(self._dir(target, "backups"), name)
        _atomic(path, make_backup(doc, note=note, when=when))
        self.read_backup(target, name)          # verified before it is reported
        return {"id": name, "created": when, "note": note, "digest": doc.codeplug.digest()}

    def read_backup(self, target: str, backup_id: str) -> Document:
        path = os.path.join(self._dir(target, "backups"), safe_id(backup_id))
        try:
            with open(path, encoding="utf-8") as f:
                return Document.from_text(f.read())
        except FileNotFoundError:
            raise DocumentError("not_found", "no such backup") from None

    def backups(self, target: str) -> list[dict]:
        d = self._dir(target, "backups")
        out = []
        for name in sorted(os.listdir(d), reverse=True):
            if not name.endswith(".m17bak.json"):
                continue
            row = {"id": name, "ok": True}
            try:
                with open(os.path.join(d, name), encoding="utf-8") as f:
                    raw = f.read()
                doc, meta = Document.from_text(raw), json.loads(raw)
                row.update(created=meta.get("created"), note=meta.get("note"), digest=doc.codeplug.digest(),
                           channels=len(doc.codeplug.channels))
            except (DocumentError, OSError, ValueError, cps.BackupCorrupt):
                row["ok"] = False
            out.append(row)
        return out

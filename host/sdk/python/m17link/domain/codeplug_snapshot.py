# SPDX-License-Identifier: MIT
"""One read of one radio, kept as its native bytes: the backup file, its verification, and comparing two of them.

The bytes are the source of truth. Secrets are removed before a snapshot exists (see `redact_settings`), so neither
memory kept after the read, nor a file, nor an API answer holds them; every other byte is the radio's."""
from __future__ import annotations

import base64
import binascii
import datetime
import hashlib
import json
import zlib

from . import codeplug_native as N
from .codeplug_wire import BLOCK, BLOCKS, SETTINGS_BLOCK, ReadError, Reader

SCHEMA, SCHEMA_VERSION = "m17link.codeplug_backup", 1


class Snapshot:
    def __init__(self, blocks: dict, *, device: dict, created: str, redacted: dict, sums: dict):
        self.blocks, self.device, self.created, self.redacted = dict(blocks), dict(device), created, dict(redacted)
        self.sums = dict(sums)           # the radio's own CRC-32 per block; not for a block that was redacted
        self._config = None

    @property
    def image(self) -> bytes:
        return N.image_of(self.blocks)

    @property
    def config(self) -> dict:
        if self._config is None:
            cfg = N.decode(self.image)
            if self.redacted.get("secrets"):
                cfg["settings_area"]["secrets"] = self.redacted["secrets"]
            self._config = cfg
        return self._config

    @property
    def sha256(self) -> str:
        """Integrity of the saved bytes. The configuration's fingerprint is `config['digest']` (Session 3's), only."""
        h = hashlib.sha256()
        for a in BLOCKS:
            h.update(a.to_bytes(4, "little") + self.blocks[a])
        return h.hexdigest()

    def compare_sums(self, sums: dict) -> dict:
        """What a fresh SUMS says about the radio since this read."""
        known = [a for a in BLOCKS if a in self.sums]
        changed = [a for a in known if sums.get(a) != self.sums[a]]
        return {"unchanged": not changed, "changed_blocks": changed, "not_compared": [a for a in BLOCKS if a not in self.sums]}

    def to_json(self) -> str:
        blocks = {f"{a:06x}": base64.b64encode(zlib.compress(self.blocks[a], 9)).decode() for a in BLOCKS}
        return json.dumps({"schema": SCHEMA, "version": SCHEMA_VERSION, "created": self.created, "device": self.device,
                           "redacted": self.redacted, "sums": {f"{a:06x}": v for a, v in sorted(self.sums.items())},
                           "sha256": self.sha256, "config_digest": self.config["digest"], "blocks": blocks},
                          ensure_ascii=False)

    @classmethod
    def from_json(cls, text: str) -> "Snapshot":
        """Verified: every block's size, the whole fingerprint, the radio's sums and the decoded digest."""
        try:
            d = json.loads(text)
            if d.get("schema") != SCHEMA:
                raise ReadError("file_unknown")
            if d.get("version") != SCHEMA_VERSION:
                raise ReadError("version_newer")
            blocks = {}
            for a in BLOCKS:
                z = zlib.decompressobj()
                data = z.decompress(base64.b64decode(d["blocks"][f"{a:06x}"], validate=True), BLOCK + 1)
                if len(data) != BLOCK or not z.eof:
                    raise ReadError("backup_corrupt", "block size")
                blocks[a] = data
            sums = {int(k, 16): int(v) for k, v in d["sums"].items()}
            s = cls(blocks, device=d["device"], created=str(d["created"]), redacted=d["redacted"], sums=sums)
            if s.sha256 != d["sha256"] or any(zlib.crc32(blocks[a]) != v for a, v in sums.items() if a in blocks) \
                    or s.config["digest"] != d["config_digest"]:
                raise ReadError("backup_corrupt", "digest")
            return s
        except ReadError:
            raise
        except (ValueError, KeyError, TypeError, AttributeError, zlib.error, binascii.Error, RecursionError) as e:
            raise ReadError("backup_corrupt", type(e).__name__) from e


def read_snapshot(exchange, *, device: dict | None = None, progress=None, cancel=None, now=None) -> tuple[Snapshot, dict]:
    """Discovery, format check, blocks, verification. Returns the snapshot and {info, requests, wire_bytes}."""
    r = Reader(exchange, progress=progress, cancel=cancel)
    r.progress("discover", 0, len(BLOCKS))
    info = r.info()
    blocks, sums = r.blocks()
    clean, redacted = N.redact_settings(blocks[SETTINGS_BLOCK])
    if clean != blocks[SETTINGS_BLOCK]:
        blocks[SETTINGS_BLOCK] = clean
        del sums[SETTINGS_BLOCK]         # a CRC of a block with secrets in it says something about them
    clean_blocks, redacted["passwords"] = N.redact_passwords(blocks)
    for a, data in clean_blocks.items():
        blocks[a] = data
        del sums[a]
    when = now or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    snap = Snapshot(blocks, device={**(device or {}), "info": info}, created=when, redacted=redacted, sums=sums)
    return snap, {"info": info, "requests": r.requests, "wire_bytes": r.wire}


_KINDS = (("channels", "number"), ("zones", "slot"), ("contacts", "index"), ("rx_lists", "index"))
# derived from other fields, or the raw form of what is listed anyway
_DERIVED = {"record", "tag", "name_raw", "power_name", "power_level"}


def compare(old: Snapshot, new: Snapshot) -> dict:
    """By the radio's own record numbers, so equal names are no problem. A record whose stored bytes changed without
    a named field changing is reported as `other_bytes`."""
    a, b = old.config, new.config
    out = {"settings": [], "kinds": {}}
    for field in ("callsign", "radio_name", "dmr_id", "zone_channels_max"):
        if a[field] != b[field]:
            out["settings"].append({"field": field, "old": a[field], "new": b[field]})
    for kind, key in _KINDS:
        x, y = {r[key]: r for r in a[kind]}, {r[key]: r for r in b[kind]}
        changed = []
        for k in sorted(x.keys() & y.keys()):
            p, q = x[k], y[k]
            fields = [{"field": f, "old": p.get(f), "new": q.get(f)}
                      for f in sorted((p.keys() | q.keys()) - _DERIVED) if p.get(f) != q.get(f)]
            raw = ()
            if kind == "contacts":                 # their bytes are not in `radio_config` 1: compared here (S8-10)
                raw = (N.contact_record(old.image, k), N.contact_record(new.image, k))
                ts = [N.contact_timeslot(r) for r in raw]
                if ts[0] != ts[1]:
                    fields.append({"field": "timeslot", "old": ts[0], "new": ts[1]})
            if not fields and (p.get("record") != q.get("record") or p.get("tag") != q.get("tag")
                               or (raw and raw[0] != raw[1])):
                fields = [{"field": "other_bytes", "old": None, "new": None}]
            if fields:
                changed.append({"id": k, "name": q["name"], "fields": fields})
        out["kinds"][kind] = {"added": [{"id": k, "name": y[k]["name"]} for k in sorted(y.keys() - x.keys())],
                              "removed": [{"id": k, "name": x[k]["name"]} for k in sorted(x.keys() - y.keys())],
                              "changed": changed}
    out["other_blocks"] = [a_ for a_ in BLOCKS if old.blocks[a_] != new.blocks[a_]]
    out["empty"] = not out["settings"] and not any(v for k in out["kinds"].values() for v in k.values())
    out["bytes_identical"] = not out["other_blocks"]
    return out

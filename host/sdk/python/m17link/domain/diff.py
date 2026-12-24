# SPDX-License-Identifier: MIT
"""Differences between two configurations (C8): per kind `added`, `removed`, `changed`, keyed by name."""
from __future__ import annotations

from dataclasses import asdict

from .model import CHANNEL_EXT_KEYS, Document

KINDS = ("channels", "zones", "contacts", "talkgroups", "scan_lists", "profiles")


def _rows(doc: Document, kind: str) -> dict:
    """name -> row. Duplicate names (an invalid file) keep a numbered key, so none is hidden."""
    if kind == "channels":
        rows = [{**asdict(c), **{k: doc.channel_ext.get(c.name, {}).get(k) for k in CHANNEL_EXT_KEYS}}
                for c in doc.codeplug.channels]
    elif kind == "profiles":
        rows = doc.profiles
    else:
        rows = getattr(doc.codeplug, kind)
    out: dict = {}
    for r in rows:
        key, n = r.get("name", ""), 2
        while key in out:
            key, n = f"{r.get('name', '')} #{n}", n + 1
        out[key] = r
    return out


def diff(old: Document, new: Document) -> dict:
    result: dict = {"settings": [], "kinds": {}}
    for f in ("callsign", "dmr_id", "radio"):
        a, b = getattr(old.codeplug, f), getattr(new.codeplug, f)
        if a != b:
            result["settings"].append({"field": f, "old": a, "new": b})
    for kind in KINDS:
        a, b = _rows(old, kind), _rows(new, kind)
        changed = []
        for name in a.keys() & b.keys():
            fields = [{"field": k, "old": a[name].get(k), "new": b[name].get(k)}
                      for k in sorted(a[name].keys() | b[name].keys()) if a[name].get(k) != b[name].get(k)]
            if fields:
                changed.append({"name": name, "fields": fields})
        order = [n for n in b if n in a] != [n for n in a if n in b]
        result["kinds"][kind] = {"added": [n for n in b if n not in a], "removed": [n for n in a if n not in b],
                                 "changed": sorted(changed, key=lambda c: c["name"]), "reordered": order}
    result["empty"] = not result["settings"] and not any(
        v["added"] or v["removed"] or v["changed"] or v["reordered"] for v in result["kinds"].values())
    return result

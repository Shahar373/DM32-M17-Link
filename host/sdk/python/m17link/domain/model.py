# SPDX-License-Identifier: MIT
"""The additive configuration model: the unchanged `m17link-cps` v2 codeplug plus host-side extensions.

The v2 document does not get new keys (an older reader builds `Channel(**keys)` and would fail), so everything
FP3.1 adds lives beside it in `ext`, keyed by channel name. Renames go through `edit.EditSession`, which keeps
those keys and every reference together. The radio stores only the v2 part; `ext` stays on the host.
"""
from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import asdict, dataclass, field

from .. import cps

# C10. "auto" is reserved: FP3.1 never selects a mode by itself.
LINK_MODES = ("m17_3200", "m17_1600", "hd_live", "hd_data", "fm", "dmr", "text_only", "location_only", "unknown")
CHANNEL_EXT_KEYS = ("link_mode", "profile", "note", "alias", "power_level", "dcs_tx", "dcs_rx", "device_name")
# alias: a name kept on the computer only. power_level: position in the radio's own power table, lowest "1";
# it is not derived from, or turned into, the v2 Low/Mid/High
PROFILE_KEYS = ("name", "link_mode", "power", "can", "destination")
MAX_NOTE = 200
NAME_CHARS = 16


class DocumentError(ValueError):
    """A file or request that is not a readable configuration. `code` is stable, `detail` is English."""

    def __init__(self, code: str, detail: str = "", **params):
        super().__init__(detail or code)
        self.code, self.detail, self.params = code, detail or code, params


def _text(v, what: str) -> str:
    if not isinstance(v, str):
        raise DocumentError("document_malformed", f"{what} must be text")
    return v


def _check_codeplug(cp: cps.Codeplug) -> None:
    """Types only (values are `validate`'s business): a malformed file must not crash a later step."""
    _text(cp.callsign, "callsign")
    if cp.dmr_id is not None and not isinstance(cp.dmr_id, int):
        raise DocumentError("document_malformed", "dmr_id must be a number")
    for c in cp.channels:
        _text(c.name, "channel name")
        _text(c.mode, "channel mode")
        _text(c.power, "channel power")
        if not isinstance(c.rx_hz, int) or not (c.tx_hz is None or isinstance(c.tx_hz, int)):
            raise DocumentError("document_malformed", f"channel {c.name}: frequencies must be whole Hz")
        for k in ("bandwidth_khz", "ctcss_tx", "ctcss_rx", "color_code", "timeslot", "can"):
            v = getattr(c, k)
            if v is not None and not isinstance(v, (int, float)):
                raise DocumentError("document_malformed", f"channel {c.name}: {k} must be a number")
        if c.contact is not None:
            _text(c.contact, "channel contact")
    for kind in ("zones", "contacts", "talkgroups", "scan_lists"):
        rows = getattr(cp, kind)
        if not isinstance(rows, list) or not all(isinstance(r, dict) and isinstance(r.get("name"), str) for r in rows):
            raise DocumentError("document_malformed", f"{kind} must be a list of named objects")
        if kind in ("zones", "scan_lists"):
            for r in rows:
                members = r.get("channels", [])
                if not isinstance(members, list) or not all(isinstance(n, str) for n in members):
                    raise DocumentError("document_malformed", f"{kind}: channels must be a list of names")


def unique_name(name: str, number: int, used: set) -> str:
    """`name`, or `name~number` when it is empty or taken; at most 16 characters. Adds the result to `used`."""
    if name and name not in used:
        used.add(name)
        return name
    n = 0
    while True:
        suffix = f"~{number}" + (f".{n}" if n else "")
        key = name[:NAME_CHARS - len(suffix)] + suffix
        if key not in used:
            used.add(key)
            return key
        n += 1


def dedupe_names(doc: "Document") -> list[dict]:
    """A radio allows equal names; the editor refers to entries by name. Every later entry of an equal name gets
    `name~number` and keeps the stored one in `device_name`. Changes `doc`; returns one note per renamed entry.
    References by name (zones, destinations) stay with the first entry: a file cannot say which one it meant."""
    notes = []

    def renamed(kind, number, old, new):
        notes.append({"code": "name_renumbered", "params": {"object": kind, "number": number, "name": old,
                                                            "shown": new}})

    taken, used = set(doc.names()), set()
    for i, c in enumerate(doc.codeplug.channels, 1):
        old = c.name
        if not old or old not in used:
            used.add(old)
            continue
        c.name = unique_name(old, i, used | taken)
        used.add(c.name)
        doc.channel_ext[c.name] = {**doc.channel_ext.get(old, {}), "device_name": old}
        renamed("channel", i, old, c.name)
    cp = doc.codeplug
    for kind, groups in (("contact", (cp.contacts, cp.talkgroups)), ("zone", (cp.zones,)),
                         ("scan_list", (cp.scan_lists,))):
        rows = [r for g in groups for r in g]
        taken, used = {r["name"] for r in rows}, set()
        for i, r in enumerate(rows, 1):
            old = r["name"]
            if old not in used:
                used.add(old)
                continue
            r["name"] = unique_name(old, i, used | taken)
            used.add(r["name"])
            r["device_name"] = old
            renamed(kind, i, old, r["name"])
    return notes


@dataclass
class Document:
    """A codeplug and its extensions."""
    codeplug: cps.Codeplug = field(default_factory=cps.Codeplug)
    channel_ext: dict = field(default_factory=dict)   # channel name -> {link_mode, profile, note, alias}
    profiles: list = field(default_factory=list)      # [{name, link_mode, power, can, destination}]

    def channel(self, name: str) -> cps.Channel | None:
        return next((c for c in self.codeplug.channels if c.name == name), None)

    def names(self) -> list[str]:
        return [c.name for c in self.codeplug.channels]

    def ext_dict(self) -> dict:
        return {"channels": {k: v for k, v in sorted(self.channel_ext.items()) if v}, "profiles": self.profiles}

    def ext_digest(self) -> str:
        return hashlib.sha256(json.dumps(self.ext_dict(), ensure_ascii=False, sort_keys=True).encode()).hexdigest()

    def codeplug_dict(self) -> dict:
        return json.loads(self.codeplug.to_json())

    def to_dict(self) -> dict:
        return {"codeplug": self.codeplug_dict(), "ext": self.ext_dict()}

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    def copy(self) -> "Document":
        return Document(cps.Codeplug(
            callsign=self.codeplug.callsign, dmr_id=self.codeplug.dmr_id, radio=self.codeplug.radio,
            channels=[cps.Channel(**asdict(c)) for c in self.codeplug.channels],
            zones=copy.deepcopy(self.codeplug.zones), contacts=copy.deepcopy(self.codeplug.contacts),
            talkgroups=copy.deepcopy(self.codeplug.talkgroups), scan_lists=copy.deepcopy(self.codeplug.scan_lists)),
            copy.deepcopy(self.channel_ext), copy.deepcopy(self.profiles))

    @classmethod
    def from_codeplug_dict(cls, codeplug: dict, ext: dict | None = None) -> "Document":
        try:
            cp = cps.Codeplug.from_json(json.dumps(codeplug))
        except DocumentError:
            raise
        except (ValueError, TypeError, AttributeError) as e:
            raise DocumentError("document_malformed", str(e)) from e
        _check_codeplug(cp)
        ext = ext or {}
        if not isinstance(ext, dict) or not isinstance(ext.get("channels", {}), dict) \
                or not isinstance(ext.get("profiles", []), list):
            raise DocumentError("document_malformed", "ext is not an object of channels and profiles")
        chans = {}
        for name, v in ext.get("channels", {}).items():
            if not isinstance(v, dict):
                raise DocumentError("document_malformed", "channel extension must be an object")
            # known keys are text; a key from a newer version is kept as it is
            kept = {k: x for k, x in v.items() if (isinstance(x, str) and (x or k == "device_name")) or
                    (k not in CHANNEL_EXT_KEYS and isinstance(x, (int, float, bool)))}
            if kept:
                chans[name] = kept
        profiles = []
        for p in ext.get("profiles", []):
            if not isinstance(p, dict) or not isinstance(p.get("name"), str):
                raise DocumentError("document_malformed", "a profile needs a name")
            profiles.append({k: p[k] for k in PROFILE_KEYS if p.get(k) is not None})
        return cls(cp, chans, profiles)

    @classmethod
    def from_dict(cls, d: dict) -> "Document":
        if not isinstance(d, dict) or not isinstance(d.get("codeplug"), dict):
            raise DocumentError("document_malformed", "no codeplug")
        return cls.from_codeplug_dict(d["codeplug"], d.get("ext"))

    @classmethod
    def from_text(cls, text: str) -> "Document":
        """A plain codeplug file (v1/v2), a CPS backup, or a configuration revision file."""
        try:
            d = json.loads(text.lstrip("\ufeff"))
        except (json.JSONDecodeError, RecursionError) as e:
            raise DocumentError("file_not_json", str(e)) from e
        if not isinstance(d, dict):
            raise DocumentError("file_unknown", "not a configuration file")
        schema = d.get("schema")
        if schema == cps.SCHEMA:
            return cls.from_codeplug_dict(d, d.get("ext"))
        if schema == cps.BACKUP_SCHEMA:
            try:
                cp, meta = cps.read_backup(json.dumps(d))
            except (cps.BackupCorrupt, ValueError, TypeError, AttributeError) as e:
                raise DocumentError("backup_corrupt", str(e)) from e
            doc = cls.from_codeplug_dict(json.loads(cp.to_json()), d.get("ext"))
            if d.get("ext") is not None and d.get("ext_sha256") != doc.ext_digest():
                raise DocumentError("backup_corrupt", "extension digest mismatch")
            return doc
        if schema == "fp31.config":
            if not isinstance(d.get("version"), int) or d["version"] > 1:
                raise DocumentError("version_newer", "a newer configuration revision format")
            return cls.from_codeplug_dict(d.get("codeplug"), d.get("ext"))
        raise DocumentError("file_unknown", "not a configuration file")


def make_backup(doc: Document, note: str = "", when: str | None = None) -> str:
    """The existing `m17link-cps-backup` format with the extensions added beside it (older readers ignore them)."""
    d = json.loads(cps.make_backup(doc.codeplug, note=note, when=when))
    d["ext"], d["ext_sha256"] = doc.ext_dict(), doc.ext_digest()
    return json.dumps(d, indent=2, ensure_ascii=False)

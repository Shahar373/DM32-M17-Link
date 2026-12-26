# SPDX-License-Identifier: MIT
"""The CPS behind Studio and the Web CPS: one draft per radio, saved as revisions.

The draft is written to disk after every change, so closing the program loses nothing; undo history lives in
memory. Every changing call names the draft `version` it saw: two windows cannot overwrite each other.
"""
from __future__ import annotations

import copy
import functools
import json
import os
import threading
import time

from .. import cps
from . import adapters as A
from . import codeplug_jobs as J
from . import csvio, he, limits as L
from .codeplug_import import HOST_KEYS, convert, report
from .codeplug_snapshot import compare
from .copyab import copy_config
from .diff import diff
from .edit import EditSession, OpError
from .lease import LeaseError, SerialLease
from .model import Document, DocumentError, dedupe_names, make_backup
from .revision import Conflict, RevisionStore, _atomic
from .validate import errors, issue_dict, validate

MAX_IMPORT_CHARS = 4 * 1024 * 1024

# C1 known records (owner-reported identities, docs/fp3-kit/HANDOFF.md). Calibration hashes are private.
TARGETS = {
    "a": {"label": "מכשיר A (נייד)", "callsign": "SHAHAR-1",
          "known": {"program_flash_jedec": "c84014", "data_flash_jedec": "852018", "calibration_addr": "0x0B3000"}},
    "b": {"label": "מכשיר B (ברכב)", "callsign": "SHAHARG1",
          "known": {"program_flash_jedec": "c84014", "data_flash_jedec": "ef4018", "calibration_addr": "0x0A7000"}},
}


def locked(fn):
    @functools.wraps(fn)
    def inner(self, *a, **kw):
        with self._mutex:
            return fn(self, *a, **kw)
    return inner


def _serializable(value) -> None:
    """Refuses what could be written to disk but never sent back (NaN, Infinity, lone surrogates)."""
    json.dumps(value, allow_nan=False, ensure_ascii=False).encode("utf-8")


def guarded(fn):
    """A change of one radio's draft happens whole or not at all: on any error the draft in memory is as before, and
    the file is only replaced after the new state was validated and serialized (`_changed`)."""
    @functools.wraps(fn)
    def inner(self, t, *a, **kw):
        with self._mutex:
            before = copy.deepcopy(self._drafts.get(t))
            try:
                return fn(self, t, *a, **kw)
            except BaseException as e:
                if before is None:
                    self._drafts.pop(t, None)
                else:
                    self._drafts[t] = before
                if isinstance(e, (DocumentError, OpError, Conflict, A.AdapterError)):
                    raise
                if isinstance(e, (ValueError, TypeError, ArithmeticError, KeyError, AttributeError, RecursionError)):
                    raise DocumentError("bad_value", f"{type(e).__name__}: {e}") from e
                raise
    return inner


def local_only(doc: Document) -> dict:
    """How much of the configuration stays on the computer: the radio gets the v2 codeplug only."""
    count = lambda key: sum(1 for v in doc.channel_ext.values() if v.get(key))  # noqa: E731
    return {"alias": count("alias"), "note": count("note"), "power_level": count("power_level"),
            "link_mode": count("link_mode"), "profiles": len(doc.profiles),
            "scan_lists": len(doc.codeplug.scan_lists)}


class CpsService:
    def __init__(self, root: str, *, simulated: bool = False, adapters: dict | None = None,
                 limits: L.DeviceLimits = L.DM32, codeplug_devices: dict | None = None):
        self.root, self.simulated, self.limits = root, simulated, limits
        self.store = RevisionStore(root)
        self._mutex = threading.RLock()
        self.approvals = A.Approvals()
        if adapters is None:
            adapters = {t: (A.SimulatedRadio(os.path.join(root, "simulated", f"{t}.json"), callsign=v["callsign"])
                            if simulated else A.DM32Adapter()) for t, v in TARGETS.items()}
        self.adapters = adapters
        # the read-only codeplug reader (codeplug_wire): synthetic devices in demo mode, none for a real radio yet
        if codeplug_devices is None:
            codeplug_devices = J.demo_devices(TARGETS) if simulated else {}
        self.codeplug = J.CodeplugReads(os.path.join(root, "native"), codeplug_devices,
                                        lambda t: self._lease(t))
        self._drafts: dict[str, dict] = {}

    # ---- draft ---------------------------------------------------------------------------------------------------
    def _target(self, t: str) -> str:
        if t not in TARGETS:
            raise DocumentError("not_found", "no such radio")
        return t

    def _path(self, t: str) -> str:
        return os.path.join(self.root, t, "draft.json")

    def _draft(self, t: str) -> dict:
        self._target(t)
        d = self._drafts.get(t)
        if d is None:
            try:
                with open(self._path(t), encoding="utf-8") as f:
                    s = json.load(f)
                d = {"session": EditSession(Document.from_dict(s), s.get("active_channel")),
                     "base": s["base_revision_id"], "version": int(s["version"]), "origin": s["origin"]}
                self._drafts[t] = d
                head, _ = self._head(t)
                if head and d["base"] != head["revision_id"] and \
                        Document.from_dict(head).to_dict() == d["session"].doc.to_dict():
                    d["base"], d["origin"] = head["revision_id"], "edited"   # saved, then stopped before this file was
                _serializable(self.draft(t))                  # a file that loads but cannot be shown is damaged
            except FileNotFoundError:
                head = self.store.head(t)
                doc = Document.from_dict(head) if head else \
                    Document(cps.Codeplug(callsign=TARGETS[t]["callsign"]))
                d = {"session": EditSession(doc), "base": head["revision_id"] if head else None, "version": 1,
                     "origin": "edited"}
            except Exception as e:                           # whatever is wrong with it, only this radio is affected
                self._drafts.pop(t, None)
                raise DocumentError("revision_corrupt", f"the saved draft is damaged: {e}") from e
            self._drafts[t] = d
        return d

    def _persist(self, t: str) -> None:
        d = self._drafts[t]
        os.makedirs(os.path.dirname(self._path(t)), exist_ok=True)
        _atomic(self._path(t), json.dumps({**d["session"].doc.to_dict(), "active_channel": d["session"].active,
                                           "base_revision_id": d["base"], "version": d["version"],
                                           "origin": d["origin"]}, ensure_ascii=False, allow_nan=False))

    def _check(self, t: str, version: int) -> dict:
        d = self._draft(t)
        if version != d["version"]:
            raise Conflict(version, d["version"])
        return d

    def _changed(self, t: str) -> dict:
        self._drafts[t]["version"] += 1
        view = self.draft(t)
        _serializable(view)
        self._persist(t)
        return view

    def _capabilities(self, t: str):
        try:
            return self.adapters[t].info().capabilities
        except A.AdapterError:
            return None

    def _head(self, t: str) -> tuple[dict | None, bool]:
        """(the saved head, False), or (None, True) when it exists and cannot be read."""
        try:
            return self.store.head(t), False
        except DocumentError:
            return None, True

    def _dirty(self, t: str, doc: Document) -> bool:
        head, damaged = self._head(t)
        if damaged:
            return True                                   # saving again makes a readable head
        if head is None:
            return bool(doc.codeplug.channels)
        return Document.from_dict(head).to_dict() != doc.to_dict()

    @locked
    def draft(self, t: str) -> dict:
        d = self._draft(t)
        s: EditSession = d["session"]
        issues = validate(s.doc, capabilities=self._capabilities(t), limits=self.limits)
        return {"target": t, "version": d["version"], "base_revision_id": d["base"],
                "head_revision_id": self.store.head_id(t), "dirty": self._dirty(t, s.doc),
                "active_channel": s.active, "can_undo": s.can_undo, "can_redo": s.can_redo,
                "issues": [issue_dict(i) for i in issues], "limits": self.limits.to_dict(), **s.doc.to_dict()}

    @locked
    def targets(self) -> list[dict]:
        out = []
        for t, v in TARGETS.items():
            row = {"id": t, **v}
            try:
                info = self.adapters[t].info()
            except A.AdapterError as e:
                info = A.DeviceInfo(read_reason=e.code, write_reason=e.code)
            row["device"] = {**info.to_dict(), "stages": A.stages(info)}
            try:
                doc = self._draft(t)["session"].doc
                row.update(channels=len(doc.codeplug.channels), dirty=self._dirty(t, doc), damaged=False)
            except DocumentError:                                # the other radio stays usable
                row.update(channels=0, dirty=True, damaged=True)
            row.update(head_revision_id=self.store.head_id(t), backups=len(self.store.backups(t)))
            out.append(row)
        return out

    # ---- editing -------------------------------------------------------------------------------------------------
    @guarded
    def apply(self, t: str, version: int, op: str, args: dict) -> dict:
        d = self._check(t, version)
        if op == "replace":
            raise OpError("bad_request", op=op)      # only through import, restore and copy
        d["session"].apply(op, args)
        return self._changed(t)

    @guarded
    def undo(self, t: str, version: int) -> dict:
        self._check(t, version)["session"].undo()
        return self._changed(t)

    @guarded
    def redo(self, t: str, version: int) -> dict:
        self._check(t, version)["session"].redo()
        return self._changed(t)

    def _replace(self, t: str, doc: Document, origin: str) -> dict:
        d = self._drafts[t]
        d["session"].apply("replace", doc.to_dict())
        d["origin"] = origin
        return self._changed(t)

    @guarded
    def save(self, t: str, version: int, note: str = "") -> dict:
        d = self._check(t, version)
        info = self.adapters[t].info()
        rev = self.store.commit(t, d["session"].doc, parent_id=d["base"], origin=d["origin"],
                                device_id=info.device_id, note=str(note)[:200], synthetic=self.simulated)
        d["base"], d["origin"] = rev["revision_id"], "edited"
        return self._changed(t)

    @guarded
    def discard(self, t: str, version: int) -> dict:
        """Drop the draft and take the saved head. A damaged draft file is kept aside, never deleted."""
        try:
            self._check(t, version)
        except DocumentError as e:
            if e.code != "revision_corrupt":
                raise
            return self._recover(t)
        head = self.store.head(t)
        if head:
            self._drafts[t]["base"] = head["revision_id"]
            return self._replace(t, Document.from_dict(head), "edited")
        return self.draft(t)

    def _recover(self, t: str) -> dict:
        if os.path.exists(self._path(t)):
            os.replace(self._path(t), f"{self._path(t)}.damaged-{time.time_ns()}")
        head, _ = self._head(t)
        doc = Document.from_dict(head) if head else Document(cps.Codeplug(callsign=TARGETS[t]["callsign"]))
        # a new version number that no open window can hold
        self._drafts[t] = {"session": EditSession(doc), "base": self.store.head_id(t),
                           "version": int(time.time()), "origin": "edited"}
        return self._changed(t)

    @locked
    def history(self, t: str) -> list[dict]:
        return self.store.history(self._target(t))

    # ---- compare, import, export, backup -------------------------------------------------------------------------
    def _other(self, t: str, against: str) -> Document:
        kind, _, ref = against.partition(":")
        if kind == "head":
            head = self.store.head(t)
            return Document.from_dict(head) if head else Document()
        if kind == "revision":
            return Document.from_dict(self.store.get(t, ref))
        if kind == "backup":
            return self.store.read_backup(t, ref)
        if kind == "radio":
            return self._draft(ref)["session"].doc
        if kind == "device":
            return self.adapters[t].read()[0]
        raise OpError("bad_request", against=against)

    @locked
    def diff(self, t: str, against: str) -> dict:
        """Changes that lead from `against` to the draft."""
        doc = self._draft(t)["session"].doc
        other = self._other(t, against)
        if against == "device":                     # the radio holds no extensions
            doc = Document(doc.codeplug)
        return diff(other, doc)

    def _preview(self, t: str, new: Document, **extra) -> dict:
        out = {"applied": False, "diff": diff(self._draft(t)["session"].doc, new),
               "issues": [issue_dict(i) for i in validate(new, capabilities=self._capabilities(t),
                                                          limits=self.limits)], **extra}
        _serializable(out)
        return out

    @guarded
    def import_text(self, t: str, version: int, fmt: str, text: str, *, apply: bool = False,
                    accept_errors: bool = False) -> dict:
        d = self._check(t, version)
        if len(text) > MAX_IMPORT_CHARS:
            raise DocumentError("too_large", "file is too large")
        row_errors: list[str] = []
        warnings: list[dict] = []
        if fmt == "csv":
            new = d["session"].doc.copy()
            chans, ext, row_errors = csvio.parse_channels(text, warnings)
            new.codeplug.channels = chans
            names = {c.name for c in chans}
            header = {h.strip() for h in text.lstrip("\ufeff").split("\n", 1)[0].replace('"', "").split(",")}
            # only the columns the file has are replaced; everything else the computer knows about a channel stays
            merged = {}
            for n in (c.name for c in chans):
                kept = {k: x for k, x in new.channel_ext.get(n, {}).items() if k not in header}
                before = new.channel_ext.get(n, {})
                if before.get("device_name") == "" and not ext.get(n, {}).get("device_name"):
                    kept["device_name"] = ""                # an empty cell cannot say "the stored name is empty"
                if kept or ext.get(n):
                    merged[n] = {**kept, **ext.get(n, {})}
            new.channel_ext = merged
            # a channel list carries no zones: references to channels it dropped are removed, and shown
            for r in new.codeplug.zones + new.codeplug.scan_lists:
                gone = [n for n in r.get("channels", []) if n not in names]
                if gone:
                    r["channels"] = [n for n in r["channels"] if n in names]
                    if r.get("priority") in gone:
                        r["priority"] = None
                    warnings.append({"code": "refs_removed", "params": {"name": r["name"], "channels": gone}})
        elif fmt == "json":
            new = Document.from_text(text)
            warnings.extend(dedupe_names(new))
        else:
            raise OpError("bad_request", format=fmt)
        if not apply or (row_errors and not accept_errors):
            return self._preview(t, new, row_errors=row_errors, warnings=warnings)
        return {"applied": True, "row_errors": row_errors, "draft": self._replace(t, new, "imported")}

    @locked
    def export_text(self, t: str, fmt: str) -> tuple[str, str]:
        doc = self._draft(t)["session"].doc
        name = f"m17link-radio-{t}"
        if fmt == "csv":
            return csvio.export_channels(doc), f"{name}-channels.csv"
        if fmt == "json":
            d = doc.codeplug_dict()
            d["ext"] = doc.ext_dict()
            if self.simulated:
                d["synthetic"] = True
            return json.dumps(d, indent=2, ensure_ascii=False), f"{name}.json"
        if fmt == "backup":
            text = make_backup(doc, note="export")
            if self.simulated:
                text = json.dumps({**json.loads(text), "synthetic": True}, indent=2, ensure_ascii=False)
            return text, f"{name}.m17bak.json"
        raise OpError("bad_request", format=fmt)

    @locked
    def backup(self, t: str, note: str = "") -> dict:
        """Also the pre-update hook for Session 1: a verified backup of what Studio holds for the radio."""
        return self.store.backup(self._target(t), self._draft(t)["session"].doc, str(note)[:200])

    @locked
    def backups(self, t: str) -> list[dict]:
        return self.store.backups(self._target(t))

    @guarded
    def restore(self, t: str, version: int, source: str) -> dict:
        self._check(t, version)
        if not source.startswith(("backup:", "revision:")):
            raise OpError("bad_request", source=source)
        return self._replace(t, self._other(t, source), "restored")

    @guarded
    def copy_from(self, t: str, version: int, source: str, *, names: list | None = None,
                  include_contacts: bool = False, apply: bool = False) -> dict:
        d = self._check(t, version)
        self._target(source)
        if source == t:
            raise OpError("bad_request", source=source)
        new, warnings = copy_config(self._draft(source)["session"].doc, d["session"].doc, names=names,
                                    include_contacts=include_contacts)
        if not apply:
            return self._preview(t, new, warnings=warnings)
        return {"applied": True, "warnings": warnings, "draft": self._replace(t, new, "edited")}

    # ---- radio ---------------------------------------------------------------------------------------------------
    def _lease(self, t: str) -> SerialLease:
        # a simulated radio has its own lock name; no serial port is opened anywhere in this module
        return SerialLease(f"sim-{t}", "configuration", run_dir=os.path.join(self.root, "run"))

    @guarded
    def read_radio(self, t: str, version: int) -> dict:
        self._check(t, version)
        adapter = self.adapters[t]
        info = adapter.info()
        if not info.can_read:
            raise A.AdapterError(info.read_reason or "no_read_protocol")
        with self._lease(t):
            doc, active = adapter.read()
        session = self._drafts[t]["session"]
        # the radio holds no extensions: keep the host's for channels that still exist
        old = session.doc
        doc.profiles = old.copy().profiles
        doc.channel_ext = {n: dict(v) for n, v in old.channel_ext.items() if n in set(doc.names())}
        session.active = None
        result = self._replace(t, doc, "read_from_radio")
        session.active = active
        self._persist(t)
        return {**result, "active_channel": active}

    @locked
    def write_preview(self, t: str, operator: str) -> dict:
        self.store.head(self._target(t))          # a saved revision that does not verify: nothing is prepared
        doc = self._draft(t)["session"].doc
        info = self.adapters[t].info()
        if not info.can_write:
            raise A.AdapterError(info.write_reason or "no_write_protocol")
        current, _ = self.adapters[t].read()
        digest = current.codeplug.digest()
        limits = self.limits
        if info.zone_channels_max == L.LEGACY_ZONE_CHANNELS:
            limits = limits.legacy_zones()
        problems = errors(validate(doc, capabilities=info.capabilities, limits=limits))
        problems += [cps._issue("error", f"channel '{n}'", "unwritable_setting", f"{k} cannot be written to the radio",
                                "channel", n, field=k) for n, k in A.unwritable(doc)]
        return {"device_id": info.device_id, "device_digest": digest, "simulated": info.simulated,
                "diff": diff(current, Document(doc.codeplug)), "local_only": local_only(doc), "issues": [issue_dict(i) for i in problems],
                "token": None if problems else self.approvals.issue(doc, operator, info.device_id, digest)}

    @locked
    def write(self, t: str, version: int, *, device_id: str, device_digest: str, token: str, operator: str) -> dict:
        d = self._check(t, version)
        self.store.head(t)
        try:
            with self._lease(t) as lease:
                result = A.write_configuration(self.adapters[t], d["session"].doc, device_id=device_id,
                                               device_digest=device_digest, token=token, operator=operator,
                                               approvals=self.approvals, lease=lease, store=self.store, target=t)
        except LeaseError as e:
            result = {"outcome": "not_started", "code": e.code, "backup_id": None}
        return result

    # ---- the stored configuration, read only -----------------------------------------------------------------------
    def codeplug_status(self, t: str) -> dict:
        return self.codeplug.status(self._target(t))

    def codeplug_read(self, t: str) -> dict:
        return self.codeplug.start(self._target(t))

    def codeplug_cancel(self, t: str) -> dict:
        return self.codeplug.cancel(self._target(t))

    def codeplug_snapshot(self, t: str, snapshot_id: str) -> dict:
        snap = self.codeplug.load(self._target(t), snapshot_id)
        return {"id": snapshot_id, "report": report(snap), "radio_config": snap.config}

    def codeplug_export(self, t: str, snapshot_id: str) -> tuple[str, str]:
        snap = self.codeplug.load(self._target(t), snapshot_id)      # verified before it leaves
        return snap.to_json(), f"m17link-radio-{t}-{snapshot_id}"

    def codeplug_compare(self, t: str, old: str, new: str) -> dict:
        self._target(t)
        return compare(self.codeplug.load(t, old), self.codeplug.load(t, new))

    @guarded
    def codeplug_load(self, t: str, version: int, snapshot_id: str, *, apply: bool = False) -> dict:
        """A snapshot into the editor. Names and notes kept on this computer stay with channels of the same name."""
        d = self._check(t, version)
        new, notes = convert(self.codeplug.load(t, snapshot_id))
        old = d["session"].doc
        new.profiles = old.copy().profiles
        # the radio stores no scan lists: the computer's stay, with the channels that exist
        names = set(new.names())
        for row in old.copy().codeplug.scan_lists:
            row["channels"] = [n for n in row.get("channels", []) if n in names]
            if row.get("priority") not in row["channels"]:
                row["priority"] = None
            new.codeplug.scan_lists.append(row)
        for name in new.names():
            mine = {k: v for k, v in old.channel_ext.get(name, {}).items() if k in HOST_KEYS}
            if mine:
                new.channel_ext[name] = {**new.channel_ext.get(name, {}), **mine}
        if not apply:
            return self._preview(t, new, notes=notes, simulated=self.codeplug.simulated(t))
        d["session"].active = None          # the stored configuration does not say which channel is in use
        return {"applied": True, "notes": notes, "draft": self._replace(t, new, "read_from_radio")}

    def catalog(self) -> dict:
        return {"he": he.MESSAGES}

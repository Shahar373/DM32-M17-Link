# SPDX-License-Identifier: MIT
"""Editing a configuration: every change is one operation on a copy, with undo and redo.

Guards (they apply to import, restore and A/B copy too, through `replace`):
- last channel: a configuration never loses its last channel, or its last zone member;
- active channel: the channel the radio is on (known after a read) is never removed;
- references: a referenced object is not removed unless the caller says to remove the references;
- names are unique per kind and a rename updates every reference in the same operation.
"""
from __future__ import annotations

import json
from dataclasses import asdict, fields

from .. import cps
from .model import CHANNEL_EXT_KEYS, PROFILE_KEYS, Document, DocumentError, _check_codeplug

CHANNEL_FIELDS = tuple(f.name for f in fields(cps.Channel))
BULK_FIELDS = ("mode", "power", "bandwidth_khz", "can", "contact")
LIST_KEYS = {"contacts": ("name", "kind", "address"), "talkgroups": ("name", "id", "timeslot")}
UNDO_LEVELS = 100
UNDO_BYTES = 64 * 1024 * 1024
_KEEP = object()


class OpError(ValueError):
    def __init__(self, code: str, **params):
        super().__init__(code)
        self.code, self.params = code, params


def _find(rows: list, name: str) -> dict:
    for r in rows:
        if r.get("name") == name:
            return r
    raise OpError("not_found", name=name)


def _channel(doc: Document, name: str) -> cps.Channel:
    c = doc.channel(name)
    if c is None:
        raise OpError("not_found", name=name)
    return c


def _free_name(name: str, taken) -> str:
    """"name 2", "name 3", ... within 16 characters."""
    n = 2
    while True:
        tail = f" {n}"
        candidate = name[:16 - len(tail)].rstrip() + tail
        if candidate not in taken:
            return candidate
        n += 1


def _new_name(name, taken) -> str:
    if not isinstance(name, str) or not name.strip():
        raise OpError("name_missing")
    if name in taken:
        raise OpError("exists", name=name)
    return name


def _set_ext(doc: Document, name: str, ext: dict) -> None:
    cur = dict(doc.channel_ext.get(name, {}))
    for k, v in ext.items():
        if k == "power_level" and str(v or "") != cur.get(k, ""):
            cur.pop("native_power", None)                 # a chosen level replaces the radio's unusual byte
        if k not in CHANNEL_EXT_KEYS:
            raise OpError("bad_request", field=k)
        if v in (None, ""):
            cur.pop(k, None)
        else:
            cur[k] = str(v)
    if cur:
        doc.channel_ext[name] = cur
    else:
        doc.channel_ext.pop(name, None)


def references(doc: Document, names: set[str]) -> list[dict]:
    out = []
    for kind, rows in (("zone", doc.codeplug.zones), ("scan_list", doc.codeplug.scan_lists)):
        for r in rows:
            hit = [n for n in r.get("channels", []) if n in names]
            if hit:
                out.append({"object": kind, "name": r["name"], "channels": hit})
    return out


class EditSession:
    def __init__(self, doc: Document | None = None, active_channel: str | None = None):
        self.doc = doc or Document()
        self.active = active_channel
        self._undo: list[tuple[str, str | None]] = []
        self._redo: list[tuple[str, str | None]] = []

    # ---- history ---------------------------------------------------------------------------------------------
    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def _snapshot(self) -> tuple[str, str | None]:
        return self.doc.to_json(), self.active

    def _restore(self, snap) -> None:
        self.doc = Document.from_dict(json.loads(snap[0]))
        # the radio's active channel is not undone by history: keep what is known if the snapshot predates it
        self.active = snap[1] or (self.active if self.active and self.doc.channel(self.active) else None)

    def undo(self) -> None:
        if not self._undo:
            raise OpError("nothing_to_undo")
        self._redo.append(self._snapshot())
        self._restore(self._undo.pop())

    def redo(self) -> None:
        if not self._redo:
            raise OpError("nothing_to_redo")
        self._undo.append(self._snapshot())
        self._restore(self._redo.pop())

    def apply(self, op: str, args: dict | None = None) -> None:
        """Run one operation. On any error the configuration and its history are unchanged."""
        fn = getattr(self, f"_op_{op}", None) if isinstance(op, str) else None
        if fn is None:
            raise OpError("bad_request", op=str(op))
        before, work, active = self._snapshot(), self.doc.copy(), self.active
        try:
            renamed = fn(work, **(args or {}))
            _check_codeplug(work.codeplug)
        except OpError:
            raise
        except DocumentError as e:
            raise OpError(e.code, detail=e.detail) from e
        except (TypeError, KeyError, AttributeError, ValueError) as e:
            raise OpError("bad_request", detail=str(e)) from e
        if renamed and active in renamed:
            active = renamed[active]
        self._guard(self.doc, work, active)
        self.doc, self.active = work, active
        self._undo.append(before)
        while len(self._undo) > UNDO_LEVELS or (len(self._undo) > 1 and sum(len(s) for s, _ in self._undo) > UNDO_BYTES):
            self._undo.pop(0)
        self._redo.clear()

    def _guard(self, old: Document, new: Document, active: str | None) -> None:
        if old.codeplug.channels and not new.codeplug.channels:
            raise OpError("last_channel")
        if any(z.get("channels") for z in old.codeplug.zones) and \
                not any(z.get("channels") for z in new.codeplug.zones):
            raise OpError("last_channel")
        if active and old.channel(active) and not new.channel(active):
            raise OpError("active_channel", name=active)

    # ---- station and channels --------------------------------------------------------------------------------
    def _op_set_station(self, d: Document, callsign: str | None = None, dmr_id: int | None = _KEEP):
        if callsign is not None:
            d.codeplug.callsign = callsign.strip().upper()
        if dmr_id is not _KEEP:                            # null clears it; not sent keeps it
            d.codeplug.dmr_id = dmr_id

    def _op_add_channel(self, d: Document, channel: dict, ext: dict | None = None, zone: str | None = None):
        if set(channel) - set(CHANNEL_FIELDS):
            raise OpError("bad_request", field=", ".join(sorted(set(channel) - set(CHANNEL_FIELDS))))
        _new_name(channel.get("name"), set(d.names()))
        d.codeplug.channels.append(cps.Channel(**channel))
        if ext:
            _set_ext(d, channel["name"], ext)
        if zone:
            _find(d.codeplug.zones, zone).setdefault("channels", []).append(channel["name"])

    def _op_update_channel(self, d: Document, name: str, changes: dict, ext: dict | None = None):
        c = _channel(d, name)
        if set(changes) - set(CHANNEL_FIELDS):
            raise OpError("bad_request", field=", ".join(sorted(set(changes) - set(CHANNEL_FIELDS))))
        new = changes.get("name", name)
        if new != name:
            _new_name(new, set(d.names()))
        for k, v in changes.items():
            setattr(c, k, v)
        if new != name:
            for r in d.codeplug.zones + d.codeplug.scan_lists:
                r["channels"] = [new if n == name else n for n in r.get("channels", [])]
                if r.get("priority") == name:
                    r["priority"] = new
            if name in d.channel_ext:
                d.channel_ext[new] = d.channel_ext.pop(name)
                d.channel_ext[new].pop("device_name", None)     # the new name is the one to store
        if ext:
            _set_ext(d, new, ext)
        return {name: new}

    def _op_bulk_update(self, d: Document, names: list, changes: dict | None = None, ext: dict | None = None):
        changes = changes or {}
        if set(changes) - set(BULK_FIELDS):
            raise OpError("bad_request", field=", ".join(sorted(set(changes) - set(BULK_FIELDS))))
        by_name = {c.name: c for c in d.codeplug.channels}
        for n in names:
            if n not in by_name:
                raise OpError("not_found", name=n)
            for k, v in changes.items():
                setattr(by_name[n], k, v)
            if ext:
                _set_ext(d, n, ext)

    def _op_duplicate_channels(self, d: Document, names: list):
        taken, wanted = set(d.names()), set(names)
        if wanted - taken or not wanted:
            raise OpError("not_found", name=", ".join(sorted(wanted - taken)))
        out = []
        for c in d.codeplug.channels:
            out.append(c)
            if c.name in wanted:
                copy = cps.Channel(**{**asdict(c), "name": _free_name(c.name, taken)})
                taken.add(copy.name)
                if c.name in d.channel_ext:
                    d.channel_ext[copy.name] = {k: v for k, v in d.channel_ext[c.name].items()
                                                if k not in ("native_number", "device_name")}
                out.append(copy)
        d.codeplug.channels = out

    def _op_delete_channels(self, d: Document, names: list, remove_refs: bool = False):
        wanted = set(names)
        if not wanted or wanted - set(d.names()):
            raise OpError("not_found", name=", ".join(sorted(wanted - set(d.names()))))
        refs = references(d, wanted)
        if refs and not remove_refs:
            raise OpError("referenced", refs=refs)
        d.codeplug.channels = [c for c in d.codeplug.channels if c.name not in wanted]
        for n in wanted:
            d.channel_ext.pop(n, None)
        for r in d.codeplug.zones + d.codeplug.scan_lists:
            r["channels"] = [n for n in r.get("channels", []) if n not in wanted]
            if r.get("priority") in wanted:
                r["priority"] = None

    def _op_move_channels(self, d: Document, names: list, to: int):
        """Move the channels, keeping their relative order, so the first lands at index `to` of the others."""
        wanted = set(names)
        if not wanted or wanted - set(d.names()) or not isinstance(to, int):
            raise OpError("bad_request")
        moved = [c for c in d.codeplug.channels if c.name in wanted]
        rest = [c for c in d.codeplug.channels if c.name not in wanted]
        to = max(0, min(to, len(rest)))
        d.codeplug.channels = rest[:to] + moved + rest[to:]

    # ---- zones and scan lists ----------------------------------------------------------------------------------
    def _op_put_zone(self, d: Document, zone: dict, old_name: str | None = None):
        rows = d.codeplug.zones
        cur = _find(rows, old_name) if old_name else None
        name = zone.get("name", old_name)
        if name != old_name:
            _new_name(name, {z["name"] for z in rows})
        channels = list(zone.get("channels", cur.get("channels", []) if cur else []))
        if set(channels) - set(d.names()):
            raise OpError("unknown_channel")
        if cur is None:
            rows.append({"name": name, "channels": channels})
        else:
            cur.update(name=name, channels=channels)

    def _op_delete_zone(self, d: Document, name: str):
        d.codeplug.zones.remove(_find(d.codeplug.zones, name))

    def _op_put_scan_list(self, d: Document, scan_list: dict, old_name: str | None = None):
        rows = d.codeplug.scan_lists
        cur = _find(rows, old_name) if old_name else None
        row = {**(cur or {"channels": [], "priority": None}),
               **{k: scan_list[k] for k in ("name", "channels", "priority") if k in scan_list}}
        if row.get("name") != old_name:
            _new_name(row.get("name"), {r["name"] for r in rows})
        if set(row["channels"]) - set(d.names()):
            raise OpError("unknown_channel")
        if row.get("priority") is not None and row["priority"] not in row["channels"]:
            row["priority"] = None
        if cur is None:
            rows.append(row)
        else:
            cur.update(row)

    def _op_delete_scan_list(self, d: Document, name: str):
        d.codeplug.scan_lists.remove(_find(d.codeplug.scan_lists, name))

    # ---- contacts and talkgroups ---------------------------------------------------------------------------------
    def _op_put_contact(self, d: Document, item: dict, kind: str = "contacts", old_name: str | None = None):
        if kind not in LIST_KEYS:
            raise OpError("bad_request", field="kind")
        rows = getattr(d.codeplug, kind)
        cur = _find(rows, old_name) if old_name else None
        name = item.get("name", old_name)
        if name != old_name:
            _new_name(name, {r["name"] for r in d.codeplug.contacts} | {r["name"] for r in d.codeplug.talkgroups})
        row = {**(cur or {}), **{k: item[k] for k in LIST_KEYS[kind] if k in item}}
        # the all-call mark belongs to the all-call address: it does not follow an edit to anything else
        if row.get("kind") != "DMR" or str(row.get("address")) != str(cps.DMR_ALL_CALL):
            row.pop("all_call", None)
            if cur is not None:
                cur.pop("all_call", None)
        if cur is None:
            rows.append(row)
        else:
            cur.update(row)
            if name != old_name:
                cur.pop("device_name", None)
                for c in d.codeplug.channels:
                    if c.contact == old_name:
                        c.contact = name
                for p in d.profiles:
                    if p.get("destination") == old_name:
                        p["destination"] = name

    def _op_delete_contact(self, d: Document, name: str, kind: str = "contacts", remove_refs: bool = False):
        if kind not in LIST_KEYS:
            raise OpError("bad_request", field="kind")
        rows = getattr(d.codeplug, kind)
        row = _find(rows, name)
        users = [{"object": "channel", "name": c.name} for c in d.codeplug.channels if c.contact == name]
        users += [{"object": "profile", "name": p["name"]} for p in d.profiles if p.get("destination") == name]
        if users and not remove_refs:
            raise OpError("referenced", refs=users)
        rows.remove(row)
        for p in d.profiles:
            if p.get("destination") == name:
                del p["destination"]
        for c in d.codeplug.channels:
            if c.contact == name:
                c.contact = None

    # ---- communication profiles ----------------------------------------------------------------------------------
    def _op_put_profile(self, d: Document, profile: dict, old_name: str | None = None):
        cur = _find(d.profiles, old_name) if old_name else None
        name = profile.get("name", old_name)
        if name != old_name:
            _new_name(name, {p["name"] for p in d.profiles})
        row = {**(cur or {}), **{k: profile[k] for k in PROFILE_KEYS if k in profile}}
        row = {k: v for k, v in row.items() if v not in (None, "")}
        if cur is None:
            d.profiles.append(row)
        else:
            d.profiles[d.profiles.index(cur)] = row
            if name != old_name:
                for ext in d.channel_ext.values():
                    if ext.get("profile") == old_name:
                        ext["profile"] = name

    def _op_delete_profile(self, d: Document, name: str, remove_refs: bool = False):
        row = _find(d.profiles, name)
        users = [n for n, e in d.channel_ext.items() if e.get("profile") == name]
        if users and not remove_refs:
            raise OpError("referenced", refs=[{"object": "channel", "name": n} for n in users])
        d.profiles.remove(row)
        for n in users:
            _set_ext(d, n, {"profile": None})

    def _op_apply_profile(self, d: Document, names: list, profile: str):
        p = _find(d.profiles, profile)
        for n in names:
            c = _channel(d, n)
            for key, attr in (("power", "power"), ("can", "can"), ("destination", "contact")):
                if key in p:
                    setattr(c, attr, p[key])
            _set_ext(d, n, {"profile": profile, "link_mode": p.get("link_mode")})

    # ---- whole configuration -------------------------------------------------------------------------------------
    def _op_replace(self, d: Document, codeplug: dict, ext: dict | None = None):
        new = Document.from_codeplug_dict(codeplug, ext)
        d.codeplug, d.channel_ext, d.profiles = new.codeplug, new.channel_ext, new.profiles

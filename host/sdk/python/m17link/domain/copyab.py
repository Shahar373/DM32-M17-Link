# SPDX-License-Identifier: MIT
"""Copy channel configuration from one radio's configuration to the other's.

Never copied: the target keeps its own callsign and DMR ID; contacts (private) stay the target's unless asked;
channel notes (private) are dropped. Identity, calibration, codec material and device permissions are not part of
the model at all, so they cannot travel."""
from __future__ import annotations

from .model import Document, unique_name


def copy_config(source: Document, target: Document, *, names: list[str] | None = None,
                include_contacts: bool = False) -> tuple[Document, list[dict]]:
    """(the target's new configuration, warnings). `names` merges only those channels; None replaces the
    channel set, zones, scan lists, talkgroups and profiles."""
    src, out, warnings = source.copy(), target.copy(), []
    picked = [c for c in src.codeplug.channels if names is None or c.name in set(names)]
    mine = {r["name"]: r for r in out.codeplug.contacts + out.codeplug.talkgroups}
    taken = set(mine) | {r["name"] for r in src.codeplug.contacts + src.codeplug.talkgroups}
    renamed: dict[str, str] = {}
    add_contacts, add_groups = [], []
    wanted_names = {c.contact for c in picked} | {p.get("destination") for p in src.profiles}

    def bring(row, kind, into):
        """Add one of the source's entries without touching an entry the target already has."""
        name, old = row["name"], mine.get(row["name"])
        keys = ("kind", "address") if kind == "contact" else ("id", "timeslot")
        if old is not None:
            if all(old.get(k) == row.get(k) for k in keys):
                return
            new_name = unique_name(name, len(taken) + 1, taken)     # same name, somewhere else: never merged
            renamed[name] = new_name
            row = {**row, "name": new_name}
            warnings.append({"code": "name_conflict_renamed", "params": {"name": name, "shown": new_name}})
        into.append(row)

    if include_contacts:
        for r in src.codeplug.contacts:
            bring(r, "contact", add_contacts)
    out.codeplug.contacts = out.codeplug.contacts + add_contacts
    # talkgroups are not private: a full copy takes the source's, a partial one the ones it uses
    for r in src.codeplug.talkgroups:
        if names is None or r["name"] in wanted_names:
            bring(r, "talkgroup", add_groups)
    if names is None:
        kept = [r for r in out.codeplug.talkgroups
                if any(all(r.get(k) == s.get(k) for k in ("name", "id", "timeslot")) for s in src.codeplug.talkgroups)]
        out.codeplug.talkgroups = kept + add_groups
    else:
        out.codeplug.talkgroups = out.codeplug.talkgroups + add_groups

    private = {r["name"] for r in src.codeplug.contacts}
    known = {r["name"] for r in out.codeplug.contacts}

    def missing(name):
        return bool(name) and name in private and renamed.get(name, name) not in known and name.upper() != "@ALL"

    for c in picked:
        if missing(c.contact):
            warnings.append({"code": "contact_not_copied", "params": {"channel": c.name, "contact": c.contact}})
            c.contact = None
        elif c.contact in renamed:
            c.contact = renamed[c.contact]
        if c.mode == "M17" and c.contact and out.codeplug.callsign and c.contact.upper() == out.codeplug.callsign.upper():
            warnings.append({"code": "destination_is_target_station", "params": {"channel": c.name}})
    for p in src.profiles:
        if missing(p.get("destination")):
            warnings.append({"code": "profile_destination_not_copied",
                             "params": {"name": p["name"], "contact": p.pop("destination")}})
        elif p.get("destination") in renamed:
            p["destination"] = renamed[p["destination"]]

    def ext_of(name):
        return {k: v for k, v in src.channel_ext.get(name, {}).items() if k not in ("note", "native_number", "native_power")}

    if names is None:
        out.codeplug.channels = picked
        out.codeplug.zones, out.codeplug.scan_lists = src.codeplug.zones, src.codeplug.scan_lists
        out.profiles = src.profiles
        out.channel_ext = {c.name: ext_of(c.name) for c in picked if ext_of(c.name)}
    else:
        at = {c.name: i for i, c in enumerate(out.codeplug.channels)}
        for c in picked:
            if c.name in at:
                out.codeplug.channels[at[c.name]] = c
            else:
                out.codeplug.channels.append(c)
            out.channel_ext.pop(c.name, None)
            if ext_of(c.name):
                out.channel_ext[c.name] = ext_of(c.name)
        wanted = {e.get("profile") for n, e in out.channel_ext.items()}
        have = {p["name"] for p in out.profiles}
        out.profiles += [p for p in src.profiles if p["name"] in wanted and p["name"] not in have]
    return out, warnings

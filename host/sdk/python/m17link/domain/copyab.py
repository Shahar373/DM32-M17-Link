# SPDX-License-Identifier: MIT
"""Copy channel configuration from one radio's configuration to the other's.

Never copied: the target keeps its own callsign and DMR ID; contacts (private) stay the target's unless asked;
channel notes (private) are dropped. Identity, calibration, codec material and device permissions are not part of
the model at all, so they cannot travel."""
from __future__ import annotations

from .model import Document


def copy_config(source: Document, target: Document, *, names: list[str] | None = None,
                include_contacts: bool = False) -> tuple[Document, list[dict]]:
    """(the target's new configuration, warnings). `names` merges only those channels; None replaces the
    channel set, zones, scan lists, talkgroups and profiles."""
    src, out, warnings = source.copy(), target.copy(), []
    picked = [c for c in src.codeplug.channels if names is None or c.name in set(names)]
    if include_contacts:
        out.codeplug.contacts = src.codeplug.contacts
    known = {c.get("name") for c in out.codeplug.contacts}
    private = {c.get("name") for c in src.codeplug.contacts}
    for c in picked:
        if c.contact in private and c.contact not in known and c.contact.upper() != "@ALL":
            warnings.append({"code": "contact_not_copied", "params": {"channel": c.name, "contact": c.contact}})
            c.contact = None
        if c.mode == "M17" and c.contact and out.codeplug.callsign and c.contact.upper() == out.codeplug.callsign.upper():
            warnings.append({"code": "destination_is_target_station", "params": {"channel": c.name}})

    def ext_of(name):
        return {k: v for k, v in src.channel_ext.get(name, {}).items() if k not in ("note", "native_number", "native_power")}

    if names is None:
        out.codeplug.channels = picked
        out.codeplug.zones, out.codeplug.scan_lists = src.codeplug.zones, src.codeplug.scan_lists
        out.codeplug.talkgroups, out.profiles = src.codeplug.talkgroups, src.profiles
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
        have_tg = {t["name"] for t in out.codeplug.talkgroups}
        used = {c.contact for c in picked}
        out.codeplug.talkgroups += [t for t in src.codeplug.talkgroups if t["name"] in used and t["name"] not in have_tg]
    return out, warnings

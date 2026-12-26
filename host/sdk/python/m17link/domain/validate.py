# SPDX-License-Identifier: MIT
"""Capability-aware validation. The v2 rules are `cps.validate` (one implementation); this adds references,
extensions, limits and capabilities. Every issue has a stable code; Hebrew comes from `he.py`."""
from __future__ import annotations

import re

from .. import cps
from . import limits as L
from .model import LINK_MODES, MAX_NOTE, Document

_MODE_FOR_LINK = {"m17_3200": "M17", "m17_1600": "M17", "hd_live": "M17", "hd_data": "M17", "text_only": "M17",
                  "location_only": "M17", "fm": "FM", "dmr": "DMR"}
_LIMIT_KINDS = (("channels", "channels_max"), ("zones", "zones_max"), ("talkgroups", "talkgroups_max"), ("scan_lists", "scan_lists_max"))


DCS = re.compile(r"D[0-7]{3}[NI]")


def _issue(level, code, message, kind="", name=None, **params) -> cps.Issue:
    return cps._issue(level, f"{kind} '{name}'" if kind else code, code, message, kind, name, **params)


ALIAS_MAX = 40                  # the editor's field; checked here too, for imports and other clients


def validate(doc: Document, *, capabilities: set[int] | None = None,
             limits: L.DeviceLimits = L.DM32) -> list[cps.Issue]:
    """`capabilities` is the radio's GET_INFO bit set, or None when no radio was read (then nothing is assumed)."""
    cp = doc.codeplug
    out = cps.validate(cp)
    names = set(doc.names())

    for n, e in doc.channel_ext.items():
        if len(e.get("alias") or "") > ALIAS_MAX:        # never written to a radio: said, not blocking
            out.append(_issue("warning", "alias_too_long", f"an alias holds up to {ALIAS_MAX} characters", "channel", n))

    seen = set()
    for z in cp.zones:
        n = z.get("name", "")
        if not n:
            out.append(_issue("error", "name_missing", "zone needs a name", "zone", n))
        if n in seen:
            out.append(_issue("error", "name_duplicate", "duplicate zone name", "zone", n))
        seen.add(n)
        members = z.get("channels", [])
        if not members:
            out.append(_issue("warning", "zone_empty", "zone is empty", "zone", n))
        if len(set(members)) != len(members):
            out.append(_issue("error", "zone_duplicate_member", "channel listed twice", "zone", n))
        if limits.zone_channels_max is not None and len(members) > limits.zone_channels_max:
            out.append(_issue("error", "limit_exceeded", "too many channels in the zone", "zone", n,
                              limit=limits.zone_channels_max, count=len(members)))
        elif limits.zone_channels_max is not None and len(members) > L.LEGACY_ZONE_CHANNELS:
            out.append(_issue("warning", "zone_over_legacy", "a radio with old zone records holds only 16", "zone", n,
                              limit=L.LEGACY_ZONE_CHANNELS, count=len(members)))
    for sl in cp.scan_lists:
        if limits.scan_channels_max is not None and len(sl.get("channels", [])) > limits.scan_channels_max:
            out.append(_issue("error", "limit_exceeded", "too many channels in the scan list", "scan_list",
                              sl.get("name"), limit=limits.scan_channels_max, count=len(sl["channels"])))
    for kind, key in _LIMIT_KINDS:
        top, count = getattr(limits, key), len(getattr(cp, kind))
        if top is not None and count > top:
            out.append(_issue("error", "limit_exceeded", f"too many {kind}", kind.rstrip("s"), kind, limit=top,
                              count=count))
    m17 = sum(1 for c in cp.channels if c.mode == "M17")
    if limits.m17_channels_max is not None and m17 > limits.m17_channels_max:
        out.append(_issue("error", "limit_exceeded", "too many M17 channels", "channel", "M17",
                          limit=limits.m17_channels_max, count=m17))
    shared = len(cp.contacts) + len(cp.talkgroups)
    if limits.contacts_max is not None and shared > limits.contacts_max:
        out.append(_issue("error", "limit_exceeded", "too many contacts and talkgroups", "contact", "contacts",
                          limit=limits.contacts_max, count=shared))
    if limits.scan_lists_supported is False and cp.scan_lists:
        out.append(_issue("warning", "scan_lists_unsupported", "the radio has no scan lists", "scan_list",
                          cp.scan_lists[0].get("name")))
    step = limits.freq_step_hz
    for c in cp.channels:
        if step and any(f is not None and f % step for f in (c.rx_hz, c.tx_hz)):
            out.append(_issue("error", "freq_step", "frequency is not a multiple of the radio's step", "channel",
                              c.name, step=step))
    name_bytes = limits.name_bytes_max
    for kind, rows in (("channel", [c.name for c in cp.channels]), ("zone", [z.get("name", "") for z in cp.zones]),
                       ("contact", [c.get("name", "") for c in cp.contacts]),
                       ("talkgroup", [c.get("name", "") for c in cp.talkgroups])):
        for n in rows:
            size = len(n.encode())
            if limits.scan_lists_supported is not None and not L.storable_name(n, limits.utf8_names):
                out.append(_issue("error", "name_unsupported", "the radio cannot store this name; use an alias",
                                  kind, n))
            if name_bytes is not None and size > name_bytes:
                out.append(_issue("error", "name_bytes", "name is too long for the radio", kind, n,
                                  limit=name_bytes, count=size))
            elif name_bytes is None and size > 16:
                # Hebrew is 2 bytes a letter; what the radio stores is not verified yet
                out.append(_issue("warning", "name_bytes_unverified", "name is over 16 bytes", kind, n, count=size))

    profile_names = set()
    for p in doc.profiles:
        n = p.get("name", "")
        if not n:
            out.append(_issue("error", "name_missing", "profile needs a name", "profile", n))
        if n in profile_names:
            out.append(_issue("error", "name_duplicate", "duplicate profile name", "profile", n))
        profile_names.add(n)
        if p.get("link_mode") is not None and p["link_mode"] not in LINK_MODES:
            out.append(_issue("error", "link_mode_unknown", "unknown link mode", "profile", n))
        if p.get("power") is not None and p["power"] not in ("Low", "Mid", "High"):
            out.append(_issue("error", "power_invalid", "power must be Low, Mid or High", "profile", n))
        if p.get("can") is not None and not (isinstance(p["can"], int) and 0 <= p["can"] <= 15):
            out.append(_issue("error", "m17_can", "M17 CAN must be 0-15", "profile", n))

    by_name = {c.name: c for c in cp.channels}
    modes = {c.name: c.mode for c in cp.channels}
    for name, ext in doc.channel_ext.items():
        if name not in names:
            out.append(_issue("error", "unknown_channel", "settings for a channel that does not exist",
                              "channel", name, channel=name))
            continue
        if len(ext.get("note", "")) > MAX_NOTE:
            out.append(_issue("error", "note_length", "note is too long", "channel", name, limit=MAX_NOTE))
        if ext.get("profile") and ext["profile"] not in profile_names:
            out.append(_issue("error", "unknown_profile", "unknown communication profile", "channel", name,
                              profile=ext["profile"]))
        stored = ext.get("native_power")
        if stored and stored.isdigit() and int(stored) > 10:
            out.append(_issue("warning", "power_byte_full", "a power byte above 10 is full power", "channel", name,
                              stored=stored))
        for side in ("tx", "rx"):
            dcs = ext.get(f"dcs_{side}")
            if dcs and not DCS.fullmatch(dcs):
                out.append(_issue("error", "dcs_invalid", "DCS is D, three octal digits, N or I", "channel", name))
            if dcs and getattr(by_name[name], f"ctcss_{side}") is not None:
                out.append(_issue("error", "tone_conflict", "one side has both CTCSS and DCS", "channel", name))
        level = ext.get("power_level")
        if level:
            c = by_name[name]
            labels = limits.power_labels(c.tx_hz or c.rx_hz)
            if labels and level not in [str(i) for i in range(1, len(labels) + 1)]:
                # kept as it is: a newer firmware may have it
                out.append(_issue("warning", "power_level_unknown", "unknown radio power level", "channel", name,
                                  power_level=str(level)))
        lm = ext.get("link_mode")
        if not lm or lm == "unknown":
            continue
        if lm not in LINK_MODES:
            out.append(_issue("error", "link_mode_unknown", "unknown link mode", "channel", name))
            continue
        if modes[name] != _MODE_FOR_LINK[lm]:
            out.append(_issue("error", "link_mode_mismatch", "link mode does not fit the channel mode",
                              "channel", name, link_mode=lm, mode=modes[name]))
        if lm in L.LINK_MODE_BITS:
            if capabilities is None:
                out.append(_issue("warning", "capability_unknown", "the radio's capabilities were not read",
                                  "channel", name, link_mode=lm))
            elif L.missing_bits(lm, capabilities):
                # C4: a missing bit disables the function with a reason; it is not an error
                out.append(_issue("warning", "capability_missing", "this radio's firmware does not offer the mode",
                                  "channel", name, link_mode=lm))
    return out


def errors(issues: list[cps.Issue]) -> list[cps.Issue]:
    return [i for i in issues if i.level == "error"]


def issue_dict(i: cps.Issue) -> dict:
    return {"level": i.level, "code": i.code, "message": i.message, "params": i.params}

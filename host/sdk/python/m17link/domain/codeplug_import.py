# SPDX-License-Identifier: MIT
"""A native snapshot as the Studio's configuration model, with a report of everything the model cannot carry.

The model (`m17link-cps` v2) names its records and needs the names to be unique; the radio numbers them and does
not. A repeated or empty name gets the record's number appended, and the stored name stays beside it. The snapshot
keeps the bytes: `serialize` gives them back unchanged while the configuration is unchanged."""
from __future__ import annotations

from dataclasses import dataclass

from .. import cps
from . import codeplug_native as N
from . import limits as L
from .codeplug_snapshot import Snapshot
from .model import Document, unique_name
from .validate import issue_dict, validate

# channel settings that live on the computer only: changing one is not a change to the radio
HOST_KEYS = ("alias", "note", "link_mode", "profile")
_MODES = {"fm": "FM", "dmr": "DMR", "m17": "M17"}


class NotSerializable(RuntimeError):
    code = "write_not_enabled"

    def __init__(self, changes: list):
        super().__init__("the configuration differs from the snapshot; writing is not enabled")
        self.changes = changes


def _mode(c: dict) -> str:
    """AM airband and broadcast FM are not stored: the radio picks the receiver by frequency."""
    if c["mode"] == "fm":
        if cps.AIRBAND[0] <= c["rx_hz"] < cps.AIRBAND[1]:
            return "AM-RX"
        if cps.BCAST[0] <= c["rx_hz"] < cps.BCAST[1]:
            return "WFM-RX"
    return _MODES[c["mode"]]


def convert(snapshot: Snapshot) -> tuple[Document, list]:
    """(document, notes). A note is {code, params}; nothing is dropped or changed without one."""
    cfg = snapshot.config
    notes: list[dict] = []

    def note(code, **params):
        notes.append({"code": code, "params": params})

    if not cfg["shown_by_radio"]:
        note("radio_hides_codeplug", good=cfg["records"]["good"], bad=cfg["records"]["bad"])
    elif cfg["records"]["bad"]:
        note("records_unreadable", bad=cfg["records"]["bad"])
    state = cfg["settings_area"]["state"]
    if state in ("bad", "newer"):
        note("settings_area_unreadable", state=state)        # M17 tags and the callsign cannot be known
    if snapshot.redacted.get("secrets"):
        note("secrets_removed", count=snapshot.redacted["secrets"])
    if snapshot.redacted.get("passwords"):
        note("passwords_removed", count=snapshot.redacted["passwords"])
    if snapshot.image[slice(*N.SERIAL_AT)].strip(b"\x00\xff"):
        note("serial_in_backup")
    if snapshot.redacted.get("leftover"):
        note("leftover_removed")
    if cfg["callsign"] is None:
        note("callsign_not_stored")
    if cfg["zone_channels_max"] == L.LEGACY_ZONE_CHANNELS:
        note("zones_old_format")

    contacts, talkgroups, contact_key, used = [], [], {}, set()
    for c in cfg["contacts"]:
        kind = c.get("type")
        if kind is None:
            note("contact_kind_unsupported", index=c["index"], name=c["name"])
            continue
        key = unique_name(c["name"], c["index"], used)
        contact_key[c["index"]] = key
        if key != c["name"]:
            note("name_renumbered", object="contact", number=c["index"], name=c["name"], shown=key)
        extra = {"slot": c["index"], **({"device_name": c["name"]} if key != c["name"] else {})}
        slot = N.contact_timeslot(N.contact_record(snapshot.image, c["index"]))
        if kind == "group":
            talkgroups.append({"name": key, "id": c["id"], "timeslot": slot, **extra})
        elif kind == "m17":
            contacts.append({"name": key, "kind": "M17", "address": "@ALL" if c["address"] == "ALL" else c["address"], **extra})
        else:
            contacts.append({"name": key, "kind": "DMR", "address": str(c["id"]), **extra,
                             **({} if slot is None else {"timeslot": slot}),
                             **({"all_call": True} if kind == "all_call" else {})})

    channels, ext, channel_key, used = [], {}, {}, set()
    for c in cfg["channels"]:
        number = c["number"]
        if c["mode"] == "other":
            note("channel_kind_unsupported", number=number, name=c["name"], kind=c.get("kind"))
            continue
        key = unique_name(c["name"], number, used)
        channel_key[number] = key
        e = {"native_number": str(number)}
        if key != c["name"]:
            e["device_name"] = c["name"]
            note("name_renumbered", object="channel", number=number, name=c["name"], shown=key)
        mode = _mode(c)
        rx_only = c["rx_only"] or mode in cps.RX_ONLY_MODES
        if mode in cps.RX_ONLY_MODES and c["tx_hz"] != c["rx_hz"]:
            note("receive_only_band_tx_stored", number=number, name=key)
        tones = {}
        for side in ("tx", "rx"):
            t = c[f"{side}_tone"]
            if t and t.startswith("D"):
                e[f"dcs_{side}"] = t
                note("tone_dcs_kept", number=number, name=key, tone=t)
                t = None
            tones[side] = None if t is None else float(t)
        # v2 knows Low/Mid/High, the radio five levels: nothing is mapped. "Low" is only the model's placeholder
        if c["power_level"] is not None:
            e["power_level"] = str(c["power_level"] + 1)
        if c["power_stored"] not in N.POWER_BYTES:
            e["native_power"] = str(c["power_stored"])
            note("power_byte_full" if c["power_stored"] > max(N.POWER_BYTES) else "power_byte_unusual",
                 number=number, name=key, stored=c["power_stored"])
        contact, can = None, None
        if mode == "M17":
            can = c["can"]
            contact = "@ALL" if c["destination"] == "ALL" else c["destination"]
        elif mode == "DMR" and c["contact"]:
            contact = contact_key.get(c["contact"])
            if contact is None:
                note("contact_missing", number=number, name=key, index=c["contact"])
        if c.get("stale_tag"):
            note("stale_tag", number=number, name=key)
        channels.append(cps.Channel(
            name=key, rx_hz=c["rx_hz"], tx_hz=None if rx_only else c["tx_hz"], mode=mode, power="Low",
            bandwidth_khz=float(c["bandwidth_khz"]), ctcss_tx=tones["tx"], ctcss_rx=tones["rx"],
            color_code=c.get("color_code") if mode == "DMR" else None,
            timeslot=c.get("timeslot") if mode == "DMR" else None, contact=contact, can=can))
        ext[key] = e

    zones, used = [], set()
    for z in cfg["zones"]:
        key = unique_name(z["name"], z["slot"] + 1, used)
        if key != z["name"]:
            note("name_renumbered", object="zone", number=z["slot"] + 1, name=z["name"], shown=key)
        if z["missing"]:
            note("zone_refers_missing", name=key, numbers=z["missing"])
        left_out = [n for n in z["channels"] if n not in channel_key]
        if left_out:
            note("zone_member_not_shown", name=key, numbers=left_out)
        zones.append({"name": key, "channels": [channel_key[n] for n in z["channels"] if n in channel_key],
                      "slot": z["slot"], **({"device_name": z["name"]} if key != z["name"] else {})})
    if cfg["rx_lists"]:
        note("rx_lists_native_only", count=len(cfg["rx_lists"]))
    doc = Document(cps.Codeplug(callsign=cfg["callsign"] or "", dmr_id=cfg["dmr_id"], channels=channels, zones=zones,
                                contacts=contacts, talkgroups=talkgroups), ext)
    return doc, notes


def limits_for(snapshot: Snapshot, base: L.DeviceLimits = L.DM32) -> L.DeviceLimits:
    return base.legacy_zones() if snapshot.config["zone_channels_max"] == L.LEGACY_ZONE_CHANNELS else base


def report(snapshot: Snapshot) -> dict:
    """What a person reads after a read: counts, what was special, and the validation against the radio's limits."""
    cfg, (doc, notes) = snapshot.config, convert(snapshot)
    issues = validate(doc, limits=limits_for(snapshot))
    return {"simulated": bool(snapshot.device.get("simulated")), "digest": cfg["digest"], "bytes_sha256": snapshot.sha256, "created": snapshot.created,
            "counts": {k: len(cfg[k]) for k in ("channels", "zones", "contacts", "rx_lists")},
            "m17_channels": sum(1 for c in cfg["channels"] if c["mode"] == "m17"),
            "callsign": cfg["callsign"], "radio_name": cfg["radio_name"], "dmr_id": cfg["dmr_id"],
            "zone_channels_max": cfg["zone_channels_max"], "shown_by_radio": cfg["shown_by_radio"],
            "settings_area": cfg["settings_area"], "redacted": snapshot.redacted,
            "notes": notes, "issues": [issue_dict(i) for i in issues]}


def _device_view(doc: Document) -> dict:
    d = doc.to_dict()
    d["codeplug"].pop("scan_lists", None)          # the radio has none: they stay on the computer
    d["ext"] = {"channels": {n: kept for n, v in d["ext"]["channels"].items()
                             if (kept := {k: x for k, x in v.items() if k not in HOST_KEYS})}}
    return d


@dataclass(frozen=True)
class WholeImage:
    """The radio's own blocks, with nothing taken out."""
    blocks: dict
    complete = True


@dataclass(frozen=True)
class RedactedImage:
    """The blocks as kept: secrets were taken out, so this is NOT the radio's configuration. It has no `blocks` and is
    no mapping, on purpose: writing it back would erase keys and passwords. A writer would have to merge them from the
    radio at write time; there is no writer (Session 8, S8-14)."""
    kept_blocks: dict
    removed: dict
    complete = False


def serialize(snapshot: Snapshot, doc: Document) -> WholeImage | RedactedImage:
    """The native blocks for `doc`. Nothing is written, so only an unchanged configuration has an answer: the
    snapshot's own bytes, named `RedactedImage` when secrets were taken out. Otherwise `NotSerializable` names what
    differs."""
    base = _device_view(convert(snapshot)[0])
    now = _device_view(doc)
    if now == base:
        removed = {k: v for k, v in snapshot.redacted.items() if v or (k == "secrets" and v is None)}
        return RedactedImage(dict(snapshot.blocks), removed) if removed else WholeImage(dict(snapshot.blocks))
    changes = [k for k in base["codeplug"] if base["codeplug"][k] != now["codeplug"].get(k)]
    if base["ext"] != now["ext"]:
        changes.append("channel_settings")
    raise NotSerializable(changes)

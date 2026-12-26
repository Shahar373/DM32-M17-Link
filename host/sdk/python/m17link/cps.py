# SPDX-License-Identifier: MIT
"""Codeplug model for the DM-32UV (Studio's CPS): versioned schema, validation, CSV/JSON, qdmr export.

Schema "m17link-cps" version 2. Files are plain JSON:
  {"schema": "m17link-cps", "version": 2, "radio": "DM-32UV", "callsign": "...",
   "channels": [...], "zones": [...], "contacts": [...], "talkgroups": [...], "scan_lists": [...]}
Version 1 files (no scan lists) are read and upgraded; newer versions are refused.

Backups (`make_backup` / `read_backup`) wrap the codeplug with its SHA-256 digest, a
timestamp and a note; reading a backup verifies the digest before returning anything.

Writing to a radio is NOT implemented. `write_to_radio()` exists only to enforce the
gate: it refuses unless the codeplug validates with no errors AND an explicit
approval token for exactly this codeplug's digest is supplied, and even then it
raises NotImplementedError. No code path here talks to hardware.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
from dataclasses import asdict, dataclass, field

SCHEMA, VERSION = "m17link-cps", 2
READABLE_VERSIONS = (1, 2)
BACKUP_SCHEMA = "m17link-cps-backup"
MODES = ("FM", "DMR", "M17", "AM-RX", "WFM-RX")
RX_ONLY_MODES = ("AM-RX", "WFM-RX")
# the firmware's own limits (core/ui/ui_menus.c CT_PRIVATE_MAX and CT_GROUP_MAX; CODEPLUG_DMR_ID_MAX in cps_limits)
DMR_ID_MAX = 16_776_415             # the station and a private contact
DMR_GROUP_MAX = 0xFFFFFE            # a talkgroup
DMR_ALL_CALL = 0xFFFFFF             # only as a contact of the all-call type ("all_call": true)
AIRBAND = (108_000_000, 136_000_000)
BCAST = (65_000_000, 108_000_000)
# DM-32UV transmit ranges (radio limits; the licence may be narrower). VHF 136-174, UHF 400-480 MHz.
TX_RANGES = ((136_000_000, 174_000_000), (400_000_000, 480_000_000))
RX_RANGES = ((65_000_000, 174_000_000), (400_000_000, 480_000_000))
B40 = " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-/."


@dataclass
class Channel:
    name: str
    rx_hz: int
    tx_hz: int | None = None        # None = RX only
    mode: str = "FM"
    power: str = "Low"              # Low / Mid / High
    bandwidth_khz: float = 12.5
    ctcss_tx: float | None = None
    ctcss_rx: float | None = None
    color_code: int | None = None   # DMR
    timeslot: int | None = None     # DMR
    contact: str | None = None      # DMR talkgroup/contact name, or M17 destination
    can: int | None = None          # M17 channel access number


@dataclass
class Codeplug:
    callsign: str = ""
    dmr_id: int | None = None
    channels: list[Channel] = field(default_factory=list)
    zones: list[dict] = field(default_factory=list)       # {"name": str, "channels": [names]}
    contacts: list[dict] = field(default_factory=list)    # {"name", "kind": "M17"|"DMR", "address"}
    talkgroups: list[dict] = field(default_factory=list)  # {"name", "id", "timeslot"}
    radio: str = "DM-32UV"
    scan_lists: list[dict] = field(default_factory=list)  # {"name", "channels": [names], "priority": name|None}

    # ---- serialisation ------------------------------------------------------
    def to_json(self) -> str:
        d = {"schema": SCHEMA, "version": VERSION, "radio": self.radio, "callsign": self.callsign,
             "dmr_id": self.dmr_id, "channels": [asdict(c) for c in self.channels], "zones": self.zones,
             "contacts": self.contacts, "talkgroups": self.talkgroups, "scan_lists": self.scan_lists}
        return json.dumps(d, indent=2, ensure_ascii=False, sort_keys=False)

    @classmethod
    def from_json(cls, text: str) -> "Codeplug":
        d = json.loads(text)
        if d.get("schema") != SCHEMA:
            raise ValueError("not an m17link-cps file")
        if d.get("version") not in READABLE_VERSIONS:
            raise ValueError(f"unsupported schema version {d.get('version')} (this build reads "
                             f"{', '.join(map(str, READABLE_VERSIONS))})")
        return cls(callsign=d.get("callsign", ""), dmr_id=d.get("dmr_id"),
                   channels=[Channel(**c) for c in d.get("channels", [])], zones=d.get("zones", []),
                   contacts=d.get("contacts", []), talkgroups=d.get("talkgroups", []), radio=d.get("radio", "DM-32UV"),
                   scan_lists=d.get("scan_lists", []) if d.get("version", 1) >= 2 else [])

    def digest(self) -> str:
        return hashlib.sha256(self.to_json().encode()).hexdigest()

    # ---- CSV (channels) -------------------------------------------------------
    CSV_FIELDS = [f for f in Channel.__dataclass_fields__]

    def channels_to_csv(self) -> str:
        out = io.StringIO()
        w = csv.DictWriter(out, fieldnames=self.CSV_FIELDS, lineterminator="\n")
        w.writeheader()
        for c in self.channels:
            w.writerow({k: ("" if v is None else csv_safe(v)) for k, v in asdict(c).items()})
        return out.getvalue()

    def channels_from_csv(self, text: str) -> list[str]:
        """Replace channels from CSV. Returns per-row parse errors (rows with errors are skipped)."""
        errs, chans = [], []
        conv = {"rx_hz": int, "tx_hz": int, "bandwidth_khz": float, "ctcss_tx": float, "ctcss_rx": float,
                "color_code": int, "timeslot": int, "can": int}
        for i, row in enumerate(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))), start=2):
            try:
                kw = {}
                for k in self.CSV_FIELDS:
                    v = csv_text((row.get(k) or "").strip())
                    kw[k] = None if v == "" and k not in ("name", "mode", "power") else (conv[k](v) if k in conv else v)
                if not kw["name"] or kw["rx_hz"] is None:
                    raise ValueError("name and rx_hz are required")
                kw["mode"] = kw["mode"] or "FM"
                kw["power"] = kw["power"] or "Low"
                if kw["bandwidth_khz"] is None:
                    kw["bandwidth_khz"] = 12.5
                chans.append(Channel(**kw))
            except (ValueError, TypeError) as e:
                errs.append(f"line {i}: {e}")
        self.channels = chans
        return errs

    # ---- CSV (contacts, talkgroups) ---------------------------------------------------
    LIST_FIELDS = {"contacts": ["name", "kind", "address"], "talkgroups": ["name", "id", "timeslot"]}

    def list_to_csv(self, kind: str) -> str:
        out = io.StringIO()
        w = csv.DictWriter(out, fieldnames=self.LIST_FIELDS[kind], lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        for row in getattr(self, kind):
            w.writerow({k: ("" if row.get(k) is None else csv_safe(row.get(k))) for k in self.LIST_FIELDS[kind]})
        return out.getvalue()

    def list_from_csv(self, kind: str, text: str) -> list[str]:
        """Replace contacts or talkgroups from CSV; returns per-row errors (bad rows skipped)."""
        errs, rows = [], []
        for i, row in enumerate(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))), start=2):
            r = {k: csv_text((row.get(k) or "").strip()) for k in self.LIST_FIELDS[kind]}
            if not r["name"]:
                errs.append(f"line {i}: name is required")
                continue
            if kind == "talkgroups":
                try:
                    r["id"] = int(r["id"])
                    r["timeslot"] = int(r["timeslot"]) if r["timeslot"] else None
                except ValueError as e:
                    errs.append(f"line {i}: {e}")
                    continue
            rows.append(r)
        setattr(self, kind, rows)
        return errs

    # ---- qdmr (experimental, not verified against qdmr) --------------------------
    def to_qdmr_yaml(self) -> str:
        """Subset of qdmr's YAML codeplug (analog and digital channels, zones). EXPERIMENTAL: not
        round-tripped through qdmr in this project; M17 and RX-only modes are exported as analog RX-only."""
        L = ["version: 0.12.0", "settings:", f"  introLine1: \"{self.callsign}\"", "radioIDs:",
             f"  - dmr: {{id: id1, name: \"{self.callsign}\", number: {self.dmr_id or 0}}}", "channels:"]
        for i, c in enumerate(self.channels, 1):
            rx = c.rx_hz / 1e6
            tx = (c.tx_hz if c.tx_hz is not None else c.rx_hz) / 1e6
            ro = "true" if c.tx_hz is None or c.mode in RX_ONLY_MODES or c.mode == "M17" else "false"
            if c.mode == "DMR":
                L.append(f"  - digital: {{id: ch{i}, name: \"{c.name}\", rxFrequency: {rx:.5f}, txFrequency: {tx:.5f}, "
                         f"rxOnly: {ro}, colorCode: {c.color_code or 1}, timeSlot: TS{c.timeslot or 1}}}")
            else:
                L.append(f"  - analog: {{id: ch{i}, name: \"{c.name}\", rxFrequency: {rx:.5f}, txFrequency: {tx:.5f}, "
                         f"rxOnly: {ro}, bandwidth: {'Wide' if c.bandwidth_khz > 12.5 else 'Narrow'}}}")
        L.append("zones:")
        names = {c.name: f"ch{i}" for i, c in enumerate(self.channels, 1)}
        for j, z in enumerate(self.zones, 1):
            ids = ", ".join(names[n] for n in z.get("channels", []) if n in names)
            L.append(f"  - {{id: zone{j}, name: \"{z['name']}\", A: [{ids}]}}")
        return "\n".join(L) + "\n"


# ---- validation -----------------------------------------------------------------
@dataclass
class Issue:
    level: str      # "error" blocks writing; "warning" does not
    where: str
    message: str
    code: str = ""  # FP3.1: stable identifier; a UI picks its own language from it (m17link.domain.he)
    params: dict = field(default_factory=dict)


_FORMULA = ("=", "+", "-", "@", "\t", "\r")


def csv_safe(value):
    """A text cell that a spreadsheet would run as a formula gets a leading apostrophe (`@ALL` is left readable)."""
    if isinstance(value, str) and value != "@ALL" and value.lstrip("'")[:1] in _FORMULA:
        return "'" + value
    return value


def csv_text(value: str) -> str:
    """The inverse of `csv_safe`."""
    rest = value[1:]
    return rest if value[:1] == "'" and rest != "@ALL" and rest.lstrip("'")[:1] in _FORMULA else value


def _dmr_target(value, highest: int) -> bool:
    """A talkgroup or private ID as stored: whole, and never rounded or cut to fit."""
    if isinstance(value, bool):                             # true is an int to Python, not an ID
        return False
    if isinstance(value, float):
        value = int(value) if value.is_integer() else None
    elif isinstance(value, str):
        value = int(value) if value.isascii() and value.isdigit() else None
    return isinstance(value, int) and 1 <= value <= highest


def _issue(level: str, where: str, code: str, message: str, kind: str = "", name: str | None = None, **params) -> Issue:
    if kind:
        params.update(object=kind, name=name or "")
    return Issue(level, where, message, code, params)


def _in(hz, ranges):
    return any(a <= hz <= b for a, b in ranges)


def valid_callsign(cs: str) -> bool:
    return 0 < len(cs) <= 9 and all(ch in B40 for ch in cs.upper()) and not cs.startswith("#") and cs.upper() != "@ALL"


def validate(cp: Codeplug) -> list[Issue]:
    out: list[Issue] = []
    if cp.callsign and not valid_callsign(cp.callsign):
        out.append(_issue("error", "callsign", "callsign_invalid", "callsign must be 1-9 characters of A-Z 0-9 - / .", "callsign", cp.callsign))
    names = set()
    m17_names = {x.get("name") for x in cp.contacts if x.get("kind") == "M17"}
    if cp.dmr_id is not None and not _dmr_target(cp.dmr_id, DMR_ID_MAX):
        out.append(_issue("error", "station", "dmr_id_range", f"the station's DMR ID must be 1-{DMR_ID_MAX}"))
    for i, c in enumerate(cp.channels):
        w = f"channel {i + 1} '{c.name}'"
        if not c.name or len(c.name) > 16:
            out.append(_issue("error", w, "name_length", "name must be 1-16 characters", "channel", c.name))
        if c.name in names:
            out.append(_issue("error", w, "name_duplicate", "duplicate channel name", "channel", c.name))
        names.add(c.name)
        if c.mode not in MODES:
            out.append(_issue("error", w, "mode_invalid", f"mode must be one of {', '.join(MODES)}", "channel", c.name))
            continue
        if not _in(c.rx_hz, RX_RANGES):
            out.append(_issue("error", w, "rx_out_of_range", "receive frequency outside the DM-32UV's ranges", "channel", c.name))
        in_air = AIRBAND[0] <= c.rx_hz < AIRBAND[1] or (c.tx_hz is not None and AIRBAND[0] <= c.tx_hz < AIRBAND[1])
        in_bc = BCAST[0] <= c.rx_hz < BCAST[1] or (c.tx_hz is not None and BCAST[0] <= c.tx_hz < BCAST[1])
        if c.mode in RX_ONLY_MODES or in_air or in_bc:
            if c.tx_hz is not None:
                out.append(_issue("error", w, "rx_only_has_tx", "airband and broadcast channels are receive-only: TX frequency must be empty", "channel", c.name))
            if in_air and c.mode != "AM-RX":
                out.append(_issue("error", w, "airband_mode", "108-136 MHz channels must use mode AM-RX", "channel", c.name))
            if in_bc and c.mode != "WFM-RX":
                out.append(_issue("error", w, "broadcast_mode", "65-108 MHz channels must use mode WFM-RX", "channel", c.name))
            continue
        if c.tx_hz is not None and not _in(c.tx_hz, TX_RANGES):
            out.append(_issue("error", w, "tx_out_of_range", "transmit frequency outside the DM-32UV's transmit ranges", "channel", c.name))
        if c.mode == "DMR":
            if c.color_code is None or not 0 <= c.color_code <= 15:
                out.append(_issue("error", w, "dmr_color_code", "DMR color code must be 0-15", "channel", c.name))
            if c.timeslot not in (1, 2):
                out.append(_issue("error", w, "dmr_timeslot", "DMR timeslot must be 1 or 2", "channel", c.name))
            if not cp.dmr_id:
                out.append(_issue("warning", w, "dmr_id_missing", "no DMR ID set: the radio will refuse DMR TX", "channel", c.name))
        if c.mode == "M17":
            if c.can is None or not 0 <= c.can <= 15:
                out.append(_issue("error", w, "m17_can", "M17 CAN must be 0-15", "channel", c.name))
            if not cp.callsign:
                out.append(_issue("error", w, "m17_callsign_missing", "M17 needs the station callsign (firmware refuses TX without one)", "channel", c.name))
            if c.contact and c.contact.upper() != "@ALL" and not valid_callsign(c.contact) and c.contact not in m17_names:
                out.append(_issue("error", w, "m17_destination_invalid", "M17 destination is not a valid callsign", "channel", c.name))
        if c.mode == "FM":
            for t in (c.ctcss_tx, c.ctcss_rx):
                # a radio may hold 30-300 Hz: refused only outside that, said when outside the usual tones
                if t is not None and not 30.0 <= t <= 300.0:
                    out.append(_issue("error", w, "ctcss_range", "CTCSS tone must be 30.0-300.0 Hz", "channel", c.name))
                elif t is not None and not 67.0 <= t <= 254.1:
                    out.append(_issue("warning", w, "ctcss_unusual", "CTCSS tone outside the usual 67.0-254.1 Hz", "channel", c.name))
        if c.power not in ("Low", "Mid", "High"):
            out.append(_issue("error", w, "power_invalid", "power must be Low, Mid or High", "channel", c.name))
    for z in cp.zones:
        for n in z.get("channels", []):
            if n not in names:
                out.append(_issue("error", f"zone '{z.get('name')}'", "unknown_channel", f"unknown channel '{n}'", "zone", z.get("name"), channel=n))
    tg_names = set()
    for t in cp.talkgroups:
        w = f"talkgroup '{t.get('name')}'"
        if not _dmr_target(t.get("id"), DMR_GROUP_MAX):
            out.append(_issue("error", w, "talkgroup_id", f"talkgroup id must be 1-{DMR_GROUP_MAX}", "talkgroup", t.get("name")))
        if t.get("timeslot") not in (None, 1, 2):
            out.append(_issue("error", w, "talkgroup_timeslot", "talkgroup timeslot must be 1 or 2", "talkgroup", t.get("name")))
        if t.get("name") in tg_names:
            out.append(_issue("error", w, "name_duplicate", "duplicate talkgroup name", "talkgroup", t.get("name")))
        tg_names.add(t.get("name"))
    ct_names = set()
    for c in cp.contacts:
        w = f"contact '{c.get('name')}'"
        kind, addr = c.get("kind"), str(c.get("address", ""))
        if not c.get("name"):
            out.append(_issue("error", w, "name_missing", "contact needs a name", "contact", c.get("name")))
        if c.get("name") in ct_names:
            out.append(_issue("error", w, "name_duplicate", "duplicate contact name", "contact", c.get("name")))
        ct_names.add(c.get("name"))
        if kind == "M17":
            if not (addr.upper() == "@ALL" or valid_callsign(addr) or (addr.startswith("#") and valid_callsign(addr[1:]))):
                out.append(_issue("error", w, "contact_m17_address", "M17 destination must be a callsign, @ALL or #NAME", "contact", c.get("name")))
        elif kind == "DMR":
            all_call = c.get("all_call") is True
            if not (addr == str(DMR_ALL_CALL) if all_call else _dmr_target(addr, DMR_ID_MAX)):
                out.append(_issue("error", w, "contact_dmr_address", f"a private DMR contact's DMR ID must be 1-{DMR_ID_MAX}; {DMR_ALL_CALL} is the all call only", "contact", c.get("name")))
        else:
            out.append(_issue("error", w, "contact_kind", "contact kind must be M17 or DMR", "contact", c.get("name")))
    for c in cp.channels:
        if c.mode == "DMR" and c.contact and c.contact not in tg_names and c.contact not in ct_names:
            out.append(_issue("warning", f"channel '{c.name}'", "dmr_contact_unknown", f"DMR contact '{c.contact}' is not a talkgroup or contact", "channel", c.name, contact=c.contact))
    sl_names = set()
    for sl in cp.scan_lists:
        w = f"scan list '{sl.get('name')}'"
        chans = sl.get("channels", [])
        if not sl.get("name") or len(sl.get("name", "")) > 16:
            out.append(_issue("error", w, "name_length", "name must be 1-16 characters", "scan_list", sl.get("name")))
        if sl.get("name") in sl_names:
            out.append(_issue("error", w, "name_duplicate", "duplicate scan list name", "scan_list", sl.get("name")))
        sl_names.add(sl.get("name"))
        if not chans:
            out.append(_issue("warning", w, "scan_list_empty", "scan list is empty", "scan_list", sl.get("name")))
        if len(chans) > 64:
            out.append(_issue("error", w, "scan_list_too_long", "at most 64 channels per scan list", "scan_list", sl.get("name")))
        if len(set(chans)) != len(chans):
            out.append(_issue("error", w, "scan_list_duplicate_member", "channel listed twice", "scan_list", sl.get("name")))
        for n in chans:
            if n not in names:
                out.append(_issue("error", w, "unknown_channel", f"unknown channel '{n}'", "scan_list", sl.get("name"), channel=n))
        pr = sl.get("priority")
        if pr is not None and pr not in chans:
            out.append(_issue("error", w, "scan_list_priority", "priority channel must be a member of the list", "scan_list", sl.get("name")))
    return out


# ---- verified backups ----------------------------------------------------------------
class BackupCorrupt(ValueError):
    pass


def make_backup(cp: Codeplug, note: str = "", when: str | None = None) -> str:
    import datetime
    when = when or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    body = json.loads(cp.to_json())
    return json.dumps({"schema": BACKUP_SCHEMA, "version": 1, "created": when, "note": note,
                       "sha256": cp.digest(), "codeplug": body}, indent=2, ensure_ascii=False)


def read_backup(text: str) -> tuple[Codeplug, dict]:
    """Parse and verify a backup. Raises BackupCorrupt if the digest does not match the content."""
    try:
        d = json.loads(text)
    except json.JSONDecodeError as e:
        raise BackupCorrupt(f"not JSON: {e}") from e
    if d.get("schema") != BACKUP_SCHEMA or d.get("version") != 1:
        raise BackupCorrupt("not an m17link-cps backup (version 1)")
    cp = Codeplug.from_json(json.dumps(d.get("codeplug")))
    if cp.digest() != d.get("sha256"):
        raise BackupCorrupt("digest mismatch: the backup was modified or damaged")
    return cp, {"created": d.get("created"), "note": d.get("note"), "sha256": d.get("sha256")}


class WriteRefused(PermissionError):
    pass


def approval_token(cp: Codeplug, operator: str) -> str:
    """What the operator's explicit approval produces: bound to this exact codeplug content."""
    return hashlib.sha256(f"approve-write:{operator}:{cp.digest()}".encode()).hexdigest()


def write_to_radio(cp: Codeplug, port: str, operator: str, token: str | None) -> None:
    errors = [i for i in validate(cp) if i.level == "error"]
    if errors:
        raise WriteRefused(f"codeplug has {len(errors)} validation errors")
    if not token or token != approval_token(cp, operator):
        raise WriteRefused("explicit operator approval for this exact codeplug is required")
    raise NotImplementedError("writing to the DM-32UV is not implemented in this release "
                              "(no hardware programming path has been verified); export a file instead")


def demo_codeplug() -> Codeplug:
    """SYNTHETIC example codeplug."""
    return Codeplug(
        callsign="N0CALL", dmr_id=1234567,
        channels=[
            Channel("Local FM", 145_500_000, 145_500_000, "FM", ctcss_tx=88.5),
            Channel("VHF RPT", 145_625_000, 145_025_000, "FM", ctcss_tx=88.5),
            Channel("DMR Local", 438_612_500, 431_012_500, "DMR", color_code=1, timeslot=2, contact="Local"),
            Channel("M17 Lab", 433_475_000, 433_475_000, "M17", can=0, contact="@ALL"),
            Channel("Tower 118.1", 118_100_000, None, "AM-RX", bandwidth_khz=25),
            Channel("FM 100.0", 100_000_000, None, "WFM-RX", bandwidth_khz=200),
        ],
        zones=[{"name": "Lab", "channels": ["Local FM", "M17 Lab", "DMR Local"]},
               {"name": "Listen", "channels": ["Tower 118.1", "FM 100.0"]}],
        contacts=[{"name": "W1AW", "kind": "M17", "address": "W1AW"}, {"name": "@ALL", "kind": "M17", "address": "@ALL"}],
        talkgroups=[{"name": "Local", "id": 2420, "timeslot": 2}, {"name": "Worldwide", "id": 91, "timeslot": 1}],
        scan_lists=[{"name": "Lab scan", "channels": ["Local FM", "VHF RPT", "M17 Lab"], "priority": "M17 Lab"},
                    {"name": "Listen scan", "channels": ["Tower 118.1", "FM 100.0"], "priority": None}])

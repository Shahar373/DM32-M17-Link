# SPDX-License-Identifier: MIT
"""Codeplug model for the DM-32UV (Studio's CPS): versioned schema, validation, CSV/JSON, qdmr export.

Schema "m17link-cps" version 1. Files are plain JSON:
  {"schema": "m17link-cps", "version": 1, "radio": "DM-32UV", "callsign": "...",
   "channels": [...], "zones": [...], "contacts": [...], "talkgroups": [...]}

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

SCHEMA, VERSION = "m17link-cps", 1
MODES = ("FM", "DMR", "M17", "AM-RX", "WFM-RX")
RX_ONLY_MODES = ("AM-RX", "WFM-RX")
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

    # ---- serialisation ------------------------------------------------------
    def to_json(self) -> str:
        d = {"schema": SCHEMA, "version": VERSION, "radio": self.radio, "callsign": self.callsign,
             "dmr_id": self.dmr_id, "channels": [asdict(c) for c in self.channels], "zones": self.zones,
             "contacts": self.contacts, "talkgroups": self.talkgroups}
        return json.dumps(d, indent=2, ensure_ascii=False, sort_keys=False)

    @classmethod
    def from_json(cls, text: str) -> "Codeplug":
        d = json.loads(text)
        if d.get("schema") != SCHEMA:
            raise ValueError("not an m17link-cps file")
        if d.get("version") != VERSION:
            raise ValueError(f"unsupported schema version {d.get('version')} (this build reads {VERSION})")
        return cls(callsign=d.get("callsign", ""), dmr_id=d.get("dmr_id"),
                   channels=[Channel(**c) for c in d.get("channels", [])], zones=d.get("zones", []),
                   contacts=d.get("contacts", []), talkgroups=d.get("talkgroups", []), radio=d.get("radio", "DM-32UV"))

    def digest(self) -> str:
        return hashlib.sha256(self.to_json().encode()).hexdigest()

    # ---- CSV (channels) -------------------------------------------------------
    CSV_FIELDS = [f for f in Channel.__dataclass_fields__]

    def channels_to_csv(self) -> str:
        out = io.StringIO()
        w = csv.DictWriter(out, fieldnames=self.CSV_FIELDS, lineterminator="\n")
        w.writeheader()
        for c in self.channels:
            w.writerow({k: ("" if v is None else v) for k, v in asdict(c).items()})
        return out.getvalue()

    def channels_from_csv(self, text: str) -> list[str]:
        """Replace channels from CSV. Returns per-row parse errors (rows with errors are skipped)."""
        errs, chans = [], []
        conv = {"rx_hz": int, "tx_hz": int, "bandwidth_khz": float, "ctcss_tx": float, "ctcss_rx": float,
                "color_code": int, "timeslot": int, "can": int}
        for i, row in enumerate(csv.DictReader(io.StringIO(text)), start=2):
            try:
                kw = {}
                for k in self.CSV_FIELDS:
                    v = (row.get(k) or "").strip()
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


def _in(hz, ranges):
    return any(a <= hz <= b for a, b in ranges)


def valid_callsign(cs: str) -> bool:
    return 0 < len(cs) <= 9 and all(ch in B40 for ch in cs.upper()) and not cs.startswith("#") and cs.upper() != "@ALL"


def validate(cp: Codeplug) -> list[Issue]:
    out: list[Issue] = []
    if cp.callsign and not valid_callsign(cp.callsign):
        out.append(Issue("error", "callsign", "callsign must be 1-9 characters of A-Z 0-9 - / ."))
    names = set()
    for i, c in enumerate(cp.channels):
        w = f"channel {i + 1} '{c.name}'"
        if not c.name or len(c.name) > 16:
            out.append(Issue("error", w, "name must be 1-16 characters"))
        if c.name in names:
            out.append(Issue("error", w, "duplicate channel name"))
        names.add(c.name)
        if c.mode not in MODES:
            out.append(Issue("error", w, f"mode must be one of {', '.join(MODES)}"))
            continue
        if not _in(c.rx_hz, RX_RANGES):
            out.append(Issue("error", w, "receive frequency outside the DM-32UV's ranges"))
        in_air = AIRBAND[0] <= c.rx_hz < AIRBAND[1] or (c.tx_hz is not None and AIRBAND[0] <= c.tx_hz < AIRBAND[1])
        in_bc = BCAST[0] <= c.rx_hz < BCAST[1] or (c.tx_hz is not None and BCAST[0] <= c.tx_hz < BCAST[1])
        if c.mode in RX_ONLY_MODES or in_air or in_bc:
            if c.tx_hz is not None:
                out.append(Issue("error", w, "airband and broadcast channels are receive-only: TX frequency must be empty"))
            if in_air and c.mode != "AM-RX":
                out.append(Issue("error", w, "108-136 MHz channels must use mode AM-RX"))
            if in_bc and c.mode != "WFM-RX":
                out.append(Issue("error", w, "65-108 MHz channels must use mode WFM-RX"))
            continue
        if c.tx_hz is not None and not _in(c.tx_hz, TX_RANGES):
            out.append(Issue("error", w, "transmit frequency outside the DM-32UV's transmit ranges"))
        if c.mode == "DMR":
            if c.color_code is None or not 0 <= c.color_code <= 15:
                out.append(Issue("error", w, "DMR color code must be 0-15"))
            if c.timeslot not in (1, 2):
                out.append(Issue("error", w, "DMR timeslot must be 1 or 2"))
            if not cp.dmr_id:
                out.append(Issue("warning", w, "no DMR ID set: the radio will refuse DMR TX"))
        if c.mode == "M17":
            if c.can is None or not 0 <= c.can <= 15:
                out.append(Issue("error", w, "M17 CAN must be 0-15"))
            if not cp.callsign:
                out.append(Issue("error", w, "M17 needs the station callsign (firmware refuses TX without one)"))
            if c.contact and c.contact.upper() != "@ALL" and not valid_callsign(c.contact):
                out.append(Issue("error", w, "M17 destination is not a valid callsign"))
        if c.mode == "FM":
            for t in (c.ctcss_tx, c.ctcss_rx):
                if t is not None and not 67.0 <= t <= 254.1:
                    out.append(Issue("error", w, "CTCSS tone must be 67.0-254.1 Hz"))
        if c.power not in ("Low", "Mid", "High"):
            out.append(Issue("error", w, "power must be Low, Mid or High"))
    for z in cp.zones:
        for n in z.get("channels", []):
            if n not in names:
                out.append(Issue("error", f"zone '{z.get('name')}'", f"unknown channel '{n}'"))
    for t in cp.talkgroups:
        if not 1 <= int(t.get("id", 0)) <= 16_777_215:
            out.append(Issue("error", f"talkgroup '{t.get('name')}'", "talkgroup id must be 1-16777215"))
    return out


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
        talkgroups=[{"name": "Local", "id": 2420, "timeslot": 2}, {"name": "Worldwide", "id": 91, "timeslot": 1}])

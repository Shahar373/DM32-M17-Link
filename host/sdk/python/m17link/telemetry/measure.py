# SPDX-License-Identifier: MIT
"""FP3.1 measurement model (S6): one record per observed event of a radio link, with honest metrics.

Metrics follow the ``fp31.linkq`` contract (docs/fp31/SHARED_CONTRACTS.md C11): ``kind`` is ``measured``,
``estimated``, ``derived`` or ``unavailable`` (with ``why``), and a value is ``None`` exactly when the kind is
``unavailable``. A missing measurement is never written as 0. ``direction`` is ``inbound`` (what the observer heard) or
``outbound`` (what the peer reported about the observer); an outbound metric must come from a peer report and is never
copied from an inbound one.

A record says who transmitted to whom (``link``: ``a_to_b`` | ``b_to_a`` | ``unknown``), who observed it (``observer``:
``A`` | ``B`` | ``SDR``), when (UTC, and a monotonic time that is comparable only inside one ``mono_boot``), where (the
position of the observer AS IT WAS KNOWN, with its age) and with what (``provenance``). Standard library only.
"""
from __future__ import annotations

import json
import math
import uuid
from dataclasses import asdict, dataclass, field, replace
from typing import Iterable, Optional

SCHEMA = "m17link.lab.record"
VERSION = 1
LINKQ_SCHEMA = "fp31.linkq"

MEASURED, ESTIMATED, DERIVED, UNAVAILABLE = "measured", "estimated", "derived", "unavailable"
KINDS = (MEASURED, ESTIMATED, DERIVED, UNAVAILABLE)
INBOUND, OUTBOUND = "inbound", "outbound"

A_TO_B, B_TO_A, UNKNOWN_LINK = "a_to_b", "b_to_a", "unknown"
LINKS = (A_TO_B, B_TO_A, UNKNOWN_LINK)
OBSERVERS = ("A", "B", "SDR")
# "attempt": the sender (or the operator) says something was transmitted; it proves nothing about reception
TYPES = ("sample", "voice", "message", "position", "mode", "sync_loss", "crc_fail", "recovery", "marker", "attempt")
TRAFFIC = ("voice", "message", "position")
# voice codecs the radios can be set to today; names as the gateway uses them
CODECS = ("imbe_4400", "codec2_3200", "codec2_1600")
CATEGORIES = ("HARDWARE", "OWNER-REPORTED", "SIMULATION", "SYNTHETIC", "HOST")

# fp31.linkmode (C10)
MODES = ("m17_3200", "m17_1600", "hd_live", "hd_data", "fm", "dmr", "text_only", "location_only", "unknown")
REQUESTED_MODES = MODES + ("auto",)

# C12 delivery states of the vehicle gateway; only ACKNOWLEDGED is delivery
DELIVERY_STATES = ("CREATED", "QUEUED", "TRANSMITTING", "TRANSMITTED", "ACKNOWLEDGED", "FAILED", "EXPIRED",
                   "CANCELLED", "DELIVERY_UNKNOWN", "RECEIVED")

GPS_VALID, GPS_STALE, GPS_INVALID, GPS_MISSING, GPS_UNKNOWN_AGE = "valid", "stale", "invalid", "missing", "unknown_age"
STALE_AFTER_S = 60.0

# name -> (unit, kinds that may carry a value, minimum, maximum)
METRICS: dict[str, tuple[str, tuple, Optional[float], Optional[float]]] = {
    "rssi": ("dBm", (MEASURED, ESTIMATED), -160.0, 20.0),
    "snr": ("dB", (MEASURED, ESTIMATED), -40.0, 80.0),
    "rel_power": ("dBFS", (MEASURED,), -200.0, 10.0),
    "freq_offset": ("Hz", (ESTIMATED,), -100_000.0, 100_000.0),
    "fer": ("ratio", (MEASURED, ESTIMATED, DERIVED), 0.0, 1.0),
    "ber": ("ratio", (MEASURED,), 0.0, 1.0),          # only with a known test pattern (source "bert")
    "fec_corrected": ("bits", (MEASURED, DERIVED), 0.0, None),     # not BER
    "crc_fail": ("count", (MEASURED, DERIVED), 0.0, None),
    "sync_loss": ("count", (MEASURED, DERIVED), 0.0, None),
    "frames_expected": ("frames", (MEASURED, DERIVED), 0.0, None),
    "frames_received": ("frames", (MEASURED,), 0.0, None),
    "frame_loss": ("ratio", (MEASURED, DERIVED), 0.0, 1.0),
    "max_consecutive_loss": ("frames", (MEASURED, DERIVED), 0.0, None),
    "packets_expected": ("packets", (MEASURED, DERIVED), 0.0, None),
    "packets_received": ("packets", (MEASURED,), 0.0, None),
    "ack_latency": ("s", (MEASURED,), 0.0, None),
    "recovery_time": ("s", (MEASURED, DERIVED), 0.0, None),
    "words_correct": ("words", (MEASURED,), 0.0, None),      # only from a human listener (source "listener")
    "words_total": ("words", (MEASURED,), 0.0, None),
}
# why a metric is usually not there, for a UI that shows an empty cell
DEFAULT_WHY = {
    "ber": "no known test pattern in this traffic",
    "snr": "not measured by this receiver",
    "rssi": "no level reported with this reception",
    "freq_offset": "needs an external SDR receiver",
}


UTC_MIN, UTC_MAX = 1.0, 4_102_444_800.0                # up to 2100-01-01. A computer without a clock reads 1970: kept
TEXT_MAX, NOTE_MAX = 200, 2000
SEQ_MAX = 2 ** 32 - 1
NUMBER_MAX = 1e15


class MeasurementError(ValueError):
    """A record or metric that breaks the model. Count it and drop it: never repair by guessing.
    ``field`` names what broke it, when one field did; ``code`` says how (for a message in the user's language)."""

    def __init__(self, message: str, field: Optional[str] = None, code: str = "invalid"):
        super().__init__(message)
        self.field, self.code = field, code


_HE = {"not_finite": "הערך אינו מספר סופי", "type": "סוג הערך אינו מתאים", "range": "הערך מחוץ לטווח המותר",
       "time": "זמן לא תקין", "version": "גרסת רשומה שאינה נתמכת", "schema": "זו אינה רשומת מדידה",
       "missing": "שדה חובה חסר", "invalid": "ערך לא תקין"}


def hebrew_error(where: str, e: Exception) -> str:
    """One sentence for the operator: which record, which field, what is wrong."""
    field_ = getattr(e, "field", None)
    at = f"{where}, שדה {field_}" if field_ else where
    return f"{at}: {_HE.get(getattr(e, 'code', 'invalid'), _HE['invalid'])}"


def _num(v, what: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise MeasurementError(f"{what}: not a number", what, "type")
    if isinstance(v, float) and not math.isfinite(v):
        raise MeasurementError(f"{what}: not a finite number", what, "not_finite")
    if not -NUMBER_MAX <= v <= NUMBER_MAX:
        raise MeasurementError(f"{what}: too large", what, "range")
    return v


def _time(v, what: str) -> float:
    if not UTC_MIN <= _num(v, what) <= UTC_MAX:
        raise MeasurementError(f"{what}: not a unix time before the year 2100", what, "time")
    return v


def _text(v, what: str, limit: int = TEXT_MAX) -> None:
    if v is not None and not isinstance(v, str):
        raise MeasurementError(f"{what}: text expected", what, "type")
    if v is not None and len(v) > limit:
        raise MeasurementError(f"{what}: longer than {limit} characters", what, "range")


def _whole(v, what: str, limit: int) -> None:
    if v is not None and (isinstance(v, bool) or not isinstance(v, int)):
        raise MeasurementError(f"{what}: a whole number expected", what, "type")
    if v is not None and not 0 <= v <= limit:
        raise MeasurementError(f"{what}: out of range", what, "range")


@dataclass(frozen=True)
class Metric:
    name: str
    value: Optional[float]
    kind: str
    source: str
    direction: str = INBOUND
    measured_at: Optional[float] = None
    why: Optional[str] = None
    basis: Optional[str] = None            # rssi: "calibrated" | "estimated"; loss: "sequence" ...
    unit: str = ""

    def __post_init__(self):
        for n in ("name", "kind", "direction", "source", "why", "basis", "unit"):
            _text(getattr(self, n), f"metrics.{n}")
        if self.measured_at is not None:
            _time(self.measured_at, "metrics.measured_at")
        spec = METRICS.get(self.name)
        if spec is None:
            raise MeasurementError(f"unknown metric {self.name!r}")
        unit, kinds, lo, hi = spec
        if not self.unit:
            object.__setattr__(self, "unit", unit)
        elif self.unit != unit:
            raise MeasurementError(f"{self.name}: unit {self.unit!r}, expected {unit!r}")
        if self.kind not in KINDS:
            raise MeasurementError(f"{self.name}: kind {self.kind!r}")
        if self.direction not in (INBOUND, OUTBOUND):
            raise MeasurementError(f"{self.name}: direction {self.direction!r}")
        if not self.source:
            raise MeasurementError(f"{self.name}: source is required")
        if (self.value is None) != (self.kind == UNAVAILABLE):
            raise MeasurementError(f"{self.name}: a value is None exactly when the kind is unavailable")
        if self.value is None:
            if not self.why:
                raise MeasurementError(f"{self.name}: unavailable needs a reason")
            return
        if self.kind not in kinds:
            raise MeasurementError(f"{self.name}: kind {self.kind} is not possible for this metric")
        v = _num(self.value, self.name)
        if (lo is not None and v < lo) or (hi is not None and v > hi):
            raise MeasurementError(f"{self.name}: {v} out of range")
        if self.name == "ber" and self.source != "bert":
            raise MeasurementError("ber: only a known test pattern (source 'bert') measures BER")
        if self.name in ("words_correct", "words_total") and self.source != "listener":
            raise MeasurementError(f"{self.name}: only a human listener (source 'listener') measures words understood")
        if self.name == "rssi" and self.kind == MEASURED and self.basis != "calibrated":
            raise MeasurementError("rssi: 'measured' needs a calibrated basis; otherwise it is 'estimated'")
        if self.direction == OUTBOUND and self.source != "peer_report":
            raise MeasurementError(f"{self.name}: an outbound value comes only from a peer report")

    def to_dict(self) -> dict:
        d = {k: v for k, v in asdict(self).items() if v is not None or k in ("value", "measured_at")}
        return d


def metric(name: str, value, *, source: str, kind: str = MEASURED, **kw) -> Metric:
    return Metric(name, value, kind, source, **kw)


def unavailable(name: str, *, source: str, why: Optional[str] = None, **kw) -> Metric:
    return Metric(name, None, UNAVAILABLE, source, why=why or DEFAULT_WHY.get(name, "not measured"), **kw)


@dataclass(frozen=True)
class Position:
    """The observer's position as known at the event. ``lat``/``lon`` are None unless the fix may be drawn."""
    validity: str
    lat: Optional[float] = None
    lon: Optional[float] = None
    fix_time: Optional[float] = None
    age_s: Optional[float] = None
    accuracy_m: Optional[float] = None
    source: Optional[str] = None

    def __post_init__(self):
        _text(self.validity, "position.validity")
        _text(self.source, "position.source")
        if self.fix_time is not None:
            _time(self.fix_time, "position.fix_time")
        if self.validity not in (GPS_VALID, GPS_STALE, GPS_INVALID, GPS_MISSING, GPS_UNKNOWN_AGE):
            raise MeasurementError(f"position validity {self.validity!r}")
        drawable = self.validity in (GPS_VALID, GPS_STALE, GPS_UNKNOWN_AGE)
        if drawable != (self.lat is not None and self.lon is not None):
            raise MeasurementError("position: coordinates exactly when valid, stale or of unknown age")
        if drawable:
            _check_coords(self.lat, self.lon)
        for v, n in ((self.age_s, "age_s"), (self.accuracy_m, "accuracy_m")):
            if v is not None and _num(v, n) < 0:
                raise MeasurementError(f"position {n} negative")


NOT_STORED = "not_stored"


def without_coordinates(r: "Record") -> "Record":
    """The record as it may be written when storing positions is off (docs/fp31/LOCATION_POLICY.md): that a position
    came, and how good it was, stay; where it was does not. The form is one that older programs read as well."""
    p = r.position
    if p is None or p.lat is None:
        return r
    return replace(r, position=Position(GPS_MISSING, source=f"{NOT_STORED}/{p.validity}"))


def not_stored(p: Optional[Position]) -> Optional[str]:
    """How good the fix was whose coordinates were not kept; None when this is not such a position."""
    s = (p.source or "") if p is not None and p.validity == GPS_MISSING else ""
    return s.split("/", 1)[1] if s.startswith(NOT_STORED + "/") else None


def _check_coords(lat, lon) -> None:
    lat, lon = _num(lat, "lat"), _num(lon, "lon")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (abs(lat) < 1e-7 and abs(lon) < 1e-7):
        raise MeasurementError("position: coordinates out of range (0,0 is not a fix)")


def position(lat=None, lon=None, *, at: float, fix_time: Optional[float] = None, accuracy_m=None, source=None,
             fix_valid: Optional[bool] = None, stale_after_s: float = STALE_AFTER_S) -> Position:
    """Classify a raw fix. Missing, refused (``fix_valid`` False, out of range, 0,0, future) and stale fixes are told
    apart; an invalid fix keeps no coordinates."""
    if fix_time is not None:                          # text, NaN or nonsense is not a fix time
        try:
            _time(fix_time, "fix_time")
        except MeasurementError:
            fix_time, fix_valid = None, False
    if accuracy_m is not None:
        try:
            if _num(accuracy_m, "accuracy_m") < 0:
                accuracy_m = None
        except MeasurementError:
            accuracy_m = None
    if lat is None or lon is None:
        return Position(GPS_INVALID if fix_valid is False else GPS_MISSING, source=source)
    try:
        _check_coords(lat, lon)
    except MeasurementError:
        return Position(GPS_INVALID, source=source)
    if fix_valid is False or (fix_time is not None and fix_time > at + 30):
        return Position(GPS_INVALID, source=source)
    if fix_time is None:
        return Position(GPS_UNKNOWN_AGE, lat, lon, None, None, accuracy_m, source)
    age = max(0.0, at - fix_time)
    return Position(GPS_STALE if age >= stale_after_s else GPS_VALID, lat, lon, fix_time, round(age, 3),
                    accuracy_m, source)


@dataclass(frozen=True)
class Delivery:
    message_key: str                     # identity of the unique message (not of one transmission)
    state: str                           # C12
    latency_s: Optional[float] = None    # first transmission -> ACKNOWLEDGED, when both are known
    bytes_ok: Optional[bool] = None      # received UTF-8 equals what was sent (when known)

    def __post_init__(self):
        _text(self.message_key, "delivery.message_key")
        _text(self.state, "delivery.state")
        if self.bytes_ok is not None and not isinstance(self.bytes_ok, bool):
            raise MeasurementError("delivery.bytes_ok: true or false", "delivery.bytes_ok", "type")
        if not self.message_key or self.state not in DELIVERY_STATES:
            raise MeasurementError(f"delivery: key and a C12 state are required, got {self.state!r}")
        if self.latency_s is not None and _num(self.latency_s, "latency_s") < 0:
            raise MeasurementError("delivery latency negative")


@dataclass(frozen=True)
class Record:
    event_id: str
    experiment_id: str
    type: str
    utc: float
    observer: str
    link: str = UNKNOWN_LINK
    mono_ns: Optional[int] = None
    mono_boot: Optional[str] = None
    device_id: Optional[str] = None
    callsign: Optional[str] = None
    position: Optional[Position] = None
    metrics: tuple = ()
    codec: Optional[str] = None
    mode_requested: Optional[str] = None
    mode_effective: Optional[str] = None
    delivery: Optional[Delivery] = None
    source: str = ""                       # which program/provider wrote it
    category: str = "HOST"
    note: Optional[str] = None
    # identity of one transmission, for reconciling several logs (all optional)
    tx_id: Optional[str] = None            # message id or any id both ends know
    tx_seq: Optional[int] = None           # sender's transmission counter; restarts and wraps
    tx_boot: Optional[str] = None          # sender's power-on session, when known
    traffic: Optional[str] = None          # of an attempt: voice | message | position
    heard: Optional[bool] = None           # operator's statement about one attempt: False = listened and heard nothing

    def __post_init__(self):
        for n in ("event_id", "experiment_id", "type", "observer", "link", "mono_boot", "device_id", "callsign",
                  "codec", "mode_requested", "mode_effective", "source", "category", "tx_id", "tx_boot", "traffic"):
            _text(getattr(self, n), n)
        _text(self.note, "note", NOTE_MAX)
        _whole(self.mono_ns, "mono_ns", 2 ** 63)
        _whole(self.tx_seq, "tx_seq", SEQ_MAX)
        if self.heard is not None and not isinstance(self.heard, bool):
            raise MeasurementError("heard: true or false", "heard", "type")
        if not self.event_id or not self.experiment_id:
            raise MeasurementError("event_id and experiment_id are required")
        if self.type not in TYPES:
            raise MeasurementError(f"record type {self.type!r}")
        if self.observer not in OBSERVERS or self.link not in LINKS:
            raise MeasurementError(f"observer {self.observer!r} / link {self.link!r}")
        if self.category not in CATEGORIES:
            raise MeasurementError(f"category {self.category!r}")
        if not self.source:
            raise MeasurementError("source is required")
        _time(self.utc, "utc")
        if self.mono_ns is not None and not self.mono_boot:
            raise MeasurementError("mono_ns needs mono_boot: monotonic times compare only within one boot")
        if self.mode_requested is not None and self.mode_requested not in REQUESTED_MODES:
            raise MeasurementError(f"requested mode {self.mode_requested!r}")
        if self.mode_effective is not None and self.mode_effective not in MODES:
            raise MeasurementError(f"effective mode {self.mode_effective!r}")
        if self.traffic is not None and self.traffic not in TRAFFIC:
            raise MeasurementError(f"traffic {self.traffic!r}")
        if self.type == "attempt" and (self.traffic is None or self.link == UNKNOWN_LINK):
            raise MeasurementError("an attempt needs its traffic and direction")
        if self.type == "message" and self.delivery is None:
            raise MeasurementError("a message record needs its delivery status")
        object.__setattr__(self, "metrics", tuple(self.metrics))
        seen = set()
        for m in self.metrics:
            k = (m.name, m.direction)
            if k in seen:
                raise MeasurementError(f"metric {m.name} given twice for {m.direction}")
            seen.add(k)

    def get(self, name: str, direction: str = INBOUND) -> Optional[Metric]:
        return next((m for m in self.metrics if m.name == name and m.direction == direction), None)

    def value(self, name: str, direction: str = INBOUND) -> Optional[float]:
        m = self.get(name, direction)
        return None if m is None else m.value

    def to_dict(self) -> dict:
        d = {k: getattr(self, k) for k in self.__dataclass_fields__ if k not in ("position", "metrics", "delivery")}
        d = {k: v for k, v in d.items() if v is not None}
        d["schema"], d["version"] = SCHEMA, VERSION
        d["metrics"] = [m.to_dict() for m in self.metrics]
        if self.position is not None:
            d["position"] = {k: v for k, v in asdict(self.position).items() if v is not None}
        if self.delivery is not None:
            d["delivery"] = {k: v for k, v in asdict(self.delivery).items() if v is not None}
        return d

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _known(cls, d: dict) -> dict:
    return {k: v for k, v in d.items() if k in cls.__dataclass_fields__}


def from_dict(d: dict) -> Record:
    """Read a record. A higher major version is refused; unknown keys are ignored (contract rule 5). Anything wrong
    raises ``MeasurementError`` and nothing else, whatever was given."""
    if not isinstance(d, dict) or d.get("schema") != SCHEMA:
        raise MeasurementError("not an m17link.lab.record", "schema", "schema")
    ver = d.get("version")
    if isinstance(ver, bool) or not isinstance(ver, int) or not 1 <= ver <= VERSION:
        raise MeasurementError(f"record version {str(ver)[:20]!r} is not supported by this reader ({VERSION})",
                               "version", "version")
    try:
        v = _known(Record, d)
        metrics = d.get("metrics", [])
        if not isinstance(metrics, (list, tuple)) or len(metrics) > 2 * len(METRICS):
            raise MeasurementError("metrics: a short list expected", "metrics", "type")
        for name, kind in (("position", "position"), ("delivery", "delivery")):
            if d.get(name) is not None and not isinstance(d[name], dict):
                raise MeasurementError(f"{name}: an object expected", kind, "type")
        v["metrics"] = tuple(Metric(**_known(Metric, m)) for m in metrics)
        v["position"] = Position(**_known(Position, d["position"])) if d.get("position") else None
        v["delivery"] = Delivery(**_known(Delivery, d["delivery"])) if d.get("delivery") else None
        return Record(**v)
    except MeasurementError:
        raise
    except (TypeError, KeyError, AttributeError, ValueError, OverflowError, RecursionError) as e:
        raise MeasurementError(f"malformed record: {type(e).__name__}") from None


def new_event_id() -> str:
    return str(uuid.uuid4())


@dataclass
class Timeline:
    """Records in time order with de-duplication. The same ``event_id`` twice is a duplicate (identical content) or a
    conflict (different content; the first stays). A record older than the newest of the same observer is counted as
    out of order and still kept, at its own time."""
    records: dict = field(default_factory=dict)
    counters: dict = field(default_factory=lambda: {"added": 0, "duplicate": 0, "conflict": 0, "out_of_order": 0})
    _newest: dict = field(default_factory=dict)

    def add(self, r: Record) -> str:
        old = self.records.get(r.event_id)
        if old is not None:
            what = "duplicate" if old == r else "conflict"
            self.counters[what] += 1
            return what
        if r.utc < self._newest.get(r.observer, 0.0):
            self.counters["out_of_order"] += 1
        else:
            self._newest[r.observer] = r.utc
        self.records[r.event_id] = r
        self.counters["added"] += 1
        return "added"

    def extend(self, rs: Iterable[Record]) -> None:
        for r in rs:
            self.add(r)

    def sorted(self) -> list[Record]:
        return sorted(self.records.values(), key=sort_key)


def sort_key(r: Record):
    return (r.utc, r.observer, r.mono_ns or 0, r.event_id)


def elapsed_s(a: Record, b: Record) -> tuple[float, str]:
    """b - a. The monotonic clock when both come from the same boot, else UTC (which can step): the basis is told."""
    if a.mono_ns is not None and b.mono_ns is not None and a.mono_boot == b.mono_boot:
        return (b.mono_ns - a.mono_ns) / 1e9, "monotonic"
    return b.utc - a.utc, "utc"


def to_linkq(peer: str, records: Iterable[Record], *, max_age_s: float = 60.0) -> dict:
    """The newest value of each (metric, direction) as an ``fp31.linkq`` v1 document."""
    latest: dict = {}
    for r in sorted(records, key=sort_key):
        for m in r.metrics:
            latest[(m.name, m.direction)] = (m, r.utc)
    out = []
    for (name, direction), (m, utc) in sorted(latest.items()):
        e = {"name": name, "value": m.value, "unit": m.unit, "kind": m.kind, "direction": direction,
             "source": m.source, "measured_at": None if m.value is None else (m.measured_at or utc)}
        if m.why:
            e["why"] = m.why
        out.append(e)
    return {"schema": LINKQ_SCHEMA, "version": 1, "peer": peer, "max_age_s": max_age_s, "metrics": out}


__all__ = ["SCHEMA", "VERSION", "Metric", "Position", "Delivery", "Record", "Timeline", "MeasurementError", "METRICS",
           "metric", "unavailable", "position", "from_dict", "to_linkq", "new_event_id", "elapsed_s", "sort_key",
           "replace", "KINDS", "MEASURED", "ESTIMATED", "DERIVED", "UNAVAILABLE", "INBOUND", "OUTBOUND", "A_TO_B",
           "B_TO_A", "UNKNOWN_LINK", "LINKS", "OBSERVERS", "TYPES", "MODES", "DELIVERY_STATES", "CATEGORIES"]

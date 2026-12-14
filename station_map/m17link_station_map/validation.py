# SPDX-License-Identifier: MIT
"""Validation of ``m17link.location.v1`` events.

Policy, in short:

* Structural problems reject the event: not an object, wrong schema version, no station identity, no source,
  a field of the wrong type, coordinates out of range or not finite, an unknown consent state.
* A secondary value that is out of its plausible range (altitude, speed, heading, accuracy, battery, link metrics)
  is dropped to ``None`` with a warning. It is never clamped to a made-up value.
* A position is used only if ``fix_valid`` is ``true`` and both coordinates are present. ``fix_valid: false`` with
  coordinates keeps the report as "no valid fix" and discards the coordinates.
* ``(0, 0)`` is not a sentinel. It is treated as a real coordinate, but flagged ``null_island``; by default
  (``reject_null_island``) it is not shown, because it is the classic output of a broken GPS driver.
* Timestamps need an explicit UTC offset. A fix time too far in the future of the receive time is untrusted
  (``fix_time_untrusted``): the position is kept, its age is taken from the receive time and the station is marked
  "fix time unknown".
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from typing import Any

from . import timeutil
from .identity import IdentityError, normalize_callsign, station_id_for
from .model import CONSENT_STATES, SCHEMA_VERSION, LinkQuality, LocationEvent

MAX_EVENT_BYTES = 8192
MAX_TEXT = 256

KNOWN_FIELDS = {
    "schema_version", "event_id", "station_id", "callsign", "display_name", "latitude", "longitude", "altitude_m",
    "speed_kmh", "heading_deg", "accuracy_m", "fix_time_utc", "received_time_utc", "fix_valid", "source",
    "receiver_id", "channel", "frequency_hz", "protocol", "battery_percent", "link_quality", "position_age_s",
    "simulation", "consent_state", "boot_id", "sequence", "message",
}


@dataclass
class ValidationPolicy:
    reject_null_island: bool = True
    max_future_skew_s: float = 120.0     # fix time may lead receive time by this much (clock differences)
    max_received_future_s: float = 120.0  # receive time may lead the local clock by this much


@dataclass
class ValidationResult:
    event: LocationEvent | None
    errors: list[tuple[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.event is not None and not self.errors


class _Reject(Exception):
    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code


def _opt_str(raw: dict, key: str, maxlen: int = 64) -> str | None:
    v = raw.get(key)
    if v is None:
        return None
    if not isinstance(v, str):
        raise _Reject(f"{key}_type", f"{key} must be a string or null")
    v = v.strip()
    if len(v) > maxlen:
        raise _Reject(f"{key}_length", f"{key} is longer than {maxlen} characters")
    if any(ord(c) < 32 for c in v):
        raise _Reject(f"{key}_control", f"{key} contains control characters")
    return v or None


def _opt_num(raw: dict, key: str) -> float | None:
    v = raw.get(key)
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise _Reject(f"{key}_type", f"{key} must be a number or null")
    v = float(v)
    if not math.isfinite(v):
        raise _Reject(f"{key}_not_finite", f"{key} must be finite")
    return v


def _ranged(value: float | None, lo: float, hi: float, name: str, warnings: list[str]) -> float | None:
    if value is None:
        return None
    if lo <= value <= hi:
        return value
    warnings.append(f"{name}_out_of_range")
    return None


def parse_json_event(line: str | bytes) -> dict:
    """Decode one JSON event with size and depth limits. Raises ValueError with a short message."""
    if isinstance(line, bytes):
        if len(line) > MAX_EVENT_BYTES:
            raise ValueError("event_too_large")
        line = line.decode("utf-8", errors="strict")
    if len(line.encode("utf-8")) > MAX_EVENT_BYTES:
        raise ValueError("event_too_large")
    obj = json.loads(line, parse_constant=_no_constants)
    if not isinstance(obj, dict):
        raise ValueError("event_not_object")
    if _depth(obj) > 4:
        raise ValueError("event_too_deep")
    return obj


def _no_constants(name: str):
    raise ValueError(f"JSON constant {name} is not allowed")


def _depth(o: Any, d: int = 1) -> int:
    if isinstance(o, dict):
        return max([d] + [_depth(v, d + 1) for v in o.values()])
    if isinstance(o, list):
        return max([d] + [_depth(v, d + 1) for v in o])
    return d


def validate_event(raw: Any, *, now: float | None = None, policy: ValidationPolicy | None = None) -> ValidationResult:
    policy = policy or ValidationPolicy()
    now = timeutil.now() if now is None else now
    warnings: list[str] = []
    try:
        ev = _validate(raw, now, policy, warnings)
    except _Reject as r:
        return ValidationResult(None, [(r.code, str(r))], warnings)
    except IdentityError as e:
        return ValidationResult(None, [(e.code, str(e))], warnings)
    ev.warnings = warnings
    return ValidationResult(ev, [], warnings)


def _validate(raw: Any, now: float, policy: ValidationPolicy, warnings: list[str]) -> LocationEvent:
    if not isinstance(raw, dict):
        raise _Reject("not_object", "an event must be a JSON object")
    if raw.get("schema_version") != SCHEMA_VERSION:
        raise _Reject("schema_version", f"schema_version must be {SCHEMA_VERSION!r}")
    unknown = [k for k in raw if k not in KNOWN_FIELDS and not k.startswith("x-")]
    if unknown:
        warnings.append("unknown_fields")

    source = _opt_str(raw, "source", 64)
    if not source:
        raise _Reject("source_missing", "source is required")

    callsign_raw = _opt_str(raw, "callsign", 16)
    callsign = normalize_callsign(callsign_raw) if callsign_raw else None
    sid = station_id_for(callsign, _opt_str(raw, "station_id", 64))

    sim = raw.get("simulation", False)
    if not isinstance(sim, bool):
        raise _Reject("simulation_type", "simulation must be a boolean")

    consent = raw.get("consent_state", "unknown")
    if consent not in CONSENT_STATES:
        raise _Reject("consent_state", f"consent_state must be one of {CONSENT_STATES}")

    # --- times -----------------------------------------------------------------------------------------------
    received = None
    from_ingest = False
    if raw.get("received_time_utc") is not None:
        try:
            received = timeutil.parse_utc(raw["received_time_utc"])
        except timeutil.TimestampError as e:
            raise _Reject("received_" + e.code, str(e)) from None
        if received > now + policy.max_received_future_s:
            raise _Reject("received_in_future", "received_time_utc is in the future of this computer's clock")
    if received is None:
        received = now
        from_ingest = True

    fix_time = None
    if raw.get("fix_time_utc") is not None:
        try:
            fix_time = timeutil.parse_utc(raw["fix_time_utc"])
        except timeutil.TimestampError as e:
            if e.code == "timestamp_type":
                raise _Reject("fix_time_type", str(e)) from None
            warnings.append("fix_time_" + e.code)
            fix_time = None
        if fix_time is not None and fix_time > received + policy.max_future_skew_s:
            warnings.append("fix_time_untrusted")
            fix_time = None

    # --- position --------------------------------------------------------------------------------------------
    lat = _opt_num(raw, "latitude")
    lon = _opt_num(raw, "longitude")
    fix_valid = raw.get("fix_valid")
    if fix_valid is not None and not isinstance(fix_valid, bool):
        raise _Reject("fix_valid_type", "fix_valid must be a boolean or null")
    if (lat is None) != (lon is None):
        raise _Reject("coordinate_incomplete", "latitude and longitude must both be present or both be null")
    if lat is not None:
        if not -90.0 <= lat <= 90.0:
            raise _Reject("latitude_out_of_range", "latitude must be within -90..90")
        if not -180.0 <= lon <= 180.0:
            raise _Reject("longitude_out_of_range", "longitude must be within -180..180")
        if lon == 180.0:
            lon = -180.0  # one representation of the antimeridian
        if fix_valid is not True:
            warnings.append("coordinates_without_valid_fix")
            lat = lon = None
        elif lat == 0.0 and lon == 0.0:
            warnings.append("null_island")
            if policy.reject_null_island:
                lat = lon = None
                fix_valid = False
    elif fix_valid is True:
        warnings.append("valid_fix_without_coordinates")
        fix_valid = None

    alt = _ranged(_opt_num(raw, "altitude_m"), -500.0, 20000.0, "altitude_m", warnings)
    speed = _ranged(_opt_num(raw, "speed_kmh"), 0.0, 2000.0, "speed_kmh", warnings)
    heading = _opt_num(raw, "heading_deg")
    if heading is not None:
        if 0.0 <= heading <= 360.0:
            heading = heading % 360.0
        else:
            warnings.append("heading_deg_out_of_range")
            heading = None
    acc = _ranged(_opt_num(raw, "accuracy_m"), 0.0, 100000.0, "accuracy_m", warnings)
    batt = _ranged(_opt_num(raw, "battery_percent"), 0.0, 100.0, "battery_percent", warnings)
    age = _ranged(_opt_num(raw, "position_age_s"), 0.0, 86400.0 * 30, "position_age_s", warnings)
    if fix_time is None and age is not None and lat is not None and "fix_time_untrusted" not in warnings:
        # The producer reported how old its fix was at reception: that is a measured value, not a guess.
        fix_time = received - age
        warnings.append("fix_time_from_position_age")

    lq = None
    lq_raw = raw.get("link_quality")
    if lq_raw is not None:
        if not isinstance(lq_raw, dict):
            raise _Reject("link_quality_type", "link_quality must be an object or null")
        lq = LinkQuality(
            rssi_dbm=_ranged(_opt_num(lq_raw, "rssi_dbm"), -200.0, 30.0, "rssi_dbm", warnings),
            snr_db=_ranged(_opt_num(lq_raw, "snr_db"), -50.0, 100.0, "snr_db", warnings),
            ber=_ranged(_opt_num(lq_raw, "ber"), 0.0, 1.0, "ber", warnings),
            quality_percent=_ranged(_opt_num(lq_raw, "quality_percent"), 0.0, 100.0, "quality_percent", warnings),
        )
        if lq.is_empty():
            lq = None

    freq = raw.get("frequency_hz")
    if freq is not None:
        if isinstance(freq, bool) or not isinstance(freq, int):
            raise _Reject("frequency_hz_type", "frequency_hz must be an integer or null")
        if not 1_000 <= freq <= 300_000_000_000:
            warnings.append("frequency_hz_out_of_range")
            freq = None

    seq = raw.get("sequence")
    if seq is not None:
        if isinstance(seq, bool) or not isinstance(seq, int) or not 0 <= seq < 2**32:
            raise _Reject("sequence_type", "sequence must be an integer 0..2^32-1 or null")

    msg_text = None
    msg = raw.get("message")
    if msg is not None:
        if not isinstance(msg, dict):
            raise _Reject("message_type", "message must be an object or null")
        msg_text = _opt_str(msg, "text", MAX_TEXT)

    return LocationEvent(
        station_id=sid,
        source=source,
        received_time=received,
        received_time_from_ingest=from_ingest,
        simulation=sim,
        consent_state=consent,
        event_id=_opt_str(raw, "event_id", 128),
        callsign=callsign,
        display_name=_opt_str(raw, "display_name", 64),
        latitude=lat,
        longitude=lon,
        altitude_m=alt,
        speed_kmh=speed,
        heading_deg=heading,
        accuracy_m=acc,
        fix_time=fix_time,
        fix_valid=fix_valid,
        receiver_id=_opt_str(raw, "receiver_id", 64),
        channel=_opt_str(raw, "channel", 32),
        frequency_hz=freq,
        protocol=_opt_str(raw, "protocol", 32),
        battery_percent=batt,
        link_quality=lq,
        position_age_s=age,
        boot_id=_opt_str(raw, "boot_id", 64),
        sequence=seq,
        message_text=msg_text,
    )

# SPDX-License-Identifier: MIT
"""Data model: the normalised location event and the per-station state.

``None`` always means *unavailable*. No field is ever filled with a guess: a missing altitude is ``None``, not 0,
and a missing position is ``None``, never ``(0, 0)``.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

SCHEMA_VERSION = "m17link.location.v1"

CONSENT_STATES = ("shared", "withdrawn", "unknown")

# Display states, in the order the legend shows them.
STATUS_CURRENT = "current"
STATUS_RECENT = "recent"
STATUS_STALE = "stale"
STATUS_OLD = "old"
STATUS_NO_FIX = "no_fix"
STATUS_NEVER = "never"
STATUS_SHARING_DISABLED = "sharing_disabled"
STATUSES = (STATUS_CURRENT, STATUS_RECENT, STATUS_STALE, STATUS_OLD, STATUS_NO_FIX, STATUS_NEVER,
            STATUS_SHARING_DISABLED)


@dataclass(slots=True)
class LinkQuality:
    rssi_dbm: float | None = None
    snr_db: float | None = None
    ber: float | None = None
    quality_percent: float | None = None

    def is_empty(self) -> bool:
        return all(v is None for v in (self.rssi_dbm, self.snr_db, self.ber, self.quality_percent))


@dataclass(slots=True)
class LocationEvent:
    """One validated report. Produced only by :func:`validation.validate_event`."""

    station_id: str
    source: str
    received_time: float          # UTC POSIX seconds; ingest time if the producer gave none
    simulation: bool
    consent_state: str
    event_id: str | None = None
    callsign: str | None = None
    display_name: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    altitude_m: float | None = None
    speed_kmh: float | None = None
    heading_deg: float | None = None
    accuracy_m: float | None = None
    fix_time: float | None = None  # UTC POSIX seconds, None if unknown or untrusted
    fix_valid: bool | None = None
    receiver_id: str | None = None
    channel: str | None = None
    frequency_hz: int | None = None
    protocol: str | None = None
    battery_percent: float | None = None
    link_quality: LinkQuality | None = None
    position_age_s: float | None = None
    boot_id: str | None = None
    sequence: int | None = None
    message_text: str | None = None
    warnings: list[str] = field(default_factory=list)
    received_time_from_ingest: bool = False

    @property
    def has_position(self) -> bool:
        """True only for a usable fix: valid flag set and both coordinates present."""
        return self.fix_valid is True and self.latitude is not None and self.longitude is not None

    @property
    def position_time(self) -> float:
        """The time the position refers to: the fix time if trusted, otherwise the receive time."""
        return self.fix_time if self.fix_time is not None else self.received_time

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        if self.link_quality is None or self.link_quality.is_empty():
            d["link_quality"] = None
        return d


@dataclass(slots=True)
class Position:
    latitude: float
    longitude: float
    fix_time: float | None
    received_time: float
    altitude_m: float | None = None
    speed_kmh: float | None = None
    heading_deg: float | None = None
    accuracy_m: float | None = None
    receiver_id: str | None = None
    channel: str | None = None
    source: str | None = None

    @property
    def time(self) -> float:
        return self.fix_time if self.fix_time is not None else self.received_time


@dataclass(slots=True)
class Station:
    station_id: str
    callsign: str | None = None
    display_name: str | None = None
    first_heard: float | None = None
    last_heard: float | None = None              # any report, with or without a position
    last_position_received: float | None = None  # when the current position arrived
    position: Position | None = None             # last valid position (never a guess)
    stored_position: Position | None = None      # the one on disk, when ``position`` may only be in memory
    gps_valid_now: bool | None = None            # the newest report said fix valid / invalid / unknown
    gps_state_time: float | None = None
    last_source: str | None = None
    last_receiver: str | None = None
    last_channel: str | None = None
    last_frequency_hz: int | None = None
    last_protocol: str | None = None
    battery_percent: float | None = None
    link_quality: LinkQuality | None = None
    simulation: bool = False
    consent_state: str = "unknown"
    favorite: bool = False
    boot_id: str | None = None
    last_sequence: int | None = None
    receivers: dict[str, float] = field(default_factory=dict)  # receiver id -> last time it heard this station
    channels: dict[str, float] = field(default_factory=dict)   # channel -> last time heard on it
    messages: list[dict[str, Any]] = field(default_factory=list)
    counters: dict[str, int] = field(default_factory=lambda: {"reports": 0, "duplicates": 0, "late": 0})
    callsign_history: list[str] = field(default_factory=list)
    fix_time_unknown: bool = False

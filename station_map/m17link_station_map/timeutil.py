# SPDX-License-Identifier: MIT
"""UTC time handling. Everything inside the station map is UTC.

Timestamps on the wire are RFC 3339 strings with an explicit offset (``Z`` or ``+02:00``). A timestamp without an
offset is ambiguous (the sender's time zone may have changed, for example at a daylight-saving switch) and is refused
rather than guessed.
"""
from __future__ import annotations

import datetime as _dt
import time as _time

UTC = _dt.timezone.utc

# Plausibility window: no M17 radio predates 2015; nothing legitimately comes from beyond 2100.
MIN_EPOCH = _dt.datetime(2015, 1, 1, tzinfo=UTC).timestamp()
MAX_EPOCH = _dt.datetime(2100, 1, 1, tzinfo=UTC).timestamp()


class TimestampError(ValueError):
    """A timestamp that cannot be used: unparsable, without a time zone, or implausible."""

    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code


def now() -> float:
    """Current UTC time as POSIX seconds."""
    return _time.time()


def parse_utc(value: object) -> float:
    """Parse an RFC 3339 timestamp with an explicit offset into POSIX seconds (UTC).

    Raises :class:`TimestampError` with code ``timestamp_type``, ``timestamp_format``, ``timestamp_no_timezone`` or
    ``timestamp_out_of_range``.
    """
    if not isinstance(value, str):
        raise TimestampError("timestamp_type", "timestamp must be a string")
    s = value.strip()
    if not 10 <= len(s) <= 40:
        raise TimestampError("timestamp_format", "timestamp has an implausible length")
    if s[-1] in "zZ":
        s = s[:-1] + "+00:00"
    try:
        d = _dt.datetime.fromisoformat(s)
    except ValueError as e:
        raise TimestampError("timestamp_format", f"not an RFC 3339 timestamp: {e}") from None
    if d.tzinfo is None or d.utcoffset() is None:
        raise TimestampError("timestamp_no_timezone", "timestamp has no UTC offset; refusing to guess the time zone")
    t = d.timestamp()
    if not MIN_EPOCH <= t <= MAX_EPOCH:
        raise TimestampError("timestamp_out_of_range", "timestamp is outside 2015..2100")
    return t


def iso(t: float | None) -> str | None:
    """POSIX seconds -> RFC 3339 UTC string with millisecond precision and a ``Z`` suffix."""
    if t is None:
        return None
    d = _dt.datetime.fromtimestamp(t, tz=UTC)
    return d.strftime("%Y-%m-%dT%H:%M:%S.") + f"{d.microsecond // 1000:03d}Z"


def iso_seconds(t: float | None) -> str | None:
    """POSIX seconds -> RFC 3339 UTC string with whole seconds (GPX, KML)."""
    if t is None:
        return None
    return _dt.datetime.fromtimestamp(t, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

# SPDX-License-Identifier: MIT
"""Station identity.

A station is keyed by a *station id* that does not depend on the channel, frequency, receiver or transport that
heard it. One station id is one marker on the map.

* If the event carries ``station_id`` it is used as given (normalised: trimmed, upper case).
* Otherwise the id is derived from the callsign: ``M17:<CALLSIGN>``.
* An alias table (operator-maintained) maps an old id onto a current one, for a station whose identity changed.

The channel, frequency and receiver are attributes of a *reception*, never part of the key.
"""
from __future__ import annotations

import re

# M17 base-40 callsigns use A-Z 0-9 space - / . ; we also accept the conventional "/P" style suffixes.
_CALLSIGN_RE = re.compile(r"^[A-Z0-9][A-Z0-9/.\-]{0,15}$")
_STATION_ID_RE = re.compile(r"^[A-Z0-9][A-Z0-9:/.\-_]{0,63}$")


class IdentityError(ValueError):
    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code


def normalize_callsign(value: object) -> str:
    if not isinstance(value, str):
        raise IdentityError("callsign_type", "callsign must be a string")
    s = value.strip().upper()
    if not _CALLSIGN_RE.match(s):
        raise IdentityError("callsign_format", "callsign must be 1-16 characters of A-Z 0-9 / . -")
    return s


def normalize_station_id(value: object) -> str:
    if not isinstance(value, str):
        raise IdentityError("station_id_type", "station_id must be a string")
    s = value.strip().upper()
    if not _STATION_ID_RE.match(s):
        raise IdentityError("station_id_format", "station_id must be 1-64 characters of A-Z 0-9 : / . - _")
    return s


def station_id_for(callsign: str | None, station_id: str | None) -> str:
    """Return the stable station id for an event. ``station_id`` wins; otherwise it is derived from the callsign."""
    if station_id:
        return normalize_station_id(station_id)
    if callsign:
        return "M17:" + normalize_callsign(callsign)
    raise IdentityError("identity_missing", "an event needs station_id or callsign")


class AliasTable:
    """Maps retired station ids onto the id that replaced them. Chains are followed; cycles are refused."""

    def __init__(self, aliases: dict[str, str] | None = None):
        self._map: dict[str, str] = dict(aliases or {})

    def resolve(self, station_id: str) -> str:
        seen = set()
        cur = station_id
        while cur in self._map:
            if cur in seen:  # defensive: never loop
                break
            seen.add(cur)
            cur = self._map[cur]
        return cur

    def add(self, old: str, new: str) -> None:
        old = normalize_station_id(old)
        new = normalize_station_id(new)
        if old == new:
            raise IdentityError("alias_self", "a station cannot be an alias of itself")
        if self.resolve(new) == old:
            raise IdentityError("alias_cycle", "this alias would create a cycle")
        self._map[old] = new

    def remove(self, old: str) -> None:
        self._map.pop(old, None)

    def items(self) -> dict[str, str]:
        return dict(self._map)

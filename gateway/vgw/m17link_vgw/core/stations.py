# SPDX-License-Identifier: MIT
"""Stations: one record per stable identity (the normalised callsign), whatever frequency or channel it was heard on.

The identity is the callsign the radio puts in the LSF source field. Nothing is merged by guesswork (no two callsigns
become one station because they were heard at the same place); an operator can give a station a display name.
"""
from __future__ import annotations

import time

from ..events import EventBus
from ..storage import Database

EDITABLE = {"display_name", "allow_tx", "allow_telegram", "allow_location", "notes"}


def station_id(callsign: str) -> str:
    return callsign.strip().upper()


class StationService:
    def __init__(self, db: Database, bus: EventBus):
        self.db, self.bus = db, bus

    def tx_allowed(self, sid: str) -> bool:
        """The operator's consent to transmit *to* a station. Asked when something is queued and again before it is
        sent: what waited must not go to a station that has been blocked since. ``@ALL`` is not a station."""
        st = None if sid == "@ALL" else self.get(sid)
        return not (st and not st["allow_tx"])

    def touch(self, callsign: str, *, kind: str = "", rssi_dbm=None, snr_db=None, battery_pct=None,
              simulated: bool = False, at: float | None = None, message: bool = False, rssi_basis: str | None = None,
              signal_at: float | None = None) -> dict:
        """``signal_at``: when the level was measured (default: the reception time). ``link_at`` is that time."""
        sid = station_id(callsign)
        now = at or time.time()
        row = self.db.one("SELECT * FROM stations WHERE id=?", (sid,))
        if row is None:
            self.db.insert("stations", {"id": sid, "callsign": sid, "first_seen": now, "last_seen": now,
                                        "last_rx_kind": kind, "simulated": int(simulated)}, or_ignore=True)
        f = {"last_seen": max(now, (row or {}).get("last_seen") or 0), "last_rx_kind": kind or (row or {}).get(
            "last_rx_kind")}
        if rssi_dbm is not None or snr_db is not None:
            f.update(rssi_dbm=rssi_dbm, snr_db=snr_db, link_at=signal_at or now, rssi_basis=rssi_basis)
        if battery_pct is not None:
            f.update(battery_pct=battery_pct, battery_at=now)
        if message:
            f["last_message_at"] = now
        self.db.update("stations", "id", sid, f)
        st = self.get(sid)
        self.bus.publish("station.update", st)
        return st

    def ensure(self, callsign: str, simulated: bool = False) -> dict:
        sid = station_id(callsign)
        if not self.db.one("SELECT id FROM stations WHERE id=?", (sid,)):
            self.db.insert("stations", {"id": sid, "callsign": sid, "simulated": int(simulated)}, or_ignore=True)
        return self.get(sid)

    def get(self, sid: str) -> dict | None:
        r = self.db.one("SELECT * FROM stations WHERE id=?", (station_id(sid),))
        return _row(r) if r else None

    def list(self) -> list[dict]:
        return [_row(r) for r in self.db.all("SELECT * FROM stations ORDER BY last_seen DESC NULLS LAST, id")]

    def update(self, sid: str, fields: dict) -> dict:
        bad = set(fields) - EDITABLE
        if bad:
            raise ValueError(f"not editable: {', '.join(sorted(bad))}")
        f = {k: (int(bool(v)) if k.startswith("allow_") else str(v)[:200]) for k, v in fields.items()}
        if not self.db.one("SELECT id FROM stations WHERE id=?", (station_id(sid),)):
            raise KeyError(sid)
        self.db.update("stations", "id", station_id(sid), f)
        st = self.get(sid)
        self.bus.publish("station.update", st)
        return st

    def active_count(self, within_s: float) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM stations WHERE last_seen >= ?", (time.time() - within_s,)))


def _row(r: dict) -> dict:
    d = dict(r)
    for k in ("allow_tx", "allow_telegram", "allow_location", "simulated"):
        d[k] = bool(d.get(k))
    return d

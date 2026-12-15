# SPDX-License-Identifier: MIT
"""Privacy: own-station sharing state and redacted diagnostics.

**Own-station location sharing** is a decision of the operator, kept in memory only. It is OFF when the program
starts, every time, and turning it on needs an explicit confirmation phrase. In this phase nothing is transmitted
when it is on: the state is exposed (``GET /api/v1/sharing``) for a future, separately approved transport, which
must re-check it before every single transmission. There is no automatic location transmission anywhere in this
application.
"""
from __future__ import annotations

import hashlib
import threading

from . import timeutil

CONFIRM_PHRASE = "share my location"


class SharingState:
    def __init__(self):
        self._lock = threading.Lock()
        self.enabled = False          # never read from disk
        self.changed_at: float | None = None
        self.transmit_implemented = False

    def set(self, enabled: bool, confirm: str | None) -> dict:
        with self._lock:
            if enabled and (confirm or "").strip().lower() != CONFIRM_PHRASE:
                raise PermissionError("enabling location sharing needs the confirmation phrase")
            self.enabled = bool(enabled)
            self.changed_at = timeutil.now()
            return self.to_dict()

    def to_dict(self) -> dict:
        return {"enabled": self.enabled, "changed_at": timeutil.iso(self.changed_at),
                "default_at_start": False, "persisted": False,
                "transmit_implemented": self.transmit_implemented,
                "note": "No position is transmitted by this application. The state is for a future, approved "
                        "transport, which must check it before each transmission."}


def pseudonym(value: str, salt: str) -> str:
    return "station-" + hashlib.sha256((salt + value).encode()).hexdigest()[:8]


def redacted_diagnostics(engine, store, maps, cfg, salt: str) -> dict:
    """A support bundle without coordinates, callsigns, messages, tokens or file paths."""
    summary = engine.summary()
    stations = []
    now = timeutil.now()
    for v in engine.snapshot():
        stations.append({
            "id": pseudonym(v["station_id"], salt), "status": v["status"],
            "position_age_s": None if v["position_age_s"] is None else round(v["position_age_s"]),
            "has_position": v["position"] is not None, "simulation": v["simulation"],
            "receivers": len(v["receivers"]), "channels": len(v["channels"]), "counters": v["counters"],
            "last_heard_age_s": None if v["last_heard_t"] is None else round(now - v["last_heard_t"]),
        })
    st = store.stats()
    return {
        "redacted": True,
        "note": "Coordinates, callsigns, display names, messages, tokens and file paths are left out.",
        "summary": {k: summary[k] for k in ("stations", "by_status", "active", "with_position", "counters",
                                            "reject_reasons")},
        "database": {k: st[k] for k in ("stations", "positions", "dedupe_keys", "journal_mode", "size_bytes")}
        | {"recovered": bool(st["recovered"])},
        "maps": [{k: m[k] for k in ("id", "format", "minzoom", "maxzoom", "tile_count", "available", "reason",
                                    "bundled")} for m in maps.list()],
        "tile_cache": maps.cache.stats(),
        "sources": {pseudonym(k, salt) if k not in ("simulator", "file-replay") else k:
                    {kk: vv for kk, vv in v.items() if kk != "last_event"} for k, v in engine.sources.items()},
        "config": {"thresholds": cfg.to_dict()["thresholds"], "history": cfg.to_dict()["history"],
                   "loopback": cfg.is_loopback(), "allowed_sources": len(cfg.allowed_sources)},
        "stations": stations,
    }

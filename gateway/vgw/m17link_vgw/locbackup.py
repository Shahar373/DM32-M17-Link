# SPDX-License-Identifier: MIT
"""Database backups and coordinates (contract C13). A copy that a person takes away holds none unless export is on and
asked for; a copy the computer makes for itself (``whole``) holds everything, or a rollback would lose the records.
Every copy says which it is, and which location switches were on; neither switches anything on when restored."""
from __future__ import annotations

import json
import os
import sqlite3

from m17link import location_policy
from m17link.location_policy import EXPORT, REFUSED, LocationPolicy, withhold

from .security import redact_location

ABOUT_KEY = "backup.location"


def policy_of(cfg) -> LocationPolicy:
    loc = cfg.location
    said = LocationPolicy(loc.local_display, loc.store_history, loc.sharing_enabled, loc.export_coordinates)
    return location_policy.load(cfg.gateway.data_dir, default=said)


def _text(s: str) -> str:
    try:
        return json.dumps(redact_location(json.loads(s)), ensure_ascii=False)
    except ValueError:
        return redact_location(s)


def _strip(db: sqlite3.Connection) -> int:
    """Take every coordinate out of a copy; returns how many stored points went with them."""
    n = db.execute("SELECT COUNT(*) FROM positions").fetchone()[0]
    db.execute("DELETE FROM positions")                # a point is its coordinates: the columns cannot be empty
    for rid, fields in db.execute("SELECT id, fields FROM rc23_reports WHERE kind IN ('d1','v1','D1','V1')").fetchall():
        db.execute("UPDATE rc23_reports SET fields=?, raw='' WHERE id=?", (json.dumps(withhold(json.loads(fields)), sort_keys=True), rid))
    db.execute("UPDATE live_locations SET last_lat=NULL, last_lon=NULL")
    db.execute("UPDATE tg_outbox SET body='' WHERE kind='location'")
    for rid, message, data in db.execute("SELECT rowid, message, data FROM events").fetchall():
        db.execute("UPDATE events SET message=?, data=? WHERE rowid=?", (redact_location(message), _text(data or "{}"), rid))
    for key, value in db.execute("SELECT key, value FROM meta WHERE key LIKE 'rc23%'").fetchall():
        db.execute("UPDATE meta SET value=? WHERE key=?", (_text(value), key))
    return n


def write(cfg, database, dest: str, *, include_positions: bool = False, whole: bool = False) -> dict:
    """``database`` (an open storage.Database) copied to ``dest``. Raises PermissionError when coordinates were asked
    for and export is off."""
    policy = policy_of(cfg)
    if include_positions and not whole and not policy.allows(EXPORT):
        raise PermissionError(REFUSED[EXPORT])
    about = {"contains_coordinates": whole or include_positions, "points_left_out": 0,
             "switches_on": [k for k in ("store_history", "external_sharing", "export_coordinates") if getattr(policy, k)]}
    if os.path.exists(dest):
        os.remove(dest)
    database.backup(dest)
    os.chmod(dest, 0o600)
    out = sqlite3.connect(dest, isolation_level=None)
    try:
        if not about["contains_coordinates"]:
            out.execute("PRAGMA secure_delete=ON")
            out.execute("BEGIN")
            about["points_left_out"] = _strip(out)
            out.execute("COMMIT")
        out.execute("INSERT OR REPLACE INTO kv(key,value) VALUES(?,?)", (ABOUT_KEY, json.dumps(about)))
        out.execute("VACUUM")                          # what was deleted is gone from the file's pages too
        out.execute("PRAGMA journal_mode=DELETE")
    except BaseException:
        out.close()
        os.remove(dest)                                # never leave a half-stripped copy behind
        raise
    out.close()
    return about

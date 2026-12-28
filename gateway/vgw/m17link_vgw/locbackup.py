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
    _strip_words(db)
    return n


def _leave_out(db: sqlite3.Connection, stations: list[str]) -> int:
    """Take what is stored of stations that said no out of a copy that goes away with positions (rule 8); returns how
    many stored points. Log lines and the alert state do not say whose a coordinate is: theirs lose all of them."""
    marks = ",".join("?" * len(stations))
    n = db.execute(f"DELETE FROM positions WHERE station_id IN ({marks})", stations).rowcount
    for rid, fields in db.execute(f"SELECT id, fields FROM rc23_reports WHERE kind IN ('d1','v1','D1','V1') AND src IN ({marks})",
                                  stations).fetchall():
        db.execute("UPDATE rc23_reports SET fields=?, raw='' WHERE id=?", (json.dumps(withhold(json.loads(fields)), sort_keys=True), rid))
    db.execute(f"UPDATE live_locations SET last_lat=NULL, last_lon=NULL WHERE station_id IN ({marks})", stations)
    db.execute(f"UPDATE tg_outbox SET body='' WHERE kind='location' AND ref IN ({marks})", stations)
    _strip_words(db)
    return n


def _strip_words(db: sqlite3.Connection) -> None:
    """The coordinates in free text: log lines, the alert state, and a Telegram answer that told a distance."""
    db.execute("UPDATE tg_outbox SET body='' WHERE ('tgpos:' || id) IN (SELECT key FROM kv)")
    for rid, message, data in db.execute("SELECT rowid, message, data FROM events").fetchall():
        db.execute("UPDATE events SET message=?, data=? WHERE rowid=?", (redact_location(message), _text(data or "{}"), rid))
    for key, value in db.execute("SELECT key, value FROM meta WHERE key LIKE 'rc23%'").fetchall():
        db.execute("UPDATE meta SET value=? WHERE key=?", (_text(value), key))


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
        no = [] if whole else [r[0] for r in out.execute("SELECT id FROM stations WHERE allow_location=0 ORDER BY id")]
        if not about["contains_coordinates"] or no:
            out.execute("PRAGMA secure_delete=ON")
            out.execute("BEGIN")
            if about["contains_coordinates"]:
                about["points_left_out"], about["stations_left_out"] = _leave_out(out, no), no
            else:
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

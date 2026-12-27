# SPDX-License-Identifier: MIT
"""SQLite storage (WAL).

* ``stations``: the current state of each station (one row per station id, JSON document).
* ``positions``: optional position history (off by default for real data, see ``HistoryConfig``).
* ``seen``: deduplication keys, pruned after the dedupe horizon.
* ``aliases``, ``bookmarks``, ``settings``, ``meta``.

On open the database is checked (``PRAGMA quick_check``). A file that is not a database or fails the check is moved
aside (``*.corrupt-<time>``) and a new one is created; the move is reported, never silent.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Iterable

from .model import LinkQuality, Position, Station

DB_SCHEMA_VERSION = 3  # 2: dedupe keys stored as 16-byte hashes (seen is a cache: dropped on upgrade)
#                       3: stations.archived (K18: inactive stations leave memory; nothing is deleted by the upgrade)

_DDL = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS stations (station_id TEXT PRIMARY KEY, data TEXT NOT NULL, updated REAL NOT NULL,
                                     archived INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS positions (
  id INTEGER PRIMARY KEY,
  station_id TEXT NOT NULL,
  t REAL NOT NULL,
  fix_time REAL,
  received_time REAL NOT NULL,
  lat REAL NOT NULL,
  lon REAL NOT NULL,
  alt REAL, speed REAL, heading REAL, accuracy REAL,
  receiver_id TEXT, channel TEXT, source TEXT,
  simulation INTEGER NOT NULL,
  late INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS positions_station_t ON positions (station_id, t);
CREATE INDEX IF NOT EXISTS positions_t ON positions (t);
CREATE TABLE IF NOT EXISTS seen (key BLOB PRIMARY KEY, station_id TEXT NOT NULL, t REAL NOT NULL,
                                 receivers TEXT NOT NULL) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS seen_t ON seen (t);
CREATE TABLE IF NOT EXISTS aliases (old TEXT PRIMARY KEY, new TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS bookmarks (id INTEGER PRIMARY KEY, name TEXT NOT NULL, lat REAL NOT NULL,
                                      lon REAL NOT NULL, zoom INTEGER NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def station_to_json(s: Station) -> str:
    """The file holds ``stored_position``, not a position that history being off keeps in memory only."""
    d = asdict(s)
    d["position"] = d.pop("stored_position")
    if d["position"] != (asdict(s.position) if s.position else None):
        d["last_position_received"] = d["position"]["received_time"] if d["position"] else None
    return json.dumps(d, separators=(",", ":"))


def station_from_json(text: str) -> Station:
    d = json.loads(text)
    pos = d.pop("position", None)
    lq = d.pop("link_quality", None)
    s = Station(**d)
    s.position = s.stored_position = Position(**pos) if pos else None
    s.link_quality = LinkQuality(**lq) if lq else None
    return s


class Store:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.recovered: dict[str, Any] | None = None
        self.migrated_from: int | None = None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = self._open()

    # ---- open and recovery ----------------------------------------------------------------------------------
    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, check_same_thread=False, timeout=10.0, isolation_level=None)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=10000")
        except sqlite3.DatabaseError:
            # close before the caller moves the corrupt file aside: Windows cannot rename an open file (16.2 K16)
            conn.close()
            raise
        return conn

    def _open(self) -> sqlite3.Connection:
        try:
            conn = self._connect()
            row = conn.execute("PRAGMA quick_check").fetchone()
            if row is None or row[0] != "ok":
                raise sqlite3.DatabaseError(f"quick_check: {row[0] if row else 'no result'}")
            conn.executescript(_DDL)
        except sqlite3.DatabaseError as e:
            try:
                conn.close()  # type: ignore[possibly-undefined]
            except Exception:
                pass
            stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
            moved = []
            for suffix in ("", "-wal", "-shm"):
                p = Path(str(self.path) + suffix)
                if p.exists():
                    dst = Path(f"{self.path}{suffix}.corrupt-{stamp}")
                    os.replace(p, dst)
                    moved.append(dst.name)
            self.recovered = {"reason": str(e), "moved": moved, "time": time.time()}
            conn = self._connect()
            conn.executescript(_DDL)
        cur = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        if cur is None:
            conn.execute("INSERT INTO meta (key, value) VALUES ('schema_version', ?)", (str(DB_SCHEMA_VERSION),))
        elif int(cur[0]) > DB_SCHEMA_VERSION:
            raise RuntimeError(f"database schema {cur[0]} is newer than this program ({DB_SCHEMA_VERSION})")
        else:
            if int(cur[0]) < 2:
                # v1 kept dedupe keys as text: the table is only a one-hour cache, so it is rebuilt empty
                conn.executescript("DROP INDEX IF EXISTS seen_t; DROP TABLE IF EXISTS seen;" + _DDL)
            if int(cur[0]) < 3:
                self.migrated_from = int(cur[0])
            conn.execute("UPDATE meta SET value=? WHERE key='schema_version'", (str(DB_SCHEMA_VERSION),))
        cols = [r[1] for r in conn.execute("PRAGMA table_info(stations)")]
        if "archived" not in cols:           # v2 -> v3: every existing station stays active (nothing archived yet)
            conn.execute("ALTER TABLE stations ADD COLUMN archived INTEGER NOT NULL DEFAULT 0")
        conn.execute("CREATE INDEX IF NOT EXISTS stations_archived ON stations (archived)")
        return conn

    def close(self) -> None:
        with self.lock:
            try:
                self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except sqlite3.Error:
                pass
            self.conn.close()

    # ---- transactions ---------------------------------------------------------------------------------------
    def begin(self) -> None:
        self.conn.execute("BEGIN IMMEDIATE")

    def commit(self) -> None:
        self.conn.execute("COMMIT")

    def rollback(self) -> None:
        try:
            self.conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass

    # ---- stations -------------------------------------------------------------------------------------------
    def load_stations(self) -> dict[str, Station]:
        out = {}
        with self.lock:
            for sid, data in self.conn.execute("SELECT station_id, data FROM stations WHERE archived=0"):
                try:
                    out[sid] = station_from_json(data)
                except (ValueError, TypeError):
                    continue  # an unreadable row is skipped, not fatal
        return out

    def save_stations(self, stations: Iterable[Station]) -> None:
        now = time.time()
        self.conn.executemany(
            "INSERT INTO stations (station_id, data, updated, archived) VALUES (?, ?, ?, 0) "
            "ON CONFLICT(station_id) DO UPDATE SET data=excluded.data, updated=excluded.updated, archived=0",
            [(s.station_id, station_to_json(s), now) for s in stations])

    def delete_station(self, station_id: str) -> None:
        self.conn.execute("DELETE FROM stations WHERE station_id=?", (station_id,))
        self.conn.execute("DELETE FROM positions WHERE station_id=?", (station_id,))
        self.conn.execute("DELETE FROM seen WHERE station_id=?", (station_id,))

    # ---- archive (K18) --------------------------------------------------------------------------------------
    def archive_stations(self, station_ids: Iterable[str]) -> None:
        self.conn.executemany("UPDATE stations SET archived=1 WHERE station_id=?", [(s,) for s in station_ids])

    def load_archived(self, station_id: str) -> Station | None:
        with self.lock:
            r = self.conn.execute("SELECT data FROM stations WHERE station_id=? AND archived=1",
                                  (station_id,)).fetchone()
        if r is None:
            return None
        try:
            return station_from_json(r[0])
        except (ValueError, TypeError):
            return None

    def archived(self, limit: int = 1000, offset: int = 0) -> tuple[list[Station], int]:
        with self.lock:
            n = self.conn.execute("SELECT COUNT(*) FROM stations WHERE archived=1").fetchone()[0]
            rows = self.conn.execute("SELECT data FROM stations WHERE archived=1 ORDER BY updated DESC, station_id "
                                     "LIMIT ? OFFSET ?", (int(limit), int(offset))).fetchall()
        out = []
        for (data,) in rows:
            try:
                out.append(station_from_json(data))
            except (ValueError, TypeError):
                continue
        return out, n

    def expired_archived(self, older_than: float, simulation: bool) -> list[str]:
        """Archived stations last heard before ``older_than`` (never favorites) of one kind, for deletion."""
        with self.lock:
            return [r[0] for r in self.conn.execute(
                "SELECT station_id FROM stations WHERE archived=1 "
                "AND COALESCE(json_extract(data, '$.favorite'), 0) = 0 "
                "AND COALESCE(json_extract(data, '$.simulation'), 0) = ? "
                "AND COALESCE(json_extract(data, '$.last_heard'), json_extract(data, '$.first_heard'), 0) < ?",
                (1 if simulation else 0, older_than))]

    # ---- history --------------------------------------------------------------------------------------------
    def add_positions(self, rows: list[tuple]) -> None:
        self.conn.executemany(
            "INSERT INTO positions (station_id, t, fix_time, received_time, lat, lon, alt, speed, heading, accuracy,"
            " receiver_id, channel, source, simulation, late) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)

    def history(self, station_id: str | None = None, start: float | None = None, end: float | None = None,
                limit: int = 100000) -> list[dict]:
        q = ("SELECT station_id, t, fix_time, received_time, lat, lon, alt, speed, heading, accuracy, receiver_id,"
             " channel, source, simulation, late FROM positions WHERE 1=1")
        args: list[Any] = []
        if station_id is not None:
            q += " AND station_id=?"
            args.append(station_id)
        if start is not None:
            q += " AND t>=?"
            args.append(start)
        if end is not None:
            q += " AND t<=?"
            args.append(end)
        q += " ORDER BY t, id LIMIT ?"
        args.append(int(limit))
        keys = ("station_id", "t", "fix_time", "received_time", "lat", "lon", "alt", "speed", "heading", "accuracy",
                "receiver_id", "channel", "source", "simulation", "late")
        with self.lock:
            return [dict(zip(keys, r)) for r in self.conn.execute(q, args)]

    def history_bounds(self) -> tuple[float | None, float | None, int]:
        with self.lock:
            r = self.conn.execute("SELECT MIN(t), MAX(t), COUNT(*) FROM positions").fetchone()
        return r[0], r[1], r[2]

    def delete_history(self, station_id: str | None = None) -> int:
        with self.lock:
            if station_id is None:
                n = self.conn.execute("DELETE FROM positions").rowcount
            else:
                n = self.conn.execute("DELETE FROM positions WHERE station_id=?", (station_id,)).rowcount
        return n

    def prune_history(self, older_than: float, max_per_station: int) -> int:
        with self.lock:
            n = self.conn.execute("DELETE FROM positions WHERE t<?", (older_than,)).rowcount
            over = self.conn.execute(
                "SELECT station_id, COUNT(*) c FROM positions GROUP BY station_id HAVING c>?",
                (max_per_station,)).fetchall()
            for sid, c in over:
                n += self.conn.execute(
                    "DELETE FROM positions WHERE id IN (SELECT id FROM positions WHERE station_id=? "
                    "ORDER BY t, id LIMIT ?)", (sid, c - max_per_station)).rowcount
        return n

    # ---- dedupe ---------------------------------------------------------------------------------------------
    @staticmethod
    def _seen_key(key: str) -> bytes:
        return hashlib.blake2b(key.encode(), digest_size=16).digest()

    def seen_get(self, key: str) -> tuple[str, list[str]] | None:
        r = self.conn.execute("SELECT station_id, receivers FROM seen WHERE key=?", (self._seen_key(key),)).fetchone()
        return (r[0], json.loads(r[1])) if r else None

    def seen_put(self, key: str, station_id: str, t: float, receivers: list[str]) -> None:
        self.conn.execute(
            "INSERT INTO seen (key, station_id, t, receivers) VALUES (?,?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET receivers=excluded.receivers",
            (self._seen_key(key), station_id, t, json.dumps(receivers, separators=(",", ":"))))

    def prune_seen(self, older_than: float) -> int:
        with self.lock:
            return self.conn.execute("DELETE FROM seen WHERE t<?", (older_than,)).rowcount

    # ---- aliases, bookmarks, settings ---------------------------------------------------------------------
    def aliases(self) -> dict[str, str]:
        with self.lock:
            return dict(self.conn.execute("SELECT old, new FROM aliases"))

    def set_alias(self, old: str, new: str) -> None:
        with self.lock:
            self.conn.execute("INSERT OR REPLACE INTO aliases (old, new) VALUES (?, ?)", (old, new))

    def bookmarks(self) -> list[dict]:
        with self.lock:
            return [dict(id=r[0], name=r[1], lat=r[2], lon=r[3], zoom=r[4], created=r[5]) for r in
                    self.conn.execute("SELECT id, name, lat, lon, zoom, created FROM bookmarks ORDER BY id")]

    def add_bookmark(self, name: str, lat: float, lon: float, zoom: int) -> int:
        with self.lock:
            cur = self.conn.execute("INSERT INTO bookmarks (name, lat, lon, zoom, created) VALUES (?,?,?,?,?)",
                                    (name, lat, lon, zoom, time.time()))
            return int(cur.lastrowid)

    def delete_bookmark(self, bid: int) -> bool:
        with self.lock:
            return self.conn.execute("DELETE FROM bookmarks WHERE id=?", (bid,)).rowcount > 0

    def get_setting(self, key: str, default: Any = None) -> Any:
        with self.lock:
            r = self.conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(r[0]) if r else default

    def set_setting(self, key: str, value: Any) -> None:
        with self.lock:
            self.conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, json.dumps(value)))

    # ---- diagnostics ----------------------------------------------------------------------------------------
    def stats(self) -> dict:
        with self.lock:
            n_st = self.conn.execute("SELECT COUNT(*) FROM stations WHERE archived=0").fetchone()[0]
            n_arch = self.conn.execute("SELECT COUNT(*) FROM stations WHERE archived=1").fetchone()[0]
            n_pos = self.conn.execute("SELECT COUNT(*) FROM positions").fetchone()[0]
            n_seen = self.conn.execute("SELECT COUNT(*) FROM seen").fetchone()[0]
            mode = self.conn.execute("PRAGMA journal_mode").fetchone()[0]
        size = 0
        for suffix in ("", "-wal", "-shm"):
            p = Path(str(self.path) + suffix)
            if p.exists():
                size += p.stat().st_size
        return {"stations": n_st, "archived_stations": n_arch, "positions": n_pos, "dedupe_keys": n_seen, "journal_mode": mode,
                "size_bytes": size, "recovered": self.recovered}

# SPDX-License-Identifier: MIT
"""The home station's own SQLite database (WAL, numbered migrations). It is separate from the gateway's database and
from the SDR receiver's session logs, which stay the record of what those services did; this one is the unified,
searchable view the dashboard reads.

* WAL with synchronous=NORMAL: a power cut can lose the last commits, never corrupt the file; readers never block
  the writer. Health samples are written every retention.health_interval_s (30 s), not per event (SD cards).
* One connection shared by the station's threads behind a lock; `tx()` commits all or nothing.
* No secrets: dashboard tokens only as salted PBKDF2 hashes; Telegram and gateway tokens never.
* Times: UTC ISO 8601 with milliseconds and "Z" (the gateway's format, from m17link_gateway.db).
"""
from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import threading
from typing import Any, Iterable, Iterator

from m17link_gateway.db import new_id, utc_after, utc_before, utcnow  # reused helpers (same time format)

__all__ = ["Database", "utcnow", "utc_after", "utc_before", "new_id", "SCHEMA_VERSION", "open_readonly"]

SCHEMA_VERSION = 2

MIGRATIONS: list[tuple[int, str]] = [
    (1, """
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE messages (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,                 -- sdr | gateway | simulated
    ext_id TEXT NOT NULL,                 -- the id the producing service gave it
    session TEXT NOT NULL DEFAULT '',
    receiver TEXT NOT NULL DEFAULT '',
    src TEXT NOT NULL, dst TEXT NOT NULL DEFAULT '',
    can INTEGER,
    text TEXT NOT NULL,
    format TEXT NOT NULL DEFAULT '',      -- sms | vd_packet | vd_stream | text ...
    label TEXT NOT NULL,                  -- LIVE | REPLAY | SYNTHETIC | SIMULATED
    validation TEXT NOT NULL DEFAULT '',  -- what the producer verified (CRC), never inferred here
    received_at TEXT NOT NULL,
    level_dbfs REAL, above_floor_db REAL, frequency_hz REAL, rssi_dbm REAL,
    fwd_state TEXT NOT NULL DEFAULT 'not_configured',
    fwd_detail TEXT NOT NULL DEFAULT '',
    fwd_attempts INTEGER NOT NULL DEFAULT 0,
    fwd_at TEXT,
    duplicate_of TEXT,
    dedup_key TEXT,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    UNIQUE (source, ext_id));
CREATE INDEX messages_received ON messages(received_at);
CREATE INDEX messages_src ON messages(src, received_at);
CREATE INDEX messages_fwd ON messages(fwd_state);
CREATE INDEX messages_dedup ON messages(dedup_key) WHERE dedup_key IS NOT NULL;
CREATE TABLE stations (
    callsign TEXT PRIMARY KEY,
    first_seen TEXT, last_seen TEXT,
    messages INTEGER NOT NULL DEFAULT 0,
    last_message TEXT NOT NULL DEFAULT '',
    last_receiver TEXT NOT NULL DEFAULT '',
    last_level_dbfs REAL, best_level_dbfs REAL, last_above_floor_db REAL, last_rssi_dbm REAL,
    battery_mv INTEGER, battery_pct INTEGER, battery_at TEXT,
    alias TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '', favorite INTEGER NOT NULL DEFAULT 0,
    labels TEXT NOT NULL DEFAULT '');     -- comma list of the labels it was heard with (LIVE, SIMULATED ...)
CREATE TABLE events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, level TEXT NOT NULL, component TEXT NOT NULL,
    kind TEXT NOT NULL, text TEXT NOT NULL, data TEXT NOT NULL DEFAULT '{}');
CREATE INDEX events_at ON events(at);
CREATE TABLE ingest_offsets (
    path TEXT PRIMARY KEY, inode INTEGER, offset INTEGER NOT NULL, lines INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL);
CREATE TABLE tokens (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL CHECK (role IN ('admin','viewer')),
    prefix TEXT NOT NULL, salt BLOB NOT NULL, hash BLOB NOT NULL,
    created_at TEXT NOT NULL, expires_at TEXT NOT NULL, last_used TEXT, revoked_at TEXT, created_by TEXT NOT NULL);
CREATE INDEX tokens_prefix ON tokens(prefix);
CREATE TABLE health_samples (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, cpu_pct REAL, mem_pct REAL, rss_kb INTEGER,
    temp_c REAL, disk_pct REAL, disk_free_mb INTEGER, load1 REAL, receiver TEXT, status TEXT);
CREATE INDEX health_samples_at ON health_samples(at);
CREATE TABLE audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
    target TEXT NOT NULL DEFAULT '', data TEXT NOT NULL DEFAULT '{}');
CREATE INDEX audit_at ON audit(at);
"""),
    # Phase 16 IR-8: m17link.location.v1 reports from the SDR receiver (receive only; nothing is sent anywhere)
    (2, """
CREATE TABLE locations (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL, ext_id TEXT NOT NULL, session TEXT NOT NULL DEFAULT '',
    callsign TEXT NOT NULL,
    latitude REAL, longitude REAL,
    fix_valid INTEGER NOT NULL DEFAULT 0,  -- 0: no fix, or a typed-in position (never shown as GPS)
    position_source TEXT,                  -- gps | host | fixed | dmr | other | NULL (format v1 does not say)
    fix_time TEXT,                         -- only when the radio sent one (format B), never invented
    received_at TEXT NOT NULL,
    protocol TEXT NOT NULL DEFAULT '', label TEXT NOT NULL DEFAULT 'LIVE',
    event TEXT NOT NULL DEFAULT '{}',      -- the m17link.location.v1 event as received
    UNIQUE (source, ext_id));
CREATE INDEX locations_callsign ON locations(callsign, received_at);
CREATE INDEX locations_received ON locations(received_at);
ALTER TABLE stations ADD COLUMN loc_lat REAL;
ALTER TABLE stations ADD COLUMN loc_lon REAL;
ALTER TABLE stations ADD COLUMN loc_fix_valid INTEGER;
ALTER TABLE stations ADD COLUMN loc_source TEXT;
ALTER TABLE stations ADD COLUMN loc_fix_time TEXT;
ALTER TABLE stations ADD COLUMN loc_at TEXT;
"""),
]


# Phase 16.2H: indexes that only speed up reads. Created at open with IF NOT EXISTS and WITHOUT a schema version
# change, so a database stays readable by the previous release after a rollback (that release refuses a newer
# user_version). messages_src_fwd covers the conversations query (src, last time, attention count): 100 000 messages,
# 175 ms -> 29 ms on a desktop CPU (docs/phase16-2/PERFORMANCE.md).
READ_INDEXES = ["CREATE INDEX IF NOT EXISTS messages_src_fwd ON messages(src, received_at, fwd_state)"]


class DatabaseError(RuntimeError):
    pass


class Database:
    def __init__(self, path: str, *, migrate: bool = True):
        self.path = path
        d = os.path.dirname(os.path.abspath(path))
        os.makedirs(d, mode=0o750, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=10)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute("PRAGMA busy_timeout=10000")
        self.conn.execute("PRAGMA cache_size=-2048")        # 2 MiB page cache: bounded on a 1 GB board too
        self.writes = 0
        self.read_only_reason = ""                           # set by the disk guard: writes refused
        if os.name == "posix":
            try:
                os.chmod(path, 0o640)
            except OSError:
                pass
        if migrate:
            self.migrate()

    # ---- schema ------------------------------------------------------------------------------------------------
    def version(self) -> int:
        return int(self.conn.execute("PRAGMA user_version").fetchone()[0])

    def migrate(self, target: int = SCHEMA_VERSION) -> list[int]:
        cur = self.version()
        if cur > SCHEMA_VERSION:
            raise DatabaseError(f"the database schema {cur} is newer than this software ({SCHEMA_VERSION}): "
                                "upgrade the software or restore a matching backup")
        done = []
        with self._lock:
            for n, sql in MIGRATIONS:
                if cur < n <= target:
                    self.conn.execute("BEGIN IMMEDIATE")
                    try:
                        for stmt in [s.strip() for s in sql.split(";") if s.strip()]:
                            self.conn.execute(stmt)
                        self.conn.execute(f"PRAGMA user_version = {n}")
                        self.conn.execute("COMMIT")
                    except Exception:
                        self.conn.execute("ROLLBACK")
                        raise
                    done.append(n)
            if self.version() >= 1:
                for stmt in READ_INDEXES:
                    self.conn.execute(stmt)
        return done

    # ---- access ------------------------------------------------------------------------------------------------
    @contextlib.contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            if self.read_only_reason:
                raise DatabaseError(f"writes are paused: {self.read_only_reason}")
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                yield self.conn
                self.conn.execute("COMMIT")
                self.writes += 1
            except BaseException:
                self.conn.execute("ROLLBACK")
                raise

    def query(self, sql: str, args: Iterable[Any] = ()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self.conn.execute(sql, tuple(args)).fetchall()]

    def one(self, sql: str, args: Iterable[Any] = ()) -> dict | None:
        with self._lock:
            r = self.conn.execute(sql, tuple(args)).fetchone()
        return dict(r) if r is not None else None

    def scalar(self, sql: str, args: Iterable[Any] = ()):
        with self._lock:
            r = self.conn.execute(sql, tuple(args)).fetchone()
        return r[0] if r is not None else None

    def execute(self, sql: str, args: Iterable[Any] = ()) -> int:
        with self.tx() as c:
            return c.execute(sql, tuple(args)).rowcount

    def insert(self, table: str, row: dict) -> int:
        with self.tx() as c:
            cur = c.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                            tuple(row.values()))
            return int(cur.lastrowid or 0)

    def get_setting(self, key: str, default: Any = None) -> Any:
        r = self.one("SELECT value FROM settings WHERE key = ?", (key,))
        return json.loads(r["value"]) if r else default

    def set_setting(self, key: str, value: Any) -> None:
        self.execute("INSERT INTO settings (key, value, updated_at) VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET "
                     "value = excluded.value, updated_at = excluded.updated_at",
                     (key, json.dumps(value), utcnow()))

    def event(self, level: str, component: str, kind: str, text: str, data: dict | None = None) -> None:
        """A station event (shown on the Logs page). Never raises: an event that cannot be written (disk full,
        writes paused) is dropped and counted, it must not take its caller down."""
        try:
            self.insert("events", {"at": utcnow(), "level": level, "component": component, "kind": kind,
                                   "text": text[:2000], "data": json.dumps(data or {}, ensure_ascii=False,
                                                                           default=str)[:8000]})
        except (sqlite3.Error, DatabaseError):
            self.events_dropped = getattr(self, "events_dropped", 0) + 1

    def audit(self, actor: str, action: str, target: str = "", data: dict | None = None) -> None:
        self.insert("audit", {"at": utcnow(), "actor": actor, "action": action, "target": target,
                              "data": json.dumps(data or {}, ensure_ascii=False)})

    # ---- maintenance -------------------------------------------------------------------------------------------
    def retention(self, *, messages_days: int, events_days: int, health_days: int, max_messages: int,
                  locations_since: str = "") -> dict:
        """Locations from before ``locations_since`` are never removed here: nobody had agreed to that (LOCATION_POLICY.md, rule 4)."""
        out = {}
        with self.tx() as c:
            out["messages"] = c.execute("DELETE FROM messages WHERE received_at < ? AND src NOT IN (SELECT callsign "
                                        "FROM stations WHERE favorite = 1)",
                                        (utc_before(messages_days * 86400),)).rowcount
            n = c.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
            if n > max_messages:
                out["messages"] += c.execute("DELETE FROM messages WHERE id IN (SELECT id FROM messages ORDER BY "
                                             "received_at LIMIT ?)", (n - max_messages,)).rowcount
            out["events"] = c.execute("DELETE FROM events WHERE at < ?", (utc_before(events_days * 86400),)).rowcount
            # location history follows the message retention (the last position stays on the station row)
            out["locations"] = c.execute("DELETE FROM locations WHERE received_at < ? AND received_at >= ?",
                                         (utc_before(messages_days * 86400), locations_since)).rowcount
            n = c.execute("SELECT COUNT(*) FROM locations WHERE received_at >= ?", (locations_since,)).fetchone()[0]
            if n > max_messages:
                out["locations"] += c.execute("DELETE FROM locations WHERE id IN (SELECT id FROM locations WHERE received_at >= ? "
                                              "ORDER BY received_at LIMIT ?)", (locations_since, n - max_messages)).rowcount
            out["audit"] = c.execute("DELETE FROM audit WHERE at < ?", (utc_before(max(events_days, 90) * 86400),)
                                     ).rowcount
            out["health_samples"] = c.execute("DELETE FROM health_samples WHERE at < ?",
                                              (utc_before(health_days * 86400),)).rowcount
            out["tokens"] = c.execute("DELETE FROM tokens WHERE expires_at < ? OR revoked_at < ?",
                                      (utc_before(30 * 86400), utc_before(30 * 86400))).rowcount
        return out

    def integrity(self, quick: bool = False) -> str:
        with self._lock:
            rows = self.conn.execute("PRAGMA quick_check" if quick else "PRAGMA integrity_check").fetchall()
        return "; ".join(r[0] for r in rows)[:2000]

    def backup(self, dest: str) -> dict:
        """A consistent online copy through SQLite's backup API (safe while the station writes)."""
        os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
        with self._lock:
            out = sqlite3.connect(dest)
            try:
                self.conn.backup(out)
                out.execute("PRAGMA journal_mode=DELETE")
                ok = out.execute("PRAGMA integrity_check").fetchone()[0]
            finally:
                out.close()
        return {"path": dest, "bytes": os.path.getsize(dest), "integrity": ok, "schema": self.version()}

    def size(self) -> dict:
        def sz(p: str) -> int:
            try:
                return os.path.getsize(p)
            except OSError:
                return 0
        return {"bytes": sz(self.path), "wal_bytes": sz(self.path + "-wal"),
                "messages": self.scalar("SELECT COUNT(*) FROM messages"),
                "stations": self.scalar("SELECT COUNT(*) FROM stations"),
                "events": self.scalar("SELECT COUNT(*) FROM events")}

    def checkpoint(self) -> None:
        with self._lock:
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def close(self) -> None:
        with self._lock:
            try:
                self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except sqlite3.Error:
                pass
            self.conn.close()


def open_readonly(path: str) -> sqlite3.Connection:
    """For diagnostics while the station is degraded or stopped: never writes, never migrates."""
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    c.row_factory = sqlite3.Row
    return c

# SPDX-License-Identifier: MIT
"""SQLite storage with numbered migrations (docs/phase10/DATABASE.md).

* WAL journal, synchronous=NORMAL: a power cut can lose the last commits but never corrupts the file, and readers do
  not block the writer. Telemetry is sampled (RetentionCfg.telemetry_interval_s), not written per frame, so an SD card
  sees a few writes a minute at rest.
* Times are UTC, ISO 8601 with milliseconds and "Z". Message ids are UUID4 hex strings.
* One connection shared by the gateway's threads behind a lock (SQLite serializes writers anyway). Transactions go
  through `tx()`: everything in it commits or nothing does.
* Secrets are not stored: API tokens only as salted PBKDF2 hashes; the Telegram token never.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import json
import os
import sqlite3
import threading
import uuid
from typing import Any, Iterable, Iterator

SCHEMA_VERSION = 5
LEGACY_TOKEN_GRACE_DAYS = 30   # K12: lifetime given on upgrade to tokens that had no expiry


def utcnow() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def utc_after(seconds: float) -> str:
    t = dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=seconds)
    return t.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def utc_before(seconds: float) -> str:
    return utc_after(-seconds)


def new_id() -> str:
    return uuid.uuid4().hex


MIGRATIONS: list[tuple[int, str]] = [
    (1, """
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE devices (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL, transport TEXT NOT NULL, callsign TEXT, firmware TEXT, profile TEXT,
    capabilities INTEGER, status_ext INTEGER, simulated INTEGER NOT NULL DEFAULT 0, first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL);
CREATE TABLE contacts (
    callsign TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', saved INTEGER NOT NULL
    DEFAULT 0, first_heard TEXT, last_heard TEXT, rx_messages INTEGER NOT NULL DEFAULT 0, tx_messages INTEGER NOT NULL
    DEFAULT 0, delivered INTEGER NOT NULL DEFAULT 0, failed INTEGER NOT NULL DEFAULT 0, last_rssi INTEGER,
    battery_mv INTEGER, battery_pct INTEGER, lat REAL, lon REAL, simulated INTEGER NOT NULL DEFAULT 0);
CREATE TABLE users (
    id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, role TEXT NOT NULL CHECK (role IN ('admin','operator','viewer')),
    created_at TEXT NOT NULL, disabled INTEGER NOT NULL DEFAULT 0);
CREATE TABLE api_tokens (
    id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), salt BLOB NOT NULL, hash BLOB NOT NULL,
    prefix TEXT NOT NULL, created_at TEXT NOT NULL, last_used TEXT, revoked INTEGER NOT NULL DEFAULT 0);
CREATE INDEX api_tokens_prefix ON api_tokens(prefix);
CREATE TABLE telegram_accounts (
    user_id INTEGER PRIMARY KEY, username TEXT, display_name TEXT, role TEXT NOT NULL, first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL, chat_id INTEGER);
CREATE TABLE callsign_mappings (
    id INTEGER PRIMARY KEY AUTOINCREMENT, callsign TEXT NOT NULL, channel TEXT NOT NULL, ref TEXT NOT NULL,
    created_at TEXT NOT NULL, UNIQUE (callsign, channel, ref));
CREATE TABLE messages (
    id TEXT PRIMARY KEY,
    correlation_id TEXT NOT NULL,
    parent_id TEXT,
    idempotency_key TEXT,
    direction TEXT NOT NULL CHECK (direction IN ('in','out')),
    kind TEXT NOT NULL DEFAULT 'text',
    src_channel TEXT NOT NULL, src_ref TEXT NOT NULL,
    dst_channel TEXT NOT NULL, dst_ref TEXT NOT NULL,
    text TEXT NOT NULL DEFAULT '',
    payload_ref TEXT,
    state TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    priority INTEGER NOT NULL DEFAULT 0,
    receipt INTEGER NOT NULL DEFAULT 0,
    hops INTEGER NOT NULL DEFAULT 0,
    authorized_by TEXT,
    authorized_at TEXT,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, expires_at TEXT,
    queued_at TEXT, submitted_at TEXT, radio_accepted_at TEXT, sent_at TEXT, delivered_at TEXT, finished_at TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    wire_id INTEGER, sdk_local INTEGER, via TEXT, rssi_dbm INTEGER,
    simulated INTEGER NOT NULL DEFAULT 0,
    dedup_key TEXT);
CREATE UNIQUE INDEX messages_idem ON messages(src_channel, idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE INDEX messages_state ON messages(state, priority DESC, created_at);
CREATE INDEX messages_created ON messages(created_at);
CREATE INDEX messages_peer ON messages(src_ref, dst_ref);
CREATE INDEX messages_corr ON messages(correlation_id);
CREATE INDEX messages_dedup ON messages(dedup_key) WHERE dedup_key IS NOT NULL;
CREATE TABLE message_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, message_id TEXT NOT NULL REFERENCES messages(id), n INTEGER NOT NULL,
    started_at TEXT NOT NULL, ended_at TEXT, result TEXT, detail TEXT);
CREATE INDEX message_attempts_msg ON message_attempts(message_id);
CREATE TABLE delivery_receipts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, message_id TEXT NOT NULL REFERENCES messages(id), kind TEXT NOT NULL,
    evidence TEXT NOT NULL, at TEXT NOT NULL);
CREATE INDEX delivery_receipts_msg ON delivery_receipts(message_id);
CREATE TABLE message_queue (
    message_id TEXT PRIMARY KEY REFERENCES messages(id), channel TEXT NOT NULL, priority INTEGER NOT NULL DEFAULT 0,
    enqueued_at TEXT NOT NULL, not_before TEXT);
CREATE INDEX message_queue_order ON message_queue(channel, priority DESC, enqueued_at);
CREATE TABLE file_transfers (
    id TEXT PRIMARY KEY, message_id TEXT, direction TEXT NOT NULL, peer TEXT NOT NULL, name TEXT NOT NULL,
    size INTEGER NOT NULL, sha256 TEXT, state TEXT NOT NULL, progress REAL NOT NULL DEFAULT 0, fragments INTEGER,
    missing INTEGER, path TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '',
    simulated INTEGER NOT NULL DEFAULT 0);
CREATE TABLE voice_messages (
    id TEXT PRIMARY KEY, message_id TEXT, transfer_id TEXT, direction TEXT NOT NULL, peer TEXT NOT NULL,
    codec INTEGER NOT NULL, duration_ms INTEGER NOT NULL, frames INTEGER NOT NULL, payload_bytes INTEGER NOT NULL,
    container_bytes INTEGER NOT NULL, crc32 TEXT NOT NULL, path TEXT, created_at TEXT NOT NULL,
    simulated INTEGER NOT NULL DEFAULT 0);
CREATE TABLE link_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, callsign TEXT NOT NULL, source TEXT NOT NULL,
    rssi_dbm INTEGER, rx_packets INTEGER, crc_failures INTEGER, frames INTEGER, frames_lost INTEGER,
    bits INTEGER, bits_corrected INTEGER, lich_failures INTEGER, scaled INTEGER, simulated INTEGER NOT NULL DEFAULT 0);
CREATE INDEX link_metrics_call ON link_metrics(callsign, at);
CREATE TABLE radio_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, kind TEXT NOT NULL, data TEXT NOT NULL);
CREATE INDEX radio_events_at ON radio_events(at);
CREATE TABLE connection_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, channel TEXT NOT NULL, state TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '');
CREATE INDEX connection_events_at ON connection_events(at);
CREATE TABLE system_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, level TEXT NOT NULL, kind TEXT NOT NULL,
    text TEXT NOT NULL, data TEXT NOT NULL DEFAULT '{}');
CREATE INDEX system_events_at ON system_events(at);
CREATE TABLE audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
    target TEXT NOT NULL DEFAULT '', data TEXT NOT NULL DEFAULT '{}', correlation_id TEXT);
CREATE INDEX audit_events_at ON audit_events(at);
"""),
    (2, """
CREATE TABLE telemetry (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, cpu_pct REAL, mem_pct REAL, mem_rss_kb INTEGER,
    disk_pct REAL, temp_c REAL, queue_depth INTEGER, radio_state TEXT);
CREATE INDEX telemetry_at ON telemetry(at);
CREATE TABLE quick_reply_profiles (
    id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, radio TEXT NOT NULL DEFAULT '', limits TEXT NOT NULL,
    doc TEXT NOT NULL, sha256 TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL);
"""),
    # Phase 16 IR-2: tokens may expire. NULL = no expiry (tokens made before v3 keep working; INTEGRATION_REQUESTS.md)
    (3, """
ALTER TABLE api_tokens ADD COLUMN expires_at TEXT;
"""),
    # Phase 16D: when the contact's position was received (not when the contact was last heard), so a position is
    # never shown fresher than its report
    (4, """
ALTER TABLE contacts ADD COLUMN loc_at TEXT;
"""),
    # Phase 16.2 K12: a token made before v3 had no expiry and stayed valid until revoked. On upgrade every such
    # active token gets a grace deadline (LEGACY_TOKEN_GRACE_DAYS from the migration) and is marked legacy_grace, so
    # the operator sees why it expires and replaces it. Runs once: a restart does not extend the deadline. A backup
    # from before v5, restored later, is migrated when opened and gets its grace from that moment.
    (5, f"""
ALTER TABLE api_tokens ADD COLUMN legacy_grace INTEGER NOT NULL DEFAULT 0;
UPDATE api_tokens SET legacy_grace = 1,
    expires_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now', '+{LEGACY_TOKEN_GRACE_DAYS} days')
    WHERE expires_at IS NULL AND revoked = 0;
UPDATE api_tokens SET legacy_grace = 1 WHERE expires_at IS NULL AND revoked = 1;
"""),
]

# tables that grow with traffic or time: retention applies to these
RETAINED = {"radio_events": "at", "connection_events": "at", "system_events": "at", "telemetry": "at",
            "link_metrics": "at"}


class DbError(RuntimeError):
    pass


class Database:
    def __init__(self, path: str):
        self.path = path
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=10.0)
        self.conn.row_factory = sqlite3.Row
        with self.lock:
            self.conn.execute("PRAGMA secure_delete = ON")     # what is emptied is overwritten, however SQLite was built
            self.conn.execute("PRAGMA foreign_keys = ON")
            if path != ":memory:":
                self.conn.execute("PRAGMA journal_mode = WAL")
            self.conn.execute("PRAGMA synchronous = NORMAL")
            self.conn.execute("PRAGMA busy_timeout = 10000")
        self._depth = 0
        self.writes = 0
        self.migrate()

    # ---- schema ------------------------------------------------------------------------------------------------
    def version(self) -> int:
        return self.conn.execute("PRAGMA user_version").fetchone()[0]

    def migrate(self, target: int = SCHEMA_VERSION) -> list[int]:
        done = []
        with self.lock:
            cur = self.version()
            if cur > SCHEMA_VERSION:
                raise DbError(f"database schema {cur} is newer than this program's {SCHEMA_VERSION}: not opened")
            for n, sql in MIGRATIONS:
                if cur < n <= target:
                    self.conn.execute("BEGIN IMMEDIATE")
                    try:
                        # statement by statement: executescript() would commit in the middle of the migration
                        for stmt in _split(sql):
                            self.conn.execute(stmt)
                        self.conn.execute(f"PRAGMA user_version = {n}")
                        self.conn.execute("COMMIT")
                    except BaseException:
                        self.conn.execute("ROLLBACK")
                        raise
                    done.append(n)
        return done

    # ---- transactions ------------------------------------------------------------------------------------------
    @contextlib.contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        """A transaction (nested calls join the outer one). An exception rolls everything back."""
        with self.lock:
            outer = self._depth == 0
            if outer:
                self.conn.execute("BEGIN IMMEDIATE")
            self._depth += 1
            try:
                yield self.conn
            except BaseException:
                self._depth -= 1
                if outer:
                    self.conn.execute("ROLLBACK")
                raise
            self._depth -= 1
            if outer:
                self.conn.execute("COMMIT")
                self.writes += 1

    def query(self, sql: str, args: Iterable[Any] = ()) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, tuple(args)).fetchall()]

    def one(self, sql: str, args: Iterable[Any] = ()) -> dict | None:
        with self.lock:
            r = self.conn.execute(sql, tuple(args)).fetchone()
            return dict(r) if r is not None else None

    def scalar(self, sql: str, args: Iterable[Any] = ()):
        with self.lock:
            r = self.conn.execute(sql, tuple(args)).fetchone()
            return r[0] if r is not None else None

    def execute(self, sql: str, args: Iterable[Any] = ()) -> int:
        with self.tx() as c:
            return c.execute(sql, tuple(args)).rowcount

    def insert(self, table: str, row: dict) -> int:
        cols = ", ".join(row)
        qs = ", ".join("?" for _ in row)
        with self.tx() as c:
            return c.execute(f"INSERT INTO {table} ({cols}) VALUES ({qs})", tuple(row.values())).lastrowid

    def update(self, table: str, key: str, value: Any, row: dict) -> int:
        sets = ", ".join(f"{k} = ?" for k in row)
        with self.tx() as c:
            return c.execute(f"UPDATE {table} SET {sets} WHERE {key} = ?", (*row.values(), value)).rowcount

    # ---- settings ----------------------------------------------------------------------------------------------
    def get_setting(self, key: str, default: Any = None) -> Any:
        r = self.one("SELECT value FROM settings WHERE key = ?", (key,))
        return json.loads(r["value"]) if r else default

    def set_setting(self, key: str, value: Any) -> None:
        with self.tx() as c:
            c.execute("INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE "
                      "SET value = excluded.value, updated_at = excluded.updated_at",
                      (key, json.dumps(value), utcnow()))

    # ---- events ------------------------------------------------------------------------------------------------
    def audit(self, actor: str, action: str, target: str = "", data: dict | None = None,
              correlation_id: str | None = None) -> None:
        self.insert("audit_events", {"at": utcnow(), "actor": actor, "action": action, "target": target,
                                     "data": json.dumps(data or {}, ensure_ascii=False),
                                     "correlation_id": correlation_id})

    def system_event(self, level: str, kind: str, text: str, data: dict | None = None) -> None:
        self.insert("system_events", {"at": utcnow(), "level": level, "kind": kind, "text": text,
                                      "data": json.dumps(data or {}, ensure_ascii=False)})

    # ---- maintenance -------------------------------------------------------------------------------------------
    def retention(self, days: dict[str, float], link_metrics_max_rows: int = 0, messages_days: float = 0) -> dict:
        """Delete old rows of the high-volume tables; messages only when finished and older than messages_days."""
        out = {}
        with self.tx() as c:
            for table, col in RETAINED.items():
                d = days.get(table)
                if d:
                    out[table] = c.execute(f"DELETE FROM {table} WHERE {col} < ?",
                                           (utc_before(d * 86400),)).rowcount
            if link_metrics_max_rows:
                n = c.execute("SELECT COUNT(*) FROM link_metrics").fetchone()[0]
                if n > link_metrics_max_rows:
                    out["link_metrics_cap"] = c.execute(
                        "DELETE FROM link_metrics WHERE id IN (SELECT id FROM link_metrics ORDER BY id LIMIT ?)",
                        (n - link_metrics_max_rows,)).rowcount
            if messages_days:
                old = utc_before(messages_days * 86400)
                ids = [r[0] for r in c.execute(
                    "SELECT id FROM messages WHERE finished_at IS NOT NULL AND finished_at < ?", (old,))]
                for chunk in _chunks(ids, 500):
                    q = ",".join("?" * len(chunk))
                    for t in ("message_attempts", "delivery_receipts", "message_queue"):
                        c.execute(f"DELETE FROM {t} WHERE message_id IN ({q})", chunk)
                    c.execute(f"DELETE FROM messages WHERE id IN ({q})", chunk)
                out["messages"] = len(ids)
        return out

    def backup(self, dest: str, positions: bool = True) -> dict:
        """An online, consistent copy (SQLite backup API), checked with integrity_check before it is reported."""
        os.makedirs(os.path.dirname(os.path.abspath(dest)) or ".", exist_ok=True)
        tmp = dest + ".part"
        if os.path.exists(tmp):
            os.unlink(tmp)
        with self.lock:
            out = sqlite3.connect(tmp)
            try:
                self.conn.backup(out)
                if not positions:                  # a copy that is taken away (C13): no coordinate in any of its pages
                    out.execute("PRAGMA secure_delete=ON")
                    out.execute("UPDATE contacts SET lat=NULL, lon=NULL, loc_at=NULL")
                    out.commit()
                    out.execute("VACUUM")
                ok = out.execute("PRAGMA integrity_check").fetchone()[0]
                ver = out.execute("PRAGMA user_version").fetchone()[0]
            finally:
                out.close()
        if ok != "ok":
            os.unlink(tmp)
            raise DbError(f"backup failed its integrity check: {ok}")
        os.replace(tmp, dest)
        return {"path": dest, "bytes": os.path.getsize(dest), "schema": ver, "integrity": ok, "contains_coordinates": positions}

    def integrity(self) -> str:
        return self.scalar("PRAGMA integrity_check")

    def size(self) -> dict:
        page = self.scalar("PRAGMA page_size")
        n = self.scalar("PRAGMA page_count")
        free = self.scalar("PRAGMA freelist_count")
        wal = self.path + "-wal"
        return {"bytes": page * n, "free_bytes": page * free,
                "wal_bytes": os.path.getsize(wal) if os.path.exists(wal) else 0}

    def close(self) -> None:
        with self.lock:
            try:
                if self.path != ":memory:":
                    self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            finally:
                self.conn.close()


def restore(backup_path: str, db_path: str) -> dict:
    """Put a backup in place of the database (the gateway must be stopped). The current file is kept as .before-restore.
    The backup is checked first: a damaged or newer-schema file is refused and nothing changes."""
    src = sqlite3.connect(f"file:{backup_path}?mode=ro", uri=True)
    try:
        ok = src.execute("PRAGMA integrity_check").fetchone()[0]
        ver = src.execute("PRAGMA user_version").fetchone()[0]
    finally:
        src.close()
    if ok != "ok":
        raise DbError(f"{backup_path}: integrity check failed ({ok})")
    if ver > SCHEMA_VERSION:
        raise DbError(f"{backup_path}: schema {ver} is newer than this program's {SCHEMA_VERSION}")
    for ext in ("-wal", "-shm"):
        if os.path.exists(db_path + ext):
            raise DbError(f"{db_path}{ext} exists: stop the gateway before restoring")
    if os.path.exists(db_path):
        os.replace(db_path, db_path + ".before-restore")
    tmp = db_path + ".restore"
    src = sqlite3.connect(f"file:{backup_path}?mode=ro", uri=True)
    dst = sqlite3.connect(tmp)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
    os.replace(tmp, db_path)
    return {"restored": db_path, "schema": ver, "previous": db_path + ".before-restore"}


def _split(sql: str) -> list[str]:
    return [s.strip() for s in sql.split(";") if s.strip()]


def _chunks(seq: list, n: int):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]

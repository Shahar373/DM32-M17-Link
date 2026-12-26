# SPDX-License-Identifier: MIT
"""SQLite storage with versioned migrations.

* WAL journal, ``synchronous=NORMAL`` (durable across a process crash; a power cut can lose the last few hundred
  milliseconds, never corrupt the file), ``foreign_keys=ON``, busy timeout.
* ``schema_version`` in ``meta``; migrations run in order inside one transaction each; a database written by a newer
  gateway is refused rather than altered.
* On open, ``PRAGMA quick_check``: a corrupt file is moved aside (``*.corrupt-<time>``) and a fresh database is
  created, and the event is reported (never deleted silently).
* One connection guarded by a lock: the gateway's traffic is a few rows per second; the calls are short and run in
  the event loop thread. ``backup()`` uses SQLite's online backup API.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import uuid

SCHEMA_VERSION = 8

MIGRATIONS: dict[int, list[str]] = {
    1: [
        """CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)""",
        """CREATE TABLE stations (
            id TEXT PRIMARY KEY,                 -- stable identity: the normalised callsign
            callsign TEXT NOT NULL,
            display_name TEXT NOT NULL DEFAULT '',
            first_seen REAL, last_seen REAL,
            last_rx_kind TEXT, battery_pct REAL, battery_at REAL,
            rssi_dbm REAL, snr_db REAL, link_at REAL,
            allow_tx INTEGER NOT NULL DEFAULT 1,    -- gateway may transmit to this station
            allow_telegram INTEGER NOT NULL DEFAULT 1, -- forward this station's traffic to Telegram
            allow_location INTEGER NOT NULL DEFAULT 1, -- share this station's position (when sharing is on)
            notes TEXT NOT NULL DEFAULT '',
            simulated INTEGER NOT NULL DEFAULT 0)""",
        """CREATE TABLE messages (
            id TEXT PRIMARY KEY,
            direction TEXT NOT NULL CHECK (direction IN ('in','out')),
            station_id TEXT NOT NULL,
            origin TEXT NOT NULL,                 -- radio | telegram | web | system | simulator
            text TEXT NOT NULL,
            state TEXT NOT NULL,
            created_at REAL NOT NULL, updated_at REAL NOT NULL,
            expires_at REAL,
            attempts INTEGER NOT NULL DEFAULT 0, max_attempts INTEGER NOT NULL DEFAULT 3,
            next_attempt_at REAL,
            held INTEGER NOT NULL DEFAULT 0,       -- queued before a restart: waits for an operator release
            dedup_key TEXT,
            author TEXT NOT NULL DEFAULT '',       -- who created it (dashboard user, Telegram name)
            tg_chat_id INTEGER, tg_message_id INTEGER,
            rssi_dbm REAL, snr_db REAL,
            error TEXT NOT NULL DEFAULT '',
            evidence TEXT NOT NULL DEFAULT '{}',   -- JSON: what each state is based on
            simulated INTEGER NOT NULL DEFAULT 0)""",
        "CREATE INDEX messages_station ON messages(station_id, created_at)",
        "CREATE INDEX messages_state ON messages(state)",
        "CREATE UNIQUE INDEX messages_dedup ON messages(dedup_key) WHERE dedup_key IS NOT NULL",
        """CREATE TABLE message_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT, message_id TEXT NOT NULL, at REAL NOT NULL,
            state TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '')""",
        "CREATE INDEX message_log_msg ON message_log(message_id)",
        """CREATE TABLE positions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            station_id TEXT NOT NULL,
            lat REAL NOT NULL, lon REAL NOT NULL,
            alt_m REAL, speed_mps REAL, course_deg REAL, accuracy_m REAL,
            fix_time REAL,                         -- when the fix was taken, if the radio sent it
            rx_time REAL NOT NULL,                 -- when the gateway received it
            battery_pct REAL, rssi_dbm REAL, snr_db REAL,
            source TEXT NOT NULL,                  -- vd-location-v1 | meta-gnss | simulator | ...
            out_of_order INTEGER NOT NULL DEFAULT 0,
            dedup_key TEXT UNIQUE,
            simulated INTEGER NOT NULL DEFAULT 0)""",
        "CREATE INDEX positions_station_time ON positions(station_id, rx_time)",
        """CREATE TABLE voice (
            id TEXT PRIMARY KEY,
            direction TEXT NOT NULL CHECK (direction IN ('in','out')),
            station_id TEXT NOT NULL,
            origin TEXT NOT NULL,
            state TEXT NOT NULL,
            created_at REAL NOT NULL, updated_at REAL NOT NULL, expires_at REAL,
            duration_s REAL, codec_mode INTEGER, frames INTEGER,
            ogg_path TEXT, c2_path TEXT,
            peaks TEXT NOT NULL DEFAULT '[]',      -- waveform summary for the UI
            author TEXT NOT NULL DEFAULT '',
            tg_chat_id INTEGER, tg_message_id INTEGER,
            held INTEGER NOT NULL DEFAULT 0,
            error TEXT NOT NULL DEFAULT '',
            evidence TEXT NOT NULL DEFAULT '{}',
            simulated INTEGER NOT NULL DEFAULT 0)""",
        """CREATE TABLE tg_outbox (
            id TEXT PRIMARY KEY,
            chat_id INTEGER NOT NULL,
            kind TEXT NOT NULL,                    -- text | voice
            body TEXT NOT NULL,                    -- text, or the voice id
            ref TEXT,                              -- message / voice id this forwards
            state TEXT NOT NULL,                   -- QUEUED | SENDING | SENT | FAILED | UNCERTAIN | EXPIRED
            attempts INTEGER NOT NULL DEFAULT 0,
            next_attempt_at REAL, created_at REAL NOT NULL, updated_at REAL NOT NULL, expires_at REAL,
            tg_message_id INTEGER, error TEXT NOT NULL DEFAULT '')""",
        "CREATE INDEX tg_outbox_state ON tg_outbox(state)",
        """CREATE TABLE live_locations (
            station_id TEXT NOT NULL, chat_id INTEGER NOT NULL,
            message_id INTEGER,                    -- Telegram's id of the live location message
            started_at REAL, expires_at REAL, last_edit_at REAL,
            last_lat REAL, last_lon REAL, last_fix_rx REAL,
            state TEXT NOT NULL DEFAULT 'idle',    -- idle | live | stopped | expired | error
            error TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (station_id, chat_id))""",
        """CREATE TABLE kv (key TEXT PRIMARY KEY, value TEXT NOT NULL)""",
        """CREATE TABLE events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, level TEXT NOT NULL,
            kind TEXT NOT NULL, message TEXT NOT NULL, data TEXT NOT NULL DEFAULT '{}')""",
        "CREATE INDEX events_at ON events(at)",
    ],
    2: [
        """CREATE TABLE connectivity (
            id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, target TEXT NOT NULL,
            ok INTEGER NOT NULL, latency_ms REAL, detail TEXT NOT NULL DEFAULT '')""",
        "CREATE INDEX connectivity_at ON connectivity(at)",
        """CREATE TABLE metrics (
            at REAL PRIMARY KEY, cpu_pct REAL, mem_pct REAL, temp_c REAL, disk_free_mb REAL,
            rss_mb REAL, db_mb REAL, queue_depth INTEGER)""",
    ],
    3: [
        "ALTER TABLE stations ADD COLUMN last_message_at REAL",
        "ALTER TABLE voice ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0",
    ],
    4: [
        # every transmission (also simulated ones), so the hourly budgets survive a restart
        """CREATE TABLE tx_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, airtime_s REAL NOT NULL, kind TEXT NOT NULL,
            ref TEXT, ok INTEGER NOT NULL, simulated INTEGER NOT NULL)""",
        "CREATE INDEX tx_log_at ON tx_log(at)",
        # 0 = urgent, 5 = normal (lower first)
        "ALTER TABLE messages ADD COLUMN priority INTEGER NOT NULL DEFAULT 5",
    ],
    5: [
        # G16 autonomous sessions: who started one, under which terms, how and why it ended
        """CREATE TABLE autonomy_sessions (
            id TEXT PRIMARY KEY, started_at REAL NOT NULL, planned_end_at REAL NOT NULL, ended_at REAL,
            end_reason TEXT, by TEXT NOT NULL, ended_by TEXT, source TEXT, terms TEXT, identity TEXT,
            tx INTEGER NOT NULL DEFAULT 0, tx_failed INTEGER NOT NULL DEFAULT 0, airtime_s REAL NOT NULL DEFAULT 0,
            voice INTEGER NOT NULL DEFAULT 0, held INTEGER NOT NULL DEFAULT 0, simulated INTEGER NOT NULL DEFAULT 1,
            detail TEXT)""",
    ],
    6: [
        # RC2.3 C3: every accepted Legacy Location v1 / Directed Location D1 / Directed Device Telemetry DT1 report,
        # with the raw packet, the path it came by and what is known of its times and RSSI (m17link_vgw.rc23)
        """CREATE TABLE rc23_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT, rx_time REAL NOT NULL, src TEXT NOT NULL, dst TEXT NOT NULL,
            path TEXT NOT NULL, kind TEXT NOT NULL, vd_id INTEGER NOT NULL, crc INTEGER NOT NULL, raw TEXT NOT NULL,
            fix_age_s REAL, fix_age_older INTEGER, fix_time_latest REAL, fields TEXT NOT NULL,
            local_rssi_dbm REAL, local_snr_db REAL, local_level_dbfs REAL,
            remote_rssi_dbm REAL, remote_rssi_scope TEXT, remote_rssi_age_s REAL,
            field_station INTEGER NOT NULL DEFAULT 0, simulated INTEGER NOT NULL DEFAULT 0)""",
        "CREATE INDEX rc23_reports_src ON rc23_reports(src, rx_time)",
        "CREATE INDEX rc23_reports_dup ON rc23_reports(src, vd_id, crc)",
        # how a stored position's fix_time was obtained: NULL (as before C3: the sender's or none),
        # 'd1_upper_bound' (reception time minus the D1 fix age: the LATEST possible fix time)
        "ALTER TABLE positions ADD COLUMN fix_time_kind TEXT",
        "ALTER TABLE positions ADD COLUMN rc23_report_id INTEGER",
    ],
    7: [
        # RC2.3 C5: how a stored level was obtained ('estimated', 'calibrated', NULL: not stated) and when it was measured
        "ALTER TABLE stations ADD COLUMN rssi_basis TEXT",
        "ALTER TABLE positions ADD COLUMN rssi_basis TEXT",
        "ALTER TABLE rc23_reports ADD COLUMN local_rssi_basis TEXT",
        "ALTER TABLE rc23_reports ADD COLUMN local_rssi_at REAL",
    ],
    8: [
        # whose consent a waiting Telegram entry needs, asked again when it is sent: "switch:STATION,..." (S8-21)
        "ALTER TABLE tg_outbox ADD COLUMN about TEXT NOT NULL DEFAULT ''",
    ],
}


class SchemaTooNew(RuntimeError):
    pass


def new_id() -> str:
    return uuid.uuid4().hex


class Database:
    def __init__(self, path: str):
        self.path = path
        self.lock = threading.RLock()
        self.recovered_from: str | None = None
        d = os.path.dirname(os.path.abspath(path))
        os.makedirs(d, exist_ok=True)
        self.conn = self._open()
        self.closed = False
        self.migrate()

    def _open(self) -> sqlite3.Connection:
        fresh = not os.path.exists(self.path)
        conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None, timeout=10)
        conn.row_factory = sqlite3.Row
        if not fresh:
            try:
                ok = conn.execute("PRAGMA quick_check").fetchone()[0]
            except sqlite3.DatabaseError as e:
                # only a damaged file is set aside. One that is locked or cannot be read now is not: with it would go the stored TX inhibit
                if (getattr(e, "sqlite_errorcode", None) or 0) & 0xFF not in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB):
                    conn.close()
                    raise
                ok = str(e)
            if ok != "ok":
                conn.close()
                aside = f"{self.path}.corrupt-{int(time.time())}"
                os.replace(self.path, aside)
                for ext in ("-wal", "-shm"):
                    if os.path.exists(self.path + ext):
                        os.replace(self.path + ext, aside + ext)
                self.recovered_from = aside
                conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None, timeout=10)
                conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        try:
            os.chmod(self.path, 0o640)
        except OSError:  # pragma: no cover
            pass
        return conn

    # ---- schema ---------------------------------------------------------------------------------------------
    def version(self) -> int:
        with self.lock:
            r = self.conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='meta'").fetchone()
            if not r:
                return 0
            v = self.conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
            return int(v[0]) if v else 0

    def migrate(self, target: int = SCHEMA_VERSION) -> list[int]:
        done = []
        with self.lock:
            cur = self.version()
            if cur > SCHEMA_VERSION:
                raise SchemaTooNew(f"database schema {cur} is newer than this gateway ({SCHEMA_VERSION})")
            for v in range(cur + 1, target + 1):
                self.conn.execute("BEGIN IMMEDIATE")
                try:
                    for sql in MIGRATIONS[v]:
                        self.conn.execute(sql)
                    self.conn.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('schema_version',?)", (str(v),))
                    self.conn.execute("COMMIT")
                except Exception:
                    self.conn.execute("ROLLBACK")
                    raise
                done.append(v)
        return done

    # ---- helpers --------------------------------------------------------------------------------------------
    def execute(self, sql: str, args: tuple | dict = ()) -> sqlite3.Cursor:
        with self.lock:
            return self.conn.execute(sql, args)

    def one(self, sql: str, args: tuple | dict = ()) -> dict | None:
        with self.lock:
            r = self.conn.execute(sql, args).fetchone()
            return dict(r) if r else None

    def all(self, sql: str, args: tuple | dict = ()) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def scalar(self, sql: str, args: tuple | dict = ()):
        with self.lock:
            r = self.conn.execute(sql, args).fetchone()
            return r[0] if r else None

    def insert(self, table: str, row: dict, or_ignore: bool = False) -> int:
        cols = ",".join(row)
        qs = ",".join("?" for _ in row)
        verb = "INSERT OR IGNORE" if or_ignore else "INSERT"
        with self.lock:
            cur = self.conn.execute(f"{verb} INTO {table} ({cols}) VALUES ({qs})", tuple(row.values()))
            return cur.rowcount

    def update(self, table: str, key: str, key_value, fields: dict) -> int:
        if not fields:
            return 0
        sets = ",".join(f"{k}=?" for k in fields)
        with self.lock:
            return self.conn.execute(f"UPDATE {table} SET {sets} WHERE {key}=?",
                                     (*fields.values(), key_value)).rowcount

    def tx(self):
        """``with db.tx():`` - one immediate transaction."""
        db = self

        class _Tx:
            def __enter__(self):
                db.lock.acquire()
                db.conn.execute("BEGIN IMMEDIATE")

            def __exit__(self, et, ev, tb):
                try:
                    db.conn.execute("ROLLBACK" if et else "COMMIT")
                finally:
                    db.lock.release()
                return False

        return _Tx()

    # ---- kv ---------------------------------------------------------------------------------------------------
    def kv_get(self, key: str, default=None):
        r = self.one("SELECT value FROM kv WHERE key=?", (key,))
        return json.loads(r["value"]) if r else default

    def kv_set(self, key: str, value) -> None:
        self.execute("INSERT OR REPLACE INTO kv(key,value) VALUES(?,?)", (key, json.dumps(value)))

    def kv_set_durable(self, key: str, value) -> None:
        """For what must survive a power cut right after: written through, not only to the log."""
        with self.lock:
            self.conn.execute("PRAGMA synchronous=FULL")
            try:
                self.kv_set(key, value)
            finally:
                self.conn.execute("PRAGMA synchronous=NORMAL")

    # ---- maintenance ----------------------------------------------------------------------------------------
    def size_mb(self) -> float:
        tot = 0
        for ext in ("", "-wal"):
            try:
                tot += os.path.getsize(self.path + ext)
            except OSError:
                pass
        return tot / 1e6

    def used_mb(self) -> float:
        """What the rows need. Deleting makes free pages, not a smaller file; SQLite uses them again."""
        with self.lock:
            page, n, free = (self.conn.execute(f"PRAGMA {p}").fetchone()[0] for p in ("page_size", "page_count", "freelist_count"))
        return page * (n - free) / 1e6

    def backup(self, dest: str) -> str:
        with self.lock:
            out = sqlite3.connect(dest)
            try:
                self.conn.backup(out)
            finally:
                out.close()
        return dest

    def checkpoint(self) -> None:
        with self.lock:
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def close(self) -> None:
        with self.lock:
            try:
                self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except sqlite3.Error:  # pragma: no cover
                pass
            self.conn.close()
            self.closed = True

    def reopen(self) -> None:
        """Open the file again after ``close()`` (a Gateway that is started again in the same process)."""
        with self.lock:
            if self.closed:
                self.conn = self._open()
                self.closed = False
                self.migrate()

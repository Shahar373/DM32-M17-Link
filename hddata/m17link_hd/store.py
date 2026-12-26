# SPDX-License-Identifier: MIT
"""Durable state of one HD DATA station: outgoing journal, inbox, finished transfers and partial ones. One SQLite file, or ":memory:".

Rules:
  * an outgoing transfer is written before its burst leaves;
  * a received object, the note that it is finished and the end of its partial are ONE transaction, and only then is COMPLETE reported;
  * times that decide something are the station's uptime, summed over restarts. It never runs ahead of real time, so a receiver claims less
    memory than it has, never more. Wall-clock times are for display;
  * ``keep_positions`` false (fp31.location-policy, storing off): no coordinate is written. Positions, sent or received, are in memory only and gone
    after a restart; the note that one was here stays. It is asked with the sender's address for a received one (a station may have said no for
    itself), without one for a sent one."""
from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3

from . import arq, objects

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value REAL NOT NULL);
CREATE TABLE IF NOT EXISTS outgoing(id INTEGER PRIMARY KEY AUTOINCREMENT, object_id INTEGER, peer INTEGER, kind INTEGER, data BLOB, mcs INTEGER, session INTEGER,
  state TEXT, sender TEXT, air_s REAL DEFAULT 0, created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS inbox(id INTEGER PRIMARY KEY AUTOINCREMENT, src INTEGER, object_id INTEGER, digest BLOB, kind INTEGER, data BLOB, received REAL,
  copies INTEGER DEFAULT 1, UNIQUE(src, object_id, digest));
CREATE TABLE IF NOT EXISTS done(src INTEGER, session INTEGER, crc INTEGER, t REAL, PRIMARY KEY(src, session, crc));
CREATE TABLE IF NOT EXISTS partial(src INTEGER, session INTEGER, crc INTEGER, size INTEGER, mcs INTEGER, t REAL, PRIMARY KEY(src, session, crc));
CREATE TABLE IF NOT EXISTS partial_frame(src INTEGER, session INTEGER, crc INTEGER, block INTEGER, i INTEGER, data BLOB, PRIMARY KEY(src, session, crc, block, i));
"""
SCHEMA_VERSION = 1
KEEP_OUTGOING, KEEP_INBOX = 500, 1000
QUEUED, HELD = "QUEUED", "HELD"                          # before the first burst; HELD: found after a restart, the operator must release it


SMALL = 200                                              # bytes; no position is larger. What an unfinished one is, nobody knows yet


class StoreError(RuntimeError):
    pass


class Store:
    def __init__(self, path=":memory:", wall=lambda: 0.0, keep_positions=lambda src=None: True):
        self.keep_positions, self._held = keep_positions, {}      # inbox id -> a received position that is not on disk
        self.db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.wall = wall
        v = self.db.execute("PRAGMA user_version").fetchone()[0]
        if v not in (0, SCHEMA_VERSION):
            raise StoreError(f"HD DATA store has schema {v}; this program knows {SCHEMA_VERSION}. The file was not changed.")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript(SCHEMA)
        self.db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        self.base = self.up = self._meta("uptime", 0.0)
        self._limits = arq.Limits()

    def close(self):
        self.db.close()

    def _meta(self, k, default):
        r = self.db.execute("SELECT value FROM meta WHERE key=?", (k,)).fetchone()
        return r[0] if r else default

    def _set(self, k, v):
        self.db.execute("INSERT INTO meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, v))

    def tick(self, up):
        """The station's uptime, written with whatever is written next."""
        self.up = max(self.up, up)

    def _tx(self):
        return _Transaction(self)

    # ---- outgoing -----------------------------------------------------------------------------------------------------
    def next_session(self) -> int:
        with self._tx():
            n = (int(self._meta("session", secrets.randbelow(1 << 16))) + 1) & 0xFFFF
            self._set("session", n)
        return n

    def add_outgoing(self, peer, obj: objects.Object, mcs, session) -> int:
        with self._tx():
            now = self.wall()
            data = b"" if obj.kind == objects.POSITION and not self.keep_positions() else obj.pack()
            i = self.db.execute("INSERT INTO outgoing(object_id,peer,kind,data,mcs,session,state,created,updated) VALUES(?,?,?,?,?,?,?,?,?)",
                                (obj.object_id, peer, obj.kind, data, mcs, session, QUEUED, now, now)).lastrowid
            self.db.execute("DELETE FROM outgoing WHERE id<=? AND state IN ('DELIVERED','REJECTED','CANCELLED','INTERRUPTED','UNKNOWN')", (i - KEEP_OUTGOING,))
        return i

    def save_outgoing(self, i, state, sender: dict | None, air_s):
        with self._tx():
            self.db.execute("UPDATE outgoing SET state=?,sender=?,air_s=?,updated=? WHERE id=?",
                            (state, sender and json.dumps(sender), air_s, self.wall(), i))

    def outgoing(self):
        cur = self.db.execute("SELECT id,object_id,peer,kind,data,mcs,session,state,sender,air_s,created,updated FROM outgoing ORDER BY id")
        names = [c[0] for c in cur.description]
        return [dict(zip(names, r)) | {"sender": json.loads(r[8]) if r[8] else None} for r in cur]

    # ---- incoming -----------------------------------------------------------------------------------------------------
    def attach(self, rx: arq.Receiver, limits: arq.Limits):
        """Give a new receiver what earlier runs left."""
        self._limits = limits
        rx.store = self
        rx.memory_from = self._meta("memory_from", 0.0)
        rx.done = {tuple(r[:3]): r[3] for r in self.db.execute("SELECT src,session,crc,t FROM done ORDER BY t, rowid")}
        for *k, size, mcs, t in self.db.execute("SELECT src,session,crc,size,mcs,t FROM partial").fetchall():
            p = rx.partials[tuple(k)] = arq.Partial(tuple(k), size, mcs, t)
            for b, i, d in self.db.execute("SELECT block,i,data FROM partial_frame WHERE src=? AND session=? AND crc=?", k):
                p.blocks.setdefault(b, {})[i] = d
                p.held += len(d)

    def partial_add(self, p: arq.Partial, block, new: dict):
        if p.size <= SMALL and not self.keep_positions(p.key[0]):
            return
        with self._tx():
            self.db.execute("INSERT INTO partial VALUES(?,?,?,?,?,?) ON CONFLICT DO UPDATE SET t=excluded.t", (*p.key, p.size, p.mcs, p.t))
            self.db.executemany("INSERT OR IGNORE INTO partial_frame VALUES(?,?,?,?,?,?)", [(*p.key, block, i, d) for i, d in new.items()])

    def _forget_partial(self, key):
        for t in ("partial", "partial_frame"):
            self.db.execute(f"DELETE FROM {t} WHERE src=? AND session=? AND crc=?", key)

    def partial_drop(self, key):
        with self._tx():
            self._forget_partial(key)

    def deliver(self, key, obj: objects.Object, data: bytes) -> int | None:
        """Store a checked object -> its inbox id, or None when this object was already here under another transfer."""
        with self._tx():
            digest = hashlib.sha256(data).digest()
            old = self.db.execute("SELECT id FROM inbox WHERE src=? AND object_id=? AND digest=?", (key[0], obj.object_id, digest)).fetchone()
            hold = obj.kind == objects.POSITION and not self.keep_positions(key[0])
            if old:
                self.db.execute("UPDATE inbox SET copies=copies+1 WHERE id=?", old)
                i = None
            else:
                i = self.db.execute("INSERT INTO inbox(src,object_id,digest,kind,data,received) VALUES(?,?,?,?,?,?)",
                                    (key[0], obj.object_id, digest, obj.kind, None if hold else data, self.wall())).lastrowid
            self.db.execute("INSERT OR REPLACE INTO done VALUES(?,?,?,?)", (*key, self.up))
            extra = self.db.execute("SELECT src,session,crc,t FROM done ORDER BY t DESC, rowid DESC LIMIT -1 OFFSET ?", (self._limits.remember,)).fetchall()
            if extra:
                self.db.executemany("DELETE FROM done WHERE src=? AND session=? AND crc=?", [r[:3] for r in extra])
                self._set("memory_from", max(self._meta("memory_from", 0.0), max(r[3] for r in extra)))
            self._forget_partial(key)
        if hold and i is not None:
            self._held[i] = data
        return i

    def inbox_full(self):
        return self.db.execute("SELECT COUNT(*) FROM inbox WHERE data IS NOT NULL").fetchone()[0] + len(self._held) >= KEEP_INBOX

    def inbox(self):
        return [{"id": r[0], "src": r[1], "object_id": r[2], "kind": r[3], "data": self._held.get(r[0], r[4]), "received": r[5], "copies": r[6]}
                for r in self.db.execute("SELECT id,src,object_id,kind,data,received,copies FROM inbox ORDER BY id")
                if r[4] is not None or r[0] in self._held]

    def inbox_delete(self, i) -> bool:
        """The content goes; the note that this object was here stays, so a repeat is not shown as new."""
        if self._held.pop(i, None) is not None:
            return True
        with self._tx():
            return self.db.execute("UPDATE inbox SET data=NULL WHERE id=? AND data IS NOT NULL", (i,)).rowcount == 1


class _Transaction:
    def __init__(self, s):
        self.s = s

    def __enter__(self):
        self.s.db.execute("BEGIN IMMEDIATE")

    def __exit__(self, exc, *_):
        if exc is None:
            try:
                self.s._set("uptime", self.s.up)
                self.s.db.execute("COMMIT")
                return
            except sqlite3.Error:
                if self.s.db.in_transaction:
                    self.s.db.execute("ROLLBACK")
                raise
        if self.s.db.in_transaction:
            self.s.db.execute("ROLLBACK")

# SPDX-License-Identifier: MIT
"""Experiments and records in ``lab.sqlite3``. Records are kept as their canonical JSON plus the columns a query
needs. ``(experiment_id, event_id)`` is unique: a repeat is a duplicate, a different content under the same id is a
conflict (the first stays). Bounded by ``max_records`` per experiment, ``max_bytes`` of data and ``min_free_bytes``
of disk. Nothing is ever deleted to make room: a full store refuses new records, and only ``purge`` (asked for, ended
experiments only) removes old ones."""
from __future__ import annotations

import json
import shutil
import sqlite3
import threading
from pathlib import Path
from typing import Iterator, Optional

from m17link.telemetry import measure as M

SCHEMA_VERSION = 1
MAX_RECORDS = 100_000                  # per experiment
MAX_BYTES = 256 * 1024 * 1024          # data in this database, all experiments
MIN_FREE_BYTES = 512 * 1024 * 1024     # recording never takes the disk below this: the gateway needs it
ID_MAX = 64


class LabError(ValueError):
    def __init__(self, code: str, detail: str, status: int = 422):
        super().__init__(detail)
        self.code, self.detail, self.status = code, detail, status


class LabStore:
    def __init__(self, path: str | Path, max_records: int = MAX_RECORDS, max_bytes: int = MAX_BYTES,
                 min_free_bytes: int = MIN_FREE_BYTES, free_bytes=None, may_store_position=None):
        """``may_store_position(callsign)``: may a coordinate of this station be written (location policy, C13)?"""
        self.may_store_position = may_store_position or (lambda _c: True)
        self.path = str(path)
        self.quarantined: dict = {}          # experiment -> stored records the last read had to skip
        self.max_records, self.max_bytes, self.min_free_bytes = max_records, max_bytes, min_free_bytes
        self._free = free_bytes or (lambda: shutil.disk_usage(Path(self.path).resolve().parent).free)
        self._lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        v = self.db.execute("PRAGMA user_version").fetchone()[0]
        if v > SCHEMA_VERSION:
            self.db.close()
            raise LabError("schema_too_new", f"lab database schema {v} is newer than this program", 500)
        self.db.executescript(
            "CREATE TABLE IF NOT EXISTS experiments (id TEXT PRIMARY KEY, created REAL NOT NULL, ended REAL,"
            " meta TEXT NOT NULL);"
            "CREATE TABLE IF NOT EXISTS records (experiment_id TEXT NOT NULL, event_id TEXT NOT NULL,"
            " utc REAL NOT NULL, observer TEXT NOT NULL, link TEXT NOT NULL, type TEXT NOT NULL, doc TEXT NOT NULL,"
            " PRIMARY KEY (experiment_id, event_id));"
            "CREATE INDEX IF NOT EXISTS records_time ON records (experiment_id, utc);"
            "CREATE INDEX IF NOT EXISTS records_type ON records (experiment_id, type, utc);")
        self.db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        # views read on a connection of their own (WAL): a long read never holds up the recorder's writes
        self._read_lock = threading.RLock()
        self.rdb = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)

    def close(self) -> None:
        with self._lock, self._read_lock:
            self.rdb.close()
            self.db.close()

    # ---- experiments ----------------------------------------------------------------------------------------------
    def create(self, exp_id: str, created: float, meta: dict) -> None:
        if not exp_id or len(exp_id) > ID_MAX or not all(c.isalnum() or c in "-_." for c in exp_id):
            raise LabError("bad_id", "experiment id: 1-64 letters, digits, - _ .")
        with self._lock:
            try:
                self.db.execute("INSERT INTO experiments (id, created, meta) VALUES (?,?,?)",
                                (exp_id, created, json.dumps(meta, ensure_ascii=False)))
            except sqlite3.IntegrityError:
                raise LabError("exists", "an experiment with this id already exists", 409) from None

    def get(self, exp_id: str) -> dict:
        with self._read_lock:
            r = self.rdb.execute("SELECT id, created, ended, meta FROM experiments WHERE id=?", (exp_id,)).fetchone()
        if r is None:
            raise LabError("not_found", "no such experiment", 404)
        return {"id": r[0], "created": r[1], "ended": r[2], "meta": json.loads(r[3])}

    def list(self) -> list[dict]:
        with self._read_lock:
            rows = self.rdb.execute(
                "SELECT e.id, e.created, e.ended, e.meta, COUNT(r.event_id), MIN(r.utc), MAX(r.utc)"
                " FROM experiments e LEFT JOIN records r ON r.experiment_id = e.id"
                " GROUP BY e.id ORDER BY e.created DESC").fetchall()
        return [{"id": r[0], "created": r[1], "ended": r[2], "meta": json.loads(r[3]), "records": r[4],
                 "from": r[5], "to": r[6]} for r in rows]

    def end(self, exp_id: str, at: float) -> None:
        self.get(exp_id)
        with self._lock:
            self.db.execute("UPDATE experiments SET ended=? WHERE id=? AND ended IS NULL", (at, exp_id))

    def reopen(self, exp_id: str) -> None:
        self.get(exp_id)
        with self._lock:
            self.db.execute("UPDATE experiments SET ended=NULL WHERE id=?", (exp_id,))

    def delete(self, exp_id: str) -> None:
        self.get(exp_id)
        with self._lock:
            self.db.execute("DELETE FROM records WHERE experiment_id=?", (exp_id,))
            self.db.execute("DELETE FROM experiments WHERE id=?", (exp_id,))

    # ---- storage --------------------------------------------------------------------------------------------------
    def used_bytes(self) -> int:
        """Bytes of live data (pages freed by a delete are reused, so they do not count)."""
        with self._lock:
            page = self.db.execute("PRAGMA page_size").fetchone()[0]
            pages = self.db.execute("PRAGMA page_count").fetchone()[0]
            free = self.db.execute("PRAGMA freelist_count").fetchone()[0]
        return (pages - free) * page

    def storage(self) -> dict:
        used, free = self.used_bytes(), self._free()
        full = "database_limit" if used >= self.max_bytes else "disk_low" if free < self.min_free_bytes else None
        return {"used_bytes": used, "max_bytes": self.max_bytes, "free_disk_bytes": free,
                "min_free_bytes": self.min_free_bytes, "max_records_per_experiment": self.max_records, "full": full}

    def count(self, exp_id: str) -> int:
        with self._read_lock:
            return self.rdb.execute("SELECT COUNT(*) FROM records WHERE experiment_id=?", (exp_id,)).fetchone()[0]

    def purge(self, older_than: float, *, apply: bool = False) -> dict:
        """Ended experiments that ended before ``older_than``. A dry run unless ``apply``."""
        with self._lock:
            ids = [r[0] for r in self.db.execute(
                "SELECT id FROM experiments WHERE ended IS NOT NULL AND ended < ? ORDER BY ended", (older_than,))]
            records = sum(self.count(i) for i in ids)
            if apply:
                for i in ids:
                    self.delete(i)
        return {"experiments": ids, "records": records, "applied": apply}

    # ---- records --------------------------------------------------------------------------------------------------
    def add(self, records: list[M.Record]) -> dict:
        out = {"added": 0, "duplicate": 0, "conflict": 0, "out_of_order": 0, "refused_full": 0,
               "positions_withheld": 0}
        if not records:
            return out
        if self.storage()["full"]:
            out["refused_full"] = len(records)
            return out
        with self._lock:
            newest: dict = {}
            count: dict = {}
            self.db.execute("BEGIN")
            try:
                for r in records:
                    if r.position is not None and r.position.lat is not None \
                            and not self.may_store_position(r.callsign or ""):
                        r = M.without_coordinates(r)
                        out["positions_withheld"] += 1
                    k = (r.experiment_id, r.observer)
                    if k not in newest:
                        newest[k] = self.db.execute(
                            "SELECT MAX(utc) FROM records WHERE experiment_id=? AND observer=?", k).fetchone()[0] or 0
                    if r.experiment_id not in count:
                        count[r.experiment_id] = self.db.execute(
                            "SELECT COUNT(*) FROM records WHERE experiment_id=?", (r.experiment_id,)).fetchone()[0]
                    doc = r.to_json()
                    old = self.db.execute("SELECT doc FROM records WHERE experiment_id=? AND event_id=?",
                                          (r.experiment_id, r.event_id)).fetchone()
                    if old is not None:
                        out["duplicate" if old[0] == doc or _same_but_position(old[0], r) else "conflict"] += 1
                        continue
                    if count[r.experiment_id] >= self.max_records:
                        out["refused_full"] += 1
                        continue
                    if r.utc < newest[k]:
                        out["out_of_order"] += 1
                    newest[k] = max(newest[k], r.utc)
                    self.db.execute("INSERT INTO records VALUES (?,?,?,?,?,?,?)",
                                    (r.experiment_id, r.event_id, r.utc, r.observer, r.link, r.type, doc))
                    count[r.experiment_id] += 1
                    out["added"] += 1
                self.db.execute("COMMIT")
            except BaseException:
                self.db.execute("ROLLBACK")
                raise
        return out

    def records(self, exp_id: str, *, since: Optional[float] = None, until: Optional[float] = None,
                type: Optional[str] = None, link: Optional[str] = None, limit: Optional[int] = None,
                newest: bool = False) -> Iterator[M.Record]:
        """Time order. ``limit`` with ``newest`` keeps the latest ones."""
        sql = "SELECT doc FROM records WHERE experiment_id=?"
        args: list = [exp_id]
        for cond, v in (("utc >= ?", since), ("utc <= ?", until), ("type = ?", type), ("link = ?", link)):
            if v is not None:
                sql += f" AND {cond}"
                args.append(v)
        sql += f" ORDER BY utc {'DESC' if newest else 'ASC'}, observer, event_id"
        if limit is not None:
            sql += " LIMIT ?"
            args.append(limit)
        with self._read_lock:
            rows = self.rdb.execute(sql, args).fetchall()
        if newest:
            rows.reverse()
        return self._valid(exp_id, rows)

    def _valid(self, exp_id: str, rows: list) -> Iterator[M.Record]:
        """A stored record this program cannot read (written before a rule, or damaged) is left where it is, skipped
        and counted: it must not take the rest of the experiment with it."""
        bad = 0
        for r in rows:
            try:
                yield M.from_dict(json.loads(r[0]))
            except (ValueError, RecursionError):
                bad += 1
        self.quarantined[exp_id] = bad


def _same_but_position(stored: str, r: M.Record) -> bool:
    """The same report again after the storing switch was changed is a repeat, not a contradiction."""
    try:
        old = M.from_dict(json.loads(stored))
    except (ValueError, RecursionError):
        return False
    if not (M.not_stored(old.position) or M.not_stored(r.position)):
        return False
    return M.without_coordinates(old) == M.without_coordinates(r)

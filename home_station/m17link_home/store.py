# SPDX-License-Identifier: MIT
"""Writes normalized adapter records into the home station database: messages, forwarding updates, the station
directory and receiver events. Everything from one poll goes in one transaction with the adapter's read position.

Duplicates: a message is identified by (source, ext_id), so reading a log again never stores it twice. The same text
from the same station heard again within DUP_WINDOW_S (two receivers, or a repeat on air) is stored and marked
`duplicate_of` the first copy: it is shown, never hidden, and never counted twice in the directory.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json

from m17link.location_policy import withhold

from .adapters.base import FWD_FORWARDED, FWD_INTERRUPTED, FWD_PENDING, FWD_RANK, FWD_RETRYING, FWD_UNCERTAIN
from .db import new_id, utc_before, utcnow

DUP_WINDOW_S = 10

MESSAGE_COLS = ("source", "ext_id", "session", "receiver", "src", "dst", "can", "text", "format", "label", "validation",
                "received_at", "level_dbfs", "above_floor_db", "frequency_hz", "rssi_dbm", "fwd_state", "fwd_detail")


def _window(at: str) -> tuple[str, str]:
    try:
        t = dt.datetime.strptime(at, "%Y-%m-%dT%H:%M:%S.%fZ")
    except (TypeError, ValueError):
        return utc_before(DUP_WINDOW_S), utcnow()
    f = "%Y-%m-%dT%H:%M:%S.%f"
    return ((t - dt.timedelta(seconds=DUP_WINDOW_S)).strftime(f)[:-3] + "Z", at)


def _dedup_key(src: str, text: str, fmt: str) -> str:
    return hashlib.sha256(f"{src.upper()}|{fmt}|{text}".encode()).hexdigest()[:32]


def apply(c, records: list[dict], events_ok: bool = True, keep_location=lambda r: True) -> dict:
    """``keep_location(record)`` false (location switch 2 off): the report is noted without its coordinates.
    Apply records on an open transaction `c`. Returns what changed (for the event bus)."""
    out = {"messages": [], "forwarding": [], "events": [], "stations": set(), "locations": []}
    for r in records:
        t = r.get("type")
        if t == "message":
            m = _message(c, r)
            if m:
                out["messages"].append(m)
                out["stations"].add(m["src"])
        elif t == "forwarding":
            f = _forwarding(c, r)
            if f:
                out["forwarding"].append(f)
        elif t == "session_interrupted":
            n = c.execute("UPDATE messages SET fwd_state = ?, fwd_detail = ?, updated_at = ? WHERE source = ? AND "
                          "session = ? AND fwd_state IN (?, ?)",
                          (FWD_INTERRUPTED, "the receiver stopped unexpectedly (crash or power loss) while it was "
                           "queued for Telegram: NOT forwarded, and not retried automatically (that could send it "
                           "twice)", utcnow(), r["source"], r["session"], FWD_PENDING, FWD_RETRYING)).rowcount
            if n:
                ids = [x[0] for x in c.execute("SELECT id FROM messages WHERE source = ? AND session = ? AND fwd_state "
                                               "= ?", (r["source"], r["session"], FWD_INTERRUPTED)).fetchall()]
                out["forwarding"] += [{"id": i, "fwd_state": FWD_INTERRUPTED} for i in ids]
                ev = {"at": utcnow(), "level": "error", "component": "receiver", "kind": "session_interrupted",
                      "text": f"receiver session {r['session']} ended without a clean stop: {n} message(s) were not "
                              "forwarded to Telegram", "data": json.dumps({"session": r["session"], "messages": n})}
                c.execute("INSERT INTO events (at, level, component, kind, text, data) VALUES (?,?,?,?,?,?)",
                          tuple(ev.values()))
                out["events"].append(ev)
            elif not c.execute("SELECT 1 FROM events WHERE kind = 'session_interrupted' AND data LIKE ?",
                               (f'%"session": "{r["session"]}"%',)).fetchone():
                # once per session, also across station restarts (the adapter's memory of it is not persistent)
                ev = {"at": utcnow(), "level": "warning", "component": "receiver", "kind": "session_interrupted",
                      "text": f"receiver session {r['session']} ended without a clean stop (crash, kill or power "
                              "loss); no message was waiting for Telegram",
                      "data": json.dumps({"session": r["session"], "messages": 0})}
                c.execute("INSERT INTO events (at, level, component, kind, text, data) VALUES (?,?,?,?,?,?)",
                          tuple(ev.values()))
                out["events"].append(ev)
        elif t == "event":
            if not events_ok and r.get("level") == "info":
                continue
            ev = {"at": r.get("at") or utcnow(), "level": r["level"], "component": r["component"], "kind": r["kind"],
                  "text": r["text"][:2000], "data": json.dumps(r.get("data") or {}, ensure_ascii=False,
                                                               default=str)[:8000]}
            c.execute("INSERT INTO events (at, level, component, kind, text, data) VALUES (?,?,?,?,?,?)",
                      tuple(ev.values()))
            out["events"].append(ev)
        elif t == "location" and r.get("live"):
            continue                                 # for the station's memory only
        elif t == "location":
            loc = _location(c, r, keep_location(r))
            if loc:
                out["locations"].append(loc)
                out["stations"].add(loc["callsign"])
        elif t == "station":
            c.execute("INSERT INTO stations (callsign) VALUES (?) ON CONFLICT(callsign) DO NOTHING", (r["callsign"],))
            c.execute("UPDATE stations SET battery_mv = COALESCE(?, battery_mv), battery_pct = COALESCE(?, "
                      "battery_pct), battery_at = ? WHERE callsign = ?",
                      (r.get("battery_mv"), r.get("battery_pct") if r.get("battery_pct") not in (255,) else None,
                       r.get("at") or utcnow(), r["callsign"]))
            out["stations"].add(r["callsign"])
    return out


def _location(c, r: dict, keep: bool = True) -> dict | None:
    """Phase 16 IR-8: one location report. A repeat (same source and id) is ignored. The station's last position
    moves only forward in received time (reports can be read out of order), and only to a valid position: a report
    without a fix is kept in the history but never replaces a position."""
    cs = str(r.get("callsign", "")).strip().upper()
    if not cs or not r.get("ext_id"):
        return None
    if not keep:
        r = withhold(r) | {"event": withhold(r.get("event") or {}) | {"position_withheld": True}}
    lat, lon = r.get("latitude"), r.get("longitude")
    ok = lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180
    row = {"id": new_id(), "source": r["source"], "ext_id": str(r["ext_id"]), "session": r.get("session", ""),
           "callsign": cs, "latitude": lat if ok else None, "longitude": lon if ok else None,
           "fix_valid": int(bool(r.get("fix_valid")) and ok), "position_source": r.get("position_source"),
           "fix_time": r.get("fix_time"), "received_at": r["received_at"], "protocol": r.get("protocol", ""),
           "label": str(r.get("label") or "LIVE").upper(),
           "event": json.dumps(r.get("event") or {}, ensure_ascii=False, default=str)[:4000]}
    cur = c.execute("INSERT OR IGNORE INTO locations (%s) VALUES (%s)" % (",".join(row), ",".join("?" * len(row))),
                    tuple(row.values()))
    if cur.rowcount == 0:
        return None
    c.execute("INSERT INTO stations (callsign) VALUES (?) ON CONFLICT(callsign) DO NOTHING", (cs,))
    if ok:
        c.execute("UPDATE stations SET loc_lat = ?, loc_lon = ?, loc_fix_valid = ?, loc_source = ?, loc_fix_time = ?, "
                  "loc_at = ? WHERE callsign = ? AND (loc_at IS NULL OR loc_at <= ?)",
                  (lat, lon, row["fix_valid"], row["position_source"], row["fix_time"], row["received_at"], cs,
                   row["received_at"]))
    return {k: row[k] for k in ("id", "callsign", "latitude", "longitude", "fix_valid", "position_source",
                                "fix_time", "received_at", "label")}


def _message(c, r: dict) -> dict | None:
    if c.execute("SELECT 1 FROM messages WHERE source = ? AND ext_id = ?", (r["source"], r["ext_id"])).fetchone():
        return None
    row = {k: r.get(k) for k in MESSAGE_COLS}
    row["fwd_detail"] = row["fwd_detail"] or ""
    row["id"] = new_id()
    row["dedup_key"] = _dedup_key(row["src"], row["text"], row["format"] or "")
    # the window is measured on the messages' own receive times, so a backlog read after a restart is judged the
    # same way as live traffic
    lo, hi = _window(row["received_at"])
    prev = c.execute("SELECT id FROM messages WHERE dedup_key = ? AND received_at >= ? AND received_at <= ? AND "
                     "duplicate_of IS NULL ORDER BY received_at LIMIT 1", (row["dedup_key"], lo, hi)).fetchone()
    row["duplicate_of"] = prev[0] if prev else None
    row["created_at"] = row["updated_at"] = utcnow()
    c.execute(f"INSERT INTO messages ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
    if not row["duplicate_of"]:
        st = r.get("receiver") or r["source"]
        c.execute("INSERT INTO stations (callsign, first_seen) VALUES (?, ?) ON CONFLICT(callsign) DO NOTHING",
                  (row["src"], row["received_at"]))
        cur = c.execute("SELECT labels, best_level_dbfs FROM stations WHERE callsign = ?", (row["src"],)).fetchone()
        labels = set(filter(None, (cur[0] or "").split(","))) | {row["label"]}
        best = cur[1]
        lvl = row["level_dbfs"]
        if lvl is not None and (best is None or lvl > best):
            best = lvl
        c.execute("UPDATE stations SET last_seen = MAX(COALESCE(last_seen, ''), ?), messages = messages + 1, "
                  "last_message = ?, last_receiver = ?, last_level_dbfs = COALESCE(?, last_level_dbfs), "
                  "best_level_dbfs = ?, last_above_floor_db = COALESCE(?, last_above_floor_db), last_rssi_dbm = "
                  "COALESCE(?, last_rssi_dbm), labels = ? WHERE callsign = ?",
                  (row["received_at"], row["text"][:200], st, lvl, best, row["above_floor_db"], row["rssi_dbm"],
                   ",".join(sorted(labels)), row["src"]))
    return row


def _forwarding(c, r: dict) -> dict | None:
    cur = c.execute("SELECT id, fwd_state, fwd_attempts FROM messages WHERE source = ? AND ext_id = ?",
                    (r["source"], r["ext_id"])).fetchone()
    if cur is None:
        return None
    mid, old, attempts = cur
    new = r["state"]
    if FWD_RANK.get(new, 0) < FWD_RANK.get(old, 0):
        return None
    detail = r.get("detail", "")
    if new == FWD_FORWARDED and old == FWD_UNCERTAIN:
        detail = ("Telegram's API accepted a retry after an attempt whose result was unknown: the chat may show it "
                  "twice (the retry is marked as a possible repeat)")
    if new == old and detail == "" and r.get("attempt") is None:
        return None
    att = max(attempts or 0, int(r.get("attempt") or 0))
    c.execute("UPDATE messages SET fwd_state = ?, fwd_detail = ?, fwd_attempts = ?, fwd_at = ?, updated_at = ? "
              "WHERE id = ?", (new, detail[:500], att, r.get("at") or utcnow(), utcnow(), mid))
    return {"id": mid, "fwd_state": new, "fwd_detail": detail}

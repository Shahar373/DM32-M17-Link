# SPDX-License-Identifier: MIT
"""Profile A: the SDR receiver's session logs and the receiver worker's heartbeat, read only.

The SDR receiver (sdr/m17link_sdr) writes one directory per run with events.jsonl (SessionLog). Each decoded message
is a MESSAGE_DECODED event; what the Telegram bridge did with it follows as MESSAGE_ACCEPTED / MESSAGE_FILTERED /
TELEGRAM_QUEUED / TELEGRAM_RETRY / TELEGRAM_UNCERTAIN / TELEGRAM_API_ACCEPTED / TELEGRAM_FAILED with the same msg_id.
This adapter turns those into normalized records. It reads only complete lines, at most READ_MAX bytes per file per
poll (bounded memory however large a log grows), and its read position is stored with the records, so a restart of
the home station neither loses nor repeats a message.

A session whose log has no SESSION_END and which is no longer the newest was interrupted (the worker was killed or
the power went): messages it still had queued for Telegram are reported as `interrupted`. Nobody retries them
automatically; the operator sees them on the dashboard.
"""
from __future__ import annotations

import collections
import datetime as dt
import json
import os
import time

from .. import redact
from .base import (FWD_FAILED, FWD_FILTERED, FWD_FORWARDED, FWD_NOT_CONFIGURED, FWD_PENDING, FWD_RETRYING,
                   FWD_UNCERTAIN, RX_NOT_RESPONDING, RX_NOT_RUNNING, Adapter)

READ_MAX = 512 * 1024
LINES_MAX = 5000
FORMAT_VALIDATION = {"sms": "M17 packet CRC-16 valid", "vd_packet": "M17 packet CRC-16 and VD CRC-16 valid",
                     "vd_stream": "VD CRC-16 valid (trusted stream frames)"}
RX_EVENTS = {
    "SESSION_START": ("info", "receiver session started"),
    "DEVICE": ("info", "receiver opened"),
    "DEVICE_LOST": ("warning", "receiver lost: retrying"),
    "DEVICE_RECONNECTED": ("info", "receiver reconnected"),
    "DEVICE_CHANGED": ("warning", "receiver changed"),
    "IQ_STALLED": ("warning", "IQ stopped arriving"),
    "IQ_RESUMED": ("info", "IQ resumed"),
    "SOURCE_ERROR": ("error", "receiver error"),
    "RETUNED": ("info", "receiver retuned"),
    "DISCONTINUITY": ("info", "samples lost (decoder resynchronised)"),
    "IQ_RECORDING": ("info", "IQ recording started"),
    "SESSION_END": ("info", "receiver session ended"),
}


def iso(t: float) -> str:
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class SdrSessionAdapter(Adapter):
    name = "sdr-worker"
    kind = "sdr"

    def __init__(self, sessions_dir: str, status_file: str, *, stale_after_s: float = 10.0, offsets: dict | None = None,
                 source: str = "sdr"):
        self.sessions_dir, self.status_file, self.stale_after_s = sessions_dir, status_file, stale_after_s
        self.source = source
        self.offsets: dict[str, dict] = dict(offsets or {})     # path -> {"inode", "offset", "lines"}
        self._ended: dict[str, bool] = {}                       # session dir -> its log ends with SESSION_END
        self._reported_interrupted: set[str] = set()
        self.tg_errors: collections.deque = collections.deque(maxlen=50)
        self.tg_counts = collections.Counter()
        self.parse_errors = 0
        self.last_poll = 0.0
        self._device = ""
        self._start_t: dict[str, float] = {}

    # ---- reading ----------------------------------------------------------------------------------------------
    def _sessions(self) -> list[str]:
        try:
            names = sorted(n for n in os.listdir(self.sessions_dir)
                           if os.path.isfile(os.path.join(self.sessions_dir, n, "events.jsonl")))
        except OSError:
            return []
        dirs = [os.path.join(self.sessions_dir, n) for n in names]
        self._forget_missing(set(dirs))
        # oldest first by the time of the log's first line (SESSION_START): names only have one-second resolution
        return sorted(dirs, key=lambda d: (self._t0(d), d))

    def _forget_missing(self, present: set[str]) -> None:
        """Bounded memory on a station that runs for years: drop what is known about pruned session directories."""
        for d in [d for d in self._start_t if d not in present]:
            del self._start_t[d]
        for d in [d for d in self._ended if d not in present]:
            del self._ended[d]
        self._reported_interrupted &= present
        for p in [p for p in self.offsets if os.path.dirname(p) not in present]:
            del self.offsets[p]

    def _t0(self, d: str) -> float:
        t = self._start_t.get(d)
        if t is None:
            t = 0.0
            try:
                with open(os.path.join(d, "events.jsonl"), "rb") as f:
                    first = f.readline(4096)
                if first.endswith(b"\n"):
                    t = float(json.loads(first.decode("utf-8")).get("t") or 0.0)
                    self._start_t[d] = t
            except (OSError, ValueError, UnicodeDecodeError, AttributeError, TypeError):
                pass
        return t

    live = None                                # the simulator's Gate.live, in this process

    def poll(self) -> tuple[list[dict], dict]:
        self.last_poll = time.time()
        hb = self.heartbeat() or {}
        rx = hb.get("receiver") or {}
        if rx.get("device"):
            self._device = f"{rx['device']} via {rx.get('source', '?')}"
        records: list[dict] = []
        cursor: dict[str, dict] = {}
        dirs = self._sessions()
        budget = LINES_MAX
        for i, d in enumerate(dirs):
            path = os.path.join(d, "events.jsonl")
            try:
                st = os.stat(path)
            except OSError:
                continue
            pos = self.offsets.get(path) or {"inode": st.st_ino, "offset": 0, "lines": 0}
            if pos.get("inode") != st.st_ino or st.st_size < pos["offset"]:
                # the file was replaced or truncated: read it again from the start (records are idempotent)
                pos = {"inode": st.st_ino, "offset": 0, "lines": 0}
            if st.st_size > pos["offset"] and budget > 0:
                with open(path, "rb") as f:
                    f.seek(pos["offset"])
                    chunk = f.read(READ_MAX)
                end = chunk.rfind(b"\n")
                if end >= 0:
                    lines = chunk[:end + 1].split(b"\n")[:-1]
                    used = 0
                    for raw in lines:
                        if budget <= 0:
                            break
                        used += len(raw) + 1
                        budget -= 1
                        pos = {"inode": st.st_ino, "offset": pos["offset"] + len(raw) + 1, "lines": pos["lines"] + 1}
                        try:
                            ev = json.loads(raw.decode("utf-8"))
                        except (ValueError, UnicodeDecodeError):
                            self.parse_errors += 1
                            continue
                        if not isinstance(ev, dict):
                            self.parse_errors += 1
                            continue
                        records.extend(self._map(ev, d))
                        if ev.get("event") == "SESSION_END":
                            self._ended[d] = True
                cursor[path] = pos
            # an older session that is fully read and never ended: interrupted
            newest = i == len(dirs) - 1
            fully_read = (cursor.get(path) or pos)["offset"] >= st.st_size
            if not newest and fully_read and d not in self._reported_interrupted:
                if not self._ended.get(d) and not self._ends_cleanly(path, st.st_size):
                    records.append({"type": "session_interrupted", "source": self.source,
                                    "session": os.path.basename(d)})
                self._reported_interrupted.add(d)
        # storing off: positions that are not in the log (positions.py); from the simulator directly, from the worker by its heartbeat
        for ev in self.live() if self.live else hb.get("live_locations") or []:
            if isinstance(ev, dict):
                records.extend(r | {"live": True} for r in self._map(ev, str(ev.get("session", ""))) if r["type"] == "location")
        return records, cursor

    def _ends_cleanly(self, path: str, size: int) -> bool:
        try:
            with open(path, "rb") as f:
                f.seek(max(0, size - 8192))
                tail = f.read().rstrip(b"\n").rsplit(b"\n", 1)[-1]
            return json.loads(tail.decode("utf-8")).get("event") == "SESSION_END"
        except (OSError, ValueError, UnicodeDecodeError, AttributeError):
            return False

    def commit(self, cursor: dict) -> None:
        self.offsets.update(cursor)

    def _map(self, ev: dict, d: str) -> list[dict]:
        name = ev.get("event")
        session = os.path.basename(d)
        t = ev.get("t") if isinstance(ev.get("t"), (int, float)) else time.time()
        mid = ev.get("msg_id")
        base = {"source": self.source, "ext_id": str(mid), "session": session}
        if name == "MESSAGE_DECODED" and mid:
            label = str(ev.get("label") or "LIVE").upper()
            return [{"type": "message", **base, "receiver": self._device, "src": str(ev.get("src", "")),
                     "dst": str(ev.get("dst", "")), "can": ev.get("can"), "text": str(ev.get("text", "")),
                     "format": str(ev.get("kind", "")), "label": label,
                     "validation": FORMAT_VALIDATION.get(ev.get("kind"), "CRC valid"),
                     "received_at": iso(t), "level_dbfs": ev.get("level_dbfs"),
                     "above_floor_db": ev.get("above_floor_db"), "frequency_hz": ev.get("frequency_hz"),
                     "fwd_state": FWD_NOT_CONFIGURED}]
        if name == "LOCATION" and ev.get("loc_id"):
            # Phase 16 IR-8: the receiver's m17link.location.v1 event; never forwarded anywhere from here
            v1 = ev.get("location_v1") if isinstance(ev.get("location_v1"), dict) else {}
            return [{"type": "location", "source": self.source, "ext_id": str(ev["loc_id"]), "session": session,
                     "callsign": str(ev.get("src", "")), "latitude": v1.get("latitude", ev.get("latitude")),
                     "longitude": v1.get("longitude", ev.get("longitude")),
                     "fix_valid": bool(v1.get("fix_valid")) if v1 else False,
                     "position_source": ev.get("position_source"), "fix_time": v1.get("fix_time_utc"),
                     "received_at": iso(t), "protocol": str(ev.get("protocol", "")),
                     "label": str(ev.get("label") or "LIVE").upper(), "event": v1}]
        if name == "MESSAGE_FILTERED" and mid:
            reason = str(ev.get("reason", ""))
            st = FWD_NOT_CONFIGURED if reason == "forwarding is disabled" else FWD_FILTERED
            return [{"type": "forwarding", **base, "state": st, "detail": reason, "at": iso(t)}]
        if name == "TELEGRAM_QUEUED" and mid:
            return [{"type": "forwarding", **base, "state": FWD_PENDING, "detail": "queued for Telegram",
                     "at": iso(t)}]
        if name == "TELEGRAM_UNCERTAIN" and mid:
            self.tg_counts["uncertain"] += 1
            self._tg_error(t, ev.get("error", "timeout"), "timeout")
            return [{"type": "forwarding", **base, "state": FWD_UNCERTAIN, "attempt": ev.get("attempt"),
                     "detail": "an attempt timed out: Telegram may or may not have it; the receiver retries and "
                               "marks the retry as a possible repeat", "at": iso(t)}]
        if name == "TELEGRAM_API_ACCEPTED" and mid:
            self.tg_counts["accepted"] += 1
            self.tg_last_ok = t
            return [{"type": "forwarding", **base, "state": FWD_FORWARDED, "attempt": ev.get("attempt"),
                     "detail": "Telegram's API accepted it (not a read receipt)", "at": iso(t),
                     "latency_s": ev.get("latency_s")}]
        if name == "TELEGRAM_FAILED" and mid:
            reason = str(ev.get("reason", "") or "")
            if "queue full" in reason:
                return [{"type": "forwarding", **base, "state": FWD_PENDING, "detail": reason, "at": iso(t)}]
            if "receiver stopped" in reason:
                return [{"type": "forwarding", **base, "state": FWD_FAILED, "at": iso(t),
                         "detail": "the receiver stopped with it still queued: not forwarded"}]
            kind = str(ev.get("kind", "error"))
            self.tg_counts[kind] += 1
            self._tg_error(t, ev.get("error", reason), kind)
            return [{"type": "forwarding", **base, "state": FWD_RETRYING, "attempt": ev.get("attempt"),
                     "detail": f"attempt {ev.get('attempt')} failed ({kind}); the receiver retries", "at": iso(t)}]
        if name in RX_EVENTS:
            level, text = RX_EVENTS[name]
            data = {k: v for k, v in ev.items() if k not in ("t", "event", "config", "receiver", "summary")}
            if name == "SESSION_END":
                summ = ev.get("summary") or {}
                data["not_forwarded"] = len(summ.get("not_forwarded") or [])
                data["messages"] = summ.get("messages")
            if name in ("DEVICE_LOST", "SOURCE_ERROR") and ev.get("error"):
                text += f": {ev.get('error')}"
            return [{"type": "event", "level": level, "component": "receiver", "kind": name.lower(),
                     "text": redact.text(text), "data": redact.obj(data), "at": iso(t)}]
        return []

    def _tg_error(self, t: float, err, kind: str) -> None:
        self.tg_errors.append({"at": iso(t), "kind": kind, "error": redact.text(str(err))[:300]})

    # ---- status -----------------------------------------------------------------------------------------------
    def heartbeat(self) -> dict | None:
        try:
            with open(self.status_file, encoding="utf-8") as f:
                hb = json.load(f)
        except (OSError, ValueError):
            return None
        # the worker never writes a secret here; redacted anyway, because everything from it reaches the dashboard
        return redact.obj(hb) if isinstance(hb, dict) else None

    def status(self) -> dict:
        hb = self.heartbeat()
        if hb is None:
            return {"status": RX_NOT_RUNNING, "adapter": self.name,
                    "detail": "the receiver worker is not running (no heartbeat file)", "worker": None,
                    "receiver": None}
        age = time.time() - float(hb.get("written", 0) or 0)
        rx = hb.get("receiver") or {}
        worker = hb.get("worker") or {}
        if worker.get("state") == "stopped":
            st, detail = RX_NOT_RUNNING, worker.get("detail") or "the receiver worker stopped"
        elif age > self.stale_after_s:
            st, detail = RX_NOT_RESPONDING, f"no heartbeat for {int(age)} s"
        else:
            st, detail = rx.get("status") or worker.get("state") or "UNKNOWN", worker.get("detail") or rx.get("error", "")
        return {"status": st, "adapter": self.name, "detail": redact.text(str(detail)), "heartbeat_age_s": round(age, 1),
                "worker": redact.obj(worker), "receiver": redact.obj(rx), "simulated": bool(worker.get("simulated"))}

    def telegram(self) -> dict:
        hb = self.heartbeat() or {}
        tg = (hb.get("receiver") or {}).get("telegram") or {}
        cfg = (hb.get("worker") or {}).get("telegram_config") or {}
        out = {"configured": bool(tg.get("enabled")), "state": tg.get("state", "TELEGRAM_DISABLED"),
               "mode": cfg.get("mode", "unknown"), "config": cfg, "queue_depth": tg.get("pending", 0),
               "last_ok": iso(tg["last_ok"]) if tg.get("last_ok") else None,
               "last_error": redact.text(str(tg.get("last_error", "")))[:300],
               "counters": {k: tg.get(k, 0) for k in ("accepted", "filtered", "queued", "api_accepted", "retries",
                                                      "uncertain", "failed_attempts", "queue_full")},
               "filter_reasons": tg.get("filter_reasons", {}),
               "rate_limited": self.tg_counts.get("rate_limited", 0),
               "recent_errors": list(self.tg_errors)[-20:]}
        return out

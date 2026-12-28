# SPDX-License-Identifier: MIT
"""HomeStation: the controller process. It owns the home station database, the event bus, the adapter and the
supervised components; the web layer (web/app.py) only reads from it and calls its few admin actions.

It holds no radio privilege: nothing here can send, authorize, arm or open a receiver. With a failing adapter,
database or disk the dashboard keeps answering and says what is degraded.
"""
from __future__ import annotations

import datetime as dt
import importlib.metadata
import json
import os
import platform
import sqlite3
import sys
import threading
import time

from m17link.location_policy import LocationPolicy, save, withhold
from m17link_gateway.events import EventBus  # reused: sequence numbers, bounded ring, slow-client resync

from . import PRODUCT, __version__, backup, positions, redact, store
from . import config as C
from .adapters.base import FWD_STATES, Adapter
from .auth import Tokens
from .db import Database, DatabaseError, utc_before, utcnow
from .supervisor import Component, Supervisor
from .sysmon import DiskGuard, Host, network, process_stats, systemd_units

OK_RX = {"RECEIVING_IQ", "NO_M17_SYNC", "M17_DETECTED", "PACKET_VALID", "CONNECTED"}
SAFE_RELOAD = {("station", "name"), ("station", "language"), ("retention", None), ("disk", None),
               ("backup", "keep"), ("services", "watch"), ("auth", "token_ttl_hours")}


class HomeStation:
    def __init__(self, cfg: C.Config, *, adapter: Adapter | None = None, start: bool = True,
                 disk_usage=None):
        self.cfg = cfg
        self.started = time.time()
        os.makedirs(cfg.station.data_dir, mode=0o750, exist_ok=True)
        os.makedirs(cfg.run_dir(), mode=0o750, exist_ok=True)
        self.db = Database(cfg.db_path())
        self.bus = EventBus(ring=1000)
        self.tokens = Tokens(self.db, cfg.auth.token_ttl_hours, cfg.auth.max_token_ttl_hours)
        self.host = Host(cfg.station.data_dir)
        kw = {"usage": disk_usage} if disk_usage else {}
        self.disk = DiskGuard(cfg.station.data_dir, cfg.disk.warn_pct, cfg.disk.critical_pct, cfg.disk.min_free_mb,
                              **kw)
        self.sim = None
        self._positions_start()
        self.adapter = adapter or self._make_adapter()
        self.sup = Supervisor()
        self._last_status: dict = {}
        self._last_host: dict = {}
        self._hardware: dict = {}
        self._integrity = {"result": None, "at": None}
        self.ingested = 0
        self.ingest_ms_max = 0.0
        self.lock = threading.RLock()
        self._build_components()
        self.db.event("info", "station", "start", f"{PRODUCT} {__version__} started",
                      {"profile": cfg.station.profile, "adapter": self.adapter.name, "simulated": cfg.simulated})
        if start:
            self.start()

    # ---- the four location switches (docs/fp31/LOCATION_POLICY.md) ----------------------------------------------
    def _positions_start(self) -> None:
        self._held: dict[str, dict] = {}          # callsign -> its newest position, while storing is off
        since = self.db.get_setting("location.policy_since")
        if since is None:
            old = self.db.scalar("SELECT COUNT(*) FROM locations WHERE latitude IS NOT NULL")
            since = utcnow() if old or self.db.scalar("SELECT COUNT(*) FROM ingest_offsets") else ""
            self.db.set_setting("location.policy_since", since)
            self.db.set_setting("location.notice", bool(old))
        self.locations_since = since

    @property
    def location_policy(self) -> LocationPolicy:
        return positions.policy(self.cfg)

    def _keep_location(self, r: dict) -> bool:
        # a report from before this rule that is only now read from the receiver's log is one of the old records
        return self.location_policy.store_history or (r.get("source") != "gateway" and r["received_at"] < self.locations_since)

    def _hold(self, r: dict) -> None:
        cs, lat, lon = str(r.get("callsign", "")).strip().upper(), r.get("latitude"), r.get("longitude")
        if not cs or lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return
        if cs in self._held and self._held[cs]["loc_at"] >= r["received_at"]:
            return
        self._held[cs] = {"loc_lat": lat, "loc_lon": lon, "loc_fix_valid": int(bool(r.get("fix_valid"))), "loc_source": r.get("position_source"),
                          "loc_fix_time": r.get("fix_time"), "loc_at": r["received_at"]}
        self.bus.publish("location.received", {"count": 1, "callsigns": [cs]})

    def location_state(self) -> dict:
        p = self.location_policy
        n, last = self.db.one("SELECT COUNT(*) AS n, MAX(received_at) AS last FROM locations WHERE latitude IS NOT NULL").values()
        return {**p.to_dict(), "stored_points": n, "stored_until": last, "kept_forever_before": self.locations_since or None,
                "retention_days": self.cfg.retention.messages_days, "sends_positions_outside": False,
                "notice": bool(self.db.get_setting("location.notice")) and not p.store_history}

    def set_location_switch(self, name: str, on: bool, actor: str) -> dict:
        with self.lock:
            save(self.cfg.station.data_dir, self.location_policy.change(**{name: on}))
            self.db.set_setting("location.notice", False)
        self.db.audit(actor, "location.switch", name, {"on": on})
        self.db.event("warning" if on and name != "local_display" else "info", "station", "location_switch",
                      f"location switch {name}: {'ON' if on else 'off'}")
        self.bus.publish("stations.updated", {"callsigns": []})
        return self.location_state()

    # ---- wiring -----------------------------------------------------------------------------------------------
    def _make_adapter(self) -> Adapter:
        c = self.cfg
        if c.receiver.adapter == "none" and c.station.profile == "gateway":
            from .adapters.gateway_api import GatewayApiAdapter
            token = ""
            if c.gateway.token_file:
                try:
                    token = C.read_secret_file(c.gateway.token_file)
                except (OSError, C.ConfigError) as e:
                    self.db.event("error", "gateway", "token", f"gateway token file: {redact.text(str(e))}")
            a = GatewayApiAdapter(c.gateway.url, token, timeout=c.gateway.timeout_s,
                                  cursor=self.db.get_setting("gateway.cursor"))
            if not token:
                a.refused = "no gateway viewer token configured ([gateway] token_file)"
            return a
        if c.receiver.adapter in ("sdr-worker", "simulated"):
            from .adapters.sdr_session import SdrSessionAdapter
            offs = {r["path"]: {"inode": r["inode"], "offset": r["offset"], "lines": r["lines"]}
                    for r in self.db.query("SELECT * FROM ingest_offsets")}
            a = SdrSessionAdapter(c.sessions_dir(), c.status_file(), stale_after_s=c.receiver.stale_after_s,
                                  offsets=offs, source="simulated" if c.simulated else "sdr")
            if c.simulated:
                from .adapters.simulated import SimulatedReceiver
                self.sim = SimulatedReceiver(c.sessions_dir(), c.status_file())
                self.sim.gate = gate = positions.Gate(c)
                a.live = lambda: gate.live
            return a
        return Adapter()

    def _build_components(self) -> None:
        c = self.cfg
        on_err = self._component_error
        self.sup.add(Component("ingest", self.ingest_once, interval=c.receiver.poll_interval_s if
                               c.station.profile == "receive-only" else c.gateway.poll_interval_s,
                               optional=False, backoff_base=1.0, backoff_max=60.0, on_error=on_err))
        self.sup.add(Component("live-status", self.live_once, interval=2.0, on_error=on_err, backoff_max=30.0))
        self.sup.add(Component("health", self.health_once, interval=c.retention.health_interval_s, on_error=on_err))
        self.sup.add(Component("retention", self.retention_once, interval=3600.0, on_error=on_err,
                               backoff_base=30.0, backoff_max=3600.0))
        self.sup.add(Component("hardware", self.hardware_once, interval=300.0, on_error=on_err, backoff_base=30.0,
                               backoff_max=1800.0))
        if c.backup.interval_hours > 0:
            self.sup.add(Component("backup", self.backup_scheduled, interval=600.0, on_error=on_err,
                                   backoff_base=300.0, backoff_max=6 * 3600.0))

    def _component_error(self, name: str, err: str, trace: str) -> None:
        level = "info" if err.startswith("recovered") else "error"
        self.db.event(level, "supervisor", "component", f"{name}: {err}", {"trace": trace} if trace else None)
        self.bus.publish("component.state", {"name": name, "error": err})

    def start(self) -> None:
        if self.sim is not None:
            self.sim.start()
        self.sup.start()

    def stop(self) -> None:
        self.sup.stop()
        if self.sim is not None:
            self.sim.stop(clean=True)
        try:
            self.ingest_once()      # what the receiver wrote last (the simulated SESSION_END)
        except Exception:  # noqa: BLE001
            pass
        self.adapter.close()
        self.db.event("info", "station", "stop", f"{PRODUCT} stopped")
        self.db.close()

    # ---- components -------------------------------------------------------------------------------------------
    def ingest_once(self) -> int:
        t0 = time.monotonic()
        try:
            records, cursor = self.adapter.poll()
        except Exception:
            raise
        if not records and not cursor:
            return 0
        events_ok = self.disk.level in ("ok", "warning", "unknown")
        with self.lock:
            with self.db.tx() as c:
                changed = store.apply(c, records, events_ok=events_ok, keep_location=self._keep_location)
                for path, pos in cursor.items():
                    if path == "cursor":
                        c.execute("INSERT INTO settings (key, value, updated_at) VALUES ('gateway.cursor', ?, ?) "
                                  "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = "
                                  "excluded.updated_at", (json.dumps(pos), utcnow()))
                    else:
                        c.execute("INSERT INTO ingest_offsets (path, inode, offset, lines, updated_at) VALUES "
                                  "(?,?,?,?,?) ON CONFLICT(path) DO UPDATE SET inode = excluded.inode, offset = "
                                  "excluded.offset, lines = excluded.lines, updated_at = excluded.updated_at",
                                  (path, pos["inode"], pos["offset"], pos["lines"], utcnow()))
            self.adapter.commit(cursor)
            for r in records:
                if r.get("type") == "location" and not self._keep_location(r):
                    self._hold(r)
        self.ingested += len(changed["messages"])
        for m in changed["messages"]:
            self.bus.publish("message.received", self.public_message(m))
        for f in changed["forwarding"]:
            self.bus.publish("message.forwarding", f)
        for ev in changed["events"]:
            self.bus.publish("event.logged", {k: ev[k] for k in ("at", "level", "component", "text")})
        if changed["stations"]:
            self.bus.publish("stations.updated", {"callsigns": sorted(changed["stations"])[:50]})
        if changed.get("locations"):
            self.bus.publish("location.received", {"count": len(changed["locations"]),
                                                   "callsigns": sorted({x["callsign"] for x in changed["locations"]})[:50]})
        self.ingest_ms_max = max(self.ingest_ms_max, (time.monotonic() - t0) * 1000)
        return len(changed["messages"])

    def live_once(self) -> None:
        st = self.receiver_status()
        key = (st.get("status"), st.get("detail"))
        if key != self._last_status.get("key"):
            if self._last_status:
                lvl = "info" if st["status"] in OK_RX else "warning"
                self.db.event(lvl, "receiver", "status", f"receiver: {st['status']}" + (
                    f" ({st['detail']})" if st.get("detail") else ""))
            self._last_status = {"key": key}
        self.bus.publish("receiver.status", {"status": st.get("status"), "detail": st.get("detail"),
                                             "simulated": st.get("simulated", False)})
        self.bus.publish("telegram.status", self.telegram_status(brief=True))

    def health_once(self) -> None:
        s = self.host.sample()
        self._last_host = s
        level = self.disk.check()
        if level in ("critical", "full") and self._last_status.get("disk") != level:
            # logged before writes are paused, so that this last event is still stored
            self.db.event("error", "disk", level, f"data disk {level}: {self.disk.pct}% used, "
                          f"{self.disk.free_mb} MB free; " + ("ALL writes paused (messages wait in the receiver's "
                          "session log and are stored when space returns)" if level == "full" else
                          "non-essential writes stopped"))
        if level == "full":
            self.db.read_only_reason = (f"only {self.disk.free_mb} MB free on the data disk: writes paused until "
                                        "space is freed")
        elif self.db.read_only_reason:
            self.db.read_only_reason = ""
            self.db.event("info", "disk", "writes_resumed", "disk space recovered: writes resumed")
        self._last_status["disk"] = level
        st = self.receiver_status()
        if level in ("ok", "warning"):
            self.db.insert("health_samples", {"at": utcnow(), "cpu_pct": s.get("cpu_pct"), "mem_pct": s.get("mem_pct"),
                                              "rss_kb": s.get("rss_kb"), "temp_c": s.get("temp_c"),
                                              "disk_pct": self.disk.pct, "disk_free_mb": self.disk.free_mb,
                                              "load1": s.get("load1"), "receiver": st.get("status"),
                                              "status": self.health()["status"]})
        self.bus.publish("metrics.updated", {**{k: s.get(k) for k in ("cpu_pct", "mem_pct", "rss_kb", "temp_c",
                                                                       "load1")}, "disk": self.disk.snapshot()})
        self.bus.publish("station.health", self.health())

    def retention_once(self) -> dict:
        r = self.cfg.retention
        out = self.db.retention(messages_days=r.messages_days, events_days=r.events_days, health_days=r.health_days,
                                max_messages=r.max_messages, locations_since=self.locations_since)
        out["sessions"] = self._prune_sessions()
        self._integrity = {"result": self.db.integrity(quick=True), "at": utcnow()}
        if self._integrity["result"] != "ok":
            self.db.event("error", "database", "integrity", f"quick_check: {self._integrity['result']}")
        if any(out.values()):
            self.db.event("info", "retention", "pruned", "retention removed old data", out)
        return out

    def _prune_sessions(self) -> int:
        """Session logs older than events_days that are fully ingested go (Profile A owns its sessions_dir)."""
        if self.cfg.station.profile != "receive-only":
            return 0
        d = self.cfg.sessions_dir()
        cutoff = time.time() - self.cfg.retention.events_days * 86400
        offs = {r["path"]: r["offset"] for r in self.db.query("SELECT path, offset FROM ingest_offsets")}
        n = 0
        try:
            names = sorted(os.listdir(d))[:-1]          # never the newest
        except OSError:
            return 0
        import shutil
        for name in names:
            p = os.path.join(d, name)
            ev = os.path.join(p, "events.jsonl")
            try:
                st = os.stat(ev)
            except OSError:
                continue
            if st.st_mtime < cutoff and offs.get(ev, -1) >= st.st_size:
                shutil.rmtree(p, ignore_errors=True)
                self.db.execute("DELETE FROM ingest_offsets WHERE path = ?", (ev,))
                n += 1
        return n

    def hardware_once(self) -> None:
        from . import discovery
        rep = discovery.run(run_dirs=[self.cfg.run_dir()], check_native=not self._hardware)
        d = rep.to_dict()
        if self._hardware.get("data", {}).get("native_decoder") and "native_decoder" not in d["data"]:
            d["data"]["native_decoder"] = self._hardware["data"]["native_decoder"]
        d["at"] = utcnow()
        self._hardware = d

    def backup_scheduled(self) -> None:
        last = self.db.get_setting("backup.last_at")
        if last and dt.datetime.fromisoformat(last.replace("Z", "+00:00")) > dt.datetime.now(dt.timezone.utc) - \
                dt.timedelta(hours=self.cfg.backup.interval_hours):
            return
        self.make_backup("scheduler")

    def make_backup(self, actor: str) -> dict:
        if self.disk.level in ("critical", "full"):
            raise DatabaseError("not enough free disk space for a backup")
        info = backup.create(self.db, self.cfg, self.cfg.backup_dir())     # whole: it stays in the station's own folder
        gone = backup.rotate(self.cfg.backup_dir(), self.cfg.backup.keep)
        self.db.set_setting("backup.last_at", utcnow())
        self.db.audit(actor, "backup.create", info["file"], {"bytes": info["bytes"], "rotated": gone})
        self.db.event("info", "backup", "created", f"backup {info['file']} ({info['bytes']} bytes)",
                      {"rotated": gone})
        self.bus.publish("backup.created", {"file": info["file"]})
        return {k: v for k, v in info.items() if k != "path"}

    # ---- reading ----------------------------------------------------------------------------------------------
    @staticmethod
    def public_message(m: dict) -> dict:
        d = dict(m)
        d.pop("dedup_key", None)
        d["duplicate"] = bool(d.get("duplicate_of"))
        d["simulated"] = d.get("label") != "LIVE"
        return d

    def receiver_status(self) -> dict:
        try:
            return self.adapter.status()
        except Exception as e:  # noqa: BLE001 - shown, never raised to the dashboard
            return {"status": "UNKNOWN", "adapter": self.adapter.name, "detail": redact.text(str(e))}

    def telegram_status(self, brief: bool = False) -> dict:
        try:
            t = self.adapter.telegram()
        except Exception as e:  # noqa: BLE001
            t = {"configured": False, "state": "UNKNOWN", "last_error": redact.text(str(e))}
        if brief:
            return {k: t.get(k) for k in ("configured", "state", "queue_depth", "last_ok", "mode")}
        day = utcnow()[:10]
        t["today"] = {r["fwd_state"]: r["n"] for r in self.db.query(
            "SELECT fwd_state, COUNT(*) AS n FROM messages WHERE received_at >= ? GROUP BY fwd_state", (day,))}
        t["attention"] = [self.public_message(m) for m in self.db.query(
            "SELECT * FROM messages WHERE fwd_state IN ('uncertain','failed','interrupted') ORDER BY received_at "
            "DESC LIMIT 20")]
        t["last_forwarded"] = self.db.one("SELECT id, src, text, fwd_at, label FROM messages WHERE fwd_state = "
                                          "'forwarded' ORDER BY fwd_at DESC LIMIT 1")
        t["note"] = ("Forwarding is done by the receiver's own Telegram bridge (or the gateway), never by the home "
                     "station. 'forwarded' means Telegram's API accepted the message; it is not a read receipt.")
        return t

    def health(self) -> dict:
        problems, warnings = [], []
        st = self.receiver_status()
        if st.get("status") not in OK_RX:
            problems.append(f"receiver: {st.get('status')}" + (f" ({st.get('detail')})" if st.get("detail") else ""))
        for c in self.sup.snapshot():
            if c["state"] in ("backing_off", "dead"):
                (problems if not c["optional"] else warnings).append(f"component {c['name']}: {c['last_error']}")
        if self.disk.level in ("critical", "full"):
            problems.append(f"disk {self.disk.level}: {self.disk.free_mb} MB free")
        elif self.disk.level == "warning":
            warnings.append(f"disk {self.disk.pct}% used")
        tg = self.telegram_status(brief=True)
        if tg.get("state") == "TELEGRAM_ERROR":
            warnings.append("Telegram: the last attempt failed")
        if self._integrity["result"] not in (None, "ok"):
            problems.append("database integrity check failed")
        t = self._last_host.get("temp_c")
        if t is not None and t >= 80:
            warnings.append(f"CPU temperature {t} °C")
        thr = self._last_host.get("throttled") or {}
        if thr.get("under_voltage_now"):
            problems.append("under-voltage: use the official 5 V / 5 A supply")
        status = "ok" if not problems and not warnings else ("degraded" if problems else "warning")
        return {"status": status, "problems": problems, "warnings": warnings, "receiver": st.get("status"),
                "disk": self.disk.level, "writes_paused": bool(self.db.read_only_reason)}

    def overview(self) -> dict:
        h = self.health()
        last = self.db.one("SELECT * FROM messages ORDER BY received_at DESC LIMIT 1")
        day = utcnow()[:10]
        today = self.db.one("SELECT COUNT(*) AS total, SUM(CASE WHEN duplicate_of IS NULL THEN 1 ELSE 0 END) AS "
                            "unique_, SUM(CASE WHEN fwd_state = 'forwarded' THEN 1 ELSE 0 END) AS forwarded FROM "
                            "messages WHERE received_at >= ?", (day,))
        rx = self.receiver_status()
        hw = self._hardware.get("data", {})
        rxd = rx.get("receiver") or {}
        return {"station": {"name": self.cfg.station.name, "profile": self.cfg.station.profile,
                            "version": __version__, "uptime_s": round(time.time() - self.started, 1),
                            "simulated": self.cfg.simulated or bool(rx.get("simulated")),
                            "host_uptime_s": self._last_host.get("host_uptime_s"),
                            "model": self._last_host.get("model") or hw.get("platform", {}).get("model"),
                            "machine": platform.machine()},
                "health": h, "receiver": {"status": rx.get("status"), "detail": rx.get("detail"),
                                          "device": rxd.get("device"), "label": rxd.get("label"),
                                          "adapter": rx.get("adapter")},
                "hardware": [{"model": u["model"], "kind": u["kind"]} for u in hw.get("usb", [])],
                "last_message": self.public_message(last) if last else None,
                "today": {"messages": today["total"] or 0, "unique": today["unique_"] or 0,
                          "forwarded": today["forwarded"] or 0},
                "telegram": self.telegram_status(brief=True),
                "host": {k: self._last_host.get(k) for k in ("cpu_pct", "mem_pct", "temp_c", "load1", "rss_kb")},
                "disk": self.disk.snapshot(), "network": network(),
                "components": self.sup.snapshot(),
                "recent": self.db.query("SELECT id, at, level, component, text FROM events WHERE level IN "
                                        "('warning','error') ORDER BY id DESC LIMIT 8"),
                "seq": self.bus.last_seq}

    def list_messages(self, *, q: str = "", src: str = "", fwd: str = "", label: str = "", fmt: str = "",
                      dup: str = "show", before: str = "", since: str = "", limit: int = 50) -> dict:
        sql, args = ["SELECT * FROM messages WHERE 1=1"], []
        if q:
            sql.append("AND (text LIKE ? ESCAPE '\\' OR src LIKE ? ESCAPE '\\')")
            pat = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            args += [pat, pat]
        if src:
            sql.append("AND src = ?")
            args.append(src.upper())
        if fwd:
            states = [s for s in fwd.split(",") if s in FWD_STATES]
            sql.append(f"AND fwd_state IN ({','.join('?' * len(states)) or 'NULL'})")
            args += states
        if label:
            sql.append("AND label = ?")
            args.append(label.upper())
        if fmt:
            sql.append("AND format = ?")
            args.append(fmt)
        if dup == "hide":
            sql.append("AND duplicate_of IS NULL")
        elif dup == "only":
            sql.append("AND duplicate_of IS NOT NULL")
        if since:
            sql.append("AND received_at >= ?")
            args.append(since)
        if before:
            at, _, mid = before.partition("|")
            sql.append("AND (received_at < ? OR (received_at = ? AND id < ?))")
            args += [at, at, mid]
        sql.append("ORDER BY received_at DESC, id DESC LIMIT ?")
        limit = max(1, min(500, int(limit)))
        args.append(limit)
        items = [self.public_message(m) for m in self.db.query(" ".join(sql), args)]
        nxt = f"{items[-1]['received_at']}|{items[-1]['id']}" if len(items) == limit else None
        total = self.db.scalar("SELECT COUNT(*) FROM messages")
        return {"items": items, "next": nxt, "total": total}

    def conversations(self) -> list[dict]:
        # aggregate first (an index-only scan of messages_src_fwd), then join the few hundred stations: joining
        # every message row to stations first made this 6x slower at 100 000 messages (Phase 16.2H)
        rows = self.db.query("SELECT g.callsign, g.messages, g.last_at, g.attention, s.alias, s.favorite FROM ("
                             "SELECT src AS callsign, COUNT(*) AS messages, MAX(received_at) AS last_at, "
                             "SUM(CASE WHEN fwd_state IN ('failed','interrupted','uncertain') THEN 1 ELSE 0 END) AS "
                             "attention FROM messages GROUP BY src) g LEFT JOIN stations s ON s.callsign = g.callsign "
                             "ORDER BY g.last_at DESC LIMIT 500")
        for r in rows:
            r["last"] = self.db.one("SELECT text, label, fwd_state FROM messages WHERE src = ? ORDER BY received_at "
                                    "DESC LIMIT 1", (r["callsign"],))
        return rows

    def stations(self, *, q: str = "", favorites: bool = False, label: str = "",
                 include_location: bool | str = True) -> list[dict]:
        """``include_location``: True, False, or "withheld" (there is a position, and the display switch is off)."""
        sql, args = ["SELECT * FROM stations WHERE 1=1"], []
        if q:
            sql.append("AND (callsign LIKE ? OR alias LIKE ? OR notes LIKE ?)")
            args += [f"%{q}%"] * 3
        if favorites:
            sql.append("AND favorite = 1")
        if label:
            sql.append("AND labels LIKE ?")
            args.append(f"%{label.upper()}%")
        sql.append("ORDER BY favorite DESC, last_seen DESC NULLS LAST, callsign LIMIT 1000")
        rows = self.db.query(" ".join(sql), args)
        now = time.time()
        return [self._shown(r, now, include_location) for r in rows]

    def _shown(self, r: dict, now: float, include_location) -> dict:
        """One station row as it leaves this class: never with the columns of the position."""
        r["favorite"] = bool(r["favorite"])
        r["simulated"] = bool(r["labels"]) and "LIVE" not in r["labels"].split(",")
        held = self._held.get(r["callsign"])
        if held and (not r.get("loc_at") or r["loc_at"] <= held["loc_at"]):
            r.update(held)
        loc = self._location_of(r, now)
        for k in ("loc_lat", "loc_lon", "loc_fix_valid", "loc_source", "loc_fix_time", "loc_at"):
            r.pop(k, None)
        if include_location == "withheld":
            r["location"] = withhold(loc)
        elif include_location:
            r["location"] = loc
        return r

    def _location_of(self, r: dict, now: float) -> dict | None:
        """The station's last received position (Phase 16 IR-8). Freshness never comes from a missing fix or a typed-in
        position, and is measured from the fix time when the radio sent one, else from the reception time (said so)."""
        if not r.get("loc_at") or r.get("loc_lat") is None:
            return None
        basis = "fix_time" if r.get("loc_fix_time") else "received_at"
        ref = r.get("loc_fix_time") or r["loc_at"]
        try:
            age = max(0.0, now - dt.datetime.fromisoformat(ref.replace("Z", "+00:00")).timestamp())
        except ValueError:
            age = None
        valid = bool(r.get("loc_fix_valid"))
        src = r.get("loc_source")
        return {"latitude": r["loc_lat"], "longitude": r["loc_lon"], "fix_valid": valid,
                "position_source": src or "unknown", "fix_time": r.get("loc_fix_time"), "received_at": r["loc_at"],
                "age_s": round(age) if age is not None else None, "age_basis": basis,
                "fresh": bool(valid and src != "fixed" and age is not None
                              and age <= self.cfg.integrations.location_fresh_s)}

    def location_history(self, callsign: str, limit: int = 100) -> list[dict]:
        rows = self.db.query("SELECT callsign, latitude, longitude, fix_valid, position_source, fix_time, received_at, "
                             "protocol, label, event LIKE '%\"position_withheld\": true%' AS position_withheld FROM locations WHERE callsign = ? ORDER BY received_at DESC, id DESC "
                             "LIMIT ?", (callsign.strip().upper(), max(1, min(1000, int(limit)))))
        for r in rows:
            r["fix_valid"] = bool(r["fix_valid"])
            r["simulated"] = r["label"] != "LIVE"
            if not r.pop("position_withheld"):
                continue
            r["position_withheld"] = True          # a report came, its position was not kept; not "no fix"
        return rows

    def update_station(self, callsign: str, body: dict, actor: str) -> dict:
        cs = callsign.strip().upper()
        if not valid_callsign(cs):
            raise ValueError("not a valid M17 callsign")
        sets = {}
        for k in ("alias", "notes"):
            if k in body:
                v = str(body[k] or "")
                if len(v) > (64 if k == "alias" else 1000):
                    raise ValueError(f"{k} is too long")
                sets[k] = v
        if "favorite" in body:
            sets["favorite"] = int(bool(body["favorite"]))
        with self.db.tx() as c:
            c.execute("INSERT INTO stations (callsign) VALUES (?) ON CONFLICT(callsign) DO NOTHING", (cs,))
            if sets:
                c.execute(f"UPDATE stations SET {', '.join(f'{k} = ?' for k in sets)} WHERE callsign = ?",
                          (*sets.values(), cs))
        self.db.audit(actor, "station.update", cs, sets)
        self.bus.publish("stations.updated", {"callsigns": [cs]})
        row = self.db.one("SELECT * FROM stations WHERE callsign = ?", (cs,))
        # an answer to a change is a view like any other: the same form as the list, with the display switch (rule 6, S8-65)
        return self._shown(row, time.time(), True if self.location_policy.local_display else "withheld")

    def import_stations(self, doc: dict, actor: str) -> dict:
        """Aliases, notes and favourites only: counters and times come from what was heard, never from a file."""
        if not isinstance(doc, dict) or doc.get("format") != "m17link-home-stations/1":
            raise ValueError("not a station directory export (format m17link-home-stations/1)")
        items = doc.get("stations")
        if not isinstance(items, list) or len(items) > 10000:
            raise ValueError("stations: a list of at most 10000 entries")
        n, skipped = 0, []
        for s in items:
            cs = str((s or {}).get("callsign", "")).strip().upper()
            if not valid_callsign(cs):
                skipped.append(cs[:12])
                continue
            self.update_station(cs, {k: s[k] for k in ("alias", "notes", "favorite") if k in s}, actor)
            n += 1
        self.db.audit(actor, "stations.import", "", {"imported": n, "skipped": len(skipped)})
        return {"imported": n, "skipped": skipped[:50]}

    def events(self, *, level: str = "", component: str = "", before: int | None = None, limit: int = 100) -> dict:
        sql, args = ["SELECT * FROM events WHERE 1=1"], []
        if level:
            levels = [x for x in level.split(",") if x in ("debug", "info", "warning", "error")]
            sql.append(f"AND level IN ({','.join('?' * len(levels)) or 'NULL'})")
            args += levels
        if component:
            sql.append("AND component = ?")
            args.append(component)
        if before:
            sql.append("AND id < ?")
            args.append(int(before))
        sql.append("ORDER BY id DESC LIMIT ?")
        args.append(max(1, min(1000, int(limit))))
        rows = self.db.query(" ".join(sql), args)
        for r in rows:
            r["text"] = redact.text(r["text"])
            try:
                r["data"] = redact.obj(json.loads(r["data"]))
            except ValueError:
                r["data"] = {}
        return {"items": rows, "next": rows[-1]["id"] if len(rows) == limit else None}

    def receiver_page(self) -> dict:
        st = self.receiver_status()
        st["events"] = self.db.query("SELECT at, level, kind, text FROM events WHERE component = 'receiver' ORDER BY "
                                     "id DESC LIMIT 40")
        st["hardware"] = self._hardware
        st["sim"] = self.sim.snapshot() if self.sim else None
        return st

    def system_page(self) -> dict:
        s = self._last_host or self.host.sample()
        units = systemd_units(self.cfg.services.watch, self.cfg.services.use_systemctl)
        return {"host": s, "disk": self.disk.snapshot(), "network": network(), "process": process_stats(),
                "units": units, "components": self.sup.snapshot(), "database": {
                    **self.db.size(), "schema": self.db.version(), "integrity": self._integrity,
                    "writes": self.db.writes, "writes_paused": self.db.read_only_reason,
                    "events_dropped": getattr(self.db, "events_dropped", 0)},
                "bus": {"published": self.bus.published, "dropped": self.bus.dropped, "ws_clients": self.bus.clients},
                "ingest": {"messages": self.ingested, "ms_max": round(self.ingest_ms_max, 1),
                           "parse_errors": getattr(self.adapter, "parse_errors", 0)},
                "health": self.health(),
                "samples": self.db.query("SELECT at, cpu_pct, mem_pct, rss_kb, temp_c, disk_pct FROM health_samples "
                                         "ORDER BY id DESC LIMIT 120")}

    def versions(self) -> dict:
        def ver(dist: str) -> str | None:
            try:
                return importlib.metadata.version(dist)
            except importlib.metadata.PackageNotFoundError:
                return None
        out = {"m17link-home-station": __version__, "python": sys.version.split()[0], "sqlite": sqlite3.sqlite_version,
               "platform": platform.platform()}
        for mod, attr in (("m17link_gateway", "__version__"), ("m17link_sdr", "__version__")):
            try:
                out[mod] = getattr(__import__(mod), attr)
            except Exception:  # noqa: BLE001 - optional in Profile B / A
                out[mod] = None
        for d in ("fastapi", "uvicorn", "pydantic", "numpy", "pyserial"):
            out[d] = ver(d)
        out["commit"] = os.environ.get("M17LINK_HOME_COMMIT") or _git_commit()
        return out

    def diagnostics(self) -> dict:
        """A redacted bundle for support. Reading only; works while degraded."""
        from . import discovery
        d = {"generated": utcnow(), "versions": self.versions(), "config": self.cfg.public_dict(),
             "health": self.health(), "overview": self.overview(), "system": self.system_page(),
             "receiver": self.receiver_status(), "telegram": self.telegram_status(),
             "discovery": discovery.run(run_dirs=[self.cfg.run_dir()], check_native=False).to_dict(),
             "events": self.events(level="warning,error", limit=200)["items"],
             "integrity": self.db.integrity(quick=True), "backups": backup.list_backups(self.cfg.backup_dir())}
        d["telegram"].pop("attention", None)
        d["overview"].pop("last_message", None)
        return redact.obj(d)

    def reload_config(self, actor: str) -> dict:
        """Re-read the configuration; apply what is safe while running, list what needs a restart."""
        if not self.cfg.path:
            raise C.ConfigError("no configuration file to reload")
        new = C.load(self.cfg.path)
        applied, needs_restart = [], []
        for sec in C.SECTIONS:
            a, b = getattr(self.cfg, sec), getattr(new, sec)
            for k in vars(b):
                if getattr(a, k) != getattr(b, k):
                    if (sec, None) in SAFE_RELOAD or (sec, k) in SAFE_RELOAD:
                        setattr(a, k, getattr(b, k))
                        applied.append(f"{sec}.{k}")
                    else:
                        needs_restart.append(f"{sec}.{k}")
        self.disk.warn_pct, self.disk.critical_pct = self.cfg.disk.warn_pct, self.cfg.disk.critical_pct
        self.disk.min_free_mb = self.cfg.disk.min_free_mb
        self.tokens.ttl = self.cfg.auth.token_ttl_hours
        self.db.audit(actor, "config.reload", self.cfg.path, {"applied": applied, "needs_restart": needs_restart})
        self.db.event("info", "station", "config_reload", f"configuration reloaded: {len(applied)} change(s) applied"
                      + (f", {len(needs_restart)} need a restart" if needs_restart else ""))
        return {"applied": applied, "needs_restart": needs_restart}


def valid_callsign(cs: str) -> bool:
    import re
    return bool(re.fullmatch(r"[A-Z0-9/.\-]{1,9}", cs)) and not cs.startswith("#")


def _git_commit() -> str | None:
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    head = os.path.join(root, ".git", "HEAD")
    try:
        with open(head, encoding="ascii") as f:
            ref = f.read().strip()
        if ref.startswith("ref: "):
            with open(os.path.join(root, ".git", ref[5:]), encoding="ascii") as f:
                return f.read().strip()[:12]
        return ref[:12]
    except OSError:
        return None


def since_hours(h: float) -> str:
    return utc_before(h * 3600)

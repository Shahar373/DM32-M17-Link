# SPDX-License-Identifier: MIT
"""RC2.3 C3 receive side: Legacy Location v1, Directed Location D1 and Directed Device Telemetry DT1 at the Gateway.

Both production receive paths hand the RAW VD packet here as an ``RxFrame("rc23")`` with the LSF source and
destination: the SDR/Pluto decoder (``m17link_sdr.decoder.Decoder(on_rc23=...)`` through ``radio/modem.py``) and the
DM32 KISS host path (``m17link_gateway.hostmsg`` ``rc23_vd`` through ``radio/dm32``). The simulator backend can inject
the same frame kind; it is labelled simulated. Nothing here transmits: no ACK, no retry, no reply of any kind.

Rules (docs/rc2-3/PHASE_C3.md, "Receive rules"):

* envelope: magic, flags, type, length, CRC, body length and version (``m17link.telemetry.rc23rx``);
* D1 and DT1 are directed-only: accepted only when the LSF destination is THIS Gateway's callsign; broadcast D1/DT1
  is rejected; a report for another Gateway is rejected and never becomes field telemetry;
* v1 is accepted broadcast or directed to this Gateway; directed to another station it is rejected the same way;
* duplicates: the same (source, VD id, CRC) within ``vdata.DEDUP_MS`` of reception time, also across a restart (the
  stored reports are the memory). VD ids are not ordered, so a rollover 65535 -> 0 is an ordinary new id;
* each sender is its own identity; only the configured field station feeds the field card and its alerts;
* D1 fix time: the fix age is measured when the packet is BUILT. The transmission delay is unknown, so the Gateway
  keeps only an upper bound: ``fix_time <= rx_time - age`` (``fix_time_kind = d1_upper_bound``); "62" means 62 s
  or older: the bound is still ``rx_time - 62``, but how much older is not known (``d1_older``), so it is never "valid"; an unknown age gives no fix time at all;
* DT1 remote RSSI is the field radio's measurement of a station identified by a 16-bit tag. It is a measurement of
  THIS Gateway only when the tag equals ``crc_hqx(own address)``; any other tag is kept as "other or unknown". The
  tag is NOT authentication and can collide (1 in 65536 for an arbitrary station);
* the local RSSI/level is the one of the SAME frame; DT1 remote RSSI is never attached to a position.
"""
from __future__ import annotations

import json
import time
from collections import Counter, deque

from m17link import vdata
from m17link.telemetry import devtel, locv2d, rc23rx
from m17link.telemetry.alerts import AlertConfig, AlertEngine, MockSink
from m17link.telemetry.model import make

from .radio.base import RxFrame

BROADCAST_NAMES = ("@ALL", "BROADCAST", "ALL")
PROTO = {rc23rx.V1: "m17-vd-location-v1", rc23rx.D1: "m17-vd-location-d1", rc23rx.DT1: "m17-vd-devtel-dt1"}
FIX_KIND = locv2d.FIX_NAMES                    # none | gnss | gnss_3d | not_gnss
GATEWAY_REASONS = ("source_invalid", "destination_unknown", "broadcast_directed", "other_gateway", "duplicate",
                   "not_field_station")


def v1_source_verdict(cfg, src: str, path: str) -> str:
    """RC2.3 C4: the single Legacy Location v1 source rule of both receive paths. ``"accept"`` or a reject reason.

    ``[telemetry] v1_sources = "field"`` (default) with a configured field station: that station only
    (``not_field_station``). ``"legacy"``, or no field station: each path as before C3: the DM32 path takes the field
    station only (none without one), every other path takes every station."""
    field = (cfg.field.station or "").upper()
    src = (src or "").upper()
    if path == "dm32_kiss" and (not field or src != field):
        return "not_field_station"            # unchanged legacy DM32 rule (and the "field" rule)
    if field and cfg.telemetry.v1_sources == "field" and src != field:
        return "not_field_station"
    return "accept"


def path_of(f: RxFrame) -> str:
    p = (f.raw_id or "").split(":", 1)[0]
    return {"sdr-rc23": "sdr", "dm32rc23": "dm32_kiss"}.get(p, "simulated" if f.simulated else (p or "unknown"))


class Rc23Receiver:
    def __init__(self, gw):
        self.gw = gw
        self.counters: Counter = Counter()
        self.rejected: Counter = Counter()
        self.recent_rejects: deque = deque(maxlen=50)
        self.latency_ms: deque = deque(maxlen=2000)          # HOST processing time per frame
        self.sink = MockSink()
        self.alerts = AlertEngine(self._alert_config(), sinks=[self.sink])
        self._saved = None
        self._load_alerts()
        self._prev_fix: dict[str, bool] = {}

    # ---- configuration ------------------------------------------------------------------------------------------
    @property
    def own(self) -> str:
        return (self.gw.cfg.gateway.callsign or "").upper()

    @property
    def field(self) -> str:
        return (self.gw.cfg.field.station or "").upper()

    def own_tag(self) -> int | None:
        try:
            return devtel.addr_tag(self.own)
        except Exception:  # noqa: BLE001 - an unencodable callsign has no tag
            return None

    def _alert_config(self) -> AlertConfig:
        t = self.gw.cfg.telemetry
        pair = (self.field, self.own) if (t.distance_m and self.field and self.gw.location.gateway_position) else None
        return AlertConfig(stale_after_s=t.stale_after_s, low_battery_pct=t.low_battery_pct, distance_pair=pair,
                           distance_m=t.distance_m if pair else None, cooldown_s=t.cooldown_s,
                           max_per_window=t.max_per_window, window_s=t.window_s)

    # ---- reception ----------------------------------------------------------------------------------------------
    def _reject(self, reason: str, f: RxFrame, detail: str = "", kind: str | None = None) -> dict:
        self.rejected[reason] += 1
        self.recent_rejects.append({"at": f.rx_time, "src": f.src, "dst": f.dst, "path": path_of(f), "kind": kind,
                                    "reason": reason, "detail": detail[:120]})
        self.gw.bus.publish("telemetry.rc23", {"accepted": False, "reason": reason, "src": f.src, "kind": kind})
        return {"accepted": False, "reason": reason, "detail": detail, "kind": kind}

    def ingest(self, f: RxFrame) -> dict:
        t0 = time.perf_counter()
        try:
            return self._ingest(f)
        finally:
            self.latency_ms.append((time.perf_counter() - t0) * 1000)

    def _ingest(self, f: RxFrame) -> dict:
        self.counters["frames"] += 1
        src = (f.src or "").upper()
        if not src or src.startswith("#") or src in BROADCAST_NAMES:
            return self._reject("source_invalid", f)
        try:
            p = rc23rx.parse(f.payload)
        except rc23rx.Rc23Reject as e:
            return self._reject(e.reason, f, e.detail)
        dst = (f.dst or "").upper()
        broadcast = dst in BROADCAST_NAMES
        if not dst:
            return self._reject("destination_unknown", f, kind=p.kind)
        if p.kind in (rc23rx.D1, rc23rx.DT1):
            if broadcast:
                return self._reject("broadcast_directed", f, kind=p.kind)
            if dst != self.own:
                return self._reject("other_gateway", f, dst, kind=p.kind)
        elif not broadcast and dst != self.own:
            return self._reject("other_gateway", f, dst, kind=p.kind)
        else:
            v = v1_source_verdict(self.gw.cfg, src, path_of(f))
            if v != "accept":
                return self._reject(v, f, src, kind=p.kind)
        crc = int.from_bytes(bytes(f.payload)[-2:], "big")
        db = self.gw.db
        if db.one("SELECT id FROM rc23_reports WHERE src=? AND vd_id=? AND crc=? AND rx_time>=?",
                  (src, p.vd_id, crc, f.rx_time - vdata.DEDUP_MS / 1000)):
            return self._reject("duplicate", f, f"id {p.vd_id}", kind=p.kind)
        row = self._row(f, src, dst, p, crc)
        if p.kind in (rc23rx.V1, rc23rx.D1) and not self.gw.may_store_position(src):
            # that a report came, and everything about it that is not a position, is kept; the bytes hold the position
            row["fields"] = json.dumps(json.loads(row["fields"]) | {"lat": None, "lon": None}, sort_keys=True)
            row["raw"] = ""
        with db.lock:
            db.insert("rc23_reports", row)
            rid = db.one("SELECT last_insert_rowid() AS i")["i"]
        self.counters[f"accepted_{p.kind}"] += 1
        self.counters["accepted"] += 1
        pos = None
        if p.kind in (rc23rx.V1, rc23rx.D1):
            pos = self._position(f, src, p, rid, row)
        else:
            # the level measured with this packet belongs to this station (C4B: the return DT1 reports it back)
            self.gw.stations.touch(src, kind="telemetry", battery_pct=p.report.battery_pct, simulated=f.simulated,
                                   **f.signal.station(), at=f.rx_time)
            if self.gw.telegram:
                self.gw.telegram.forward_telemetry(src, json.loads(row["fields"]), f.simulated, f.path or path_of(f))
        if src == self.field:
            self._observe(src, p, row)
        self.gw.bus.publish("telemetry.rc23", {"accepted": True, "src": src, "kind": p.kind, "id": rid,
                                               "field": src == self.field})
        return {"accepted": True, "kind": p.kind, "id": rid, "position": pos}

    def _row(self, f: RxFrame, src: str, dst: str, p: rc23rx.Rc23Packet, crc: int) -> dict:
        r = p.report
        row = {"rx_time": f.rx_time, "src": src, "dst": "@ALL" if dst in BROADCAST_NAMES else dst, "path": path_of(f),
               "kind": p.kind, "vd_id": p.vd_id, "crc": crc, "raw": bytes(f.payload).hex(),
               "fix_age_s": None, "fix_age_older": None, "fix_time_latest": None,
               "local_rssi_dbm": f.signal.rssi_dbm, "local_snr_db": f.signal.snr_db,
               "local_rssi_basis": f.signal.rssi_basis, "local_rssi_at": f.signal.measured_at,
               "local_level_dbfs": f.signal.level_dbfs, "remote_rssi_dbm": None, "remote_rssi_scope": None,
               "remote_rssi_age_s": None, "field_station": int(src == self.field), "simulated": int(f.simulated)}
        if p.kind == rc23rx.D1:
            fields = {"fix": FIX_KIND[r.fix], "lat": r.lat, "lon": r.lon, "age_s": r.age_s, "age_older": r.age_older,
                      "alt_m": r.alt_m, "speed_mps": r.speed_mps, "course_deg": r.course_deg,
                      "acc_max_m": r.acc_max_m, "acc_worse": r.acc_worse}
            if r.age_s is not None:
                row.update(fix_age_s=r.age_s, fix_age_older=int(r.age_older), fix_time_latest=f.rx_time - r.age_s)
        elif p.kind == rc23rx.DT1:
            fields = {"role": r.role, "battery_mv": r.battery_mv, "battery_pct": r.battery_pct, "charging": r.charging,
                      "gps": r.gps, "satellites": r.satellites, "rssi_dbm": r.rssi_dbm, "rssi_kind": r.rssi_kind,
                      "rssi_age_s": r.rssi_age_s, "rssi_age_older": r.rssi_age_older, "rssi_tag": r.rssi_tag,
                      "caps": sorted(r.caps), "tx_power": r.tx_power, "uptime_s": r.uptime_s,
                      "uptime_longer": r.uptime_longer}
            if r.rssi_dbm is not None:
                tag = self.own_tag()
                row.update(remote_rssi_dbm=r.rssi_dbm, remote_rssi_age_s=r.rssi_age_s,
                           remote_rssi_scope="this_gateway" if tag is not None and r.rssi_tag == tag
                           else "other_or_unknown")
        else:
            fields = {"lat": r.lat, "lon": r.lon, "alt_m": r.alt_m}
        row["fields"] = json.dumps(fields, sort_keys=True)
        return row

    def _position(self, f: RxFrame, src: str, p: rc23rx.Rc23Packet, rid, row: dict) -> dict | None:
        r = p.report
        extra = {"rc23_report_id": rid}
        if p.kind == rc23rx.V1:
            loc = {"lat": r.lat, "lon": r.lon, "alt_m": r.alt_m, "fix_valid": True, "fix_time": None}
        elif r.fix == locv2d.FIX_NONE:
            loc = {"fix_valid": False}
        else:
            loc = {"lat": r.lat, "lon": r.lon, "alt_m": r.alt_m, "speed_mps": r.speed_mps,
                   "course_deg": r.course_deg, "accuracy_m": r.acc_max_m, "fix_valid": r.fix_valid,
                   "fix_time": row["fix_time_latest"]}
            if row["fix_time_latest"] is not None:
                extra["fix_time_kind"] = "d1_older" if r.age_older else "d1_upper_bound"
        loc["protocol"] = PROTO[p.kind]
        lf = RxFrame("location", src, f.dst, location=loc, vd_id=p.vd_id, signal=f.signal, rx_time=f.rx_time,
                     simulated=f.simulated, raw_id=f.raw_id)
        return self.gw.location.ingest(lf, extra=extra)

    # ---- alerts (local, mock-only) -----------------------------------------------------------------------------
    def _observe(self, src: str, p: rc23rx.Rc23Packet, row: dict) -> None:
        if not self.gw.cfg.telemetry.alerts_enabled:
            return
        r = p.report
        kw = {}
        if p.kind == rc23rx.DT1:
            kw = {"battery_pct": r.battery_pct}
            rec = make(src, row["rx_time"], protocol=PROTO[p.kind], **{k: v for k, v in kw.items() if v is not None})
        elif p.kind == rc23rx.D1 and r.fix == locv2d.FIX_NONE:
            rec = make(src, row["rx_time"], fix_valid=False, protocol=PROTO[p.kind])
        else:
            rec = make(src, row["rx_time"], latitude=r.lat, longitude=r.lon, fix_valid=p.kind == rc23rx.V1 or r.fix_valid, protocol=PROTO[p.kind])
        gp = self.gw.location.gateway_position
        if gp and self.alerts.config.distance_pair:
            self.alerts._latest[self.own] = make(self.own, row["rx_time"], latitude=gp[0], longitude=gp[1],
                                                 labels={"latitude": "CONFIGURED", "longitude": "CONFIGURED"})
        self.alerts.observe(rec)
        self.alerts.tick(row["rx_time"])
        self._save_alerts()

    # RC2.3 C4: the alert engine's state and the recent alerts survive a Gateway restart (existing ``meta`` table),
    # so an active condition is not alerted again and a recovery after the restart is still reported.
    _META = "rc23_alert_state"

    def _load_alerts(self) -> None:
        try:
            r = self.gw.db.one("SELECT value FROM meta WHERE key=?", (self._META,))
            if not r:
                return
            s = json.loads(r["value"])
            self.alerts.load_state(s.get("engine") or {})
            from m17link.telemetry.alerts import Alert
            self.sink.alerts[:] = [Alert(a["kind"], a["station"], a["time"], a["detail"]) for a in s.get("alerts", [])]
            self._saved = r["value"]
            self.counters["alert_state_restored"] += 1
        except Exception:  # noqa: BLE001 - a damaged state starts empty, as before C4
            self.counters["alert_state_unreadable"] += 1

    def _save_alerts(self) -> None:
        engine = self.alerts.to_state()
        for sid, latest in engine["latest"].items():
            if not self.gw.may_store_position(sid):
                latest.pop("latitude", None)
                latest.pop("longitude", None)
        near = self.gw.may_store_position(self.field or None)          # a distance from the gateway is a position
        v = json.dumps({"engine": engine,
                        "alerts": [{"kind": a.kind, "station": a.station, "time": a.time,
                                    "detail": a.detail if near else {k: x for k, x in a.detail.items() if k != "distance_m"}}
                                   for a in self.sink.alerts[-200:]]}, sort_keys=True)
        if v != self._saved:
            self.gw.db.execute("INSERT OR REPLACE INTO meta(key, value) VALUES(?, ?)", (self._META, v))
            self._saved = v

    def tick(self, now: float | None = None) -> None:
        if self.gw.cfg.telemetry.alerts_enabled:
            self.alerts.tick(time.time() if now is None else now)
            self._save_alerts()

    def alert_list(self) -> dict:
        self.tick()
        def shows(station: str) -> bool:                      # a distance is between the field station and the gateway
            return self.gw.location.shows_stored(station) and not (self.field and not self.gw.location.shows_stored(self.field))
        return {"schema": "m17link.telemetry.alerts.v1", "enabled": self.gw.cfg.telemetry.alerts_enabled,
                "sink": "mock (local only; nothing is sent)", "suppressed": self.alerts.suppressed,
                "alerts": [{"kind": a.kind, "station": a.station, "time": a.time,
                            "detail": a.detail if shows(a.station) else
                            {k: x for k, x in a.detail.items() if k not in ("distance_m", "latitude", "longitude")}}
                           for a in self.sink.alerts[-200:]],
                "note": "stale_position means no report was received; it is not a confirmed disconnection"}

    # ---- queries ------------------------------------------------------------------------------------------------
    def latest(self, sid: str, kind: str) -> dict | None:
        r = self.gw.db.one("SELECT * FROM rc23_reports WHERE src=? AND kind=? ORDER BY rx_time DESC, id DESC LIMIT 1",
                           (sid.upper(), kind))
        if r:
            r["fields"] = json.loads(r["fields"])
        return r

    def reports(self, sid: str, kind: str | None = None, limit: int = 500) -> list[dict]:
        q, a = "SELECT * FROM rc23_reports WHERE src=?", [sid.upper()]
        if kind:
            q, a = q + " AND kind=?", a + [kind]
        rows = self.gw.db.all(q + " ORDER BY rx_time DESC, id DESC LIMIT ?", (*a, max(1, min(limit, 5000))))
        shows = self.gw.location.shows_stored(sid)            # rule 8: what was stored of a station that says no
        for r in rows:
            r["fields"] = json.loads(r["fields"])
            if not shows and r["kind"].lower() in ("d1", "v1"):
                r["fields"] |= {"lat": None, "lon": None, "position_withheld": True}
                r["raw"] = ""                                 # the coordinates are in it
        return rows

    def stats(self) -> dict:
        lat = sorted(self.latency_ms)

        def pct(q):
            return round(lat[min(len(lat) - 1, int(q * len(lat)))], 3) if lat else None
        return {"schema": "m17link.telemetry.rc23.stats.v1", "own": self.own, "own_tag": self.own_tag(),
                "field_station": self.field or None, "counters": dict(self.counters),
                "rejected": dict(self.rejected), "recent_rejects": list(self.recent_rejects)[-20:],
                "latency_ms_host": {"n": len(lat), "p50": pct(0.5), "p99": pct(0.99), "max": lat[-1] if lat else None},
                "acks_sent": 0, "note": "reports are never acknowledged or retried"}

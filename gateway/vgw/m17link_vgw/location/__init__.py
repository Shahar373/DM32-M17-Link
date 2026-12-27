# SPDX-License-Identifier: MIT
"""Station positions: validation, de-duplication, ordering, freshness, tracks and export.

Rules (the same as the Station Map's and the firmware's location fixes, docs/phase16/GPS_INTEGRATION.md):

* Never a substitute coordinate. A report without a valid fix is recorded as "no fix" for the station and stores no
  position; 0,0 (null island) is refused as a fix, and so is anything outside -90..90 / -180..180.
* The fix time is the radio's when it sent one; otherwise the reception time, and the position is marked
  ``fix_time = null`` (age known only from reception).
* A report whose fix is older than the station's current one (out of order, delayed) goes into the track at its own
  time and never replaces the current position.
* Duplicates (same station, same fix time and coordinates to 6 decimals, or the same raw id) are counted, not stored.
* Freshness: ``valid`` (age < stale_after_s), ``stale`` (< lost_after_s), ``lost`` (older), ``missing`` (never had a
  fix). An old fix is never presented as current: every API answer carries its age and status.
* Storing is a person's opt-in (docs/fp31/LOCATION_POLICY.md). Without it, or for a station with ``allow_location`` off,
  only the newest position is known, in memory, until a restart. What was stored of such a station before is kept but
  not shown.
"""
from __future__ import annotations

import json
import math
import time
from collections import OrderedDict

from ..config import Config
from ..events import EventBus
from ..radio.base import RxFrame
from ..sim import bearing_deg, haversine_m
from ..storage import Database


HD_SOURCE = "hd-data"                # ``positions.source`` of an HD DATA position starts with this


EXPORT_LIMIT = 50_000
KEYS_IN_MEMORY = 1000                 # reports that were not stored: enough to know a repeat

class LocationError(ValueError):
    pass


def validate(lat, lon) -> tuple[float, float]:
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        raise LocationError("coordinates are not numbers") from None
    if not (math.isfinite(lat) and math.isfinite(lon)):
        raise LocationError("coordinates are not finite")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise LocationError("coordinates out of range")
    if abs(lat) < 1e-7 and abs(lon) < 1e-7:
        raise LocationError("0,0 is not a fix")
    return lat, lon


class LocationService:
    def __init__(self, cfg: Config, db: Database, bus: EventBus, stations):
        self.cfg, self.db, self.bus, self.stations = cfg, db, bus, stations
        self.hooks: list = []         # fn(station_id, position dict) for current positions (Telegram live location)
        self.counters = {"stored": 0, "duplicates": 0, "invalid": 0, "no_fix": 0, "out_of_order": 0,
                         "too_old": 0, "future": 0, "not_stored": 0}
        self.no_fix: dict[str, float] = {}
        self._live: dict[tuple[str, bool], dict] = {}      # (station, came by HD DATA) -> its newest row that is not on disk
        self._live_keys: OrderedDict[str, None] = OrderedDict()

    # ---- what may be kept and shown (C13) -------------------------------------------------------------------
    def shows_stored(self, sid: str) -> bool:
        """What was stored of a station that says no is neither shown nor deleted (rule 8)."""
        st = self.stations.get(sid)
        return not st or bool(st["allow_location"])

    def may_store(self, sid: str) -> bool:
        return self.cfg.location.store_history is True and self.shows_stored(sid)

    def live_row(self, sid: str, hd: bool = True) -> dict | None:
        """The newest position that is only in memory, if there is one."""
        rows = [r for k in ((False, True) if hd else (False,)) if (r := self._live.get((sid.upper(), k)))]
        return self._newest(rows)

    def _newest(self, rows: list) -> dict | None:
        ahead = time.time() + self.cfg.location.max_future_s
        t = lambda r: r["fix_time"] or r["rx_time"]              # noqa: E731
        return max(rows, key=lambda r: (t(r) <= ahead, t(r)), default=None)

    @property
    def gateway_position(self) -> tuple[float, float] | None:
        g = self.cfg.gateway
        if g.latitude is None or g.longitude is None:
            return None
        return g.latitude, g.longitude

    # ---- ingest ---------------------------------------------------------------------------------------------
    def ingest(self, f: RxFrame, extra: dict | None = None) -> dict | None:
        """``extra``: further ``positions`` columns of this report (RC2.3 C3: fix_time_kind, rc23_report_id)."""
        loc = f.location or {}
        sid = f.src.upper()
        now = time.time()
        self.stations.touch(sid, kind="location", **f.signal.station(),
                            battery_pct=f.battery_pct, simulated=f.simulated, at=f.rx_time)
        if loc.get("fix_valid") is False:
            self.counters["no_fix"] += 1
            self.no_fix[sid] = f.rx_time
            self.bus.publish("position.new", {"station_id": sid, "no_fix": True, "rx_time": f.rx_time,
                                             "simulated": f.simulated})
            return None
        try:
            lat, lon = validate(loc.get("lat", loc.get("latitude")), loc.get("lon", loc.get("longitude")))
        except LocationError as e:
            self.counters["invalid"] += 1
            self.bus.publish("log", {"level": "warning", "kind": "location", "message": f"{sid}: {e}"})
            return None
        fix_time = loc.get("fix_time") or None
        if isinstance(fix_time, str):
            fix_time = _parse_iso(fix_time)
        if fix_time is not None:
            if fix_time > now + self.cfg.location.max_future_s:
                self.counters["future"] += 1
                return None
        t = fix_time or f.rx_time
        if now - t > self.cfg.location.max_fix_age_s:
            self.counters["too_old"] += 1
        hd = str(loc.get("protocol") or "").startswith(HD_SOURCE)         # kept apart: it must not hide the same or an older M17 position
        key = f"{'hd:' if hd else ''}{sid}:{round(t, 1)}:{lat:.6f}:{lon:.6f}"
        last = self.current(sid, raw=True, hd=hd)
        # a stored time after now was written while the clock was wrong: it proves nothing about the order
        ooo = bool(last and t < (last["fix_time"] or last["rx_time"]) <= now + self.cfg.location.max_future_s)
        if ooo:
            self.counters["out_of_order"] += 1
        row = {"station_id": sid, "lat": lat, "lon": lon, "alt_m": _num(loc.get("alt_m", loc.get("altitude_m"))),
               "speed_mps": _num(loc.get("speed_mps", (loc["speed_kmh"] / 3.6) if loc.get("speed_kmh") is not None
                                         else None)),
               "course_deg": _num(loc.get("course_deg", loc.get("heading_deg"))),
               "accuracy_m": _num(loc.get("accuracy_m")), "fix_time": fix_time, "rx_time": f.rx_time,
               "battery_pct": f.battery_pct, "rssi_dbm": f.signal.rssi_dbm, "snr_db": f.signal.snr_db,
               "rssi_basis": f.signal.rssi_basis,
               "source": str(loc.get("protocol") or "unknown")[:40], "out_of_order": int(ooo), "dedup_key": key,
               "simulated": int(f.simulated)}
        if extra:
            row.update(extra)
        if not self._keep(row, hd):
            self.counters["duplicates"] += 1
            return None
        self.no_fix.pop(sid, None)
        pos = self.current(sid) if not ooo else None
        self.bus.publish("position.new", {"station_id": sid, "out_of_order": ooo, "position": pos or _pos(row, self)})
        if pos and not ooo and now - t <= self.cfg.location.max_fix_age_s and not hd:
            for fn in self.hooks:
                try:
                    fn(sid, pos)
                except Exception:  # noqa: BLE001
                    pass
        return pos or _pos(row, self)

    def _keep(self, row: dict, hd: bool) -> bool:
        """On disk when that was allowed, else in memory. False: this report was here before."""
        sid, key = row["station_id"], row["dedup_key"]
        if key in self._live_keys:
            return False
        if self.may_store(sid):
            if not self.db.insert("positions", row, or_ignore=True):
                return False
            self.counters["stored"] += 1
            return True
        if self.db.one("SELECT 1 FROM positions WHERE dedup_key=?", (key,)):
            return False
        self._live_keys[key] = None
        while len(self._live_keys) > KEYS_IN_MEMORY:
            self._live_keys.popitem(last=False)
        if not row["out_of_order"]:
            self._live[sid, hd] = {"id": None, "fix_time_kind": None, "rc23_report_id": None, **row}
        self.counters["not_stored"] += 1
        return True

    # ---- queries --------------------------------------------------------------------------------------------
    def current(self, sid: str, raw: bool = False, hd: bool = True) -> dict | None:
        """``hd=False``: without positions that came by HD DATA (Telegram never gets those)."""
        r = self.db.one("SELECT * FROM positions WHERE station_id=? AND out_of_order=0 "
                        + ("" if hd else f"AND source NOT LIKE '{HD_SOURCE}%' ") + "ORDER BY COALESCE(fix_time, rx_time) > ?, COALESCE(fix_time, rx_time) DESC LIMIT 1",
                        (sid.upper(), time.time() + self.cfg.location.max_future_s)) if self.shows_stored(sid) else None
        r = self._newest([x for x in (r, self.live_row(sid, hd)) if x])
        if raw or r is None:
            return r
        return _pos(r, self)

    def status(self, age: float | None) -> str:
        if age is None:
            return "missing"
        if age < self.cfg.location.stale_after_s:
            return "valid"
        if age < self.cfg.location.lost_after_s:
            return "stale"
        return "lost"

    def all_current(self, hd: bool = True) -> list[dict]:
        out = []
        for st in self.stations.list():
            p = self.current(st["id"], hd=hd)
            out.append({"station_id": st["id"], "callsign": st["callsign"], "display_name": st["display_name"],
                        "position": p, "status": p["status"] if p else "missing",
                        "no_fix_since": self.no_fix.get(st["id"]), "battery_pct": st.get("battery_pct"),
                        "last_seen": st.get("last_seen"), "rssi_dbm": st.get("rssi_dbm"), "snr_db": st.get("snr_db"),
                        "simulated": st.get("simulated", False)})
            if not self.shows_stored(st["id"]):
                out[-1]["allow_location"] = False
                if p is None:
                    out[-1]["position_withheld"] = True                       # the station's own switch, not "never had one"
        return out

    def track(self, sid: str, since: float | None = None, until: float | None = None, limit: int = 5000) \
            -> list[dict]:
        """The stored points; none of a station that says no (its live position is ``current``)."""
        return self._points(sid, since, until, limit) if self.shows_stored(sid) else []

    def _points(self, sid: str, since: float | None, until: float | None, limit: int) -> list[dict]:
        sql = "SELECT * FROM positions WHERE station_id=?"
        args: list = [sid.upper()]
        if since:
            sql += " AND COALESCE(fix_time, rx_time) >= ?"
            args.append(since)
        if until:
            sql += " AND COALESCE(fix_time, rx_time) <= ?"
            args.append(until)
        sql += " ORDER BY COALESCE(fix_time, rx_time) DESC LIMIT ?"         # the newest ones, when there are more
        args.append(max(1, min(limit, 50000)))
        return [_pos(r, self, track=True) for r in reversed(self.db.all(sql, tuple(args)))]

    def export(self, sid: str, fmt: str, since=None, until=None) -> tuple[str, str]:
        """All stored points. Whether their coordinates may be in the file is decided by the caller (``locpriv``)."""
        pts = self._points(sid, since, until, EXPORT_LIMIT)
        live = self.live_row(sid)
        if live and (since or 0) <= (t := live["fix_time"] or live["rx_time"]) and (not until or t <= until):
            pts = sorted(pts + [_pos(live, self, track=True)], key=lambda p: p["time"])[-EXPORT_LIMIT:]
        cut = len(pts) >= EXPORT_LIMIT               # the newest ones: there may be older points that are left out
        simulated = any(p["simulated"] for p in pts)
        if fmt == "geojson":
            gj = {"type": "FeatureCollection", "truncated": cut, "simulated": simulated, "features": [{
                "type": "Feature", "properties": {"station": sid, "points": len(pts)},
                "geometry": {"type": "LineString", "coordinates": [[p["lon"], p["lat"]] for p in pts]}}] + [
                {"type": "Feature", "geometry": {"type": "Point", "coordinates": [p["lon"], p["lat"]]},
                 "properties": {"time": p["time_iso"], "alt_m": p["alt_m"], "speed_mps": p["speed_mps"],
                                "source": p["source"], "simulated": p["simulated"]}} for p in pts]}
            return json.dumps(gj, ensure_ascii=False), "application/geo+json"
        if fmt == "gpx":
            from xml.sax.saxutils import escape
            seg = "".join(
                f'<trkpt lat="{p["lat"]:.7f}" lon="{p["lon"]:.7f}">'
                + (f"<ele>{p['alt_m']}</ele>" if p["alt_m"] is not None else "")
                + f"<time>{p['time_iso']}</time></trkpt>" for p in pts)
            name = escape(sid)
            mark = "<desc>SIMULATION</desc>" if simulated else ""     # the name stays the callsign (test_location)
            note = " · ".join(filter(None, ["SIMULATION" if simulated else "",
                                             f"CUT: the newest {len(pts)} points only" if cut else ""]))
            meta = f"<metadata><desc>{note}</desc></metadata>" if note else ""
            return (f'<?xml version="1.0" encoding="UTF-8"?><gpx version="1.1" creator="M17Link Gateway" '
                    f'xmlns="http://www.topografix.com/GPX/1/1">{meta}<trk><name>{name}</name>{mark}<trkseg>{seg}</trkseg>'
                    f"</trk></gpx>"), "application/gpx+xml"
        if fmt == "csv":
            lines = ["time_utc,lat,lon,alt_m,speed_mps,course_deg,accuracy_m,source,fix_time_known,simulated"]
            for p in pts:
                lines.append(f"{p['time_iso']},{p['lat']:.7f},{p['lon']:.7f},{_c(p['alt_m'])},{_c(p['speed_mps'])},"
                             f"{_c(p['course_deg'])},{_c(p['accuracy_m'])},{p['source']},{int(p['fix_known'])},"
                             f"{int(p['simulated'])}")
            if cut:
                lines.insert(0, f"# CUT: the newest {len(pts)} points only")
            return "\n".join(lines) + "\n", "text/csv"
        raise LocationError(f"unknown export format {fmt!r}")

    def bounds(self) -> dict | None:
        r = self.db.one("SELECT MIN(COALESCE(fix_time, rx_time)) a, MAX(COALESCE(fix_time, rx_time)) b, "
                        "COUNT(*) n FROM positions")
        return r


def _num(v):
    try:
        return None if v is None else round(float(v), 2)
    except (TypeError, ValueError):
        return None


def _c(v) -> str:
    return "" if v is None else str(v)


def _iso(t: float) -> str:
    import datetime as dt
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _parse_iso(s: str) -> float | None:
    import datetime as dt
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _pos(r: dict, svc: LocationService, track: bool = False) -> dict:
    t = r["fix_time"] or r["rx_time"]
    age, ahead = max(0.0, time.time() - t), t > time.time() + svc.cfg.location.max_future_s
    d = {"lat": r["lat"], "lon": r["lon"], "alt_m": r["alt_m"], "speed_mps": r["speed_mps"],
         "course_deg": r["course_deg"], "accuracy_m": r["accuracy_m"], "fix_time": r["fix_time"],
         "rx_time": r["rx_time"], "time": t, "time_iso": _iso(t), "fix_known": r["fix_time"] is not None,
         "battery_pct": r["battery_pct"], "rssi_dbm": r["rssi_dbm"], "snr_db": r["snr_db"], "source": r["source"],
         "simulated": bool(r["simulated"]), "out_of_order": bool(r["out_of_order"])}
    if not track:
        older = r.get("fix_time_kind") == "d1_older"
        d["age_s"] = None if ahead else round(age, 1)                      # stored while the clock was ahead: how old it is, nobody knows
        d["age_at_least"], d["clock_ahead"] = older, ahead
        d["status"] = "lost" if ahead else svc.status(age)
        if older and d["status"] == "valid":
            d["status"] = "stale"                                          # "at least so old" is not fresh
        gw = svc.gateway_position
        if gw:
            d["distance_m"] = round(haversine_m(gw[0], gw[1], r["lat"], r["lon"]), 1)
            d["bearing_deg"] = round(bearing_deg(gw[0], gw[1], r["lat"], r["lon"]), 1)
    return d

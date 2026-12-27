# SPDX-License-Identifier: MIT
"""RC2.2 telemetry for the Gateway web UI (EXPERIMENTAL, read only).

A thin adapter: the station history stays in the existing ``positions`` table (``LocationService``); this module reads
it into ``m17link.telemetry`` records and returns what the UI shows. Nothing is stored, sent or estimated here.

* Reception metadata: a stored position carries the RSSI/SNR of the SAME frame that brought it (``RxFrame.signal``),
  so it is a local measurement of that report (``message_id = pos:<row id>``). No other RSSI source (radio view, link
  quality counters) is joined to positions.
* Gateway position: the configured fixed position (``[gateway] latitude/longitude``); without it, distance and bearing
  are unavailable.
* Times: ``fix_time`` is the sender's fix time and may be unknown; ``rx_time`` is this gateway's receive time. The card
  gives the fix age and the report age separately and never fills one from the other.
* Satellites, link quality index and position accuracy are shown as unavailable unless a report carried them; no live
  M17 location format carries satellites.

``demo_frames`` builds the deterministic synthetic route (``m17link.telemetry.demo``) as simulated frames for the
simulator backend only (``POST /api/v1/telemetry/demo``).
"""
from __future__ import annotations

import time

from m17link.telemetry import demo as tdemo
from m17link.telemetry import export as texport
from m17link.telemetry.geo import classify_speed, position_age, relative, track_summary
from m17link.telemetry.linkq import LinkQualityHistory
from m17link.telemetry.model import TelemetryRecord, make

from .radio.base import RxFrame, SignalReport

DEMO_STATION = "N0FIELD"
DEMO_PROTOCOL = "rc22-synthetic-demo"
NOT_CARRIED = "not_carried"           # the report format has no such field
NO_GATEWAY_POSITION = "no_gateway_position"
NO_FIX_TIME = "fix_time_unknown"
NO_DATA = "no_data"
LIVE = "live"                          # message id of a position that is not stored
WITHHELD = "position_withheld"         # the station's own switch is off and nothing came since


def _rows(gw, sid: str, limit: int = 5000) -> list[dict]:
    """The newest ``limit`` rows, oldest first. The newest position that is only in memory is the last of them. Of a
    station that says no, what was stored before has no coordinates here (docs/fp31/LOCATION_POLICY.md, rule 8)."""
    rows, live = _stored(gw, sid, limit), gw.location.live_row(sid)
    if not gw.location.shows_stored(sid):
        rows = [{**r, "lat": None, "lon": None} for r in rows]
    return sorted(rows + [live], key=lambda r: r["rx_time"]) if live else rows


def _stored(gw, sid: str, limit: int) -> list[dict]:
    return gw.db.all("SELECT * FROM positions WHERE station_id=? ORDER BY rx_time DESC, id DESC LIMIT ?",
                     (sid.upper(), max(1, min(limit, 50000))))[::-1]


def record(r: dict) -> TelemetryRecord:
    meas = r["rssi_dbm"] is not None or r["snr_db"] is not None
    return make(r["station_id"], r["rx_time"], latitude=r["lat"], longitude=r["lon"], altitude_m=r["alt_m"],
                speed_mps=r["speed_mps"], course_deg=(r["course_deg"] % 360) if r["course_deg"] is not None else None,
                accuracy_m=r["accuracy_m"], fix_time=r["fix_time"], battery_pct=r["battery_pct"],
                rssi_dbm=r["rssi_dbm"], snr_db=r["snr_db"], reception_source="local_rx_meta" if meas else None,
                message_id=f"pos:{r['id']}" if r["id"] is not None else LIVE, protocol=r["source"], simulation=bool(r["simulated"]))


def records(gw, sid: str, limit: int = 5000) -> list[TelemetryRecord]:
    return [record(r) for r in _rows(gw, sid, limit)]


def _gw_record(gw) -> TelemetryRecord | None:
    p = gw.location.gateway_position
    if not p:
        return None
    return make(gw.cfg.gateway.callsign or "GATEWAY", time.time(), latitude=p[0], longitude=p[1],
                labels={"latitude": "CONFIGURED", "longitude": "CONFIGURED"})


def _v(value, unit=None, provenance=None, reason=None, **extra) -> dict:
    """One card value: ``available`` False carries the reason, never a placeholder number."""
    if value is None:
        return {"available": False, "value": None, "unit": unit, "reason": reason or NO_DATA, **extra}
    return {"available": True, "value": value, "unit": unit, "provenance": provenance, **extra}


def _rssi_basis(gw, r: TelemetryRecord | None) -> str | None:
    """"estimated" | "calibrated" | None (not stated) for a stored position's level."""
    if r is None or r.rssi_dbm is None or not r.message_id:
        return None
    if r.message_id == LIVE:
        return (gw.location.live_row(r.station) or {}).get("rssi_basis")
    return (gw.db.one("SELECT rssi_basis FROM positions WHERE id=?", (int(r.message_id[4:]),)) or {}).get("rssi_basis")


def _r(x, n=1):
    return None if x is None else round(x, n)


def predicted(gw, sid: str, now: float | None = None) -> dict:
    """SIMULATION-ONLY display aid: where the station may be now, by dead reckoning from its latest report.

    An ESTIMATE: computed on request, never stored, never added to the position history or exports, never labelled
    as a GPS measurement. Not available when the latest report has no valid fix, no fix time, no speed or course, is
    not moving, or is older than the horizon (``m17link.telemetry.predict``)."""
    from m17link.telemetry import predict as P
    now = time.time() if now is None else now
    recs = records(gw, sid)
    base = {"schema": "m17link.telemetry.predicted.v1", "station_id": sid.upper(), "now": now,
            "label": "ESTIMATED (simulation)", "measurement": False,
            "horizon_s": min(P.HORIZON_S, gw.cfg.telemetry.prediction_max_s)}     # RC2.3 C3: at most 30 s
    if not recs:
        return {**base, "available": False, "reason": NO_DATA, "estimated": True}
    last = max(recs, key=lambda r: (r.fix_time if r.fix_time is not None else r.received_time))
    age = None if last.fix_time is None else now - last.fix_time
    no_fix_since = gw.location.no_fix.get(sid.upper())       # a later report declared no fix: stop predicting
    if not last.has_position and not gw.location.shows_stored(sid):
        return {**base, "available": False, "reason": WITHHELD, WITHHELD: True, "estimated": True}
    if not last.has_position or (no_fix_since is not None and no_fix_since >= last.received_time):
        return {**base, "available": False, "reason": "fix_invalid", "estimated": True}
    if age is not None and age > base["horizon_s"]:
        return {**base, "available": False, "reason": "stale", "estimated": True, "fix_age_s": round(age, 1)}
    e = P.estimate(last.latitude, last.longitude, fix_valid=last.fix_valid, fix_age_s=age,
                   speed_mps=last.speed_mps, course_deg=last.course_deg, accuracy_m=last.accuracy_m)
    e.pop("horizon_s", None)
    out = {**base, **e, "from": {"lat": last.latitude, "lon": last.longitude, "fix_time": last.fix_time,
                                 "message_id": last.message_id}}
    return out


def card(gw, sid: str, now: float | None = None) -> dict:
    now = time.time() if now is None else now
    recs = records(gw, sid)
    st = gw.stations.get(sid) or {}
    last = recs[-1] if recs else None
    usable = [r for r in recs if r.usable_position]
    latest = max(usable, key=lambda r: (r.fix_time if r.fix_time is not None else r.received_time), default=None)
    ts = track_summary(recs)
    g = _gw_record(gw)
    rel = relative(g, latest) if (g and latest) else None
    age = position_age(latest, now) if latest else None
    cfg = gw.cfg.location
    stale_basis = None
    stale = None
    if age is not None:
        a, stale_basis = (age.seconds, "fix_time") if age.seconds is not None else (age.report_age_s, "received_time")
        stale = "valid" if a < cfg.stale_after_s else "stale" if a < cfg.lost_after_s else "lost"
    no_fix_since = gw.location.no_fix.get(sid.upper())
    battery = next((r for r in reversed(recs) if r.battery_pct is not None), None)
    speed = latest.speed_mps if latest else None
    movement = ts.movement if ts.points_used else "unknown"
    gwr = "" if g else NO_GATEWAY_POSITION
    return {
        "schema": "m17link.telemetry.card.v1", "station_id": sid.upper(), "now": now,
        "simulated": bool(latest.simulation) if latest else bool(st.get("simulated")),
        "reports": len(recs),
        "gateway": {"lat": g.latitude, "lon": g.longitude, "source": "configured"} if g else None,
        "distance_m": _v(_r(rel.distance_m) if rel else None, "m", "DERIVED", gwr or NO_DATA),
        "bearing_deg": _v(_r(rel.bearing_deg) if rel and rel.bearing_deg is not None else None, "deg", "DERIVED",
                          gwr or NO_DATA, cardinal=rel.cardinal if rel else None),
        "altitude_diff_m": _v(_r(rel.altitude_diff_m) if rel else None, "m", "DERIVED",
                              "altitude_unknown" if rel else (gwr or NO_DATA)),
        # the CURRENT movement: from the latest declared speed when there is one, else from the track; the whole
        # track's dominant class is given apart (track_movement)
        "movement": _v(classify_speed(speed) if speed is not None else (None if movement == "unknown" else movement),
                       None, "DERIVED", NO_DATA, basis="latest_declared_speed" if speed is not None else "track",
                       track_movement=None if movement == "unknown" else movement),
        "speed_mps": _v(_r(speed, 2), "m/s", "DECLARED", NOT_CARRIED if latest else NO_DATA,
                        movement=classify_speed(speed) if speed is not None else None),
        "course_deg": _v(_r(latest.course_deg) if latest else None, "deg", "DECLARED",
                         NOT_CARRIED if latest else NO_DATA),
        "altitude_m": _v(_r(latest.altitude_m) if latest else None, "m", "DECLARED",
                         NOT_CARRIED if latest else NO_DATA),
        "cumulative_distance_m": _v(_r(ts.distance_m) if ts.points_used else None, "m", "DERIVED", NO_DATA,
                                    points=ts.points_used, jitter=ts.jitter, out_of_order=ts.out_of_order,
                                    outliers=ts.outliers, time_basis=ts.time_basis),
        "last_rx_time": _v(last.received_time if last else None, "s", "MEASURED", NO_DATA),
        "report_age_s": _v(_r(now - last.received_time) if last else None, "s", "DERIVED", NO_DATA),
        "fix_time": _v(latest.fix_time if latest else None, "s", "DECLARED", NO_FIX_TIME if latest else NO_DATA),
        "fix_age_s": _v(_r(age.seconds) if age and age.seconds is not None else None, "s", "DERIVED",
                        NO_FIX_TIME if latest else NO_DATA),
        "position_status": _v(stale, None, "DERIVED", NO_DATA, basis=stale_basis,
                              stale_after_s=cfg.stale_after_s, lost_after_s=cfg.lost_after_s),
        "no_fix_since": _v(no_fix_since, "s", "DECLARED", "fix_reported"),
        "rssi_dbm": _v(last.rssi_dbm if last else None, "dBm", "MEASURED", "no_measurement" if last else NO_DATA,
                       message_id=last.message_id if last else None, basis=_rssi_basis(gw, last)),
        "snr_db": _v(last.snr_db if last else None, "dB", "MEASURED", "no_measurement" if last else NO_DATA),
        "accuracy_m": _v(latest.accuracy_m if latest else None, "m", "DECLARED", NOT_CARRIED if latest else NO_DATA),
        "satellites": _v(None, "count", None, NOT_CARRIED),
        "battery_pct": _v(battery.battery_pct if battery else None, "%", "DECLARED", NOT_CARRIED),
        "protocol": last.protocol if last else None,
    } | _rc23_card(gw, sid, now, st, latest)


def _rc23_card(gw, sid: str, now: float, st: dict, latest: TelemetryRecord | None) -> dict:
    """RC2.3 C3 additions (Directed Location D1, Directed Device Telemetry DT1). Each DT1 value is DECLARED by the
    field radio at the time it BUILT the report; ``measured_age_s`` is the age of that report at this Gateway (the
    transmission delay is not known, so it is a lower bound of the measurement's age). Missing values stay unknown."""
    rc = getattr(gw, "rc23", None)
    out: dict = {"callsign": sid.upper(), "field_station": sid.upper() == (gw.cfg.field.station or "").upper(),
                 "station_name": _v(st.get("display_name") or None, None, "CONFIGURED", "not_configured"),
                 "last_comm_time": _v(st.get("last_seen"), "s", "MEASURED", NO_DATA,
                                      basis="any reception from this callsign")}
    if rc is None:
        return out
    pos_row = None
    if latest and latest.message_id == LIVE:
        pos_row = gw.location.live_row(sid)
    elif latest and latest.message_id and latest.message_id.startswith("pos:"):
        pos_row = gw.db.one("SELECT fix_time_kind, rc23_report_id FROM positions WHERE id=?",
                            (int(latest.message_id[4:]),))
    kind = (pos_row or {}).get("fix_time_kind")
    out["fix_time_kind"] = kind                     # None: the sender's (or no) fix time; d1_upper_bound: rx - age
    d1 = rc.latest(sid, "d1")
    out["fix_type"] = _v(d1["fields"]["fix"] if d1 else None, None, "DECLARED", NOT_CARRIED if latest else NO_DATA,
                         report_id=d1["id"] if d1 else None)
    dt = rc.latest(sid, "dt1")
    if not dt:
        why = NO_DATA
        for k in ("battery_mv", "gps_state", "tx_power", "uptime_s", "remote_rssi_dbm", "telemetry_age_s"):
            out[k] = _v(None, None, None, why)
        return out
    f, age = dt["fields"], _r(now - dt["rx_time"])
    m = {"measured_at_rx": dt["rx_time"], "measured_age_s": age, "report_id": dt["id"]}
    out["telemetry_age_s"] = _v(age, "s", "DERIVED", NO_DATA, basis="dt1_received_time")
    out["satellites"] = _v(f["satellites"], "count", "DECLARED", "not_reported", **m)
    out["battery_pct"] = _v(f["battery_pct"], "%", "DECLARED", "not_reported", **m)
    out["battery_mv"] = _v(f["battery_mv"], "mV", "DECLARED", "not_reported", **m)
    out["gps_state"] = _v(f["gps"], None, "DECLARED", "not_reported", **m)
    out["tx_power"] = _v(f["tx_power"], None, "DECLARED", "not_reported", basis="configured_level", **m)
    out["uptime_s"] = _v(f["uptime_s"], "s", "DECLARED", "not_reported", longer=f["uptime_longer"],
                         basis="at_report_build", **m)
    scope = dt["remote_rssi_scope"]
    mine = scope == "this_gateway"
    out["remote_rssi_dbm"] = _v(dt["remote_rssi_dbm"] if mine else None, "dBm", "REMOTE",
                                "rssi_not_this_gateway" if scope else "not_reported", scope=scope,
                                kind=f["rssi_kind"], age_at_build_s=f["rssi_age_s"], age_older=f["rssi_age_older"],
                                tag_note="16-bit tag, not authentication; may collide", **m)
    return out


def history(gw, sid: str, limit: int = 5000) -> dict:
    """Points of the accepted track (fix time order) with the values that exist at each point; missing = null."""
    recs = records(gw, sid, limit)
    ts = track_summary(recs)
    steps = {(t, la, lo): d for t, la, lo, d in ts.segments}
    g = _gw_record(gw)
    kinds = {f"pos:{r['id']}": r["fix_time_kind"] for r in gw.db.all(
        "SELECT id, fix_time_kind FROM positions WHERE station_id=? AND fix_time_kind IS NOT NULL", (sid.upper(),))}
    kinds[LIVE] = (gw.location.live_row(sid) or {}).get("fix_time_kind")
    pts, cum = [], 0.0
    seen = set()
    for r in sorted((r for r in recs if r.usable_position),
                    key=lambda r: (r.fix_time if r.fix_time is not None else r.received_time)):
        t = r.fix_time if r.fix_time is not None else r.received_time
        if (t, r.latitude, r.longitude) in seen:
            continue
        seen.add((t, r.latitude, r.longitude))
        key = (t, r.latitude, r.longitude)
        cum += steps.get(key, 0.0)
        rel = relative(g, r) if g else None
        ub = r.fix_time is not None and kinds.get(r.message_id) in ("d1_upper_bound", "d1_older")
        pts.append({"t": t, "time_basis": ("fix_time_upper_bound" if ub else "fix_time") if r.fix_time is not None
                    else "received_time",
                    # RC2.3 C4: a D1 fix time is an UPPER bound, so the age derived from it is a LOWER bound
                    "fix_time_bound": "upper" if ub else None,
                    "position_age_bound": "lower" if ub else None,
                    "location_kind": "reported",
                    "rx_time": r.received_time, "lat": r.latitude, "lon": r.longitude,
                    "in_track": key in steps,
                    "distance_m": _r(rel.distance_m) if rel else None, "cumulative_m": _r(cum),
                    "rssi_dbm": r.rssi_dbm, "snr_db": r.snr_db, "speed_mps": r.speed_mps, "altitude_m": r.altitude_m,
                    "position_age_at_rx_s": _r(r.received_time - r.fix_time) if r.fix_time is not None else None,
                    "battery_pct": r.battery_pct, "message_id": r.message_id})
    return {"schema": "m17link.telemetry.history.v1", "station_id": sid.upper(), "points": pts,
            **({} if gw.location.shows_stored(sid) else {"allow_location": False}),      # why there is no track
            "summary": ts.to_dict(),
            "units": {"distance_m": "m", "cumulative_m": "m", "rssi_dbm": "dBm", "snr_db": "dB", "speed_mps": "m/s",
                      "altitude_m": "m", "position_age_at_rx_s": "s"},
            "gateway_position": "configured" if g else None}


def link_quality(gw, sid: str) -> dict:
    h = LinkQualityHistory()
    for r in records(gw, sid):
        h.add_record(r)
    out = h.map_points("local", sid.upper())
    out["refused_without_measurement"] = h.refused
    # RC2.3 C3: the field radio's REMOTE measurements (DT1). Kept apart from the local points and never placed on the
    # map: a DT1 carries no position, and no coverage is inferred where nothing was measured.
    rc = getattr(gw, "rc23", None)
    out["remote"] = [{"t": r["rx_time"], "rssi_dbm": r["remote_rssi_dbm"], "scope": r["remote_rssi_scope"],
                      "age_at_build_s": r["remote_rssi_age_s"], "report_id": r["id"], "map_position": None}
                     for r in (rc.reports(sid, "dt1") if rc else []) if r["remote_rssi_dbm"] is not None][::-1]
    return out


EXPORT_TYPES = {"csv": ("text/csv; charset=utf-8", "csv"), "geojson": ("application/geo+json", "geojson"),
                "gpx": ("application/gpx+xml", "gpx")}


def export(gw, sid: str, fmt: str) -> tuple[str, str, str]:
    """All known reports. Whether their coordinates may be in the file is decided by the caller (``locpriv``)."""
    live = gw.location.live_row(sid)
    rows = sorted(_stored(gw, sid, 50000) + ([live] if live else []), key=lambda r: r["rx_time"])
    body = texport.EXPORTERS[fmt]([record(r) for r in rows])
    ctype, ext = EXPORT_TYPES[fmt]
    return body, ctype, ext


def demo_frames(gw, seed: int = 7, now: float | None = None, station: str = DEMO_STATION) -> list[RxFrame]:
    """The synthetic route around the configured gateway position, ending now, as simulated receptions in the order
    the gateway receives them (a duplicate, a delayed report, reports without RSSI, one declared GPS loss)."""
    now = time.time() if now is None else now
    origin = gw.location.gateway_position or (31.8969, 35.0095)
    _pts, recs = tdemo.build(seed, origin=origin)
    recs = [r for r in recs if r.station == tdemo.FIELD]
    shift = now - recs[-1].received_time
    out = []
    for r in recs:
        if not r.has_position:
            loc = {"fix_valid": False, "protocol": DEMO_PROTOCOL}
        else:
            loc = {"lat": r.latitude, "lon": r.longitude, "alt_m": r.altitude_m, "speed_mps": r.speed_mps,
                   "course_deg": r.course_deg, "accuracy_m": r.accuracy_m, "fix_valid": True,
                   "fix_time": r.fix_time + shift, "protocol": DEMO_PROTOCOL}
        sig = SignalReport(rssi_dbm=r.rssi_dbm) if r.rssi_dbm is not None else SignalReport()
        out.append(RxFrame("location", station, location=loc, battery_pct=r.battery_pct, signal=sig,
                           rx_time=r.received_time + shift, simulated=True, raw_id=f"rc22demo:{r.message_id}"))
    return out


def demo_moving_tail(gw, now: float | None = None, station: str = DEMO_STATION) -> RxFrame:
    """SYNTHETIC: one more report of the demo handheld, moving (8 m/s, 45 deg) with a fix 2 s old, so the
    simulation-only prediction overlay has something to estimate from."""
    now = time.time() if now is None else now
    last = (records(gw, station) or [None])[-1]
    lat, lon = (last.latitude, last.longitude) if last and last.has_position else (gw.location.gateway_position
                                                                                  or (31.8969, 35.0095))
    # newer than every stored fix (the route ends "now" too), so it is the latest report even right after the route
    fix = max([now - 2] + [r.fix_time + 1 for r in records(gw, station) if r.fix_time is not None])
    loc = {"lat": lat + 0.0003, "lon": lon + 0.0003, "speed_mps": 8.0, "course_deg": 45.0, "accuracy_m": 6.0,
           "fix_valid": True, "fix_time": fix, "protocol": DEMO_PROTOCOL}
    return RxFrame("location", station, location=loc, rx_time=now, simulated=True, raw_id=f"rc22demo:tail:{now:.0f}")

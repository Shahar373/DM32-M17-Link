# SPDX-License-Identifier: MIT
"""What the lab page asks for. ``allow_location(callsign)`` is the gateway's per-station privacy switch: a station it
refuses is never drawn or exported with coordinates."""
from __future__ import annotations

import re
import time
import uuid
from bisect import bisect_left
from typing import Callable, Optional

from m17link.telemetry import fieldplan, labexport, labstats, labsynth
from m17link.telemetry import measure as M
from m17link.telemetry.geo import bearing_deg, cardinal, distance_m

from .store import LabError, LabStore

META_KEYS = ("name", "note", "radios", "mode", "mode_policy", "frequency_hz", "power_setting", "antennas",
             "environment", "with_pi", "checkpoint_km", "leg", "providers", "clock_source", "clock_offset_s",
             "category", "synthetic_seed")
MAP_POINT_LIMIT = 4000
JOIN_WINDOW_S = 60.0          # a measurement of the fixed end is placed at the mobile's position report this close in time
BATCH_LIMIT = 5000


class LabService:
    def __init__(self, store: LabStore, *, allow_location: Optional[Callable[[str], bool]] = None,
                 clock: Callable[[], float] = time.time, stale_after_s: float = M.STALE_AFTER_S):
        self.store, self.clock, self.stale_after_s = store, clock, stale_after_s
        self.allow_location = allow_location or (lambda _c: True)

    # ---- experiments ----------------------------------------------------------------------------------------------
    def create(self, meta: dict, exp_id: Optional[str] = None) -> dict:
        unknown = set(meta) - set(META_KEYS)
        if unknown:
            raise LabError("bad_meta", f"unknown fields: {', '.join(sorted(unknown))}")
        cat = meta.get("category", "HOST")
        if cat not in M.CATEGORIES:
            raise LabError("bad_meta", "category")
        exp_id = exp_id or uuid.uuid4().hex[:12]
        self.store.create(exp_id, self.clock(), {**meta, "category": cat})
        return self.store.get(exp_id)

    def ingest(self, exp_id: str, docs: list) -> dict:
        exp = self.store.get(exp_id)
        if len(docs) > BATCH_LIMIT:
            raise LabError("too_many", f"at most {BATCH_LIMIT} records at once", 413)
        records, errors = [], []
        for i, d in enumerate(docs):
            try:
                r = M.from_dict(d)
                if r.experiment_id != exp["id"]:
                    raise M.MeasurementError("record belongs to another experiment")
                records.append(r)
            except M.MeasurementError as e:
                if len(errors) < 20:
                    errors.append({"index": i, "error": str(e)})
        out = self.store.add(records)
        out["invalid"] = len(docs) - len(records)
        out["errors"] = errors
        return out

    def marker(self, exp_id: str, note: str, *, position: Optional[dict] = None, observer: str = "A") -> dict:
        self.store.get(exp_id)
        now = self.clock()
        pos = None
        if position:
            pos = M.position(position.get("lat"), position.get("lon"), at=now, fix_time=position.get("fix_time"),
                             source="operator")
        r = M.Record(event_id=M.new_event_id(), experiment_id=exp_id, type="marker", utc=now, observer=observer,
                     position=pos, note=note[:200], source="lab-ui", category="HOST")
        self.store.add([r])
        return r.to_dict()

    def demo(self, seed: int = 1, policy: str = "fixed") -> dict:
        exp_id = f"synthetic-{policy}-{seed}"
        try:
            self.store.get(exp_id)
        except LabError:
            self.create({"name": f"ניסוי סינתטי ({'מסתגל' if policy == 'adaptive' else 'קבוע'}) #{seed}",
                         "category": "SYNTHETIC", "mode_policy": policy, "synthetic_seed": seed,
                         "radios": {"A": {"callsign": "N0SYN-A"}, "B": {"callsign": "N0SYN-B"}}}, exp_id)
            self.store.add(labsynth.experiment(seed, experiment_id=exp_id, policy=policy))
        return self.store.get(exp_id)

    # ---- views ----------------------------------------------------------------------------------------------------
    def _all(self, exp_id: str, **kw) -> list:
        self.store.get(exp_id)
        return list(self.store.records(exp_id, **kw))

    def summary(self, exp_id: str, since=None, until=None) -> dict:
        rs = self._all(exp_id, since=since, until=until)
        links = {}
        for link in (M.A_TO_B, M.B_TO_A):
            mine = [r for r in rs if r.link == link]
            last = max((r.utc for r in mine if r.type == "voice" or r.type == "sample"
                        or (r.delivery and r.delivery.state in ("ACKNOWLEDGED", "RECEIVED"))), default=None)
            links[link] = {"frames": labstats.frame_delivery(mine),
                           "messages": labstats.delivery_summary(mine), "last_evidence_utc": last}
        latest: dict = {}
        for r in rs:
            for m in r.metrics:
                latest[(r.link, m.name, m.direction)] = {**m.to_dict(), "link": r.link, "at": r.utc}
        return {"experiment": self.store.get(exp_id), "records": len(rs), "links": links,
                "latest_metrics": sorted(latest.values(), key=lambda m: (m["link"], m["name"], m["direction"])),
                "positions": labstats.position_delivery(rs),
                "recovery": labstats.recovery_events(rs),
                "categories": sorted({r.category for r in rs}),
                "from": rs[0].utc if rs else None, "to": rs[-1].utc if rs else None}

    def series(self, exp_id: str, metric: str, *, link: str = M.A_TO_B, direction: str = M.INBOUND,
               since=None, until=None, buckets: int = 300) -> dict:
        if metric not in M.METRICS:
            raise LabError("bad_metric", "unknown metric")
        pts, kinds, unavailable = [], set(), 0
        for r in self._all(exp_id, since=since, until=until, link=link):
            m = r.get(metric, direction)
            if m is None:
                continue
            kinds.add(m.kind)
            if m.value is None:
                unavailable += 1
            pts.append((r.utc, m.value))
        return {"metric": metric, "unit": M.METRICS[metric][0], "link": link, "direction": direction,
                "kinds": sorted(kinds), "unavailable": unavailable, "samples": len(pts),
                "points": labstats.bucket_series(pts, max(10, min(int(buckets), 1000)))}

    def events(self, exp_id: str, *, types=("mode", "sync_loss", "crc_fail", "marker", "message"), since=None,
               until=None, limit: int = 500) -> dict:
        rs = self._all(exp_id, since=since, until=until)
        out, mode = [], {}
        for r in rs:
            if r.mode_effective and r.link != M.UNKNOWN_LINK:
                if r.link in mode and mode[r.link] != r.mode_effective:
                    out.append({"utc": r.utc, "type": "mode", "link": r.link, "from": mode[r.link],
                                "to": r.mode_effective, "requested": r.mode_requested})
                mode[r.link] = r.mode_effective
            if r.type == "message" and r.delivery:
                out.append({"utc": r.utc, "type": "message", "link": r.link, "state": r.delivery.state,
                            "latency_s": r.delivery.latency_s, "key": r.delivery.message_key})
            elif r.type == "marker":
                out.append({"utc": r.utc, "type": "marker", "link": r.link, "note": r.note})
            for name in ("sync_loss", "crc_fail"):
                v = r.value(name)
                if v:
                    out.append({"utc": r.utc, "type": name, "link": r.link, "count": v})
        for e in labstats.recovery_events(rs):
            out.append({"utc": e["recovered_at"], "type": "recovery", "link": e["link"],
                        "duration_s": e["duration_s"], "basis": e["basis"]})
        out = sorted((e for e in out if e["type"] in types or e["type"] == "recovery"), key=lambda e: e["utc"])
        return {"total": len(out), "events": out[-max(1, min(limit, 5000)):]}

    def map(self, exp_id: str, *, metric: str = "frame_loss", link: str = M.A_TO_B, since=None, until=None,
            mobile: str = "A") -> dict:
        """Positions of A and B, their routes, markers, and the values of ``metric`` of one link direction placed
        where the ``mobile`` radio was: at its own position when it measured, else at its position report closest in
        time (at most ``JOIN_WINDOW_S``, marked ``joined``). A value without such a position is counted ``unplaced``,
        never placed elsewhere. Nothing is interpolated."""
        if metric not in M.METRICS:
            raise LabError("bad_metric", "unknown metric")
        rs = self._all(exp_id, since=since, until=until)
        now = self.clock()
        routes: dict = {"A": [], "B": []}
        last: dict = {}
        points, markers, withheld, unplaced = [], [], 0, 0
        track = sorted((r.position.fix_time or r.utc, r.position.lat, r.position.lon, r.position.validity)
                       for r in rs if r.observer == mobile and r.type != "marker" and r.position is not None
                       and r.position.lat is not None and self.allow_location(r.callsign or ""))
        times = [p[0] for p in track]
        for r in rs:
            m = r.get(metric)
            if r.link != link or m is None or r.observer == "SDR":
                continue
            own = r.position if r.observer == mobile else None
            if own is not None and own.lat is not None and self.allow_location(r.callsign or ""):
                at = (own.lat, own.lon, own.validity, False)
            else:
                i = bisect_left(times, r.utc)
                near = min(track[max(0, i - 1):i + 1], key=lambda p: abs(p[0] - r.utc), default=None)
                at = (near[1], near[2], near[3], True) if near and abs(near[0] - r.utc) <= JOIN_WINDOW_S else None
            if at is None:
                unplaced += 1
                continue
            points.append({"lat": at[0], "lon": at[1], "value": m.value, "kind": m.kind, "utc": r.utc,
                           "validity": at[2], "joined": at[3], "why": m.why})
        for r in rs:
            p = r.position
            if p is None or r.observer == "SDR":
                continue
            if not self.allow_location(r.callsign or ""):
                withheld += p.lat is not None
                continue
            if r.type == "marker":
                if p.lat is not None:
                    markers.append({"lat": p.lat, "lon": p.lon, "note": r.note, "utc": r.utc})
                continue
            if p.lat is None:
                last.setdefault(r.observer, {}).update(no_fix_since=r.utc, last_validity=p.validity)
                continue
            t = p.fix_time if p.fix_time is not None else r.utc
            cur = last.get(r.observer)
            if not cur or "lat" not in cur or t >= cur["t"]:
                last[r.observer] = {"lat": p.lat, "lon": p.lon, "t": t, "fix_time": p.fix_time, "utc": r.utc,
                                    "validity": p.validity, "accuracy_m": p.accuracy_m, "callsign": r.callsign,
                                    "last_validity": p.validity}
            routes[r.observer].append((t, p.lat, p.lon))
        for k, v in routes.items():
            dedup = []
            for t, la, lo in sorted(v):
                if not dedup or dedup[-1][1:] != [la, lo]:
                    dedup.append([t, la, lo])
            routes[k] = _thin(dedup, MAP_POINT_LIMIT)
        for obs, cur in last.items():
            if "lat" not in cur:
                continue
            age = max(0.0, now - cur["t"]) if cur["fix_time"] is not None else None
            cur["age_s"] = None if age is None else round(age, 1)
            cur["age_from_report_s"] = round(max(0.0, now - cur["utc"]), 1)
            stale = age is None or age >= self.stale_after_s or cur.get("no_fix_since", 0) > cur["utc"]
            cur["stale"] = stale
        rel = None
        a, b = last.get("A"), last.get("B")
        if a and b and "lat" in a and "lat" in b:
            br = bearing_deg(b["lat"], b["lon"], a["lat"], a["lon"])
            rel = {"distance_m": round(distance_m(b["lat"], b["lon"], a["lat"], a["lon"]), 1),
                   "bearing_deg": None if br is None else round(br, 1), "cardinal": cardinal(br),
                   "stale": a["stale"] or b["stale"]}
        return {"metric": metric, "unit": M.METRICS[metric][0], "link": link, "stations": last, "routes": routes,
                "points": _thin(points, MAP_POINT_LIMIT), "markers": markers, "relative": rel,
                "withheld_by_privacy": withheld, "unplaced": unplaced, "mobile": mobile, "coverage_inferred": False}

    def compare(self, exp_ids: list, *, min_n: int = 30) -> dict:
        rs = []
        for e in exp_ids[:10]:
            rs += self._all(e)
        out = labstats.compare(rs, min_n=min_n)
        out["experiments"] = exp_ids[:10]
        out["categories"] = sorted({r.category for r in rs})
        return out

    def ranges(self, exp_id: str) -> dict:
        """Ranges by checkpoint: the records after a "checkpoint N km" marker belong to it until the next one. The
        marker may declare what was sent there: "checkpoint 5 km voice=10 position=5"."""
        groups: dict = {}
        sent: dict = {}
        km = None
        for r in self._all(exp_id):
            if r.type == "marker" and r.note and r.note.startswith("checkpoint "):
                try:
                    km = float(r.note.split()[1])
                except (IndexError, ValueError):
                    km = None
                if km is not None:
                    sent[km] = {k: int(v) for k, v in re.findall(r"\b(voice|position)=(\d{1,4})\b", r.note)}
                continue
            if km is not None:
                groups.setdefault(km, []).append(r)
        return labstats.ranges(groups, sent=sent)

    def replay(self, exp_id: str, *, after: Optional[float] = None, limit: int = 200) -> dict:
        """The next records in time order after ``after`` (exclusive): the page plays them at its own speed."""
        rs = self._all(exp_id, since=after)
        if after is not None:
            rs = [r for r in rs if r.utc > after]
        chunk = rs[: max(1, min(limit, 2000))]
        if chunk:                                   # never split one instant across two pages
            chunk += [r for r in rs[len(chunk):] if r.utc == chunk[-1].utc]
        return {"records": [r.to_dict() for r in chunk], "next_after": chunk[-1].utc if chunk else after,
                "done": len(chunk) == len(rs)}

    # ---- export ---------------------------------------------------------------------------------------------------
    def export_preview(self, exp_id: str, include_positions: bool, since=None, until=None) -> dict:
        return labexport.preview(self._all(exp_id, since=since, until=until), include_positions=include_positions,
                                 allow_location=self.allow_location)

    def export(self, exp_id: str, fmt: str, include_positions: bool, since=None, until=None) -> tuple[str, str]:
        rs = self._all(exp_id, since=since, until=until)
        kw = {"include_positions": include_positions, "allow_location": self.allow_location}
        if fmt == "csv":
            return labexport.to_csv(rs, **kw), "text/csv; charset=utf-8"
        if fmt == "gpx":
            if not include_positions:
                raise LabError("positions_required", "a GPX file is nothing but coordinates: choose to include them")
            return labexport.to_gpx(rs, **kw), "application/gpx+xml"
        raise LabError("bad_format", "csv or gpx")

    @staticmethod
    def plan() -> dict:
        return {"checkpoints_km": fieldplan.CHECKPOINTS_KM, "optional_km": fieldplan.OPTIONAL_CHECKPOINTS_KM,
                "runs": fieldplan.plan()}


def _thin(xs: list, limit: int) -> list:
    """Every k-th item (and the last) when there are too many for a browser; never invents one."""
    if len(xs) <= limit:
        return xs
    k = len(xs) // limit + 1
    out = xs[::k]
    if out[-1] != xs[-1]:
        out.append(xs[-1])
    return out

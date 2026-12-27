# SPDX-License-Identifier: MIT
"""What the lab page asks for. ``allow_location(callsign)`` is the gateway's per-station privacy switch: a station it
refuses is never drawn or exported with coordinates."""
from __future__ import annotations

import csv
import math
import re
import time
import uuid
from pathlib import Path
from typing import Callable, Optional

from m17link.location_policy import EXPORT, REFUSED
from m17link.telemetry import counterdelta, fieldplan, labexport, labstats, labsynth, posassoc, reconcile, report, s5import
from m17link.telemetry import measure as M
from m17link.telemetry.geo import bearing_deg, cardinal, distance_m

from .store import LabError, LabStore

META_KEYS = ("name", "note", "radios", "mode", "mode_policy", "frequency_hz", "power_setting", "antennas",
             "environment", "with_pi", "checkpoint_km", "leg", "providers", "clock_source", "clock_offset_s",
             "category", "synthetic_seed", "speed_profile", "installation")
MAP_POINT_LIMIT = 4000
VIEW_LIMIT = 50_000            # records one view reads (the newest); a Pi must not load an unbounded experiment
DEFAULT_MAX_UNCERTAINTY_M = 250.0
BATCH_LIMIT = 5000


DEMO_NAMES = {"fixed": "IMBE 4400", "m17_3200": "Codec2 3200", "m17_1600": "Codec2 1600",
              "adaptive": "מדיניות היפותטית, לא קיימת במכשיר"}


class LabService:
    def __init__(self, store: LabStore, *, allow_location: Optional[Callable[[str], bool]] = None,
                 clock: Callable[[], float] = time.time, stale_after_s: float = M.STALE_AFTER_S,
                 research_dir: Optional[Path] = None, may_show: Callable[[], bool] = lambda: True,
                 may_export: Callable[[], bool] = lambda: True):
        """``may_show`` and ``may_export``: the operator's switches for coordinates on the page and in files (C13)."""
        self.may_show, self.may_export = may_show, may_export
        self.store, self.clock, self.stale_after_s = store, clock, stale_after_s
        self.allow_location = allow_location or (lambda _c: True)
        self.research_dir = research_dir

    # ---- experiments ----------------------------------------------------------------------------------------------
    def create(self, meta: dict, exp_id: Optional[str] = None) -> dict:
        unknown = set(meta) - set(META_KEYS)
        if unknown:
            raise LabError("bad_meta", f"unknown fields: {', '.join(sorted(unknown))}")
        offset = meta.get("clock_offset_s")
        if offset not in (None, ""):
            try:
                ok = math.isfinite(float(offset)) and abs(float(offset)) <= 86_400
            except (TypeError, ValueError, OverflowError):
                ok = False
            if not ok:
                raise LabError("bad_meta", "clock_offset_s: שדה clock_offset_s חייב להיות מספר שניות")
        if meta.get("speed_profile", "unknown") not in posassoc.PROFILES:
            raise LabError("bad_meta", f"speed_profile: one of {', '.join(posassoc.PROFILES)}")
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
                made = exp["meta"].get("category")
                if made in ("SYNTHETIC", "SIMULATION") and r.category in ("HARDWARE", "OWNER-REPORTED"):
                    r = M.replace(r, category=made)          # a file cannot turn a demonstration into evidence
                records.append(r)
            except M.MeasurementError as e:
                if len(errors) < 20:
                    errors.append({"index": i, "field": e.field, "error": str(e),
                                   "message": M.hebrew_error(f"רשומה {i + 1}", e)})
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
            self.create({"name": f"ניסוי סינתטי ({DEMO_NAMES[policy]}) #{seed}",
                         "category": "SYNTHETIC", "mode_policy": policy, "synthetic_seed": seed, "speed_profile": "urban",
                         "radios": {"A": {"callsign": "N0SYN-A"}, "B": {"callsign": "N0SYN-B"}}}, exp_id)
            self.store.add(labsynth.experiment(seed, experiment_id=exp_id, policy=policy))
        return self.store.get(exp_id)

    # ---- views ----------------------------------------------------------------------------------------------------
    def _all(self, exp_id: str, **kw) -> list:
        self.store.get(exp_id)
        return list(self.store.records(exp_id, limit=VIEW_LIMIT, newest=True, **kw))

    # ---- position association ---------------------------------------------------------------------------------------
    def _policy(self, exp: dict, profile: Optional[str], max_uncertainty_m: Optional[float]) -> posassoc.Policy:
        meta = exp["meta"]
        try:
            return posassoc.Policy(
                profile=profile or meta.get("speed_profile") or "unknown",
                max_uncertainty_m=DEFAULT_MAX_UNCERTAINTY_M if max_uncertainty_m is None else max_uncertainty_m,
                clock_offset_s=float(meta.get("clock_offset_s") or 0.0))
        except ValueError as e:
            raise LabError("bad_policy", str(e)) from None

    def _locator(self, rs: list, policy: posassoc.Policy, mobile: str) -> Callable[[M.Record], posassoc.Located]:
        """Where the mobile radio was when a record was made. Only its own fixes are used, and none of a station whose
        position may not be shown."""
        fixes = posassoc.track(((r.utc, r.position) for r in rs
                                if r.observer == mobile and r.type != "marker" and r.position is not None
                                and self.allow_location(r.callsign or "")), policy)
        times = [f.t for f in fixes]
        t0 = rs[0].utc if rs else 0.0
        return lambda r: posassoc.associate(r.utc, fixes, policy, since_sync_s=r.utc - t0, times=times)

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
        for r in self._deltas(exp_id, since, until, link):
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

    def _deltas(self, exp_id: str, since=None, until=None, link=None) -> list:
        """Running totals as deltas. Computed before the time window is applied, so a window keeps its baseline."""
        rs = counterdelta.as_deltas(self._all(exp_id, link=link))
        return [r for r in rs if (since is None or r.utc >= since) and (until is None or r.utc <= until)]

    def events(self, exp_id: str, *, types=("mode", "sync_loss", "crc_fail", "marker", "message"), since=None,
               until=None, limit: int = 500) -> dict:
        rs = self._deltas(exp_id, since, until)
        replay_skipped = counterdelta.replayed_copies(rs)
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
            for name in () if replay_skipped and r.source == "replay" else ("sync_loss", "crc_fail"):
                v = r.value(name)
                if v:
                    out.append({"utc": r.utc, "type": name, "link": r.link, "count": v, "source": r.source})
        for e in labstats.recovery_events(rs):
            out.append({"utc": e["recovered_at"], "type": "recovery", "link": e["link"],
                        "duration_s": e["duration_s"], "basis": e["basis"]})
        out = sorted((e for e in out if e["type"] in types or e["type"] == "recovery"), key=lambda e: e["utc"])
        return {"total": len(out), "events": out[-max(1, min(limit, 5000)):], "replay_not_counted": replay_skipped}

    def map(self, exp_id: str, *, metric: str = "frame_loss", link: str = M.A_TO_B, since=None, until=None,
            mobile: str = "A", profile: Optional[str] = None, max_uncertainty_m: Optional[float] = None,
            confidence: Optional[list] = None) -> dict:
        """Positions of A and B, their routes, markers, and the values of ``metric`` of one link direction placed
        where the ``mobile`` radio was (``m17link.telemetry.posassoc``). Each point says how it was placed and with
        what uncertainty; a value that cannot be placed within the limit is counted ``unlocated``, never drawn."""
        if metric not in M.METRICS:
            raise LabError("bad_metric", "unknown metric")
        want = set(confidence or posassoc.CLASSES[:3])
        if want - set(posassoc.CLASSES[:3]):
            raise LabError("bad_confidence", "confidence: observed, interpolated, estimated")
        exp = self.store.get(exp_id)
        policy = self._policy(exp, profile, max_uncertainty_m)
        rs = self._deltas(exp_id, since, until)
        now = self.clock()
        if not self.may_show():                     # the same answer with nothing to draw, and it says why
            return {"metric": metric, "unit": M.METRICS[metric][0], "link": link, "stations": {},
                    "routes": {"A": [], "B": []}, "points": [], "markers": [], "relative": None,
                    "position_withheld": True, "withheld_by_privacy": 0, "not_stored": 0, "unplaced": 0, "mobile": mobile,
                    "location": {c: 0 for c in posassoc.CLASSES}, "unlocated_reasons": {}, "filtered_out": 0,
                    "policy": {"profile": policy.profile, "speed_bound_mps": posassoc.PROFILES[policy.profile],
                               "max_uncertainty_m": policy.max_uncertainty_m}, "coverage_inferred": False}
        locate = self._locator(rs, policy, mobile)
        routes: dict = {"A": [], "B": []}
        last: dict = {}
        points, markers, withheld, filtered, not_stored = [], [], 0, 0, 0
        location = {c: 0 for c in posassoc.CLASSES}
        reasons: dict = {}
        for r in rs:
            m = r.get(metric)
            if r.link != link or m is None or r.observer == "SDR":
                continue
            at = locate(r)
            location[at.cls] += 1
            if at.cls == posassoc.UNLOCATED:
                reasons[at.reason] = reasons.get(at.reason, 0) + 1
                continue
            if at.cls not in want:
                filtered += 1
                continue
            points.append({"lat": at.lat, "lon": at.lon, "value": m.value, "kind": m.kind, "utc": r.utc,
                           "class": at.cls, "uncertainty_m": at.uncertainty_m, "dt_s": at.dt_s,
                           "accuracy_assumed": at.accuracy_assumed, "why": m.why})
        for r in rs:
            p = r.position
            if p is None or r.observer == "SDR":
                continue
            if M.not_stored(p):
                not_stored += 1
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
                "withheld_by_privacy": withheld, "not_stored": not_stored, "unplaced": location[posassoc.UNLOCATED], "mobile": mobile,
                "location": location, "unlocated_reasons": reasons, "filtered_out": filtered,
                "policy": {"profile": policy.profile, "speed_bound_mps": posassoc.PROFILES[policy.profile],
                           "max_uncertainty_m": policy.max_uncertainty_m}, "coverage_inferred": False}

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
        marker may declare what was sent there: "checkpoint 5 km voice=10 position=5". A declared checkpoint is a
        point even when nothing was received there, and two legs to one checkpoint add up."""
        self.store.get(exp_id)
        groups: dict = {}
        legs: dict = {}
        km = None
        for r in self.store.records(exp_id):                # all of them: a cut would drop early checkpoints
            if r.type == "marker" and r.note and r.note.startswith("checkpoint "):
                try:
                    km = float(r.note.split()[1])
                except (IndexError, ValueError):
                    km = None
                if km is not None:
                    groups.setdefault(km, [])
                    legs.setdefault(km, []).append(
                        {k: int(v) for k, v in re.findall(r"\b(voice|position)=(\d{1,4})\b", r.note)})
                continue
            if km is not None:
                groups[km].append(r)
        sent = {}
        for k, each in legs.items():
            names = {n for leg in each for n in leg}
            sent[k] = {n: sum(leg.get(n, 0) for leg in each) for n in names}
            sent[k]["partial"] = sorted(n for n in names if any(n not in leg for leg in each))
        return labstats.ranges(groups, sent=sent)

    def replay(self, exp_id: str, *, after: Optional[float] = None, limit: int = 200) -> dict:
        """The next records in time order after ``after`` (exclusive): the page plays them at its own speed."""
        rs = self._all(exp_id, since=after)
        if after is not None:
            rs = [r for r in rs if r.utc > after]
        chunk = rs[: max(1, min(limit, 2000))]
        if chunk:                                   # never split one instant across two pages
            chunk += [r for r in rs[len(chunk):] if r.utc == chunk[-1].utc]
        return {"records": [self._shown(r) for r in chunk], "next_after": chunk[-1].utc if chunk else after,
                "done": len(chunk) == len(rs)}

    def _shown(self, r: M.Record) -> dict:
        """A record as a viewer may see it: a station that refused sharing has no position, only the fact of it."""
        d = r.to_dict()
        if M.not_stored(r.position) or r.position is not None and not self.allow_location(r.callsign or ""):
            d.pop("position", None)
            d["position_withheld"] = True
        return d

    # ---- reconciliation, report, research ---------------------------------------------------------------------------
    def reconcile(self, exp_id: str, *, limit: int = 500) -> dict:
        out = reconcile.reconcile(self._all(exp_id))
        txs = out.pop("transmissions")
        return {**out, "total": len(txs), "transmissions": [t.to_dict() for t in txs[-max(1, min(limit, 5000)):]]}

    def import_sheet(self, exp_id: str, text: str) -> dict:
        exp = self.store.get(exp_id)
        records, errors = reconcile.parse_sheet(text, exp_id, category=exp["meta"].get("category", "HOST"))
        return {**self.store.add(records), "rows": len(records), "errors": errors}

    def report(self, exp_id: str) -> dict:
        exp = self.store.get(exp_id)
        rs = self._all(exp_id)
        locate = self._locator(rs, self._policy(exp, None, None), "A")
        location = {c: 0 for c in posassoc.CLASSES}
        for r in rs:
            if r.type in ("voice", "sample") and r.observer != "SDR":
                location[locate(r).cls] += 1
        out = report.build(exp, rs, ranges=self.ranges(exp_id), location=location)
        total = self.store.count(exp_id)
        bad = self.store.quarantined.get(exp_id, 0)
        if bad:
            out["warnings"].insert(0, f"{bad} רשומות שמורות אינן קריאות ולא נכללו.")
        elif total > len(rs):
            out["warnings"].insert(0, f"הדוח מבוסס על {len(rs)} הרשומות האחרונות מתוך {total}.")
        return out

    def report_html(self, exp_id: str) -> str:
        return report.to_html(self.report(exp_id))

    def research(self) -> dict:
        d = self.research_dir
        if d is None or not (Path(d) / "system.csv").is_file():
            return {"available": False, "provenance": "SIMULATED", "expected": "system.csv, delivery.csv"}
        source = Path(d) / "COMMIT"
        try:
            commit = source.read_text().strip()[:40] if source.is_file() else None
            return {"available": True, **s5import.load(d, commit=commit)}
        except (OSError, ValueError, TypeError, KeyError, AttributeError, csv.Error) as e:
            what = str(e)[:150] if isinstance(e, ValueError) else type(e).__name__
            raise LabError("bad_research", f"קובצי המחקר אינם תקינים ולא נטענו ({what})") from None

    # ---- export ---------------------------------------------------------------------------------------------------
    def export_preview(self, exp_id: str, include_positions: bool, since=None, until=None) -> dict:
        rs = self._all(exp_id, since=since, until=until)
        stored = self.store.count(exp_id)
        include_positions = include_positions and self.may_export()
        return {"positions_allowed": self.may_export(), **labexport.preview(rs, include_positions=include_positions, allow_location=self.allow_location),
                "stored": stored, "truncated": len(rs) >= VIEW_LIMIT and stored > len(rs)}

    def export(self, exp_id: str, fmt: str, include_positions: bool, since=None, until=None) -> tuple[str, str]:
        """The export switch wins over what was asked: a table comes without coordinates, a GPX file not at all."""
        if fmt == "gpx" and not self.may_export():
            raise LabError(REFUSED[EXPORT], "exporting coordinates is switched off", 409)
        include_positions = include_positions and self.may_export()
        rs = self._all(exp_id, since=since, until=until)          # the raw totals are the evidence
        stored = self.store.count(exp_id)
        cut = f"CUT: the newest {len(rs)} of {stored} records" if len(rs) >= VIEW_LIMIT and stored > len(rs) else ""
        kw = {"include_positions": include_positions, "allow_location": self.allow_location, "cut": cut}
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

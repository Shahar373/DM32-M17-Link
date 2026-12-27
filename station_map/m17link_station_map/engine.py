# SPDX-License-Identifier: MIT
"""The ingest engine: validation -> source allow-list -> identity -> deduplication -> merge -> storage.

Rules enforced here (each has a regression test in ``tests/station_map``):

* **One station, one marker.** The station key never contains the channel, frequency, receiver or transport. A
  station heard on a new channel or by another receiver updates its existing record and track.
* **Duplicates** (the same transmission heard by several receivers, or a re-sent file) are merged: the receivers
  are recorded, the position is not applied twice and the track gets no extra point.
* **Out-of-order** reports (an older fix arriving after a newer one) never move the marker back. They go into the
  history (marked late) if history is on.
* **No fix** reports keep the last valid position but mark the station "no valid fix"; nothing is guessed.
* **Consent.** Coordinates are used only from reports with ``consent_state = "shared"``. ``withdrawn`` removes the
  station's position (and, by default, its history) and shows "sharing disabled".
* **Sources.** Events are accepted only from allow-listed sources; ``simulator`` only while simulation is allowed and
  only with ``simulation: true``.
"""
from __future__ import annotations

import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Callable

from . import timeutil
from .config import Config
from .identity import AliasTable
from .model import (STATUS_CURRENT, STATUS_NEVER, STATUS_NO_FIX, STATUS_OLD, STATUS_RECENT,
                    STATUS_SHARING_DISABLED, STATUS_STALE, LocationEvent, Position, Station)
from .store import Store
from .validation import ValidationPolicy, validate_event

MAX_MESSAGES_PER_STATION = 20
SEEN_HORIZON_S = 3600.0   # dedupe keys kept in the database (survive a restart)
SEEN_MEMORY_S = 120.0     # ... and in memory, as a cache in front of the database (misses fall back to it)
SEEN_MEMORY_MAX = 20000   # hard cap of the in-memory cache, whatever the event rate
SIMULATOR_SOURCE = "simulator"


@dataclass
class IngestResult:
    outcome: str  # rejected | untrusted_source | duplicate | position | late | no_fix | heard | withdrawn
    station_id: str | None = None
    errors: list[tuple[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"outcome": self.outcome, "station_id": self.station_id,
                "errors": [{"code": c, "detail": d} for c, d in self.errors], "warnings": self.warnings}


def classify(st: Station, now: float, thr) -> tuple[str, float | None]:
    """Display state of a station and the age (s) of its position. Mirrors ``web/status.js``."""
    if st.consent_state == "withdrawn":
        return STATUS_SHARING_DISABLED, None
    if st.position is None:
        return (STATUS_NO_FIX if st.gps_valid_now is False else STATUS_NEVER), None
    age = max(0.0, now - st.position.time)
    if st.gps_valid_now is False and (st.gps_state_time or 0) >= st.position.received_time:
        return STATUS_NO_FIX, age
    if age < thr.current_s:
        # Without a fix time the age is only the time since reception: the radio may have re-sent an old fix,
        # so such a position is never shown as current (at best "recent", with "fix time unknown").
        return (STATUS_RECENT if st.position.fix_time is None else STATUS_CURRENT), age
    if age < thr.recent_s:
        return STATUS_RECENT, age
    if age < thr.stale_s:
        return STATUS_STALE, age
    return STATUS_OLD, age


class Engine:
    def __init__(self, config: Config, store: Store, clock: Callable[[], float] = timeutil.now):
        self.config = config
        self.store = store
        self.clock = clock
        self.lock = threading.RLock()
        self.policy = ValidationPolicy(reject_null_island=config.reject_null_island,
                                       max_future_skew_s=config.max_future_skew_s)
        self.stations: dict[str, Station] = store.load_stations()
        self.aliases = AliasTable(store.aliases())
        self._seen: OrderedDict[str, tuple[str, float, list[str]]] = OrderedDict()
        self._last_report: dict[str, tuple[float, float | None, float | None, str | None]] = {}
        self.changed: set[str] = set()
        self.removed: set[str] = set()
        self.sources: dict[str, dict[str, Any]] = {}
        self.counters = {"accepted": 0, "rejected": 0, "untrusted": 0, "duplicates": 0, "late": 0, "positions": 0}
        self.reject_reasons: dict[str, int] = {}
        self.last_event_time: float | None = None
        self.listeners: list[Callable[[], None]] = []
        self.allow_simulation = config.simulation_allowed
        self.retention_counters = {"archived": 0, "revived": 0, "deleted_real": 0, "deleted_simulated": 0,
                                   "last_run_t": None}

    # ---- public ---------------------------------------------------------------------------------------------
    def ingest(self, raw: Any, transport: str = "api") -> IngestResult:
        return self.ingest_many([raw], transport)[0]

    def ingest_many(self, raws: list[Any], transport: str = "api") -> list[IngestResult]:
        now = self.clock()
        results: list[IngestResult] = []
        dirty: dict[str, Station] = {}
        history_rows: list[tuple] = []
        with self.lock, self.store.lock:
            self.store.begin()
            try:
                for raw in raws:
                    results.append(self._one(raw, now, transport, dirty, history_rows))
                if dirty:
                    self.store.save_stations(dirty.values())
                if history_rows:
                    self.store.add_positions(history_rows)
                self.store.commit()
            except BaseException:
                self.store.rollback()
                raise
            self.changed.update(dirty)
        if dirty:
            for cb in list(self.listeners):
                cb()
        return results

    def is_source_allowed(self, source: str, simulation: bool) -> bool:
        if source == SIMULATOR_SOURCE:
            return self.allow_simulation and simulation
        return source in self.config.allowed_sources

    # ---- the pipeline ---------------------------------------------------------------------------------------
    def _reject(self, code: str) -> None:
        self.counters["rejected"] += 1
        self.reject_reasons[code] = self.reject_reasons.get(code, 0) + 1

    def _one(self, raw: Any, now: float, transport: str, dirty: dict, history_rows: list) -> IngestResult:
        vr = validate_event(raw, now=now, policy=self.policy)
        if not vr.ok:
            self._reject(vr.errors[0][0])
            return IngestResult("rejected", None, vr.errors, vr.warnings)
        ev = vr.event
        assert ev is not None
        src = self.sources.get(ev.source)
        if src is None:
            # K18: bounded; a sender inventing source names cannot grow this without limit
            while len(self.sources) >= max(16, int(self.config.retention.max_sources)):
                oldest = min(self.sources, key=lambda k: self.sources[k]["last_event"] or 0.0)
                del self.sources[oldest]
                self.counters["sources_dropped"] = self.counters.get("sources_dropped", 0) + 1
            src = self.sources[ev.source] = {"events": 0, "rejected": 0, "last_event": None,
                                             "transport": transport, "simulation": ev.simulation}
        if not self.is_source_allowed(ev.source, ev.simulation):
            self.counters["untrusted"] += 1
            src["rejected"] += 1
            self._reject("untrusted_source")
            return IngestResult("untrusted_source", None, [("untrusted_source",
                                                            f"source {ev.source!r} is not on the allow-list")],
                                ev.warnings)
        src["events"] += 1
        src["last_event"] = now
        src["transport"] = transport
        self.last_event_time = now
        self.counters["accepted"] += 1

        sid = self.aliases.resolve(ev.station_id)
        ev.station_id = sid
        st = self.stations.get(sid)
        if st is None:
            st = self._revive(sid)          # K18: an archived station heard again comes back with its history
        if st is not None and st.simulation != ev.simulation:
            # A station is real or simulated for life: simulated data must never update (or, through
            # "clear simulation", delete) a real station, and real reports never land on a simulated one.
            self.counters["accepted"] -= 1
            src["events"] -= 1
            self._reject("simulation_mismatch")
            return IngestResult("rejected", sid, [("simulation_mismatch",
                                                   "this station id is already used by "
                                                   + ("simulated" if st.simulation else "real") + " reports")],
                                ev.warnings)
        if st is None:
            st = Station(station_id=sid, first_heard=ev.received_time, simulation=ev.simulation)
            self.stations[sid] = st

        # ---- deduplication --------------------------------------------------------------------------------
        dup = self._check_duplicate(ev, st)
        if dup:
            self.counters["duplicates"] += 1
            st.counters["duplicates"] = st.counters.get("duplicates", 0) + 1
            if ev.receiver_id:
                st.receivers[ev.receiver_id] = max(st.receivers.get(ev.receiver_id, 0.0), ev.received_time)
            dirty[sid] = st
            return IngestResult("duplicate", sid, [], ev.warnings)

        st.counters["reports"] = st.counters.get("reports", 0) + 1
        self._update_heard(st, ev)

        # ---- consent --------------------------------------------------------------------------------------
        if ev.consent_state == "withdrawn":
            st.consent_state = "withdrawn"
            st.position = st.stored_position = None
            st.last_position_received = None
            if self.config.delete_history_on_withdraw:
                self.store.conn.execute("DELETE FROM positions WHERE station_id=?", (sid,))
                history_rows[:] = [r for r in history_rows if r[0] != sid]
            dirty[sid] = st
            return IngestResult("withdrawn", sid, [], ev.warnings)
        if ev.consent_state == "shared":
            st.consent_state = "shared"

        outcome = "heard"
        if ev.has_position:
            if ev.consent_state != "shared":
                ev.warnings.append("position_without_consent_discarded")
            else:
                outcome = self._apply_position(st, ev, history_rows)
        elif ev.fix_valid is False:
            if st.gps_state_time is None or ev.received_time >= st.gps_state_time:
                st.gps_valid_now = False
                st.gps_state_time = ev.received_time
            outcome = "no_fix"

        dirty[sid] = st
        return IngestResult(outcome, sid, [], ev.warnings)

    def _check_duplicate(self, ev: LocationEvent, st: Station) -> bool:
        sid = st.station_id
        keys = []
        if ev.event_id:
            keys.append(f"id:{sid}:{ev.event_id}")
        if ev.sequence is not None:
            keys.append(f"seq:{sid}:{ev.boot_id or ''}:{ev.sequence}")
        if ev.has_position and ev.fix_time is not None and "fix_time_from_position_age" not in ev.warnings:
            keys.append(f"fix:{sid}:{ev.fix_time:.3f}:{ev.latitude:.6f}:{ev.longitude:.6f}")
        rx = ev.receiver_id or ""
        for k in keys:
            hit = self._seen.get(k)
            if hit is None:
                row = self.store.seen_get(k)
                if row is not None:
                    hit = (row[0], ev.received_time, row[1])
            if hit is not None:
                receivers = hit[2]
                if rx and rx not in receivers:
                    receivers = receivers + [rx]
                    self.store.seen_put(k, sid, hit[1], receivers)
                self._seen[k] = (hit[0], hit[1], receivers)
                return True
        if not keys:
            # No identifier at all (for example a VD v1 location without fix time): the same coordinates from a
            # *different* receiver inside the dedupe window are one transmission heard twice.
            last = self._last_report.get(sid)
            if last is not None:
                t, lat, lon, last_rx = last
                if (abs(ev.received_time - t) <= self.config.dedupe_window_s and rx and last_rx and rx != last_rx
                        and lat == ev.latitude and lon == ev.longitude):
                    return True
        else:
            for k in keys:
                self._seen[k] = (sid, ev.received_time, [rx] if rx else [])
                self.store.seen_put(k, sid, ev.received_time, [rx] if rx else [])
            while len(self._seen) > SEEN_MEMORY_MAX:
                self._seen.popitem(last=False)
        self._last_report[sid] = (ev.received_time, ev.latitude, ev.longitude, rx or None)
        return False

    def _update_heard(self, st: Station, ev: LocationEvent) -> None:
        if ev.receiver_id:
            st.receivers[ev.receiver_id] = max(st.receivers.get(ev.receiver_id, 0.0), ev.received_time)
        if ev.channel:
            st.channels[ev.channel] = max(st.channels.get(ev.channel, 0.0), ev.received_time)
            if len(st.channels) > 32:
                for k in sorted(st.channels, key=st.channels.get)[:-32]:
                    del st.channels[k]
        if ev.message_text:
            st.messages.append({"t": ev.received_time, "text": ev.message_text, "receiver_id": ev.receiver_id})
            st.messages.sort(key=lambda m: m["t"])
            del st.messages[:-MAX_MESSAGES_PER_STATION]
        if ev.boot_id and ev.boot_id != st.boot_id:
            if st.boot_id is not None:
                st.counters["restarts"] = st.counters.get("restarts", 0) + 1
            st.boot_id = ev.boot_id
        if ev.sequence is not None:
            st.last_sequence = ev.sequence
        if st.last_heard is not None and ev.received_time < st.last_heard:
            return  # an older report does not overwrite newer link data
        st.last_heard = ev.received_time
        st.last_source = ev.source
        st.last_receiver = ev.receiver_id or st.last_receiver
        if ev.channel:
            st.last_channel = ev.channel
        if ev.frequency_hz is not None:
            st.last_frequency_hz = ev.frequency_hz
        if ev.protocol:
            st.last_protocol = ev.protocol
        if ev.battery_percent is not None:
            st.battery_percent = ev.battery_percent
        if ev.link_quality is not None:
            st.link_quality = ev.link_quality
        if ev.callsign and ev.callsign != st.callsign:
            if st.callsign:
                st.callsign_history = (st.callsign_history + [st.callsign])[-10:]
            st.callsign = ev.callsign
        if ev.display_name:
            st.display_name = ev.display_name

    def _apply_position(self, st: Station, ev: LocationEvent, history_rows: list) -> str:
        assert ev.latitude is not None and ev.longitude is not None
        pos = Position(latitude=ev.latitude, longitude=ev.longitude, fix_time=ev.fix_time,
                       received_time=ev.received_time, altitude_m=ev.altitude_m, speed_kmh=ev.speed_kmh,
                       heading_deg=ev.heading_deg, accuracy_m=ev.accuracy_m, receiver_id=ev.receiver_id,
                       channel=ev.channel, source=ev.source)
        late = st.position is not None and pos.time < st.position.time
        if late:
            self.counters["late"] += 1
            st.counters["late"] = st.counters.get("late", 0) + 1
        else:
            st.position = pos
            st.last_position_received = ev.received_time
            st.fix_time_unknown = ev.fix_time is None
            self.counters["positions"] += 1
        if st.gps_state_time is None or ev.received_time >= st.gps_state_time:
            st.gps_valid_now = True
            st.gps_state_time = ev.received_time
        h = self.config.history
        if (h.simulation_enabled if ev.simulation else h.real_enabled):
            st.stored_position = st.position
            history_rows.append((st.station_id, pos.time, pos.fix_time, pos.received_time, pos.latitude,
                                 pos.longitude, pos.altitude_m, pos.speed_kmh, pos.heading_deg, pos.accuracy_m,
                                 pos.receiver_id, pos.channel, pos.source, int(ev.simulation), int(late)))
        return "late" if late else "position"

    def _revive(self, sid: str) -> Station | None:
        st = self.store.load_archived(sid)
        if st is not None:
            self.stations[sid] = st
            self.retention_counters["revived"] += 1
        return st

    # ---- operator actions -----------------------------------------------------------------------------------
    def restore_archived(self, station_id: str) -> bool:
        """Bring an archived station back onto the map (it is archived again later if it stays silent)."""
        with self.lock, self.store.lock:
            if station_id in self.stations:
                return True
            st = self._revive(station_id)
            if st is None:
                return False
            # counted from now, so the next maintenance does not archive it again at once
            st.counters["restored_at"] = int(self.clock())
            self.store.save_stations([st])
            self.changed.add(station_id)
        self._notify()
        return True

    def set_favorite(self, station_id: str, fav: bool) -> bool:
        with self.lock, self.store.lock:
            st = self.stations.get(station_id)
            if st is None:
                return False
            st.favorite = fav
            self.store.save_stations([st])
            self.changed.add(station_id)
        self._notify()
        return True

    def delete_station(self, station_id: str) -> bool:
        with self.lock, self.store.lock:
            if self.stations.pop(station_id, None) is None and self.store.load_archived(station_id) is None:
                return False
            self.store.delete_station(station_id)
            self._last_report.pop(station_id, None)
            self._seen = OrderedDict((k, v) for k, v in self._seen.items() if v[0] != station_id)
            self.removed.add(station_id)
        self._notify()
        return True

    def delete_history(self, station_id: str | None = None) -> int:
        return self.store.delete_history(station_id)

    def merge_station(self, old: str, new: str) -> bool:
        """Operator action for an identity change: ``old`` becomes an alias of ``new``; its marker goes away."""
        with self.lock, self.store.lock:
            if old not in self.stations or new not in self.stations or old == new:
                return False
            if self.stations[old].simulation != self.stations[new].simulation:
                return False  # never fold simulated data into a real station or the reverse
            self.aliases.add(old, new)
            self.store.set_alias(old, new)
            self.store.conn.execute("UPDATE positions SET station_id=? WHERE station_id=?", (new, old))
            o = self.stations.pop(old)
            n = self.stations[new]
            n.callsign_history = (n.callsign_history + [c for c in [o.callsign] if c]
                                  + o.callsign_history)[-10:]
            for k, v in o.receivers.items():
                n.receivers[k] = max(n.receivers.get(k, 0.0), v)
            for k, v in o.channels.items():
                n.channels[k] = max(n.channels.get(k, 0.0), v)
            if o.position and (n.position is None or o.position.time > n.position.time):
                n.position = o.position
            if o.stored_position and (n.stored_position is None or o.stored_position.time > n.stored_position.time):
                n.stored_position = o.stored_position
            self.store.conn.execute("DELETE FROM stations WHERE station_id=?", (old,))
            self.store.save_stations([n])
            self.removed.add(old)
            self.changed.add(new)
        self._notify()
        return True

    def clear_simulation(self) -> int:
        """Remove every simulated station and its history (reset of the demo)."""
        with self.lock, self.store.lock:
            sims = [sid for sid, st in self.stations.items() if st.simulation]
            for sid in sims:
                self.stations.pop(sid)
                self.store.delete_station(sid)
                self._last_report.pop(sid, None)
                self.removed.add(sid)
            self._seen = OrderedDict((k, v) for k, v in self._seen.items() if v[0] not in sims)
            self.store.conn.execute("DELETE FROM positions WHERE simulation=1")
        self._notify()
        return len(sims)

    def maintenance(self) -> dict:
        now = self.clock()
        h = self.config.history
        n_hist = self.store.prune_history(now - h.retention_hours * 3600.0, h.max_points_per_station)
        horizon = now - max(SEEN_HORIZON_S, self.config.dedupe_window_s)
        n_seen = self.store.prune_seen(horizon)
        mem_horizon = now - max(SEEN_MEMORY_S, self.config.dedupe_window_s)
        with self.lock:
            self._seen = OrderedDict((k, v) for k, v in self._seen.items() if v[1] >= mem_horizon)
        ret = self.apply_retention(now)
        return {"history_pruned": n_hist, "seen_pruned": n_seen, **ret}

    def apply_retention(self, now: float | None = None) -> dict:
        """K18: archive (non-destructive) and, only where a policy says so, delete inactive stations.

        Inactivity is measured from the last report (or the first, or a manual restore). Favorites are exempt. Real
        stations are deleted only with ``retention.delete_inactive_days`` > 0, which the operator sets."""
        now = self.clock() if now is None else now
        r = self.config.retention
        arch_s = r.archive_inactive_days * 86400.0
        del_real_s = r.delete_inactive_days * 86400.0
        del_sim_s = r.simulation_delete_inactive_hours * 3600.0
        to_archive: list[str] = []
        to_delete: dict[str, bool] = {}          # station id -> simulated
        with self.lock:
            for sid, st in self.stations.items():
                if st.favorite:
                    continue
                last = max(st.last_heard or st.first_heard or 0.0, float(st.counters.get("restored_at", 0)))
                idle = now - last
                limit = del_sim_s if st.simulation else del_real_s
                if limit and idle > limit:
                    to_delete[sid] = st.simulation
                elif arch_s and idle > arch_s:
                    to_archive.append(sid)
        with self.lock, self.store.lock:
            # stations archived earlier whose deletion time has come (not in memory any more)
            if del_real_s:
                for sid in self.store.expired_archived(now - del_real_s, False):
                    to_delete.setdefault(sid, False)
            if del_sim_s:
                for sid in self.store.expired_archived(now - del_sim_s, True):
                    to_delete.setdefault(sid, True)
            if to_archive or to_delete:
                self.store.begin()
                try:
                    self.store.archive_stations(to_archive)
                    for sid in to_delete:
                        self.store.delete_station(sid)
                    self.store.commit()
                except BaseException:
                    self.store.rollback()
                    raise
            gone = set(to_archive) | set(to_delete)
            for sid in gone:
                if self.stations.pop(sid, None) is not None:
                    self.removed.add(sid)
                    self.changed.discard(sid)
                self._last_report.pop(sid, None)
            for sim in to_delete.values():
                self.retention_counters["deleted_simulated" if sim else "deleted_real"] += 1
            if to_delete:
                dead = set(to_delete)
                self._seen = OrderedDict((k, v) for k, v in self._seen.items() if v[0] not in dead)
            self.retention_counters["archived"] += len(to_archive)
            self.retention_counters["last_run_t"] = now
        if gone:
            self._notify()
        return {"archived": len(to_archive), "deleted": len(to_delete)}

    def _notify(self) -> None:
        for cb in list(self.listeners):
            cb()

    # ---- views ----------------------------------------------------------------------------------------------
    def view(self, st: Station, now: float | None = None) -> dict:
        now = self.clock() if now is None else now
        status, age = classify(st, now, self.config.thresholds)
        p = st.position
        return {
            "station_id": st.station_id,
            "callsign": st.callsign,
            "display_name": st.display_name,
            "status": status,
            "position_age_s": age,
            "position": None if p is None else {
                "lat": p.latitude, "lon": p.longitude, "alt": p.altitude_m, "speed": p.speed_kmh,
                "heading": p.heading_deg, "accuracy": p.accuracy_m,
                "fix_time": timeutil.iso(p.fix_time), "fix_time_t": p.fix_time,
                "received_time": timeutil.iso(p.received_time), "received_time_t": p.received_time,
                "time_t": p.time, "receiver_id": p.receiver_id, "channel": p.channel, "source": p.source,
            },
            "fix_time_unknown": st.fix_time_unknown,
            "gps_valid_now": st.gps_valid_now,
            "gps_state_time_t": st.gps_state_time,
            "first_heard_t": st.first_heard,
            "last_heard_t": st.last_heard,
            "last_position_received_t": st.last_position_received,
            "last_source": st.last_source,
            "last_receiver": st.last_receiver,
            "last_channel": st.last_channel,
            "last_frequency_hz": st.last_frequency_hz,
            "last_protocol": st.last_protocol,
            "battery_percent": st.battery_percent,
            "link_quality": None if st.link_quality is None else {
                "rssi_dbm": st.link_quality.rssi_dbm, "snr_db": st.link_quality.snr_db,
                "ber": st.link_quality.ber, "quality_percent": st.link_quality.quality_percent},
            "simulation": st.simulation,
            "consent_state": st.consent_state,
            "favorite": st.favorite,
            "receivers": st.receivers,
            "channels": st.channels,
            "messages": st.messages[-5:],
            "counters": st.counters,
            "callsign_history": st.callsign_history,
        }

    def snapshot(self) -> list[dict]:
        now = self.clock()
        with self.lock:
            return [self.view(st, now) for st in self.stations.values()]

    def take_changes(self) -> tuple[list[dict], list[str]]:
        now = self.clock()
        with self.lock:
            ch = [self.view(self.stations[s], now) for s in self.changed if s in self.stations]
            rm = list(self.removed)
            self.changed.clear()
            self.removed.clear()
        return ch, rm

    def summary(self) -> dict:
        now = self.clock()
        counts: dict[str, int] = {}
        with self.lock:
            for st in self.stations.values():
                s, _ = classify(st, now, self.config.thresholds)
                counts[s] = counts.get(s, 0) + 1
            n = len(self.stations)
        active = sum(counts.get(k, 0) for k in (STATUS_CURRENT, STATUS_RECENT))
        with_gps = sum(counts.get(k, 0) for k in (STATUS_CURRENT, STATUS_RECENT, STATUS_STALE, STATUS_OLD))
        return {"stations": n, "by_status": counts, "active": active, "with_position": with_gps,
                "last_event_t": self.last_event_time, "counters": dict(self.counters),
                "reject_reasons": dict(self.reject_reasons), "retention": dict(self.retention_counters)}

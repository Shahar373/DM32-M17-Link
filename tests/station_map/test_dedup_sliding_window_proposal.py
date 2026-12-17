# SPDX-License-Identifier: MIT
"""PROPOSAL, not production: a bounded sliding-window duplicate check for VD v1 locations heard by two receivers
(docs/post-rc1/LOCATION_DEDUP_PROPOSAL.md). It is a subclass of the real Station Map engine defined in this file only;
no production code is changed. HOST / SIMULATION: synthetic events and a fixed clock.

The problem: event_id = vd:<CALL>:<message id>:<int(received // 30)>, so two receivers that straddle a 30 s boundary
produce two ids and the second copy of one transmission is stored as a new report.
The proposal: remember, per station, the last few accepted reports (receiver, time, message id, coordinates), and treat
a new report as a copy when a *different receiver* sent the *same message id* with the *same payload* within W seconds.
"""
import random
from collections import OrderedDict, deque

import pytest

from m17link_station_map.engine import Engine
from m17link_station_map.store import Store
from .conftest import T0, ev

W_S = 10.0           # the window: the existing dedupe_window_s default
PER_STATION = 8      # reports remembered per station
STATIONS_MAX = 4096  # stations remembered, least recently used first


class SlidingWindowEngine(Engine):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._recent = OrderedDict()   # station_id -> deque[(t, receiver, message id, lat, lon, alt)]

    @staticmethod
    def _message_id(event_id):
        p = (event_id or "").split(":")
        return p[2] if len(p) == 4 and p[0] == "vd" else None   # production would carry a field, not parse the id

    def _check_duplicate(self, e, st):
        mid = self._message_id(e.event_id)
        rx = e.receiver_id or ""
        if mid is not None and e.has_position and rx:
            dq = self._recent.get(st.station_id)
            if dq is not None:
                for (t, r, m, la, lo, al) in dq:
                    if (m == mid and r != rx and abs(e.received_time - t) <= W_S and la == e.latitude
                            and lo == e.longitude and al == e.altitude_m):
                        return True
        dup = super()._check_duplicate(e, st)
        if not dup and mid is not None and e.has_position and rx:
            dq = self._recent.setdefault(st.station_id, deque(maxlen=PER_STATION))
            self._recent.move_to_end(st.station_id)
            dq.append((e.received_time, rx, mid, e.latitude, e.longitude, e.altitude_m))
            while len(self._recent) > STATIONS_MAX:
                self._recent.popitem(last=False)
        return dup


def vd(call, mid, t, rx, lat=31.5, lon=34.5, alt=None):
    from m17link_station_map.timeutil import iso
    return ev(callsign=call, lat=lat, lon=lon, t=t, source=rx, receiver_id=rx, fix_time_utc=...,
              event_id=f"vd:{call}:{mid}:{int(t // 30)}", altitude_m=alt, simulation=True, received_time_utc=iso(t))


@pytest.fixture(params=["current", "proposed"])
def eng(request, cfg, clock):
    cfg.allowed_sources = ["sdr-a", "sdr-b", "sdr-c", "file-replay"]
    store = Store(cfg.db_path)
    cls = Engine if request.param == "current" else SlidingWindowEngine
    e = cls(cfg, store, clock=clock)
    e.allow_simulation = True
    e.kind = request.param
    yield e
    store.close()


def outcomes(e, events):
    return [r.outcome for r in e.ingest_many(events, "test")]


B = (T0 // 30 + 1) * 30   # a 30 s window boundary


def test_boundary_straddle_is_the_difference(eng):
    out = outcomes(eng, [vd("SIM1", 11, B - 0.05, "sdr-a"), vd("SIM1", 11, B + 0.05, "sdr-b")])
    assert out == (["position", "position"] if eng.kind == "current" else ["position", "duplicate"])


def test_same_window_copy_is_a_duplicate_in_both(eng):
    assert outcomes(eng, [vd("SIM1", 11, B + 10, "sdr-a"), vd("SIM1", 11, B + 10.2, "sdr-b")]) == \
        ["position", "duplicate"]


def test_stationary_station_reporting_again_is_kept(eng):
    """Same coordinates, new message id, even seconds apart and from the other receiver: genuine reports."""
    out = outcomes(eng, [vd("SIM1", 11, B - 3, "sdr-a"), vd("SIM1", 12, B + 2, "sdr-b"),
                         vd("SIM1", 13, B + 4, "sdr-a"), vd("SIM1", 14, B + 70, "sdr-b")])
    assert out == ["position"] * 4


def test_other_payload_with_the_same_message_id_is_kept(eng):
    """A different position under one id from a different receiver is not a copy (corrupt or reused id)."""
    out = outcomes(eng, [vd("SIM1", 11, B - 0.05, "sdr-a"), vd("SIM1", 11, B + 0.05, "sdr-b", lat=31.6)])
    assert out == ["position", "position"]


def test_same_message_id_after_the_window_is_kept_by_the_proposal(eng):
    """An id reused after W (a sender restart) from another receiver is a new report."""
    out = outcomes(eng, [vd("SIM1", 11, B - 40, "sdr-a"), vd("SIM1", 11, B + 20, "sdr-b")])
    assert out == ["position", "position"]


def test_other_stations_never_interfere(eng):
    out = outcomes(eng, [vd("SIM1", 11, B - 0.05, "sdr-a"), vd("SIM2", 11, B + 0.05, "sdr-b")])
    assert out == ["position", "position"]


def test_three_receivers_all_collapse_to_one(eng):
    out = outcomes(eng, [vd("SIM1", 11, B - 0.1, "sdr-a"), vd("SIM1", 11, B + 0.1, "sdr-b"),
                         vd("SIM1", 11, B + 0.3, "sdr-c")])
    assert out[0] == "position" and (out[1:] == ["duplicate", "duplicate"] if eng.kind == "proposed" else True)


def test_leak_rate_over_random_straddles():
    """Seeded Monte Carlo: two receivers hear one transmission dt apart at a random time. current ~ dt / 30."""
    rnd = random.Random(1)

    def run(cls, dts):
        import tempfile
        from m17link_station_map import config as cfgmod
        leaks = 0
        with tempfile.TemporaryDirectory() as d:
            c = cfgmod.Config(data_dir=d)
            c.history.real_enabled = True
            c.allowed_sources = ["sdr-a", "sdr-b"]
            s = Store(c.db_path)
            e = cls(c, s, clock=lambda: T0 + 10 ** 6)
            e.allow_simulation = True
            for i, (dt, off) in enumerate(dts):
                t = T0 + i * 100 + off
                o = outcomes(e, [vd(f"S{i}", 5, t, "sdr-a"), vd(f"S{i}", 5, t + dt, "sdr-b")])
                leaks += o[1] != "duplicate"
            s.close()
        return leaks

    dts = [(rnd.uniform(0.0, 2.0), rnd.uniform(0, 30)) for _ in range(600)]
    cur, new = run(Engine, dts), run(SlidingWindowEngine, dts)
    mean_dt = sum(x for x, _ in dts) / len(dts)
    assert new == 0
    assert abs(cur / len(dts) - mean_dt / 30) < 0.02     # about dt / 30 = 3.3 % for dt averaging 1 s
    print(f"leaks: current {cur}/{len(dts)} ({cur / len(dts):.1%}), proposed {new}/{len(dts)}")


def test_memory_is_bounded(cfg, clock):
    cfg.allowed_sources = ["sdr-a", "sdr-b"]
    s = Store(cfg.db_path)
    e = SlidingWindowEngine(cfg, s, clock=clock)
    e.allow_simulation = True
    for i in range(STATIONS_MAX + 500):
        e.ingest(vd(f"S{i}", 1, T0 + i, "sdr-a"), "test")
    assert len(e._recent) <= STATIONS_MAX
    for j in range(PER_STATION * 3):
        e.ingest(vd("BUSY", 100 + j, T0 + 10000 + j * 20, "sdr-a" if j % 2 else "sdr-b"), "test")
    assert len(e._recent["BUSY" if "BUSY" in e._recent else next(reversed(e._recent))]) <= PER_STATION
    s.close()

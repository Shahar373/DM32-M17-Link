# SPDX-License-Identifier: MIT
"""Phase 16: location reports through the real SDR decoder, from synthetic IQ (synthetic stations and coordinates).

A location goes to the session log (LOCATION) and, if configured, to a JSONL file in m17link.location.v1. It never
becomes a Message, so it can never reach Telegram."""
from __future__ import annotations

import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "sdr"), str(ROOT / "host/sdk/python"), str(ROOT / "station_map")]

import pytest  # noqa: E402

from m17link import location as m17loc  # noqa: E402
from m17link_sdr import config as C  # noqa: E402
from m17link_sdr import synth  # noqa: E402
from m17link_sdr.decoder import Decoder  # noqa: E402

RATE, OFF = 250_000.0, 50_000.0


def run(items, **kw):
    z = synth.scene(items, RATE, OFF)
    locs, msgs = [], []
    d = Decoder(RATE, OFF, label="SYNTHETIC", on_location=locs.append, on_message=msgs.append, **kw)
    for i in range(0, len(z), 25_000):
        d.feed(z[i:i + 25_000])
    d.flush()
    d.close()
    return d, locs, msgs


def test_v1_packet_and_stream_negative_coordinates():
    d, locs, msgs = run([{"kind": "location", "text": "31.25,-0.5", "src": "SIM1", "msg_id": 3},
                         {"kind": "location_stream", "text": "-0.25,34.1", "src": "SIM4", "msg_id": 6}])
    assert [(r.src, r.kind) for r in locs] == [("SIM1", "vd_packet"), ("SIM4", "vd_stream")]
    assert locs[0].location["longitude"] == -0.5 and locs[1].location["latitude"] == -0.25
    assert msgs == [] and d.stages.c["location_decoded"] == 2 and d.stages.c["unsupported"] == 0
    ev = locs[0].to_event("sdr-sim", receiver_id="rx-a")
    assert ev["fix_time_utc"] is None and ev["protocol"] == "m17-vd-location-v1" and ev["simulation"] is True
    assert ev["event_id"].startswith("vd:SIM1:3:")


def test_format_b_only_when_enabled_and_fixed_is_not_gps():
    items = [{"kind": "location", "text": "31.25,34.75;fix=1796112000;src=gps", "src": "SIM2", "msg_id": 4},
             {"kind": "location", "text": "31.25,34.75;fix=1796112000;src=fixed", "src": "SIM3", "msg_id": 5}]
    d, locs, _ = run(items)
    assert locs == [] and d.stages.reject_reasons.get("VD packet: body") == 2      # as the firmware: dropped
    d, locs, _ = run(items, location_format_b=True)
    gps, fixed = (r.to_event("sdr-sim") for r in locs)
    assert gps["fix_valid"] is True and gps["fix_time_utc"] == "2026-12-01T08:00:00.000Z"
    assert fixed["fix_valid"] is False                       # a typed-in position is never a GPS fix


def test_duplicate_and_meta_gnss():
    d, locs, msgs = run([{"kind": "location", "text": "31.0,34.0", "src": "SIM1", "msg_id": 9},
                         {"kind": "location", "text": "31.0,34.0", "src": "SIM1", "msg_id": 9},
                         {"kind": "meta_gnss", "text": "30.5,35.0|hello", "src": "SIM5"},
                         {"kind": "meta_gnss", "text": "30.5,35.0;src=none|no fix", "src": "SIM6"}])
    assert [r.src for r in locs] == ["SIM1", "SIM5"]          # SIM6 sent META GNSS without a valid position
    assert d.stages.c["duplicates"] == 1
    assert [m.text for m in msgs] == ["hello", "no fix"]     # the SMS under a META GNSS LSF still arrives
    assert d.stages.reject_reasons.get("META GNSS without a valid position") == 1
    g = locs[1].location
    assert abs(g["lat_deg"] - 30.5) < 1e-4 and abs(g["lon_deg"] - 35.0) < 1e-4


def test_decode_off():
    d, locs, _ = run([{"kind": "location", "text": "31.0,34.0", "src": "SIM1"}], decode_location=False)
    assert locs == [] and d.stages.c["unsupported"] == 1


def test_events_validate_against_the_station_map_schema():
    from m17link_station_map import validation
    _, locs, _ = run([{"kind": "location", "text": "31.25,-0.5", "src": "SIM1", "msg_id": 3},
                      {"kind": "meta_gnss", "text": "30.5,35.0|x", "src": "SIM5"}])
    for r in locs:
        ev = r.to_event("sdr-sim", receiver_id="rx-a", channel="CH1")
        res = validation.validate_event(ev, now=r.t_wall + 1)
        assert res.ok, (ev, res.errors)


def test_runner_writes_session_log_and_jsonl(tmp_path):
    from m17link_sdr.runner import ReceiverRun, make_source
    cfg = C.Config()
    cfg.receiver.source = "synthetic"
    cfg.filters.allowed_sources = ["SIM1"]
    cfg.logs.dir = str(tmp_path / "logs")
    cfg.location.jsonl = str(tmp_path / "loc.jsonl")
    cfg.location.station_id = "sdr-sim"
    cfg.location.store_history = True               # off by default: test_the_session_log_holds_no_coordinate_...
    src = make_source(cfg, items=[{"kind": "location", "text": "31.5,34.5", "src": "SIM1", "msg_id": 1},
                                  {"kind": "sms", "text": "after", "src": "SIM1"}], realtime=False)
    run_ = ReceiverRun(cfg, src, None, status_file=str(tmp_path / "status.json"))
    run_.open()
    summary = run_.run(seconds=20)
    ev = [json.loads(x) for x in (pathlib.Path(summary["log_dir"]) / "events.jsonl").read_text().splitlines()]
    locs = [e for e in ev if e["event"] == "LOCATION"]
    assert len(locs) == 1 and locs[0]["src"] == "SIM1" and locs[0]["latitude"] == 31.5
    assert [e["text"] for e in ev if e["event"] == "MESSAGE_DECODED"] == ["after"]
    lines = (tmp_path / "loc.jsonl").read_text().splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["source"] == "sdr-sim"
    st = json.loads((tmp_path / "status.json").read_text())     # IR-5
    assert st["locations"] == 1 and "stages" in st and st["pid"] > 0


def test_make_source_repeat_ir7():
    from m17link_sdr.runner import make_source
    cfg = C.Config()
    cfg.receiver.source = "synthetic"
    assert make_source(cfg, realtime=False, repeat=True).repeat is True
    assert make_source(cfg, realtime=False).repeat is False


def test_session_log_abandon_ir6(tmp_path):
    from m17link_sdr.session import SessionLog
    log = SessionLog(tmp_path, "SYNTHETIC")
    log.event("X")
    log.abandon()
    log.abandon()                                                # idempotent
    log.event("after")                                           # dropped, no exception
    ev = [json.loads(x)["event"] for x in (log.dir / "events.jsonl").read_text().splitlines()]
    assert ev == ["SESSION_START", "X"] and log.closed


@pytest.mark.parametrize("body", [b"", b"\x00" * 10, b"\x00" * 12, b"\x7f" * 11])
def test_malformed_bodies(body):
    with pytest.raises(m17loc.LocationError):
        m17loc.decode_vd_location(body, accept_v2=True)


def test_make_source_repeat_follows_configuration_ir7():
    """Phase 16.2 re-verification of IR-7. The Phase 16 change added ``repeat=`` to make_source, but every caller
    that runs a soak (the home station worker, ``m17link_sdr run``) calls ``make_source(cfg)``: the synthetic scene
    still ended, so a long soak was many sessions. Now the configuration carries it. Fails on 4f93987 (no
    ``synthetic_repeat`` field and make_source(cfg) never repeats)."""
    from m17link_sdr.runner import make_source
    cfg = C.Config()
    cfg.receiver.source = "synthetic"
    cfg.receiver.synthetic_repeat = True
    src = make_source(cfg, items=[{"kind": "sms", "text": "x", "src": "SIM1"}], realtime=False)
    assert src.repeat is True
    assert make_source(cfg, realtime=False, repeat=False).repeat is False      # an explicit argument wins
    src.open()
    n_scene = len(src.z)
    read = 0
    while read < 3 * n_scene:            # read through the end of the scene three times: no EOFError
        read += len(src.read().z)
    cfg.receiver.synthetic_repeat = False
    once = make_source(cfg, items=[{"kind": "sms", "text": "x", "src": "SIM1"}], realtime=False)
    once.open()
    with pytest.raises(EOFError):
        while True:
            once.read()


def test_worker_soak_is_one_session_with_synthetic_repeat_ir7(tmp_path):
    """The home station worker builds its source with make_source(self.cfg): with [receiver] synthetic_repeat the
    synthetic soak stays in ONE session for longer than the scene lasts (the original defect: a new session after
    every pass of the scene)."""
    import sys
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "home_station"))
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "gateway"))
    from m17link_home import config as HC
    from m17link_home.receiver_worker import Worker
    home = HC.Config()
    home.station.data_dir = str(tmp_path / "data")
    home.station.run_dir = str(tmp_path / "run")
    cfg = C.Config()
    cfg.receiver.source = "synthetic"
    cfg.receiver.synthetic_repeat = True
    cfg.filters.allowed_sources = ["SIM1"]
    cfg.logs.dir = str(tmp_path / "logs")
    w = Worker(home, cfg, None, mode="off", backoff_min=0.05, backoff_max=0.1, status_interval=0.2)
    rc = w.serve(seconds=14)          # the default synthetic scene lasts about 6.2 s
    sessions = [p for p in pathlib.Path(home.sessions_dir()).iterdir() if p.is_dir()]
    assert rc == 0
    assert len(sessions) == 1, f"expected one session, got {len(sessions)}"


def test_the_session_log_holds_no_coordinate_without_an_opt_in(tmp_path):
    """S8-22, contract C13: that a report came is written; where the station was is not, in any file of the session."""
    from m17link_sdr.runner import ReceiverRun, make_source
    cfg = C.Config()
    cfg.receiver.source = "synthetic"
    cfg.logs.dir = str(tmp_path / "logs")
    src = make_source(cfg, items=[{"kind": "location", "text": "31.5125,34.5375", "src": "SIM1", "msg_id": 1}], realtime=False)
    run_ = ReceiverRun(cfg, src, None, status_file=str(tmp_path / "status.json"))
    run_.open()
    seen = []
    run_.on_location = seen.append
    summary = run_.run(seconds=20)
    ev = [json.loads(x) for x in (pathlib.Path(summary["log_dir"]) / "events.jsonl").read_text().splitlines()]
    loc = [e for e in ev if e["event"] == "LOCATION"]
    assert len(loc) == 1 and loc[0]["src"] == "SIM1" and loc[0]["loc_id"] and loc[0]["position_withheld"] is True
    assert loc[0]["latitude"] is None and loc[0]["location_v1"]["latitude"] is None
    assert len(seen) == 1 and abs(seen[0].location["latitude"] - 31.5125) < 1e-4          # live it is known
    files = [f for f in tmp_path.rglob("*") if f.is_file()]
    near = re.compile(rb"(?<!\d{8})(?<!\d\d:\d\d:)(?:31\.51|34\.53)")      # and not the seconds of a time
    assert files and not [f for f in files if near.search(f.read_bytes())]

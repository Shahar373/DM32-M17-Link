# SPDX-License-Identifier: MIT
"""FP3.1 S6: the findings of S7's review of cf20563 (S6-1, 2, 4, 6, 10). HOST, SYNTHETIC / SIMULATION."""
import asyncio
import threading
import time
from types import SimpleNamespace

import httpx

from m17link.telemetry import measure as M, report
from m17link_vgw.lab import LabService, LabStore
from m17link_vgw.lab.recorder import Recorder

from test_fp31_s6_lab_api import A, app_for

SRC = "test"


def store_at(tmp_path, name="a.sqlite3"):
    st = LabStore(tmp_path / name, min_free_bytes=0)
    st.create("x", 0, {})
    return st


def marker(i, note):
    return M.Record(event_id=f"m{i}", experiment_id="x", type="marker", utc=1000.0 * i, observer="B",
                    link=M.UNKNOWN_LINK, source=SRC, category="HARDWARE", note=note)


def calls(i, n):
    ms = (M.metric("frames_expected", 100, source=SRC), M.metric("frames_received", 100, source=SRC))
    return [M.Record(event_id=f"v{i}-{k}", experiment_id="x", type="voice", utc=1000.0 * i + 1 + k, observer="B",
                     link=M.A_TO_B, source=SRC, category="HARDWARE", metrics=ms) for k in range(n)]


def voice(tmp_path, name, records):
    st = store_at(tmp_path, name)
    st.add(records)
    return LabService(st).ranges("x")["metrics"]["voice"]


def test_a_declared_checkpoint_with_nothing_heard_is_a_failed_point(tmp_path):
    v = voice(tmp_path, "a", [marker(1, "checkpoint 5 km voice=30"), *calls(1, 30),
                              marker(2, "checkpoint 10 km voice=30"),
                              marker(3, "checkpoint 15 km voice=30"), *calls(3, 30)])
    assert [(p["km"], p["state"]) for p in v["points"]] == [(5, "met"), (10, "not_met"), (15, "met")]
    assert v["points"][1]["stat"]["k"] == 0 and v["points"][1]["stat"]["transmissions"] == 30
    assert v["farthest_met_km"] == 5


def test_nothing_beyond_an_undecided_checkpoint_counts(tmp_path):
    v = voice(tmp_path, "a", [marker(1, "checkpoint 5 km voice=30"), *calls(1, 30), marker(2, "checkpoint 10 km"),
                              marker(3, "checkpoint 15 km voice=30"), *calls(3, 30)])
    assert [p["state"] for p in v["points"]] == ["met", "insufficient", "met"] and v["farthest_met_km"] == 5


def test_two_legs_to_one_checkpoint_add_up(tmp_path):
    v = voice(tmp_path, "a", [marker(1, "checkpoint 5 km voice=30"), marker(2, "checkpoint 5 km voice=30"),
                              *calls(2, 30)])
    assert v["points"][0]["state"] == "not_met" and v["points"][0]["stat"]["transmissions"] == 60
    partial = voice(tmp_path, "b", [marker(1, "checkpoint 5 km voice=30"), *calls(1, 30),
                                    marker(2, "checkpoint 5 km"), *calls(2, 5)])
    assert partial["points"][0]["state"] == "insufficient"


def sheet(st, rows):
    head = "utc,observer,direction,traffic,event,seq,mode\n"
    LabService(st).import_sheet("x", head + "".join(rows))


def test_no_delivery_rate_while_declared_transmissions_are_unknown(tmp_path):
    st = store_at(tmp_path)
    at = lambda s: f"2027-01-10T10:{s // 60:02d}:{s % 60:02d}Z"  # noqa: E731
    sheet(st, [f"{at(20 * i)},A,a_to_b,voice,sent,{i + 1},imbe\n" for i in range(10)]
          + [f"{at(20 * i + 1)},B,a_to_b,voice,heard,{i + 1},imbe\n" for i in range(3)])
    rep = report.build({"id": "x", "meta": {}}, list(st.records("x")),
                       ranges={"metrics": {}, "field_evidence": False}, location={})
    row = rep["counts"]["a_to_b"]["voice"]
    assert (row["declared_received"], row["unknown"], row["rate"]) == (3, 7, None)
    assert row["bounds"] == {"lo": 0.3, "hi": 1.0, "n": 10}
    assert rep["voice"]["a_to_b"]["availability_proxy"] is None
    assert "אין שיעור" in report.to_html(rep)


def event(type_, data, seq):
    return SimpleNamespace(type=type_, data=data, seq=seq, ts=100.0 + seq)


def test_an_event_marked_simulated_is_not_hardware_and_a_restart_is_not_ended(tmp_path):
    st = store_at(tmp_path)
    rec = Recorder(st, category="HARDWARE")
    st.end("x", 5.0)
    rec.start("x")
    assert st.get("x")["ended"] is None and st.purge(1e12)["experiments"] == []
    rec.on_event(event("radio.rx", {"src": "N0AAA", "signal": {}, "at": 1.0, "simulated": True}, 1))
    rec.on_event(event("radio.rx", {"src": "N0AAA", "signal": {}, "at": 2.0, "simulated": False}, 2))
    rec.close()
    assert [r.category for r in st.records("x")] == ["SIMULATION", "HARDWARE"]


def test_a_full_queue_drops_and_counts(tmp_path):
    st = store_at(tmp_path)
    rec = Recorder(st, queue_max=3)
    rec.start("x")
    with st._lock:                                   # the writer cannot finish while this is held
        began = time.monotonic()
        for i in range(20):
            rec.on_event(event("radio.rx", {"src": "N0AAA", "signal": {}, "at": float(i)}, i))
        assert time.monotonic() - began < 0.5        # the publisher did not wait for the database
    rec.close()
    assert rec.counters["dropped"] >= 16 and rec.counters["recorded"] + rec.counters["dropped"] == 20


def test_the_publisher_does_not_wait_for_a_busy_database(tmp_path):
    """Deterministic: another thread holds the store's lock for a second, as a long read used to."""
    st = store_at(tmp_path)
    rec = Recorder(st)
    rec.start("x")
    held = threading.Event()

    def hold():
        with st._lock:
            held.set()
            time.sleep(1.0)

    other = threading.Thread(target=hold)
    other.start()
    held.wait(5)
    began = time.monotonic()
    rec.on_event(event("radio.rx", {"src": "N0AAA", "signal": {}, "at": 1.0}, 1))
    took = time.monotonic() - began
    other.join()
    rec.close()
    assert took < 0.5 and st.count("x") == 1


def test_the_event_loop_is_not_held_by_page_reads_of_a_full_view(tmp_path):
    """50,000 records (what one view reads), a tab reading the map and summary, events arriving: the loop keeps going."""
    c = app_for(tmp_path, recorder=True)
    exp = c.post(f"{A}/experiments", json={"name": "big"}).json()["id"]
    rssi = (M.metric("rssi", -100.0, source=SRC, kind=M.ESTIMATED),)
    c.service.store.add([M.Record(event_id=f"r{i}", experiment_id=exp, type="sample", utc=1000.0 + i, observer="B",
                                  link=M.A_TO_B, source=SRC, category="SIMULATION", metrics=rssi)
                         for i in range(50_000)])
    c.recorder.start(exp)

    async def go():
        transport = httpx.ASGITransport(app=c.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t", headers={"x-role": "viewer"},
                                     timeout=120) as http:
            done, lags, spent = asyncio.Event(), [], []

            async def publisher():
                i = 0
                while not done.is_set():
                    before = time.monotonic()
                    await asyncio.sleep(0.05)
                    lags.append(time.monotonic() - before - 0.05)
                    before = time.monotonic()
                    c.recorder.on_event(event("radio.rx", {"src": "N0SYN-A", "signal": {}, "at": 9e4 + i}, i))
                    spent.append(time.monotonic() - before)
                    i += 1

            task = asyncio.create_task(publisher())
            for view in ("map", "summary", "map"):
                assert (await http.get(f"{A}/experiments/{exp}/{view}")).status_code == 200
            done.set()
            await task
            return sorted(lags), max(spent)

    lags, spent = asyncio.run(go())
    c.recorder.close()
    p95 = lags[int(0.95 * (len(lags) - 1))]
    print(f"loop lag p95 {p95 * 1000:.0f} ms, max {lags[-1] * 1000:.0f} ms, on_event max {spent * 1000:.1f} ms")
    assert spent < 0.25 and p95 < 0.5 and c.recorder.counters["dropped"] == 0

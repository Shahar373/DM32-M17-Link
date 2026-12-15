# SPDX-License-Identifier: MIT
"""Ingest from the SDR receiver's session logs: exactly once across restarts, forwarding states that never regress,
interrupted sessions, partial lines (power loss), duplicates, labels."""
import json
import os
import time

from .conftest import make_cfg, write_heartbeat

from m17link_home.station import HomeStation


def msgs(hs, **kw):
    return hs.list_messages(limit=500, **kw)["items"]


def test_message_and_forwarding_states(station, session_factory):
    s = session_factory("LIVE")
    a = s.message(src="4X1ABC", text="hello")
    b = s.message(src="4X1DEF", text="filtered one")
    c = s.message(src="4X1ABC", text="uncertain then ok")
    s.ev("TELEGRAM_QUEUED", msg_id=a)
    s.ev("TELEGRAM_API_ACCEPTED", msg_id=a, attempt=1)
    s.ev("MESSAGE_FILTERED", msg_id=b, reason="source 4X1DEF is not in the allow-list")
    s.ev("TELEGRAM_QUEUED", msg_id=c)
    s.ev("TELEGRAM_UNCERTAIN", msg_id=c, error="timeout")
    s.ev("TELEGRAM_API_ACCEPTED", msg_id=c, attempt=2)
    station.ingest_once()
    by = {m["text"]: m for m in msgs(station)}
    assert by["hello"]["fwd_state"] == "forwarded"
    assert by["filtered one"]["fwd_state"] == "filtered"
    assert by["uncertain then ok"]["fwd_state"] == "forwarded"
    assert "twice" in by["uncertain then ok"]["fwd_detail"]          # the operator is told it may show twice
    assert all(m["label"] == "LIVE" for m in by.values())


def test_state_never_regresses(station, session_factory):
    s = session_factory("LIVE")
    a = s.message()
    s.ev("TELEGRAM_API_ACCEPTED", msg_id=a, attempt=1)
    station.ingest_once()
    s.ev("TELEGRAM_QUEUED", msg_id=a)                  # a late, out-of-order line
    station.ingest_once()
    assert msgs(station)[0]["fwd_state"] == "forwarded"


def test_synthetic_label_is_kept(station, session_factory):
    s = session_factory("SYNTHETIC")
    s.message(text="synthetic")
    station.ingest_once()
    m = msgs(station)[0]
    assert m["label"] == "SYNTHETIC"
    assert "SYNTHETIC" in station.stations()[0]["labels"]


def test_exactly_once_across_restart(tmp_path, session_factory):
    cfg = make_cfg(tmp_path)
    s = session_factory("LIVE")
    for i in range(30):
        s.message(text=f"m{i}")
    hs = HomeStation(cfg, start=False)
    hs.ingest_once()
    assert hs.db.scalar("SELECT COUNT(*) FROM messages") == 30
    hs.sup.stop()
    hs.db.close()
    for i in range(30, 40):
        s.message(text=f"m{i}")
    hs2 = HomeStation(cfg, start=False)          # a restart: offsets come from the database
    hs2.ingest_once()
    hs2.ingest_once()
    assert hs2.db.scalar("SELECT COUNT(*) FROM messages") == 40
    assert hs2.db.scalar("SELECT COUNT(DISTINCT ext_id) FROM messages") == 40
    hs2.db.close()


def test_offsets_lost_still_no_duplicates(tmp_path, session_factory):
    """Even if the read positions were lost (restored old database), (source, ext_id) keeps every row unique."""
    cfg = make_cfg(tmp_path)
    s = session_factory("LIVE")
    for i in range(5):
        s.message(text=f"m{i}")
    hs = HomeStation(cfg, start=False)
    hs.ingest_once()
    hs.db.execute("DELETE FROM ingest_offsets")
    hs.adapter.offsets.clear()
    hs.ingest_once()
    assert hs.db.scalar("SELECT COUNT(*) FROM messages") == 5
    hs.db.close()


def test_partial_line_power_loss(station, session_factory):
    s = session_factory("LIVE")
    s.message(text="complete")
    rec = {"t": time.time(), "session": s.log.id, "label": "LIVE", "event": "MESSAGE_DECODED", "msg_id": "half-1",
           "kind": "sms", "src": "4X1ABC", "dst": "@ALL", "text": "written in two halves"}
    line = json.dumps(rec) + "\n"
    s.raw(line[:25])                                       # the power went mid-write
    station.ingest_once()
    assert [m["text"] for m in msgs(station)] == ["complete"]
    s.raw(line[25:])                                       # (or the rest arrives later)
    station.ingest_once()
    assert sorted(m["text"] for m in msgs(station)) == ["complete", "written in two halves"]


def test_garbage_lines_are_counted_not_fatal(station, session_factory):
    s = session_factory("LIVE")
    s.raw("this is not json\n[1,2]\n")
    s.message(text="after garbage")
    station.ingest_once()
    assert [m["text"] for m in msgs(station)] == ["after garbage"]
    assert station.adapter.parse_errors == 2


def test_interrupted_session(station, session_factory):
    s1 = session_factory("LIVE")
    a = s1.message(text="queued when killed")
    b = s1.message(text="already sent")
    s1.ev("TELEGRAM_QUEUED", msg_id=a)
    s1.ev("TELEGRAM_API_ACCEPTED", msg_id=b, attempt=1)
    station.ingest_once()
    assert {m["text"]: m["fwd_state"] for m in msgs(station)}["queued when killed"] == "pending"
    # the worker was SIGKILLed (no SESSION_END) and a new session started
    s2 = session_factory("LIVE")
    s2.message(text="new session")
    station.ingest_once()
    st = {m["text"]: m["fwd_state"] for m in msgs(station)}
    assert st["queued when killed"] == "interrupted"            # shown, NOT retried automatically
    assert st["already sent"] == "forwarded"
    ev = station.db.query("SELECT * FROM events WHERE kind = 'session_interrupted'")
    assert len(ev) == 1 and ev[0]["level"] == "error"
    station.ingest_once()
    assert station.db.scalar("SELECT COUNT(*) FROM events WHERE kind = 'session_interrupted'") == 1


def test_clean_end_is_not_interrupted(station, session_factory):
    s1 = session_factory("LIVE")
    s1.message()
    s1.end()
    s2 = session_factory("LIVE")
    s2.message(text="x")
    station.ingest_once()
    assert station.db.scalar("SELECT COUNT(*) FROM events WHERE kind = 'session_interrupted'") == 0


def test_unclean_end_without_pending_is_a_warning(station, session_factory):
    s1 = session_factory("LIVE")
    s1.message()
    session_factory("LIVE").message(text="x")
    station.ingest_once()
    ev = station.db.query("SELECT level FROM events WHERE kind = 'session_interrupted'")
    assert [e["level"] for e in ev] == ["warning"]


def test_duplicates_marked_not_hidden(station, session_factory):
    s = session_factory("LIVE")
    s.message(src="4X1ABC", text="same text")
    s.message(src="4X1ABC", text="same text")
    s.message(src="4X1ABC", text="other text")
    station.ingest_once()
    allm = msgs(station)
    assert len(allm) == 3
    assert len(msgs(station, dup="only")) == 1
    assert len(msgs(station, dup="hide")) == 2
    assert station.stations()[0]["messages"] == 2           # the directory does not count a duplicate twice


def test_backlog_duplicate_detected_on_message_time(station, session_factory):
    """Two copies decoded 2 s apart an hour ago, read only now (after a restart): still a duplicate."""
    s = session_factory("LIVE")
    old = time.time() - 3600
    for i, t in enumerate((old, old + 2)):
        s.raw(json.dumps({"t": t, "session": s.log.id, "label": "LIVE", "event": "MESSAGE_DECODED",
                          "msg_id": f"old-{i}", "kind": "sms", "src": "4X1ABC", "text": "repeat"}) + "\n")
    s.raw(json.dumps({"t": old + 60, "session": s.log.id, "label": "LIVE", "event": "MESSAGE_DECODED",
                      "msg_id": "old-2", "kind": "sms", "src": "4X1ABC", "text": "repeat"}) + "\n")
    station.ingest_once()
    assert len(msgs(station, dup="only")) == 1                # the copy 60 s later is a new message


def test_large_log_read_in_bounded_steps(station, session_factory):
    s = session_factory("LIVE")
    for i in range(6000):
        s.message(src=f"N{i % 50}AB", text=f"m{i}")
    n1 = station.ingest_once()
    assert 0 < station.db.scalar("SELECT COUNT(*) FROM messages") < 6000     # one poll reads a bounded amount
    for _ in range(10):
        station.ingest_once()
    assert station.db.scalar("SELECT COUNT(*) FROM messages") == 6000
    assert n1 is not None


def test_search_hebrew_and_filters(station, session_factory):
    s = session_factory("LIVE")
    s.message(src="4X1ABC", text="שלום עולם")
    s.message(src="4X1DEF", text="hello 100% _x_")
    station.ingest_once()
    assert [m["src"] for m in msgs(station, q="שלום")] == ["4X1ABC"]
    assert [m["src"] for m in msgs(station, q="100%")] == ["4X1DEF"]
    assert msgs(station, q="%") and len(msgs(station, q="_x_")) == 1
    assert [m["src"] for m in msgs(station, src="4x1def")] == ["4X1DEF"]
    assert msgs(station, fwd="forwarded") == []


def test_pagination_cursor(station, session_factory):
    s = session_factory("LIVE")
    for i in range(25):
        s.message(text=f"p{i}")
    station.ingest_once()
    seen, before = [], ""
    while True:
        r = station.list_messages(limit=10, before=before)
        seen += [m["id"] for m in r["items"]]
        if not r["next"]:
            break
        before = r["next"]
    assert len(seen) == 25 and len(set(seen)) == 25


def test_receiver_status_from_heartbeat(station):
    hb = station.cfg.status_file()
    assert station.receiver_status()["status"] in ("NOT_RUNNING", "NOT_RESPONDING")
    write_heartbeat(hb, status="PACKET_VALID")
    station.live_once()
    assert station.receiver_status()["status"] == "PACKET_VALID"
    write_heartbeat(hb, status="PACKET_VALID", age=120)       # the worker stopped writing: stale
    station.live_once()
    assert station.receiver_status()["status"] == "NOT_RESPONDING"


def test_receiver_name_comes_from_heartbeat(station, session_factory):
    write_heartbeat(station.cfg.status_file(), device="RSP1B (serial 123)")
    s = session_factory("LIVE")
    s.message()
    station.ingest_once()
    assert "RSP1B" in msgs(station)[0]["receiver"]


def test_no_secret_in_heartbeat_derived_status(station):
    p = station.cfg.status_file()
    write_heartbeat(p)
    d = json.load(open(p))
    d["worker"]["telegram_config"] = {"enabled": True, "token": "123456789:AAEhBOweik6ad9r_QWERTYUIOPASDFGHJKLZX"}
    json.dump(d, open(p, "w"))
    station.live_once()
    assert "AAEhBOweik" not in json.dumps(station.telegram_status()) + json.dumps(station.receiver_page())


def test_session_prune_keeps_recent(station, session_factory):
    s = session_factory("LIVE")
    s.message()
    s.end()
    station.ingest_once()
    os.utime(s.log.dir, (time.time() - 400 * 86400,) * 2)
    station.retention_once()
    assert os.path.isdir(os.path.dirname(s.log.dir))


def test_interrupted_warning_once_across_station_restarts(tmp_path, session_factory):
    cfg = make_cfg(tmp_path)
    session_factory("LIVE").message()
    session_factory("LIVE").message(text="x")
    for _ in range(3):
        hs = HomeStation(cfg, start=False)
        hs.ingest_once()
        hs.ingest_once()
        n = hs.db.scalar("SELECT COUNT(*) FROM events WHERE kind = 'session_interrupted'")
        hs.db.close()
        assert n == 1


def test_adapter_forgets_pruned_sessions(station, session_factory):
    import shutil
    s1 = session_factory("LIVE")
    s1.message()
    s1.end()
    session_factory("LIVE").message(text="x")
    station.ingest_once()
    a = station.adapter
    assert len(a.offsets) == 2 and len(a._start_t) == 2
    shutil.rmtree(s1.log.dir)
    station.ingest_once()
    assert len(a.offsets) == 1 and len(a._start_t) == 1 and not a._ended

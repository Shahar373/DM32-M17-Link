# SPDX-License-Identifier: MIT
"""Phase 16.2H: the read endpoints skip FastAPI's jsonable_encoder. Same JSON as before, for data with Hebrew text,
duplicates, locations and favourites. SYNTHETIC session logs, in-process client."""
import json

from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient


def test_fast_path_returns_exactly_what_the_encoder_would(station, session_factory):
    from m17link_home.web.app import create_app
    s = session_factory()
    s.message(src="4X1ABC", text="שלום עולם")
    s.message(src="4X1ABC", text="שלום עולם")              # duplicate
    s.message(src="4Z5XYZ", text="CQ CQ", kind="sms")
    station.ingest_once()
    station.update_station("4X1ABC", {"alias": "בית", "favorite": True}, "test")
    tok, _ = station.tokens.create("t", "viewer", created_by="test", ttl_hours=1)
    h = {"Authorization": f"Bearer {tok}", "Host": "127.0.0.1"}
    expected = {
        "/api/v1/messages?limit=50": lambda: station.list_messages(limit=50),
        "/api/v1/conversations": lambda: {"items": station.conversations()},
        "/api/v1/events?limit=20": lambda: station.events(limit=20),
    }
    with TestClient(create_app(station), base_url="http://127.0.0.1") as cl:
        for url, fn in expected.items():
            r = cl.get(url, headers=h)
            assert r.status_code == 200, r.text
            assert r.headers["content-type"].startswith("application/json")
            assert r.json() == json.loads(json.dumps(jsonable_encoder(fn()))), url
        body = cl.get("/api/v1/messages?limit=50", headers=h).json()
        assert {m["text"] for m in body["items"]} == {"שלום עולם", "CQ CQ"} and body["total"] == 3
        st = cl.get("/api/v1/stations", headers=h).json()
        assert any(x["callsign"] == "4X1ABC" and x["favorite"] is True and x["alias"] == "בית" for x in st["items"])
        ov = cl.get("/api/v1/overview", headers=h)
        assert ov.status_code == 200 and ov.json()["last_message"]["src"] in ("4X1ABC", "4Z5XYZ")
        # the security headers still come from the middleware
        assert ov.headers["Cache-Control"] == "no-store" and "default-src 'self'" in ov.headers[
            "Content-Security-Policy"]


def test_read_index_is_additive_and_conversations_unchanged(station, session_factory):
    """The covering index needs no schema version change (a rollback can still open the database), and the
    aggregate-then-join query returns what the join-then-aggregate one did."""
    from m17link_home.db import SCHEMA_VERSION, Database
    names = {r["name"] for r in station.db.query("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert "messages_src_fwd" in names and station.db.version() == SCHEMA_VERSION
    s = session_factory()
    for i in range(30):
        s.message(src=f"4X{i % 4}ABC", text=f"m{i}")
    station.ingest_once()
    station.update_station("4X1ABC", {"alias": "א", "favorite": True}, "test")
    old = station.db.query(
        "SELECT m.src AS callsign, COUNT(*) AS messages, MAX(m.received_at) AS last_at, SUM(CASE WHEN m.fwd_state IN "
        "('failed','interrupted','uncertain') THEN 1 ELSE 0 END) AS attention, s.alias, s.favorite FROM messages m "
        "LEFT JOIN stations s ON s.callsign = m.src GROUP BY m.src ORDER BY last_at DESC LIMIT 500")
    new = [{k: v for k, v in r.items() if k != "last"} for r in station.conversations()]
    assert new == old and len(new) == 4
    again = Database(station.db.path)                     # opening twice is idempotent
    assert again.version() == SCHEMA_VERSION
    again.close()

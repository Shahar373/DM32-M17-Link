# SPDX-License-Identifier: MIT
"""RC2.3 C3: Legacy Location v1, Directed Location D1 and Directed Device Telemetry DT1 at the Gateway.

Inputs are the C2 FIRMWARE's own packets (docs/rc2-3/golden/c2_golden_packets.json, produced by the firmware's transmit
stage in its host test harness) and packets derived from them.
SIMULATION / SYNTHETIC only: no radio, no RF, no Telegram.

* path A: firmware bytes -> simulator backend (``rc23`` frame) -> production receiver -> station model -> API
* path B: firmware bytes -> synthetic M17 IQ (m17link_sdr transmitter) -> REAL SDR decoder -> Gateway -> API
* path C: firmware bytes -> simulated DM32 KISS link -> REAL DM32 backend + host messenger -> Gateway -> API
"""
from __future__ import annotations

import asyncio
import json
import os
import struct
import time

import pytest
from fastapi.testclient import TestClient

from m17link import vdata
from m17link.telemetry import devtel, locv2d
from m17link_vgw.api import create_app
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.radio.base import RxFrame, SignalReport
from m17link_vgw.storage import Database
from vgw_fakes import wait_for

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
GOLD = json.load(open(os.path.join(ROOT, "docs", "rc2-3", "golden", "c2_golden_packets.json")))
GW, FIELD, OTHER_GW = "4X1ABC", "4X1XYZ", "4Z5GW"


def golden():
    for k in ("v1", "d1", "dt1"):
        for e in GOLD[k]:
            yield k, e, ("@ALL" if e["lsf_dst"] == "BROADCAST" else e["lsf_dst"]), bytes.fromhex(e["hex"])


def env(t: int, body: bytes, vd_id: int, flags: int = 0) -> bytes:
    b = bytes([vdata.MAGIC, t, flags]) + struct.pack(">H", vd_id) + bytes([len(body)]) + body
    return b + struct.pack(">H", vdata.crc16(b))


def d1(vd_id, lat=32.0853, lon=34.7818, age=0, fix=locv2d.FIX_3D):
    if fix == locv2d.FIX_NONE:
        return env(vdata.LOCATION, locv2d.encode(fix=fix, age_s=None), vd_id)
    return env(vdata.LOCATION, locv2d.encode(fix=fix, lat=lat, lon=lon, age_s=age, alt_m=30), vd_id)


def dt1_body(gold_dt1: bytes, **change) -> bytes:
    t = devtel.decode(gold_dt1[6:-2])
    return devtel.encode(t.__class__(**{**t.__dict__, **change}))


def cfg(make_cfg, sub="rc23", **kw):
    return make_cfg(sub, gateway={"callsign": GW, "latitude": 32.08, "longitude": 34.78},
                    field={"station": FIELD}, security={"auth_required": False}, telegram={"enabled": False},
                    **{"location": {"store_history": True}, **kw})          # these tests read the stored rows


def frame(raw, dst=GW, src=FIELD, t=None, sig=None):
    return RxFrame("rc23", src, dst, payload=raw, rx_time=time.time() if t is None else t, simulated=True,
                   raw_id="test", signal=sig or SignalReport())


@pytest.fixture
def gw(make_cfg):
    g = Gateway(cfg(make_cfg, telemetry={"alerts_enabled": True, "distance_m": 500.0, "cooldown_s": 0}))
    yield g
    g.db.close()


# ---- rules --------------------------------------------------------------------------------------------------------
def test_firmware_golden_packets_are_accepted_by_their_destination(gw):
    gw.set_location_switch("store_history", True, "test")            # the stored fields are compared below
    out = [(k, gw.rc23.ingest(frame(raw, dst))) for k, e, dst, raw in golden()]
    acc = [k for k, r in out if r["accepted"]]
    rej = [r["reason"] for k, r in out if not r["accepted"]]
    assert (acc.count("v1"), acc.count("d1"), acc.count("dt1")) == (5, 4, 8)
    assert rej == ["other_gateway", "other_gateway"]                  # the two v1 sent to 4Z5GW after a gateway change
    reps = {(r["kind"], r["vd_id"]): r for r in gw.rc23.reports(FIELD)}
    for k, e, dst, raw in golden():                                     # the decoded values match the C2 reference
        if dst == OTHER_GW:
            continue
        f = reps[(k, e["vd_id"])]["fields"]
        for key, v in e["decoded"].items():
            if key == "caps":
                assert f["caps"] == sorted(v)
            elif key == "fix":
                assert f["fix"] == locv2d.FIX_NAMES[v]
            elif isinstance(v, float):
                assert f[key] == pytest.approx(v)
            else:
                assert f[key] == v, (k, key)
    assert gw.rc23.stats()["acks_sent"] == 0


def test_directed_reports_for_another_gateway_or_broadcast_never_become_field_telemetry(gw):
    g_d1 = bytes.fromhex(GOLD["d1"][0]["hex"])
    g_dt1 = bytes.fromhex(GOLD["dt1"][0]["hex"])
    assert gw.rc23.ingest(frame(g_d1, "@ALL"))["reason"] == "broadcast_directed"
    assert gw.rc23.ingest(frame(g_dt1, "@ALL"))["reason"] == "broadcast_directed"
    assert gw.rc23.ingest(frame(g_d1, OTHER_GW))["reason"] == "other_gateway"
    assert gw.rc23.ingest(frame(g_dt1, OTHER_GW))["reason"] == "other_gateway"
    assert gw.rc23.ingest(frame(g_d1, ""))["reason"] == "destination_unknown"
    assert gw.location.current(FIELD) is None and gw.rc23.reports(FIELD) == []
    assert gw.stations.get(FIELD) is None


@pytest.mark.parametrize("mutate,reason", [
    (lambda b: b[:-1] + bytes([b[-1] ^ 1]), "crc"),
    (lambda b: b[:-3], "short"),
    (lambda b: b + b"\x00", "length"),
    (lambda b: env(b[1], b[6:-2], 5, flags=vdata.F_ACKREQ), "flags"),
    (lambda b: env(b[1], b[6:-2], 5, flags=0x80), "flags"),
    (lambda b: env(b[1], bytes([b[6] | 0x40]) + b[7:-2], 5), "version"),
    (lambda b: env(b[1], b[6:-2] + b"\x00", 5), "body_length"),
    (lambda b: b"\x00" + b[1:], "not_vd"),
])
def test_invalid_envelopes_are_rejected_by_reason(gw, mutate, reason):
    for k in ("d1", "dt1"):
        r = gw.rc23.ingest(frame(mutate(bytes.fromhex(GOLD[k][0]["hex"]))))
        assert r["accepted"] is False and r["reason"] == reason, (k, r)
    assert gw.rc23.stats()["counters"].get("accepted", 0) == 0
    assert gw.rc23.rejected[reason] == 2


def test_a_truncated_d1_is_indistinguishable_from_v1_by_length_only(gw):
    """11 bytes of a D1 body under type 2 ARE a v1 envelope (the length is the version); documented limitation:
    such a v1 is accepted only if its coordinates are in range, and it is labelled v1, never D1."""
    raw = bytes.fromhex(GOLD["d1"][0]["hex"])
    r = gw.rc23.ingest(frame(env(vdata.LOCATION, raw[6:-3], 5)))
    assert r.get("kind") == "v1" or r["reason"] == "field_invalid"


def test_unsupported_types_and_bad_sources(gw):
    assert gw.rc23.ingest(frame(env(vdata.TEXT, b"hi", 3)))["reason"] == "not_rc23"
    raw = bytes.fromhex(GOLD["d1"][0]["hex"])
    assert gw.rc23.ingest(frame(raw, src="@ALL"))["reason"] == "source_invalid"
    assert gw.rc23.ingest(frame(raw, src="#000000000000"))["reason"] == "source_invalid"
    dt = bytearray(bytes.fromhex(GOLD["dt1"][0]["hex"]))
    body = bytearray(dt[6:-2])
    assert gw.rc23.ingest(frame(env(devtel.VD_TYPE_PROPOSED, bytes(body[:11]), 9)))["reason"] == "body_length"


def test_duplicates_rollover_out_of_order_stale_and_independent_senders(gw):
    now = time.time()
    a = d1(65535, age=2)
    assert gw.rc23.ingest(frame(a, t=now - 5))["accepted"]
    assert gw.rc23.ingest(frame(a, t=now - 4))["reason"] == "duplicate"          # the same packet heard again
    assert gw.rc23.ingest(frame(d1(0, lon=34.79, age=1), t=now - 3))["accepted"]   # id rollover 65535 -> 0
    # out of order: an older fix arriving later is stored but not "current"
    assert gw.rc23.ingest(frame(d1(7, lon=34.70, age=30), t=now - 2))["accepted"]
    cur = gw.location.current(FIELD)
    assert round(cur["lon"], 2) == 34.79
    assert gw.location.counters["out_of_order"] == 1
    # "62 s or older": kept as history with the upper bound rx - 62, never as a fresh fix
    r = gw.rc23.ingest(frame(d1(8, lon=34.60, age=80), t=now - 1))
    assert r["accepted"]
    rep = gw.rc23.latest(FIELD, "d1")
    assert rep["fix_age_older"] == 1 and rep["fix_time_latest"] == pytest.approx(now - 1 - 62)
    # another sender with the same id is its own identity and never the field handheld
    assert gw.rc23.ingest(frame(a, src="4X9OTH", t=now))["accepted"]
    assert round(gw.location.current(FIELD)["lon"], 2) == 34.79
    assert gw.rc23.reports("4X9OTH")[0]["field_station"] == 0
    # D1 fix time is an upper bound (fix age measured when the packet was built)
    pos = gw.db.one("SELECT fix_time, rx_time, fix_time_kind FROM positions WHERE station_id=? AND rc23_report_id="
                    "(SELECT id FROM rc23_reports WHERE src=? AND vd_id=0)", (FIELD, FIELD))
    assert pos["fix_time_kind"] == "d1_upper_bound" and pos["fix_time"] == pytest.approx(pos["rx_time"] - 1)


def test_no_fix_and_unknown_age_stay_unknown(gw):
    assert gw.rc23.ingest(frame(d1(1, fix=locv2d.FIX_NONE)))["accepted"]
    assert gw.location.current(FIELD) is None and FIELD in gw.location.no_fix
    raw = env(vdata.LOCATION, locv2d.encode(fix=locv2d.FIX_3D, lat=32.1, lon=34.8, age_s=None), 2)
    assert gw.rc23.ingest(frame(raw))["accepted"]
    p = gw.db.one("SELECT fix_time, fix_time_kind, speed_mps FROM positions WHERE station_id=?", (FIELD,))
    assert p == {"fix_time": None, "fix_time_kind": None, "speed_mps": None}


def test_remote_rssi_counts_only_with_this_gateways_tag_and_never_on_a_position(gw):
    g = bytes.fromhex(GOLD["dt1"][0]["hex"])
    assert devtel.decode(g[6:-2]).rssi_tag == devtel.addr_tag(GW)
    assert gw.rc23.ingest(frame(g, sig=SignalReport(level_dbfs=-31.5, snr_db=18.0)))["accepted"]
    c = gw.rc23.latest(FIELD, "dt1")
    assert c["remote_rssi_scope"] == "this_gateway" and c["local_level_dbfs"] == -31.5
    other = env(devtel.VD_TYPE_PROPOSED, dt1_body(g, rssi_tag=devtel.addr_tag("4Z5GW")), 900)
    assert gw.rc23.ingest(frame(other))["accepted"]
    assert gw.rc23.latest(FIELD, "dt1")["remote_rssi_scope"] == "other_or_unknown"
    none = env(devtel.VD_TYPE_PROPOSED, dt1_body(g, rssi_dbm=None, rssi_kind=None, rssi_age_s=None, rssi_tag=0), 901)
    assert gw.rc23.ingest(frame(none))["accepted"]
    assert gw.rc23.latest(FIELD, "dt1")["remote_rssi_dbm"] is None
    assert gw.db.one("SELECT count(*) AS n FROM positions")["n"] == 0                # DT1 carries no position


def test_alerts_are_local_mock_rate_limited_and_never_claim_disconnection(gw):
    now = time.time()
    g = bytes.fromhex(GOLD["dt1"][0]["hex"])
    gw.rc23.ingest(frame(d1(1), t=now - 900))
    gw.rc23.ingest(frame(d1(2, fix=locv2d.FIX_NONE), t=now - 890))
    gw.rc23.ingest(frame(d1(3), t=now - 880))
    gw.rc23.ingest(frame(env(devtel.VD_TYPE_PROPOSED, dt1_body(g, battery_pct=12), 4), t=now - 870))
    gw.rc23.ingest(frame(env(devtel.VD_TYPE_PROPOSED, dt1_body(g, battery_pct=11), 5), t=now - 860))
    gw.rc23.ingest(frame(d1(6, lat=32.2, lon=34.9), t=now - 850))                 # > 500 m from the gateway
    gw.rc23.tick(now)                                                               # 850 s of silence
    gw.rc23.ingest(frame(d1(9, lat=32.2, lon=34.9), t=now))                        # communication resumed
    a = gw.rc23.alert_list()
    kinds = [x["kind"] for x in a["alerts"]]
    assert kinds.count("lost_fix") == 1 and kinds.count("fix_restored") == 1
    assert kinds.count("low_battery") == 1                                         # deduplicated (edge triggered)
    assert "distance" in kinds and "stale_position" in kinds and "link_restored" in kinds
    assert "not a confirmed disconnection" in a["note"] and a["sink"].startswith("mock")


def test_restart_keeps_reports_and_duplicate_memory(make_cfg):
    c = cfg(make_cfg, "restart")
    g1 = Gateway(c)
    raw = bytes.fromhex(GOLD["d1"][0]["hex"])
    t = time.time()
    assert g1.rc23.ingest(frame(raw, t=t))["accepted"]
    g1.db.close()
    g2 = Gateway(c)
    assert g2.rc23.ingest(frame(raw, t=t + 2))["reason"] == "duplicate"
    assert len(g2.rc23.reports(FIELD)) == 1 and g2.location.current(FIELD) is not None
    g2.db.close()


def test_schema_5_database_migrates_without_losing_history(tmp_path):
    p = str(tmp_path / "old.sqlite3")
    db = Database.__new__(Database)
    db.path, db.recovered_from, db.closed = p, None, False
    import threading
    db.lock = threading.RLock()
    db.conn = db._open()
    assert db.migrate(target=5) == [1, 2, 3, 4, 5]
    db.insert("stations", {"id": FIELD, "callsign": FIELD, "first_seen": 1.0, "last_seen": 1.0})
    db.insert("positions", {"station_id": FIELD, "lat": 32.0, "lon": 34.0, "rx_time": 1.0, "source": "v1",
                            "out_of_order": 0, "dedup_key": "k", "simulated": 1})
    db.conn.close()
    db2 = Database(p)
    assert db2.version() == 7
    row = db2.one("SELECT * FROM positions")
    assert row["lat"] == 32.0 and row["fix_time_kind"] is None and row["rc23_report_id"] is None
    assert db2.all("SELECT * FROM rc23_reports") == []
    db2.close()


# ---- path A: simulator backend -> API ----------------------------------------------------------------------------
def test_path_a_firmware_packets_through_the_api(make_cfg):
    g = Gateway(cfg(make_cfg, "patha"))
    g.backend.auto_traffic = False
    app = create_app(g, static_dir="/nonexistent")
    with TestClient(app) as c:
        frames = [{"src": FIELD, "dst": dst, "hex": raw.hex()} for k, e, dst, raw in golden()]
        r = c.post("/api/v1/telemetry/rc23/inject", json={"frames": frames}).json()
        assert r["frames"] == 19 and r["label"] == "SIMULATION"
        end = time.time() + 10
        while time.time() < end and c.get("/api/v1/telemetry/rc23").json()["counters"].get("frames", 0) < 19:
            time.sleep(0.05)
        s = c.get("/api/v1/telemetry/rc23").json()
        assert s["counters"]["accepted"] == 17 and s["rejected"] == {"other_gateway": 2}
        f = c.get("/api/v1/telemetry/field").json()
        assert f["configured"] and f["station_id"] == FIELD and f["field_station"]
        # the last DT1 received (id 479) was built with the GPS off: satellites and GPS state stay unknown
        assert f["satellites"]["available"] is False and f["satellites"]["reason"] == "not_reported"
        assert f["gps_state"]["available"] is False
        assert f["battery_mv"]["value"] == 7310 and f["battery_mv"]["provenance"] == "DECLARED"
        assert f["tx_power"]["available"] and f["uptime_s"]["available"]
        assert f["remote_rssi_dbm"]["value"] == -109 and f["remote_rssi_dbm"]["scope"] == "this_gateway"
        assert f["fix_type"]["available"] and f["fix_time_kind"] in ("d1_upper_bound", None)
        assert f["distance_m"]["available"]
        h = c.get(f"/api/v1/stations/{FIELD}/telemetry/history").json()
        assert all(p["location_kind"] == "reported" for p in h["points"])
        assert any(p["time_basis"] == "fix_time_upper_bound" for p in h["points"])
        lq = c.get(f"/api/v1/stations/{FIELD}/telemetry/linkq").json()
        assert lq["remote"] and all(x["map_position"] is None for x in lq["remote"])
        reps = c.get(f"/api/v1/stations/{FIELD}/telemetry/reports?kind=dt1").json()["reports"]
        assert len(reps) == 8
        assert g.backend.counters.get("tx", 0) == 0 if hasattr(g.backend, "counters") else True


# ---- path B: synthetic IQ -> real SDR decoder ----------------------------------------------------------------------
def test_path_b_firmware_packets_over_synthetic_iq_through_the_real_sdr_decoder(make_cfg):
    np = pytest.importorskip("numpy")
    pytest.importorskip("m17link_sdr.modem_rx")
    from m17link_sdr import channel
    from m17link_sdr.modem_tx import M17Transmitter
    from m17link_vgw.radio.modem import M17Demodulator
    rate, off = 250_000.0, 50_000.0
    tx = M17Transmitter(rate, off)
    g = Gateway(cfg(make_cfg, "pathb"))
    picked = [("d1", GOLD["d1"][0]), ("dt1", GOLD["dt1"][0]), ("v1", GOLD["v1"][3]), ("d1", GOLD["d1"][1])]
    for receiver in ("modem", "baseline"):
        got = []
        dem = M17Demodulator(rate, off, got.append, receiver=receiver, simulated=True)
        assert dem.rc23_rx_supported
        pad = np.zeros(int(0.2 * rate), np.complex64)
        z = np.concatenate([pad] + [np.concatenate([tx.packet(FIELD, "@ALL" if e["lsf_dst"] == "BROADCAST"
                                                              else e["lsf_dst"], b"\x00" + bytes.fromhex(e["hex"])).iq,
                                                    pad]) for _, e in picked])
        zz = channel.apply(z, rate, channel.Impairments(cnr_db=25.0), seed=3, signal_power=0.09)
        for ch in channel.chunks(zz, "variable", seed=3):
            dem.feed(ch)
        dem.flush()
        rc = [f for f in got if f.kind == "rc23"]
        assert [f.payload.hex() for f in rc] == [e["hex"] for _, e in picked], receiver
        assert [f.dst for f in rc] == [GW, GW, "@ALL", GW]
        assert all(f.signal.rssi_dbm is None for f in rc)                       # dBFS level, never a dBm RSSI
        res = [g.rc23.ingest(f) for f in rc]
        # the second receiver hears the same four packets again: the Gateway suppresses them as duplicates
        assert [r.get("reason") for r in res] == ([None] * 4 if receiver == "modem" else ["duplicate"] * 4)
    assert len(g.rc23.reports(FIELD)) == 4
    g.db.close()


# ---- path C: simulated DM32 KISS link -> real DM32 backend ---------------------------------------------------------
@pytest.mark.asyncio
async def test_path_c_firmware_packets_through_the_dm32_kiss_backend(make_cfg):
    from m17link_vgw.radio.dm32.simulated import Dm32SimBackend
    c = make_cfg("pathc", gateway={"callsign": GW}, field={"station": FIELD},
                 radio={"backend": "dm32", "tx_enabled": False},
                 security={"auth_required": False}, telegram={"enabled": False})
    be = Dm32SimBackend(c, stations=(FIELD, OTHER_GW))
    gw = Gateway(c, backend=be)
    await gw.start()
    try:
        await wait_for(lambda: be.state == "connected", timeout=10, what="DM32 connected")
        st = be.world.station(FIELD)
        sent = 0
        for k, e, dst, raw in golden():
            if k == "v1":
                continue                                                        # v1 keeps its existing DM32 path
            st.send_raw_vd(raw, dst)
            sent += 1
        st.send_raw_vd(bytes.fromhex(GOLD["d1"][0]["hex"]), "@ALL")              # broadcast D1: rejected
        st.send_raw_vd(bytes.fromhex(GOLD["dt1"][0]["hex"]), OTHER_GW)           # for another gateway: rejected
        await wait_for(lambda: gw.rc23.counters.get("frames", 0) >= sent + 2, timeout=15, what="rc23 frames")
        assert gw.rc23.counters["accepted_d1"] == 4 and gw.rc23.counters["accepted_dt1"] == 8
        assert gw.rc23.rejected["broadcast_directed"] == 1
        assert be.role_counters["rc23_in"] >= sent + 1
        assert all(r["path"] == "dm32_kiss" and r["local_rssi_dbm"] is None for r in gw.rc23.reports(FIELD))
        assert be.adapter.m.stats.rx_bad == 0                                   # no longer dropped by the SDK decoder
        assert gw.rc23.stats()["acks_sent"] == 0
    finally:
        await gw.stop()
        await asyncio.sleep(0)


def test_retention_prunes_old_reports_with_their_positions(gw):
    old = time.time() - (gw.cfg.retention.positions_days + 1) * 86400
    assert gw.rc23.ingest(frame(d1(11), t=old))["accepted"]
    assert gw.rc23.ingest(frame(d1(12)))["accepted"]
    gw.db.kv_set("location.policy_since", 0)          # these rows count as stored under the switches, so they age out
    out = gw.retention()
    assert out["rc23_reports"] == 1 and len(gw.rc23.reports(FIELD)) == 1

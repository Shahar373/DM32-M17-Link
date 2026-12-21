# SPDX-License-Identifier: MIT
"""RC2.3 C4: closing the C3 findings (v1 source rule, alert state across restarts, history bounds). SIMULATION."""
from __future__ import annotations

import time

import pytest

from m17link.telemetry import devtel
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.radio.base import RxFrame
from m17link_vgw.rc23 import v1_source_verdict
from test_rc23_receive import FIELD, GOLD, GW, cfg, d1, dt1_body, env, frame

V1 = bytes.fromhex(GOLD["v1"][3]["hex"])          # a broadcast v1 from the firmware


@pytest.mark.parametrize("mode,field,src,path,want", [
    ("field", FIELD, FIELD, "sdr", "accept"),
    ("field", FIELD, "4X9OTH", "sdr", "not_field_station"),
    ("field", FIELD, "4X9OTH", "dm32_kiss", "not_field_station"),
    ("field", "", "4X9OTH", "sdr", "accept"),               # no field station: legacy SDR behaviour
    ("legacy", FIELD, "4X9OTH", "sdr", "accept"),           # legacy: SDR took every station
    ("legacy", FIELD, "4X9OTH", "dm32_kiss", "not_field_station"),
    ("legacy", "", FIELD, "dm32_kiss", "not_field_station"),   # legacy DM32: nothing without a field station
])
def test_one_v1_source_rule_for_both_paths(make_cfg, mode, field, src, path, want):
    c = make_cfg("v1", field={"station": field}, telemetry={"v1_sources": mode})
    assert v1_source_verdict(c, src, path) == want


def test_other_stations_never_reach_the_field_card_or_alerts(make_cfg):
    g = Gateway(cfg(make_cfg, "v1other", telemetry={"alerts_enabled": True}))
    r = g.rc23.ingest(frame(V1, "@ALL", src="4X9OTH"))
    assert r["reason"] == "not_field_station" and g.location.current("4X9OTH") is None
    assert g.rc23.ingest(frame(V1, "@ALL"))["accepted"]                       # the field station itself
    assert g.rc23.alerts._latest.keys() == {FIELD}
    g.db.close()


@pytest.mark.asyncio
async def test_dm32_v1_from_another_station_is_counted_not_stored(make_cfg):
    from m17link_vgw.radio.dm32.simulated import Dm32SimBackend
    c = make_cfg("dm32v1", gateway={"callsign": GW}, field={"station": FIELD},
                 radio={"backend": "dm32", "tx_enabled": False}, telegram={"enabled": False})
    be = Dm32SimBackend(c, stations=(FIELD,))
    gw = Gateway(c, backend=be)
    body = V1[6:-2].hex()
    be._on_vd_in({"type": 2, "peer": "4X9OTH", "id": 3, "body": body, "dup": False, "for_us": False,
                  "broadcast": True, "ackreq": False, "crc": 0, "text": "", "via": "packet"})
    assert be.role_counters["loc_other"] == 1 and gw.location.current("4X9OTH") is None
    gw.db.close()


def test_alert_state_survives_restart_without_duplicates_and_keeps_recoveries(make_cfg):
    c = cfg(make_cfg, "alerts", telemetry={"alerts_enabled": True, "cooldown_s": 0})
    g = bytes.fromhex(GOLD["dt1"][0]["hex"])
    now = time.time()
    g1 = Gateway(c)
    g1.rc23.ingest(frame(d1(1), t=now - 100))
    g1.rc23.ingest(frame(d1(2, fix=0), t=now - 90))                                  # GPS fix lost
    g1.rc23.ingest(frame(env(devtel.VD_TYPE_PROPOSED, dt1_body(g, battery_pct=10), 3), t=now - 80))   # low battery
    kinds1 = [a["kind"] for a in g1.rc23.alert_list()["alerts"]]
    assert kinds1.count("lost_fix") == 1 and kinds1.count("low_battery") == 1
    g1.db.close()
    g2 = Gateway(c)                                                                    # Gateway restart
    assert g2.rc23.counters["alert_state_restored"] == 1
    g2.rc23.ingest(frame(env(devtel.VD_TYPE_PROPOSED, dt1_body(g, battery_pct=9), 4), t=now - 70))   # still low
    g2.rc23.ingest(frame(d1(5, fix=0), t=now - 60))                                  # still no fix
    k = [a["kind"] for a in g2.rc23.alert_list()["alerts"]]
    assert k.count("low_battery") == 1 and k.count("lost_fix") == 1                  # no duplicate after restart
    g2.rc23.ingest(frame(d1(6), t=now - 50))                                         # recovery after the restart
    g2.rc23.ingest(frame(env(devtel.VD_TYPE_PROPOSED, dt1_body(g, battery_pct=80), 7), t=now - 40))
    g2.rc23.ingest(frame(env(devtel.VD_TYPE_PROPOSED, dt1_body(g, battery_pct=8), 8), t=now - 30))  # recurrence
    k = [a["kind"] for a in g2.rc23.alert_list()["alerts"]]
    assert k.count("fix_restored") == 1 and k.count("low_battery") == 2
    g2.db.close()


def test_unreadable_alert_state_starts_empty(make_cfg):
    c = cfg(make_cfg, "alertsbad", telemetry={"alerts_enabled": True})
    g1 = Gateway(c)
    g1.db.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('rc23_alert_state', '{not json')")
    g1.db.close()
    g2 = Gateway(c)
    assert g2.rc23.counters["alert_state_unreadable"] == 1 and g2.rc23.alert_list()["alerts"] == []
    g2.db.close()


def test_history_marks_d1_bounds(make_cfg):
    from m17link_vgw import fieldtelemetry
    g = Gateway(cfg(make_cfg, "hist"))
    g.rc23.ingest(frame(d1(1, age=5), t=time.time() - 20))
    g.location.ingest(RxFrame("location", FIELD, location={"lat": 32.1, "lon": 34.8, "fix_time": time.time() - 3,
                                                           "fix_valid": True}, rx_time=time.time(), simulated=True))
    pts = fieldtelemetry.history(g, FIELD)["points"]
    b = [p for p in pts if p["fix_time_bound"] == "upper"]
    assert len(b) == 1 and b[0]["position_age_bound"] == "lower" and b[0]["time_basis"] == "fix_time_upper_bound"
    assert [p["fix_time_bound"] for p in pts if p not in b] == [None]
    g.db.close()


# ---- Part 2-6: Gateway position, GWS1 status provider, simulated return path ------------------------------------
import asyncio  # noqa: E402
import sys  # noqa: E402
from pathlib import Path  # noqa: E402

from m17link.telemetry import gws1, locv2d  # noqa: E402
from m17link_vgw.gwpos import GatewayPositionService, SimulatedGnss  # noqa: E402
from m17link_vgw.gwstatus import build_return  # noqa: E402

sys.path.append(str(Path(__file__).resolve().parents[3] / "tools" / "rc23"))
import gws1_handheld  # noqa: E402


@pytest.fixture(scope="module")
def hh_exe(tmp_path_factory):
    return gws1_handheld.build(tmp_path_factory.mktemp("hh"))


def gw_c4(make_cfg, sub, **kw):
    kw.setdefault("telegram", {"enabled": True, "mode": "mock"})
    c = make_cfg(sub, gateway={"callsign": GW, "latitude": 32.08, "longitude": 34.78}, field={"station": FIELD},
                 security={"auth_required": False}, **kw)
    return Gateway(c)


def healthy(g):
    g.backend.set_state("connected")
    asyncio.run(g.network.check())                         # the simulated world's Internet, recorded by the monitor
    g.telegram._set("online")


def deliver(hh, g, t_ms, vd_id=1, dst=None, src=None, now=None):
    r = build_return(g, g.gwstatus, vd_id, now=now)
    for p in r["packets"]:
        hh.rx(src or GW, dst or FIELD, t_ms, p["raw"])
    return r


def test_position_sources_are_explicit_and_never_made_up(make_cfg):
    c = make_cfg("pos", gateway={"latitude": None, "longitude": None})
    p = GatewayPositionService(c).current()
    assert (p.source, p.valid, p.lat, p.gws1_pos_src) == ("none", False, None, "none")
    c = make_cfg("pos2", gateway={"latitude": 32.08, "longitude": 34.78})
    p = GatewayPositionService(c).current()
    assert (p.source, p.valid, p.age_s, p.gnss_fix, p.gws1_pos_src) == ("configured", True, None, None, "configured")
    gn = SimulatedGnss()
    s = GatewayPositionService(c, gn)
    gn.feed(32.1, 34.8, True, at=1000.0)
    p = s.current(1010.0)
    assert (p.source, p.lat, p.age_s, p.simulated, p.gws1_pos_src) == ("simulated_gnss", 32.1, 10.0, True, "simulated")
    assert s.current(1031.0).source == "configured"          # a stale simulated fix falls back, never extrapolated
    s2 = GatewayPositionService(make_cfg("pos3", gateway={"latitude": None, "longitude": None}), gn)
    p = s2.current(1031.0)
    assert (p.source, p.valid, p.lat, p.stale, p.gws1_pos_src) == ("simulated_gnss", False, None, True, "gnss_no_fix")
    gn.feed(None, None, False, at=1040.0)
    assert s2.current(1041.0).lat is None
    with pytest.raises(ValueError):
        gn.feed(0.0, 0.0, True)                               # 0,0 is not a fix


def test_status_provider_reads_recorded_state(make_cfg):
    g = gw_c4(make_cfg, "prov")
    st, prov = g.gwstatus.snapshot()
    assert st.host is None and st.internet is None and st.bridge is None     # nothing recorded yet: unknown
    assert prov["internet"] == "never checked" and "mock API" in prov["bridge"]
    healthy(g)
    st, prov = g.gwstatus.snapshot()
    assert (st.host, st.radio, st.service, st.internet, st.bridge) == ("connected", "ok", "ok", "connected", "online")
    assert st.pos_src == "configured" and (st.sw_major, st.sw_minor) == (0, 1) and "chat_bridge" in st.caps
    g.backend.world.internet = False
    asyncio.run(g.network.check())
    g.backend.set_state("unavailable", "test")
    g.telegram._set("degraded")
    st, _ = g.gwstatus.snapshot()
    assert (st.host, st.radio, st.internet, st.bridge) == ("disconnected", "unavailable", "disconnected", "degraded")
    g.db.close()
    g2 = gw_c4(make_cfg, "prov2", telegram={"enabled": False})
    st, prov = g2.gwstatus.snapshot()
    assert st.bridge is None and "chat_bridge" not in st.caps and prov["bridge"] == "not configured"
    g2.db.close()


def test_preview_and_sim_api_never_transmit(make_cfg):
    from fastapi.testclient import TestClient
    from m17link_vgw.api import create_app
    g = gw_c4(make_cfg, "api")
    with TestClient(create_app(g)) as c:
        tx0 = dict(g.backend.counters)
        assert c.get("/api/v1/gateway/position").json()["source"] == "configured"
        r = c.post("/api/v1/telemetry/gws1/sim", json={"mock": {"internet": "disconnected"},
                                                       "gnss": {"lat": 32.1, "lon": 34.8, "fix": True}}).json()
        assert r["position"]["source"] == "simulated_gnss"
        p = c.get("/api/v1/telemetry/gws1/preview").json()
        assert p["transmitted"] is False and p["dst"] == FIELD and p["provenance"]["internet"] == "mock"
        assert [x["kind"] for x in p["packets"]] == ["gws1", "d1", "dt1"]
        assert gws1.decode(bytes.fromhex(p["packets"][0]["raw"])[6:-2]).internet == "disconnected"
        assert c.post("/api/v1/telemetry/gws1/sim", json={"gnss": {"lat": 0, "lon": 0, "fix": True}}).status_code == 400
        assert g.scheduler.depth == 0 and g.backend.counters.get("tx_packets", 0) == tx0.get("tx_packets", 0)
        assert g.rc23.stats().get("acks_sent", 0) == 0
    g.db.close()


SCENARIOS = {
    "healthy": ({}, dict(host="connected", radio="connected", service="connected", internet="connected",
                         telegram="connected")),
    "host_disconnected": ({"host": "disconnected", "radio": "unavailable"},
                          dict(host="disconnected", radio="disconnected", internet="connected")),
    "radio_unavailable": ({"radio": "unavailable"}, dict(host="connected", radio="disconnected")),
    "internet_unavailable": ({"internet": "disconnected"}, dict(internet="disconnected", telegram="connected")),
    "telegram_unavailable": ({"bridge": "offline"}, dict(telegram="disconnected", internet="connected")),
}


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_return_path_scenarios_through_the_handheld_receiver(make_cfg, hh_exe, name):
    mock, want = SCENARIOS[name]
    g = gw_c4(make_cfg, f"sc_{name}")
    healthy(g)
    g.gwstatus.mock = mock
    hh = gws1_handheld.Handheld(hh_exe, FIELD, GW)
    deliver(hh, g, 1000)
    hh.snap(2000)
    out = hh.run()
    assert out[:3] == ["gws1", "d1", "dt1"]
    s = out[3]
    for k, v in want.items():
        assert s[k] == v, (name, k, s)
    assert s["pos"] == "2" and s["fix"] == str(locv2d.FIX_OTHER)      # configured, never shown as a GNSS fix
    assert s["dt1"] == "1" and s["uptime"] != "u"
    g.db.close()


def test_stale_report_is_never_current_connectivity(make_cfg, hh_exe):
    g = gw_c4(make_cfg, "stale")
    healthy(g)
    hh = gws1_handheld.Handheld(hh_exe, FIELD, GW)
    deliver(hh, g, 1000)
    hh.snap(1000 + 280_000)
    hh.snap(1000 + 400_000)
    out = hh.run()
    assert out[3]["host"] == "connected"
    assert {out[4][k] for k in ("host", "radio", "service", "internet", "telegram")} == {"stale"}
    g.db.close()


def test_missing_gateway_position_sends_no_d1(make_cfg, hh_exe):
    c = make_cfg("nopos", gateway={"callsign": GW, "latitude": None, "longitude": None}, field={"station": FIELD},
                 security={"auth_required": False}, telegram={"enabled": False})
    g = Gateway(c)
    r = build_return(g, g.gwstatus, 1)
    assert [p["kind"] for p in r["packets"]] == ["gws1", "dt1"] and r["position"]["source"] == "none"
    hh = gws1_handheld.Handheld(hh_exe, FIELD, GW)
    deliver(hh, g, 1000)
    hh.snap(1000)
    s = hh.run()[-1]
    assert s["d1"] == "0" and s["pos"] == "1" and s["telegram"] == "not_configured"
    g.db.close()


def test_gateway_and_handheld_restart(make_cfg, hh_exe):
    c = make_cfg("restart", gateway={"callsign": GW, "latitude": 32.08, "longitude": 34.78}, field={"station": FIELD},
                 security={"auth_required": False}, telegram={"enabled": False})
    g1 = Gateway(c)
    hh = gws1_handheld.Handheld(hh_exe, FIELD, GW)
    deliver(hh, g1, 1000, vd_id=500)
    g1.db.close()
    g2 = Gateway(c)                                        # restart: same database, a new boot epoch
    assert g2.gwstatus.boot_epoch == (g1.gwstatus.boot_epoch + 1) % 16
    deliver(hh, g2, 2000, vd_id=1)                         # a lower id after a restart is still accepted
    hh.snap(2000)
    out = hh.run()
    assert out[3] == "gws1" and out[-1]["restart"] == "1"
    hh2 = gws1_handheld.Handheld(hh_exe, FIELD, GW)       # handheld restart: RAM only, nothing shown until a report
    hh2.snap(5000)
    s = hh2.run()[0]
    assert s["gws1"] == "0" and s["host"] == "unknown" and s["d1"] == "0"
    g2.db.close()


def test_wrong_source_destination_duplicates_and_delays(make_cfg, hh_exe):
    g = gw_c4(make_cfg, "wrong")
    healthy(g)
    raw = build_return(g, g.gwstatus, 10)["packets"][0]["raw"]
    hh = gws1_handheld.Handheld(hh_exe, FIELD, GW)
    hh.rx("4Z5GW", FIELD, 1000, raw)                       # another gateway
    hh.rx(GW, "4X9OTH", 1000, raw)                         # another handheld
    hh.rx(GW, "@ALL", 1000, raw)                           # broadcast: GWS1 is directed only
    hh.rx(GW, FIELD, 1000, raw)
    hh.rx(GW, FIELD, 1500, raw)                            # duplicate
    g.gwstatus.mock = {"internet": "disconnected"}
    hh.rx(GW, FIELD, 2000, build_return(g, g.gwstatus, 12)["packets"][0]["raw"])
    g.gwstatus.mock = {}
    hh.rx(GW, FIELD, 3000, build_return(g, g.gwstatus, 11)["packets"][0]["raw"])   # delayed older report
    hh.snap(3000)
    out = hh.run()
    assert out[:7] == ["other_src", "not_for_us", "not_for_us", "gws1", "dup", "gws1", "older"]
    assert out[7]["internet"] == "disconnected"           # the newer report stays
    g.db.close()


def test_legacy_firmware_and_invalid_versions(make_cfg, hh_exe):
    g = gw_c4(make_cfg, "legacy")
    healthy(g)
    raw = build_return(g, g.gwstatus, 20)["packets"][0]["raw"]
    from m17link_vgw.gwstatus import envelope
    body = bytearray(raw[6:-2])
    body[0] |= 0x40                                         # version 1
    hh = gws1_handheld.Handheld(hh_exe, FIELD, GW)
    hh.rx(GW, FIELD, 1000, envelope(10, bytes(body), 21))
    body[0] &= 0x3F
    body[5] |= 0x7F                                         # reserved bits: ignored
    hh.rx(GW, FIELD, 1000, envelope(10, bytes(body), 22))
    hh.rx(GW, FIELD, 1000, envelope(10, bytes(body) + b"\0", 23))   # unknown extra field: refused, not guessed
    out = hh.run()
    assert out == ["bad_version", "gws1", "malformed"]
    # legacy firmware (no GWS1 switch) passes type 10 on and its VD decoder refuses it: tests/unit test_m17l_gws1_0
    g.db.close()


def test_gateway_ignores_gws1_it_hears_and_never_counts_it_as_field_telemetry(make_cfg):
    g = gw_c4(make_cfg, "hear")
    healthy(g)
    raw = build_return(g, g.gwstatus, 30)["packets"][0]["raw"]
    r = g.rc23.ingest(RxFrame("rc23", "4Z5GW", GW, payload=raw, rx_time=time.time(), simulated=True, raw_id="t"))
    assert not (r or {}).get("accepted")
    assert g.rc23.latest(FIELD, "dt1") is None and g.rc23.latest(FIELD, "d1") is None
    assert not g.rc23.reports(FIELD, None, 10)
    g.db.close()


def test_return_dt1_rssi_is_tagged_for_the_handheld_only(make_cfg, hh_exe):
    g = gw_c4(make_cfg, "rssi")
    now = time.time()
    g.stations.touch("4X9OTH", kind="text", rssi_dbm=-60, at=now)          # another station's signal: not sent
    hh = gws1_handheld.Handheld(hh_exe, FIELD, GW)
    deliver(hh, g, 1000, now=now)
    g.stations.touch(FIELD, kind="text", rssi_dbm=-91, at=now)
    r = deliver(hh, g, 2000, vd_id=10, now=now + 5)
    t = devtel.decode(r["packets"][-1]["raw"][6:-2])
    assert (t.rssi_dbm, t.rssi_kind, t.rssi_age_s, t.role) == (-91, "last", 4, "gateway") and t.rssi_from(FIELD)
    hh.snap(2000)
    out = hh.run()
    assert out[-1]["rssi_ours"] == "1"
    g.db.close()

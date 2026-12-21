# SPDX-License-Identifier: MIT
"""RC2.2 round 3: offline Location v2 "D1" and device telemetry "DT1" reference codecs, and the combined policy
simulation. HOST / SIMULATION only: nothing here transmits."""
import pytest

from m17link.telemetry import devtel as T
from m17link.telemetry import locv2, locv2d as D, policysim as P

TLV = dict(fix=2, lat=32.0853, lon=34.7818, age_s=1, alt_m=40, speed_mps=13.9, course_deg=272, acc_m=5)
GOLDEN_D1 = [
    (dict(fix=0), "00000000000001fffffffff0"),
    (TLV, "22da1e68c5deaa08870e3650"),
    (dict(fix=1, lat=-33.8688, lon=151.2093), "1cfd4bf35c3683fffffffff0"),
    (dict(fix=3, lat=90, lon=180, age_s=500, alt_m=-500, speed_mps=0, course_deg=0, acc_m=1000),
     "37fffffc000001f0000000e0"),
]
FULL = T.DT1(role="handheld", battery_mv=7420, battery_pct=63, gps="fix_3d", satellites=9, rssi_dbm=-97,
             rssi_kind="average", rssi_age_s=42, rssi_tag=T.addr_tag("N0GATE"), caps=frozenset(T.CAPS))
GOLDEN_DT1 = [(T.DT1(), "0fffffffffffc00000003ffe"), (FULL, "12e67fc96142b183003ffffe"),
              (T.DT1(role="handheld", battery_mv=7420, battery_pct=63, gps="fix_3d", satellites=9, rssi_dbm=-97,
                     rssi_kind="average", rssi_age_s=42, rssi_tag=T.addr_tag("N0GATE"), caps=frozenset(T.CAPS),
                     tx_power="high", uptime_s=3725), "12e67fc96142b183003fd03e"),
              (T.DT1(role="gateway", tx_power="low", uptime_s=10**6), "2fffffffffffc000000007fc")]


@pytest.mark.parametrize("kw,hexs", GOLDEN_D1)
def test_d1_golden_vectors(kw, hexs):
    assert D.encode(**kw).hex() == hexs
    assert D.encode(**{k: v for k, v in D.decode(bytes.fromhex(hexs)).__dict__.items() if k in ("fix", "lat", "lon")},
                    **{k: kw[k] for k in kw if k not in ("fix", "lat", "lon")}) == bytes.fromhex(hexs)


def test_d1_no_fix_bits_by_hand():
    # 55 zero bits (version, fix, lat, lon), then age 63, alt 4095, speed 255, course 127, acc 15 (37 ones), 4 zero
    assert int.from_bytes(D.encode(fix=0), "big") == ((1 << 37) - 1) << 4
    d = D.decode(D.encode(fix=0))
    assert (d.lat, d.lon, d.fix_valid, d.age_s, d.alt_m, d.speed_mps, d.course_deg, d.acc_max_m) == \
        (None, None, False, None, None, None, None, None)


def test_d1_round_trip_resolution_and_fields():
    d = D.decode(D.encode(**TLV))
    assert abs(d.lat - 32.0853) * 111_320 < 0.6 and abs(d.lon - 34.7818) * 111_320 < 0.6
    assert (d.fix_valid, d.age_s, d.alt_m, d.speed_mps, d.course_deg) == (True, 1, 40, 14.0, 270)
    assert d.acc_max_m >= 5 and not d.acc_worse
    assert d.fix_time(1000.0) == 999.0
    assert D.RESOLUTION_M < 0.6


def test_d1_edges_and_unknowns():
    d = D.decode(D.encode(fix=3, lat=90, lon=180, age_s=500, acc_m=1000))
    assert d.lat == pytest.approx(90, abs=1e-5) and d.lon == -180        # +180 is sent as -180
    assert d.fix_valid is False and d.age_s == 62 and d.age_older and d.acc_worse
    assert D.decode(D.encode(fix=1, lat=0, lon=0, age_s=None)).fix_time(5.0) is None
    assert D.decode(D.encode(fix=1, lat=-90, lon=-180)).lat == -90


def test_d1_one_frame_and_distinct_length():
    assert D.LEN + locv2.VD_OVERHEAD + locv2.PKT_OVERHEAD == 23 <= locv2.FRAME_BYTES
    assert D.LEN + locv2.VD_OVERHEAD + locv2.VD_DST + locv2.PKT_OVERHEAD > locv2.FRAME_BYTES   # in-VD dst: 2 frames
    assert D.LEN not in locv2.LAYOUTS.values()
    assert not D.legacy_v1_accepts(D.encode(**TLV)) and not locv2.legacy_accepts(D.encode(**TLV))


@pytest.mark.parametrize("body,why", [
    (b"", "bytes"), (bytes(11), "bytes"), (bytes(13), "bytes"), ("x" * 12, "bytes"),
    (bytes([0x40]) + bytes(11), "version"),                         # version 1
    (bytes([0x00, 0x00, 0x00, 0x01]) + bytes(8), "no fix"),          # no fix with a coordinate bit set
])
def test_d1_malformed(body, why):
    with pytest.raises(D.D1Error, match=why):
        D.decode(body)


def test_d1_bad_course_code_and_ignored_reserved_bits():
    n = int.from_bytes(D.encode(**TLV), "big")
    bad = (n & ~(0x7F << 8)) | (72 << 8)
    with pytest.raises(D.D1Error, match="course"):
        D.decode(bad.to_bytes(12, "big"))
    assert D.decode((n | 0xF).to_bytes(12, "big")) == D.decode(D.encode(**TLV))


@pytest.mark.parametrize("kw", [dict(fix=4), dict(fix=0, lat=1, lon=1), dict(fix=1), dict(fix=1, lat=91, lon=0),
                                dict(fix=1, lat=0, lon=0, age_s=-1), dict(fix=1, lat=0, lon=0, alt_m=8000),
                                dict(fix=1, lat=0, lon=0, speed_mps=200), dict(fix=1, lat=0, lon=0, course_deg=400),
                                dict(fix=1, lat=0, lon=0, acc_m=-1)])
def test_d1_encoder_refuses(kw):
    with pytest.raises(D.D1Error):
        D.encode(**kw)


@pytest.mark.parametrize("t,hexs", GOLDEN_DT1)
def test_dt1_golden_vectors(t, hexs):
    assert T.encode(t).hex() == hexs
    assert T.encode(T.decode(bytes.fromhex(hexs))).hex() == hexs


def test_dt1_round_trip_and_rssi_source():
    d = T.decode(T.encode(FULL))
    assert (d.role, d.battery_mv, d.battery_pct, d.charging, d.gps, d.satellites) == \
        ("handheld", 7420, 63, None, "fix_3d", 9)
    assert (d.rssi_dbm, d.rssi_kind, d.rssi_age_s) == (-97, "average", 40)      # age in 4 s steps, truncated
    assert d.rssi_from("N0GATE") and not d.rssi_from("N0OTHER") and d.caps == frozenset(T.CAPS)
    assert T.decode(T.encode(T.DT1())) == T.DT1()                               # every field unknown
    assert T.decode(T.encode(T.DT1(rssi_dbm=-60, rssi_kind="last", rssi_age_s=5000, rssi_tag=1))).rssi_age_older


def test_dt1_power_uptime_and_reserved_bit():
    d = T.decode(bytes.fromhex(GOLDEN_DT1[2][1]))
    assert (d.tx_power, d.uptime_s, d.uptime_longer) == ("high", 3720, False)      # 2-minute steps, truncated
    g = T.decode(bytes.fromhex(GOLDEN_DT1[3][1]))
    assert (g.role, g.tx_power, g.uptime_s, g.uptime_longer) == ("gateway", "low", 1022 * 120, True)
    assert T.decode(T.encode(T.DT1())).uptime_s is None and T.decode(T.encode(T.DT1())).tx_power is None
    body = T.encode(FULL)
    assert T.decode(body[:-1] + bytes([body[-1] | 1])) == T.decode(body)          # reserved bit ignored
    assert sum(w for _, w in T.FIELDS) == 96 and dict(T.FIELDS)["reserved"] == 1


def test_d1_carries_altitude_so_dt1_does_not():
    assert dict(D.FIELDS)["alt"] == 12 and "alt" not in dict(T.FIELDS)


def test_dt1_from_firmware_battery_never_invents():
    assert T.from_firmware_battery(0, 0) == dict(battery_mv=None, battery_pct=None, charging=None)
    assert T.from_firmware_battery(7400, 0)["battery_pct"] is None              # 0 % means "not known" in firmware
    assert T.from_firmware_battery(7400, 55) == dict(battery_mv=7400, battery_pct=55, charging=None)


def _patch(body: bytes, name: str, value: int) -> bytes:
    n, shift = int.from_bytes(body, "big"), 96
    for f, w in T.FIELDS:
        shift -= w
        if f == name:
            n = (n & ~(((1 << w) - 1) << shift)) | (value << shift)
    return n.to_bytes(12, "big")


@pytest.mark.parametrize("field,value,why", [
    ("version", 2, "version"), ("bat_pct", 101, "%"), ("charging", 2, "charging"), ("rssi_kind", 2, "kind"),
    ("rssi_tag", 7, "without a measurement"), ("tx_power", 3, "tx power"), ("tx_power", 6, "tx power"),
])
def test_dt1_malformed(field, value, why):
    with pytest.raises(T.DT1Error, match=why):
        T.decode(_patch(T.encode(T.DT1()), field, value))


def test_dt1_malformed_lengths_and_measurement_without_tag():
    for b in (b"", bytes(11), bytes(13)):
        with pytest.raises(T.DT1Error):
            T.decode(b)
    with pytest.raises(T.DT1Error, match="tag"):
        T.decode(_patch(T.encode(FULL), "rssi_tag", 0))


@pytest.mark.parametrize("t", [T.DT1(role="boss"), T.DT1(battery_pct=101), T.DT1(satellites=31),
                               T.DT1(rssi_dbm=-90), T.DT1(rssi_kind="last", rssi_dbm=-90),
                               T.DT1(rssi_kind="last", rssi_dbm=5, rssi_tag=1), T.DT1(caps=frozenset({"x"})),
                               T.DT1(battery_mv=50_000), T.DT1(tx_power="max"), T.DT1(uptime_s=-1)])
def test_dt1_encoder_refuses(t):
    with pytest.raises(T.DT1Error):
        T.encode(t)


def test_policy_study_metrics_and_budgets():
    rows = {(r["policy"], r["telemetry_s"]): r for r in P.study()}
    assert len(rows) == 8
    fixed = rows[("fixed_60s", 600)]
    assert fixed["location_reports"] == 60 and fixed["location_max_per_rolling_hour"] <= 60
    assert fixed["max_age_s"] >= 120                               # the 120 s GPS loss shows as age
    pos = rows[("posrep", 300)]
    assert pos["location_max_per_rolling_hour"] <= P.HANDHELD_LIMITS["max_reports_per_hour_by_min_interval"]
    for r in rows.values():
        assert r["gateway_within_limits"]
        assert r["report_airtime_s_total"] == pytest.approx(r["report_frames_total"] * P.FRAME_S)
        assert r["p95_error_m"] >= r["mean_error_m"] > 0
        assert r["channel_occupancy_pct"] < 5
    assert rows[("posrep", 300)]["telemetry_per_hour"] == 12 and rows[("posrep", 600)]["telemetry_per_hour"] == 6
    assert P.GATEWAY_LIMITS == {"max_tx_per_hour": 120, "max_airtime_s_per_hour": 360.0, "min_tx_gap_s": 1.0,
                                "urgent_reserve": 0.1}


def test_policy_limits_match_gateway_config_unchanged():
    cfg = pytest.importorskip("m17link_vgw.config")
    f = cfg.RadioCfg.model_fields
    assert f["max_tx_per_hour"].default == P.GATEWAY_LIMITS["max_tx_per_hour"]
    assert f["max_airtime_s_per_hour"].default == P.GATEWAY_LIMITS["max_airtime_s_per_hour"]


# ---------------------------------------------------------------- round 4: realistic study and prediction rules
from m17link.telemetry import predict as PRD  # noqa: E402
from m17link.telemetry import realsim as R  # noqa: E402


def test_realsim_is_deterministic_and_scenarios_are_realistic():
    assert R.run("walk", "proposed", 1) == R.run("walk", "proposed", 1)
    u = R.scenario("urban_drive", 1)
    assert len(u) == 3600 and sum(not s.fix for s in u) >= 20                      # outages
    assert any(s.speed == 0 for s in u) and any(s.speed == 5.0 for s in u)          # stops and roundabouts
    st = R.scenario("stationary", 1)
    assert all(s.speed == 0 for s in st) and max(abs(s.mx - s.x) for s in st) > 3   # jitter only


def test_realsim_budgets_are_separate_and_respected():
    for p in ("adaptive", "proposed", "proposed_paced"):
        r = R.run("urban_drive", p, 1)
        assert r["max_pos_per_rolling_h"] <= R.POS_BUDGET_H and r["telemetry"] <= R.TEL_BUDGET_H
    assert R.run("urban_drive", "posrep", 1)["max_pos_per_rolling_h"] > R.POS_BUDGET_H   # firmware: no budget


def test_pacing_prevents_budget_starvation():
    hard, paced = R.run("urban_drive", "proposed", 1), R.run("urban_drive", "proposed_paced", 1)
    assert paced["max_age_s"] < hard["max_age_s"] and paced["max_age_s"] <= 3600 / (R.POS_BUDGET_H - R.BURST) + 120


def test_reported_and_estimated_positions_are_kept_apart():
    r = R.run("walk", "fixed_60s", 2)
    assert len(r["e_rep"]) == len(r["e_est"]) and r["e_rep"] != r["e_est"]
    rep = R.Rep(0, 10.0, 20.0, 2.0, 90.0)
    assert R.estimate(rep, 30) == (70.0, pytest.approx(20.0), True)
    assert R.estimate(rep, 61) == (10.0, 20.0, False)                                # beyond the horizon
    assert R.estimate(R.Rep(0, 1.0, 2.0, 0.0, 90.0), 5) == (1.0, 2.0, False)         # not moving


def test_prediction_rules():
    ok = dict(fix_valid=True, fix_age_s=30.0, speed_mps=10.0, course_deg=0.0, accuracy_m=None)
    e = PRD.estimate(32.0, 34.0, **ok)
    assert e["available"] and e["estimated"] and e["accuracy_assumed"] and e["lat"] > 32.0
    assert e["radius_m"] == pytest.approx(10 + 30 * (0.5 + 1.5))
    for k, v, why in (("fix_valid", False, "fix_invalid"), ("fix_age_s", None, "fix_time_unknown"),
                      ("fix_age_s", 61.0, "stale"), ("fix_age_s", -1.0, "fix_time_in_future"),
                      ("course_deg", None, "no_speed_or_course"), ("speed_mps", 0.2, "not_moving")):
        r = PRD.estimate(32.0, 34.0, **{**ok, k: v})
        assert r == {"available": False, "reason": why, "estimated": True}
    assert PRD.radius_m(5, 10, 20) > PRD.radius_m(5, 10, 10)

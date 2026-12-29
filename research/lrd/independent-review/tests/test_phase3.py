"""Checks of the phase 3 tools and of what PHASE3_REVIEW.md quotes from their results. Needs neither S2's tree nor a compiler for the radio."""
import json, pathlib, sys
import numpy as np
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path[:0] = [str(ROOT/"scripts"), str(ROOT/"scripts"/"phase3")]
import pathsim as P, stop
load = lambda n: json.loads((ROOT/"results"/f"phase3_{n}.json").read_text())["rows"]

def test_stop_is_exact_on_a_line():
    """against 4,000,000 small steps, for lines that pass near zero, on both sides, and with the peak outside the piece"""
    r = np.random.default_rng(1); T = 2.6e-6
    for L in (2*np.pi*3e5, 2*np.pi*1e5):
        for _ in range(12):
            a, b = (r.normal(size=2)*.2 for _ in "ab"); t = np.linspace(0, 1, 400_001); x, y = a[0]+(b[0]-a[0])*t, a[1]+(b[1]-a[1])*t
            d = np.angle((x[1:]+1j*y[1:])*(x[:-1]-1j*y[:-1])); w = np.clip(d, -L*T/400_000, L*T/400_000).sum()
            assert abs(stop.limited(np.array([a[0], b[0]]), np.array([a[1], b[1]]), T, L)[0]-w) < 1e-4
def test_no_stop_is_the_plain_phase():
    r = np.random.default_rng(2); z, _ = P.make_if(25., .02, 200, r); u = P.up(z, 8); g = stop.limited(u.real.copy(), u.imag.copy(), 1/(8*P.FB), 0.)
    assert np.allclose(g, P.step(u), atol=1e-9)
def test_service_defects_are_recorded():
    s = load("service")
    assert all(q["six_hours_later"] == {"shown": 0, "answered": 1} for q in s["repeat"]["result"]) and s["stale"]["result"]["answer_waits_s"] > 20 and s["deadline"]["result"]["on_air_s"] < s["deadline"]["result"]["burst_s"]
    assert [q["shown"] for q in s["jitter"]["result"]] == [0, 0, 1, 1, 1]
def test_nothing_wrong_in_the_race():
    for q in load("race"): assert q["exit"] == 0 and q["shown"] > 0 and q["shown_wrong"] == q["confirmed_falsely_or_double"] == q["without_result"] == 0 and q["preempted_radio_task"] > 1000
def test_carrier_rule_passes_no_bad_radio():
    rows = load("carrier_rule"); bad = [q for q in rows if q["detector"] not in ("none", "wrap")]
    assert len(bad) >= 40 and not any(q["phase"].startswith(("PROMIS", "SUPPOR")) for q in bad)
    assert all(q["phase"].startswith("PROMIS") for q in rows if q["detector"] == "none" and q["cn0"] == 30)
def test_cycles_add_up():
    c = load("cycles"); assert abs(c["cycles_an_instruction"]*c["instructions_a_block"]["measured P25"]/(168e6*.032)-.085) < 5e-4 and abs(c["search_pct"]+c["ordinary_m17_modem_pct"]-c["modem_and_search_pct"]) < .2
def test_paired_costs():
    s = {q["case"]: q for q in load("saturation")}; assert s["no stop"]["cost_db"] == 0 and 0 < s["300 kHz"]["cost_db"] < s["100 kHz"]["cost_db"] < s["50 kHz"]["cost_db"]
    f = {q["case"]: q for q in load("saturation_fine")}; assert all(abs(f[k]["cost_db"]-s[k]["cost_db"]) < .3 for k in ("300 kHz", "100 kHz"))
def test_fading_loss_is_not_chance():
    f = {q["case"]: q for q in load("fading")}; assert f["k9-tight"]["lo"] > 0 and f["both"]["lo"] < 0 < f["both"]["hi"]
def test_occupancy_counts():
    o = load("occupancy"); assert [sum(q[k] for q in o) for k in ("begun_during_another", "of_them_decoded", "begun_on_free", "free_decoded")] == [46, 3, 134, 134]

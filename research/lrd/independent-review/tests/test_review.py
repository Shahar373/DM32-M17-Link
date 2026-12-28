"""Checks of the review's own tools and of the consistency of its stored results. python -m pytest -q tests"""
import json, pathlib, sys
import numpy as np
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT/"scripts"))
import bounds as B, pathsim as P, exp_fp31 as F, exp_deviation as D
load = lambda n: json.loads((ROOT/"results"/(n+".json")).read_text())

def test_noise_normalisation():
    """C/N0 set by make_if, measured back from signal and noise power: the convention that a factor of two would break."""
    r = np.random.default_rng(1); x, _ = P.make_if(40., .03, 400, r); n, _ = P.make_if(-100., .03, 400, r)
    N0 = np.mean(np.abs(n)**2)/(2*(3750+400))                             # over the filter's bandwidth, both sides
    assert abs(10*np.log10(N0)-100) < .4 and abs(10*np.log10(np.mean(np.abs(x)**2)/(1+8300/1e4))) < .2      # C = 1
def test_iq_matches_closed_form():
    r = np.random.default_rng(2); e = 0
    for _ in range(4):
        z, k = P.make_if(24., .03, 1000, r); e += P.tone_errors(z[::3], k, .03)
    p = P.ser4(10**2.4*.03); assert abs(e/4000-p) < 4*np.sqrt(p*(1-p)/4000)
def test_detector_area_is_kept_only_by_a_full_turn():
    r = np.random.default_rng(3); z, k = P.make_if(26., .03, 800, r); e = {}
    for n, a in (("wrap", (1,)), ("wrap8", (8,)), ("sin", (8,))):
        e[n] = P.tone_errors(P.rebuild(P.flatten(P.audio(P.det(z, n.rstrip("8"), *a), a[0]))), k, .03)
    assert e["wrap"] < 40 and abs(e["wrap"]-e["wrap8"]) < 15 and e["sin"] > 5*e["wrap"]+50
def test_coherent_bound_known_value():
    assert abs(10*np.log10(B.min_energy(1e6, 1e-3)/1e6)+1.59) < .05      # -1.59 dB for long messages
def test_information_limits():
    assert B.mfsk_info(4, 1e-3)[0] < .01 and B.mfsk_info(4, 100.)[0] > 1.99
def test_viterbi_against_union_bound():
    """K = 7 (171, 133) at Eb/N0 = 3 dB: bit errors just under the textbook union bound of 4.3e-4."""
    r = np.random.default_rng(4); s = np.sqrt(1/10**.3); bad = 0; n = 4000
    for _ in range(n):
        u = r.integers(0, 2, 184, np.uint8); u[-6:] = 0; bad += int((F.vit(1-2.*F.enc(u, *F.G)+r.normal(0, s, 368), 184, *F.G) != u).sum())
    assert 1.5e-4 < bad/n/178 < 5.5e-4
def test_deviation_example():
    b = 73; assert D.step(b, 100) == 4 and load("deviation")[0]["at_27hz_per_step"] == 108.0
def test_bounds_below_simulations():
    b = {r["case"]: r["cn0_at_10_percent_loss"] for r in load("information")["rows"] if r["receiver"].startswith("DM32")}
    f = {(r["plan"], r["bits"]): r["dbhz_50_90_99"]["logistic"][1] for r in load("stats")["fits"]}
    for c, k in (("text 60 ms", ("LRD-M radio, 60 ms", 448)), ("text 30 ms", ("LRD-M radio, 30 ms", 448)), ("position 60 ms", ("LRD-M radio, 60 ms", 96)), ("position 30 ms", ("LRD-M radio, 30 ms", 96))):
        assert b[c] < f[k] < b[c]+5
def test_reference_agrees():
    t = next(r for r in load("fp31")["exchange"] if r["message"].startswith("text, 178") and r["tries"] == "3"); assert abs(t["confirmed90_dbhz"]-45.4) < .5
def test_payload_results_kept():
    p = load("payload"); assert all(m["round_trip"] for m in p["messages"]) and p["position"]["max_error_m"] < 1.3

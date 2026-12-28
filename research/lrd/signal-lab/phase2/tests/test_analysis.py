# SPDX-License-Identifier: MIT
"""Known faults go in, the analysis has to find them, and to say nothing where it cannot know"""
import copy

import numpy as np
import pytest

from lrdlab import NUMPY_DECODER, analyse as A, capture as C, decide as D, iq as I, nocc, pair as Q, path as P, phase as H, synth as S  # noqa: F401
from lrd import fec

DT = 1 / 8000


@pytest.fixture(scope="session")
def res(demo):
    return {n: A.dm32(C.read(demo / n)) for n in S.SCENES}


def carrier(cn0, seconds, seed, hz=300., drift=0., hw=P.Hw(up=16)):
    """What the laboratory sees of a steady carrier, in Hz"""
    r, t = np.random.default_rng(seed), np.arange(int((seconds + 1) * P.FS)) / P.FS - .5
    x = P.receive(np.exp(2j * np.pi * np.cumsum(hz + drift * t) / P.FS) + P.noise(seconds + 1, r, cn0), hw, r)[4000:]
    return H.hertz(x[:int(seconds * 8000)], 5.8)


def test_known_frequency_offset_and_drift():
    for hz, dr in ((300., 0.), (-740., 1.5), (55., -3.)):
        c = H.carrier(carrier(32., 10., 1, hz, dr))
        assert c["found"] and c["offset_hz"] == pytest.approx(hz + dr * 5, abs=2.) and c["drift_hz_s"] == pytest.approx(dr, abs=.15) and abs(c["deficit_db"]) < 1.2, (hz, dr, c["offset_hz"], c["drift_hz_s"], c["deficit_db"])


def test_gain_error_is_measured():
    for g in (.94, 1.05):
        c = H.carrier(carrier(32., 10., 2) * g)
        assert c["scale"] * g == pytest.approx(1., abs=.012) and abs(c["deficit_db"]) < 1.2


def test_noise_has_no_carrier_and_strong_ones_say_nothing_about_clicks(res):
    assert not res["01-noise-clean"]["carrier"]["found"]
    c = H.carrier(carrier(60., 6., 3))
    assert c["found"] and c["cn0_dbhz"] > 50                                     # decide.py takes 20..42 only


def test_filter_response_near_zero():
    r = np.random.default_rng(0)
    x = r.normal(0, 1500., 480_000)
    ok = A.highpass([x])
    a = 1 / (1 + 2 * np.pi * .5 * DT)
    y, p = np.empty_like(x), 0.
    for i in range(x.size):
        p = a * (p + x[i] - (x[i - 1] if i else 0))
        y[i] = p
    bad = A.highpass([y])
    assert ok["evidence"] < D.HINT and bad["evidence"] > D.NOTCH and .3 < bad["corner_hz"] < .8


def test_demo_faults_are_found_and_named(res):
    j = {n: D.judge([r]) for n, r in res.items()}
    c = {n: {k: v["cls"] for k, v in q.items()} for n, q in j.items()}
    assert c["02-noise-capacitor"]["afc"] == D.DEG and c["01-noise-clean"]["afc"] == D.PRO
    assert c["01-noise-clean"]["clicks"] == c["01-noise-clean"]["phase"] == D.INC                                                # noise alone cannot tell
    assert c["03-carrier-clean"]["phase"] == D.PRO and c["04-carrier-short"]["phase"] == D.PRO
    assert c["05-carrier-stops"]["phase"] == D.DEG and c["05-carrier-stops"]["lrdm60"] in (D.DEG, D.NOT)
    assert c["06-carrier-gain"]["gain"] == D.DEG and c["06-carrier-gain"]["phase"] == D.PRO
    assert c["08-clipping"]["range"] == D.DEG and c["01-noise-clean"]["range"] == D.PRO
    assert set(c["10-damaged"].values()) == {D.BAD}
    assert all(v["en"] and v["he"] for q in j.values() for v in q.values())


def test_nothing_synthetic_is_ever_supported_and_groups_stay_apart(res):
    ok = [r for r in res.values() if r["valid"]]
    assert all(v["cls"] != D.SUP for r in res.values() for v in D.judge([r]).values())
    assert all(v["cls"] != D.SUP for v in D.judge(ok, A.pool(ok)).values())
    h = copy.deepcopy(res["03-carrier-clean"])
    h["label"] = h["meta"]["measurement_source"] = "HARDWARE"
    g = D.groups([h, res["05-carrier-stops"]])
    assert set(g) == {"HARDWARE", "SYNTHETIC"} and len(g["HARDWARE"]) == 1


def test_support_needs_two_hardware_recordings(res):
    rs = []
    for i in range(2):
        rs.append(copy.deepcopy(res["03-carrier-clean"]))
        rs[-1].update(label="HARDWARE", id=f"h{i}")
    one, two = D.judge(rs[:1]), D.judge(rs)
    assert one["phase"]["cls"] == D.PRO and "second" in one["phase"]["en"] and one["integrity"]["cls"] == D.SUP
    assert two["phase"]["cls"] == two["clicks"]["cls"] == D.SUP and two["lrdm30"]["cls"] == D.PRO          # never a GO for the mode itself
    rs[1]["carrier"].update(deficit_db=5., deficit_halves=[5., 5.])
    assert D.judge(rs)["phase"]["cls"] == D.DEG


def test_hardware_noise_alone_supports_no_receiver(res):
    rs = []
    for i in range(6):
        h = copy.deepcopy(res["01-noise-clean"])
        h["label"] = "HARDWARE"
        h["id"] = f"h{i}"
        rs.append(h)
    j = D.judge(rs, A.pool(rs))
    assert all(j[k]["cls"] == D.INC for k in ("clicks", "phase", "loss", "lrdm30", "lrdm60")) and j["lrdl"]["cls"] != D.SUP


def test_unknown_gain_stays_unknown(tmp_path):
    x = np.random.default_rng(0).normal(0, 3000, 60000).clip(-32768, 32767).astype(np.int16)
    r = A.dm32(C.read(C.write(tmp_path / "a", x)))
    assert "nominal" in r["counts_from"] and D.judge([r])["gain"]["cls"] == D.INC


def test_phase_never_crosses_a_gap(res):
    r = res["09-gaps"]
    assert len(r["gaps"]) == 3
    a = r["phase"]["t0"]
    b = a + len(r["phase"]["turns"]) * r["phase"]["dt"]
    assert not any(a + .01 < g[0] < b - .01 for g in r["gaps"])


def test_pairs_with_independent_clocks(demo):
    for n in ("11-pair", "12-pair-weak"):
        c = C.read(demo / n)
        q = I.load(demo / f"{n}-sdr.wav")
        r = Q.compare(c.x, I.channel(q, 9000.), c.counts)
        m = r["match"]
        # the scene: the SDR starts 1.3 s earlier, its clock is 11 ppm off, its tuning 3.7 Hz
        assert m["ok"] and m["lag_s"] == pytest.approx(1.3, abs=1e-3) and abs(m["ppm"] + 11) < 3.5 * m["ppm_sd"] + 1 and m["offset_hz"] == pytest.approx(3.7, abs=3.) and not m["inverted"], (n, m)
        assert any("separate antennas" in s for s in r["refused"])


def test_unrelated_recordings_do_not_match(demo):
    c, q = C.read(demo / "11-pair"), I.load(demo / "12-pair-weak-sdr.wav")
    r = Q.compare(c.x, I.channel(q, 9000.), c.counts)
    assert r["allowed"] == [] and "phase" not in r and "gain" not in r                       # two messages of one mode share their sync tones: alike in places, never treated as one
    z = np.random.default_rng(0).normal(0, 1, (2, 24000 * 20))
    r = Q.compare(c.x, z[0] + 1j * z[1], c.counts)
    assert not r["match"]["ok"] and r["allowed"] == [] and "could not be matched" in r["refused"][0]


def test_numpy_decoder_is_the_same_decoder():
    r = np.random.default_rng(0)
    for g, tb, k in ((fec.K9_3, True, 448), (fec.K7, False, 100)):
        u = r.integers(0, 2, k).astype(np.uint8)
        L = (1 - 2. * fec.conv(u, g, tb)) + r.normal(0, 1.1, k * len(g))
        assert (nocc.viterbi(L, g, tb) == fec.viterbi(L, g, tb)).all() and (nocc.crc(u, 16) == fec.crc(u, 16)).all()


def test_two_messages_of_one_mode_are_never_called_one_transmission(monkeypatch):
    p = dict(cn0=30., burst=True)
    for n in ("one", "two"):
        monkeypatch.setitem(S.SCENES, n, ("", 32, p, {}, {}))
    x, _ = S.dm32("one")
    o = {n: Q.compare(x, I.channel(I.Iq(S.sdr(n, more=10, ppm=11., late=1.3, hz=-3.7).astype(np.complex64), 48000., None, "", [], {}, {}), 9000.), S.COUNTS) for n in ("one", "two")}
    assert o["one"]["match"]["ok"] and o["one"]["same"]
    assert not o["two"]["match"]["ok"] or not o["two"]["same"]                # they share sync tones and may fit in time; nothing more
    assert "gain" not in o["two"] and "phase" not in o["two"]

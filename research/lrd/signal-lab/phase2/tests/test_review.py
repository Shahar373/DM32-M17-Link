# SPDX-License-Identifier: MIT
"""Cases an independent review found: the laboratory said too much, the wrong thing, or stopped"""
import http.client
import json
import threading

import numpy as np
import pytest

from lrdlab import capture as C, decide as D, iq as I, path as P, phase as H, server, session as S
from lrd import radio as R


def radio(cn0, seconds, seed=1, hz=300., drift=0., **hw):
    r, t = np.random.default_rng(seed), np.arange(int(seconds * R.FS)) / R.FS
    return P.receive(P.noise(seconds, r, cn0) + np.exp(2j * np.pi * (hz * t + drift * t * t / 2)), P.Hw(up=16, **hw), r)


def result(tmp_path, x, name="a", **k):
    return S.analyse(C.write(tmp_path / name, np.asarray(x, np.int16), **k))


HARD = dict(measurement_source="hardware", device_type="DM-32UV", device_revision="x", firmware_commit="1234567")


def test_a_fault_in_range_or_drift_reaches_the_mode(tmp_path):
    x = radio(34., 10)
    j = D.judge([result(tmp_path, np.clip(x, -28000, 28000))])
    assert j["range"]["cls"] == D.DEG and j["lrdm30"]["cls"] == D.DEG and "range" in j["lrdm30"]["en"]
    j = D.judge([result(tmp_path, radio(30., 10, drift=5.), "b")])
    assert j["drift"]["cls"] == D.DEG and j["lrdm60"]["cls"] in (D.DEG, D.NOT)


@pytest.mark.parametrize("cn0", [42., 43., 45., 50., 60.])
def test_a_strong_carrier_on_an_intact_radio_is_no_fault(tmp_path, cn0):
    j = D.judge([result(tmp_path, radio(cn0, 10))])
    assert not {k: v["en"] for k, v in j.items() if v["cls"] in D.WORSE}, cn0
    assert j["clicks"]["cls"] in (D.INC, D.PRO)


def test_too_weak_is_not_called_too_strong(tmp_path):
    r = result(tmp_path, radio(28., 10))
    r["carrier"]["cn0_dbhz"] = 16.
    j = D.judge([r])
    assert "too weak" in j["clicks"]["en"] and "חלש מדי" in j["clicks"]["he"] and j["clicks"]["cls"] == j["phase"]["cls"] == D.INC


def test_a_carrier_dragged_by_a_capacitor_did_not_stay(tmp_path):
    rs = [result(tmp_path, radio(26., 5, s, hp_hz=.03), f"h{s}", **HARD) for s in range(4)]
    assert D.judge(rs)["afc"]["cls"] != D.SUP
    rs = [result(tmp_path, radio(30., 5, s), f"k{s}", **HARD) for s in range(2)]
    assert D.judge(rs)["afc"]["cls"] == D.SUP and " 5 s" in D.judge(rs)["afc"]["en"]


def test_a_rejected_file_is_never_silent(tmp_path):
    good = [result(tmp_path, radio(30., 5, s), f"g{s}", **HARD) for s in range(2)]
    d = C.write(tmp_path / "bad", radio(30., 5).astype(np.int16), **HARD)
    b = bytearray((d / "capture.raw").read_bytes())
    b[100] ^= 1
    (d / "capture.raw").write_bytes(b)
    o = S.build([*good, S.analyse(d)])
    g = o["groups"][0]
    assert g["judge"]["integrity"]["cls"] == D.BAD and "1 of 3" in g["judge"]["integrity"]["en"]
    assert any("damaged" in s for s in g["plain"][0]) and g["judge"]["phase"]["cls"] == D.SUP


def test_an_unreadable_origin_is_not_called_made_up(tmp_path):
    d = C.write(tmp_path / "a", radio(30., 5).astype(np.int16), **HARD)
    m = (d / "capture.json").read_text()
    for t in (m[:200], m.replace('"hardware"', '"Hardware"')):
        (d / "capture.json").write_text(t)
        e = S.build([S.analyse(d)])["groups"][0]["plain"][0]
        assert not any("made up" in s for s in e) and any("damaged" in s for s in e)


def test_one_hardware_recording_is_told_as_one(tmp_path):
    e = S.build([result(tmp_path, radio(30., 5), **HARD)])["groups"][0]["plain"][0]
    assert any("one recording" in s and "second" in s for s in e)


def test_the_loss_grows_with_the_shortfall_and_the_worst_detector_is_incompatible():
    v = [D.extra(30, x) for x in np.linspace(0, 16, 60)]
    assert all(b >= a for a, b in zip(v, v[1:])) and D.extra(30, 13.9) > D.LEAD[30] and D.extra(60, 13.9) > D.LEAD[60]


@pytest.mark.parametrize("change", [lambda m: m["gain_calibration"].pop("polarity"), lambda m: m.update(extensions=[1]), lambda m: m.update(extensions="x"), lambda m: m.update(raw_sha256=5), lambda m: m.update(capture_id=7),
                                    lambda m: m.update(sample_rate_hz=10 ** 400), lambda m: m.update(gain_calibration=7), lambda m: m.update(discontinuities=3)])
def test_odd_files_are_rejected_and_the_report_still_made(tmp_path, change):
    d = C.write(tmp_path / "a", radio(30., 5).astype(np.int16), gain_calibration=dict(C.NOMINAL))
    m = json.loads((d / "capture.json").read_text())
    change(m)
    (d / "capture.json").write_text(json.dumps(m))
    r = S.analyse(d)
    assert not r["valid"]
    S.report([r, result(tmp_path, radio(30., 5), "ok")], tmp_path / "r.html")
    S.summary([r])


def test_a_number_of_5000_digits(tmp_path):
    d = C.write(tmp_path / "a", np.arange(3000, dtype=np.int16))
    m = (d / "capture.json").read_text()
    (d / "capture.json").write_text(m.replace('"sample_count": 3000', '"sample_count": ' + "9" * 5000))
    assert S.analyse(d)["issues"][0]["code"] == "E_JSON"


@pytest.mark.parametrize("rate", [20, 100, 1500, 48000])
def test_another_rate_is_shown_but_not_judged(tmp_path, rate):
    r = result(tmp_path, np.random.default_rng(1).normal(0, 3000, 6000), sample_rate_hz=rate)
    j = D.judge([r])
    assert r["valid"] and j["response"]["cls"] == j["phase"]["cls"] == j["afc"]["cls"] == D.INC and "nan" not in json.dumps({k: v["en"] for k, v in j.items()})
    S.report([r], tmp_path / "r.html")


def test_samples_upside_down_give_the_same_picture(tmp_path):
    x = radio(30., 5).clip(-32767, 32767)
    a, b = (result(tmp_path, v, n, gain_calibration=dict(C.NOMINAL, polarity=p)) for v, n, p in ((x, "a", "positive_is_higher"), (-x, "b", "positive_is_lower")))
    assert a["stats"]["rms_hz"] == pytest.approx(b["stats"]["rms_hz"]) and np.isfinite(b["stats"]["rms_by_second_db"]).all()
    assert (np.diff(b["hist"][0]) > 0).all() and a["carrier"]["offset_hz"] == pytest.approx(b["carrier"]["offset_hz"], abs=.5)


def test_iq_never_closed_and_unscaled_floats(tmp_path):
    r = np.random.default_rng(2)
    z = (r.normal(0, .1, 50000) + 1j * r.normal(0, .1, 50000)).astype(np.complex64)
    p = tmp_path / "a.wav"
    I.write_wav(p, z, 48000, 433.5e6)
    b = bytearray(p.read_bytes())
    i = b.index(b"data")
    b[i + 4:i + 8] = bytes(4)
    p.write_bytes(b)
    q = I.load(p)
    assert q.z.size == 50000 and any(i.code == "size" for i in q.issues)
    (tmp_path / "b.cf32").write_bytes((z * 2000).tobytes())
    (tmp_path / "b.json").write_text(json.dumps(dict(sample_format="cf32le", sample_rate_hz=48000, iq_order="IQ", center_frequency_hz=1)))
    q = I.load(tmp_path / "b.cf32")
    assert q.ok and [i.code for i in q.issues] == ["scale"]


def test_a_channel_made_in_pieces_is_the_same():
    from scipy import signal
    r = np.random.default_rng(3)
    for rate, n in ((250000, 5_100_001), (2_000_000, 4_300_017), (48000, 100_003), (62500, 3_000_001)):
        z = (r.normal(0, 1, n) + 1j * r.normal(0, 1, n)).astype(np.complex64)
        q = I.Iq(z, float(rate), None, "", [], {}, {})
        f = np.gcd(24000, rate)
        whole = signal.resample_poly(z * np.exp(-2j * np.pi * 7000. * np.arange(n) / rate), 24000 // f, rate // f, window=("kaiser", 8.))
        assert np.abs(I.channel(q, 7000.) - whole).max() < 1e-6 * np.abs(whole).max(), rate


def test_start_of_the_sdr_counts_from_the_files(demo, tmp_path):
    c = C.read(demo / "11-pair")
    d = C.write(tmp_path / "gap", c.x, gaps=[(40000, 800, "overrun")], center_frequency_hz=c.meta["center_frequency_hz"])
    a, b = (S.analyse(q, demo / "11-pair-sdr.wav")["pair"]["match"] for q in (demo / "11-pair", d))
    assert a["ok"] and b["ok"] and abs(a["sdr_lead_s"] - a["lag_s"]) < 1e-9 and abs(b["sdr_lead_s"] + .1 - a["sdr_lead_s"]) < 2e-3


def test_hardware_beside_synthetic_is_synthetic(demo, tmp_path):
    c = C.read(demo / "11-pair")
    d = C.write(tmp_path / "h", c.x, center_frequency_hz=c.meta["center_frequency_hz"], **HARD)
    s = I.load(demo / "11-pair-sdr.wav")
    s.z.tofile(tmp_path / "s.cf32")
    (tmp_path / "s.json").write_text(json.dumps(dict(sample_format="cf32le", sample_rate_hz=s.rate, iq_order="IQ", center_frequency_hz=s.center, measurement_source="synthetic")))
    r = S.analyse(d, tmp_path / "s.cf32")
    assert r["label"] == "SYNTHETIC" and any(i["code"] == "L_MIXED" for i in r["issues"])


def test_a_report_address_is_looked_up_not_resolved(tmp_path, monkeypatch):
    (tmp_path / "r").mkdir()
    s = server.make(tmp_path, tmp_path / "r", 0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    import pathlib
    monkeypatch.setattr(pathlib.Path, "resolve", lambda *a: pytest.fail("built a path from the address"))
    try:
        for u in ("/reports///evil.example/share/x.html", "/reports/%5C%5Cevil.example%5Cshare%5Cx.html", "/reports/..%2F..%2Fx.html"):
            c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=5)
            c.request("GET", u)
            assert c.getresponse().status == 404
    finally:
        s.shutdown()


def test_the_gain_search_never_makes_it_worse():
    for s in range(3):
        k = H.carrier(H.hertz(radio(43., 10, s)))
        assert k["deficit_db"] <= k["deficit_unscaled_db"] + 1e-9 and k["deficit_db"] < .5

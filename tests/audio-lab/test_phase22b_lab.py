# SPDX-License-Identifier: MIT
"""Phase 22B: mic-chain ports, the radio screen renderer, the self-listen simulator (module and server), the
listening-test builder and the gallery scenarios. HOST only, synthetic inputs, no device, no network.

None of these tests skips: where the RadioFoundry tree (C reference chain, bitmap fonts) is absent, as on CI, the
test checks the committed golden values and the documented fallback instead."""
import ast
import ctypes
import hashlib
import http.client
import json
import re
import sys
import threading
from pathlib import Path

import numpy as np
import pytest

from audiolab import adiag, codecs, radioscreen, rfdsp, selflisten
from audiolab.server import make_server

ROOT = Path(__file__).resolve().parents[2]
LAB = ROOT / "tools" / "audio-lab"
GOLD = json.loads((Path(__file__).parent / "phase22b_rfdsp_golden.json").read_text())
HAVE_FONTS = radioscreen.rf_tree() is not None


def case_input(seed, amp, dc):
    """Integer-only generator (PCG64 integers): identical on every platform."""
    rng = np.random.default_rng(seed)
    n = 160 * 150
    env = np.repeat(rng.integers(0, amp + 1, n // 160), 160)
    x = rng.integers(-32768, 32768, n) * env // 32768 + dc
    return np.clip(x, -32768, 32767).astype(np.int16)


def _rfdsp_ref():
    p = codecs.native_library_path()
    for name in ("librfdsp_ref.so", "rfdsp_ref.dll", "librfdsp_ref.dll", "librfdsp_ref.dylib"):
        lib = p.parent / name if p else None
        if lib and lib.exists():
            L = ctypes.CDLL(str(lib))
            L.rr_m17_tx_chain.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32,
                                          ctypes.c_uint16, ctypes.c_int]
            return L
    return None


# ------------------------------------------------------------------------------------------------ mic chain
def test_mic_chain_port_is_bit_exact():
    """The Python port of RadioFoundry's hpf1 + miclimit equals the C (golden hashes made from the C reference;
    when the reference library is built here, it is compared directly as well)."""
    L = _rfdsp_ref()
    for c in GOLD["cases"]:
        x = case_input(c["seed"], c["amp"], c["dc"])
        assert rfdsp.m17_gain_q8(c["step"]) == c["q8"]
        y, info = rfdsp.m17_tx_chain(x, c["q8"], hpf=bool(c["hpf"]))
        assert hashlib.sha256(y.astype("<i2").tobytes()).hexdigest() == c["sha256"], c
        assert info["low_q8"] == c["low_q8"], c
        if L is not None:
            out = np.zeros_like(x)
            assert L.rr_m17_tx_chain(x.ctypes.data, out.ctypes.data, x.size, 160, c["q8"], c["hpf"]) == c["low_q8"]
            assert np.array_equal(out, y)
    for d, q8 in GOLD["db_q8"].items():
        assert rfdsp.db_q8(int(d)) == q8, d


def test_default_gain_and_ceilings():
    assert rfdsp.m17_gain_q8(5) == 11442 and round(rfdsp.q8_db(11442), 1) == 33.0
    x = case_input(4, 32767, 0)
    for chain, ceil in (("existing", 28000), ("miclimit_24k", 24000), ("miclimit_20k", 20000),
                        ("miclimit_16k", 16000)):
        y, _ = rfdsp.apply_chain(chain, x, rfdsp.m17_gain_q8(10))
        assert int(np.abs(y.astype(np.int32)).max()) <= ceil, chain
    for c in rfdsp.CHAINS:
        y, _ = rfdsp.apply_chain(c.id, x, rfdsp.m17_gain_q8(5))
        assert y.dtype == np.int16 and y.size == x.size // 160 * 160
    assert [c.id for c in rfdsp.CHAINS if c.production] == ["existing"]


def test_synthetic_raw_mic():
    clean = np.sin(np.arange(16000) * 0.3) * np.repeat([0, 1, 0, 1, 1], 3200)
    raw = rfdsp.synthetic_raw_mic(clean, -58.0)
    assert raw.dtype == np.int16 and abs(float(np.mean(raw)) - 2750) < 30
    act = rfdsp.active_rms(raw.astype(float) - 2750) / 32768
    assert abs(20 * np.log10(act) + 58) < 1.0
    sil = rfdsp.synthetic_raw_mic(np.zeros(8000), -200)
    assert abs(float(np.mean(sil)) - 2750) < 1 and abs(float(np.std(sil)) - 10 ** (-84 / 20) * 32768) < 0.2   # the -84 dBFS floor


# ------------------------------------------------------------------------------------------------ renderer
def test_bidi_visual_order():
    assert radioscreen.visual("Codec2 3200") == "Codec2 3200"
    v = radioscreen.visual("שיא 5.0 s")
    assert "5.0 s" in v and v.endswith("איש")
    assert radioscreen.visual("קיבולת 3200").endswith("תלוביק") and "3200" in radioscreen.visual("קיבולת 3200")


def test_strings_complete_in_both_languages():
    en, he = radioscreen.T["en"], radioscreen.T["he"]
    assert set(en) == set(he)
    assert len(en["menu"]) == len(he["menu"]) == 7
    assert "transmit" in en["local"].lower() or "tx" in en["local"].lower()


def test_render_every_screen_or_report_missing_fonts():
    st = adiag.make_engine("python")
    st.init(6144)
    d = st.status().as_dict()
    screens = ["menu", "monitor", "recording", "processing", "ready", "playing", "error", "levels", "diagnostics"]
    if not HAVE_FONTS:
        with pytest.raises(radioscreen.FontsUnavailable, match="fetch_rf_reference"):
            radioscreen.render("menu", "en", d)
        return
    for lang in ("en", "he"):
        for s in screens:
            png = radioscreen.render(s, lang, d, plays=["3200"], diag={"pool": 6144, "ctx": 408,
                                                                         "capacity_ms": {"3200": 10000}})
            assert png[:8] == b"\x89PNG\r\n\x1a\n" and b"IHDR" in png[:40]
            w, h = int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")
            assert (w, h) == (240, 320)
    with pytest.raises(ValueError):
        radioscreen.render("nonsense", "en", d)


# ------------------------------------------------------------------------------------------------ simulator module
def _sim(**kw):
    s = selflisten.SelfListen()
    s.configure(engine="python", **kw)
    return s


def _run(s, n=500):
    for _ in range(n):
        snap, pcm = s.tick(10)
        if snap["status"]["state"] not in ("MONITOR", "RECORDING", "PROCESSING", "PLAYING"):
            return snap
    return snap


def test_simulator_full_take_and_playback():
    s = _sim(pool="radio")
    assert s.snapshot()["screen"] == "menu"
    s.action("record", kind="3200")
    for _ in range(10):
        snap, pcm = s.tick(10)
    assert snap["screen"] == "recording" and pcm == b"" and snap["status"]["rec_samples"] == 100 * 160
    assert snap["status"]["remaining_ms"] == 10000 - 2000
    s.action("stop")
    snap = _run(s)
    assert snap["status"]["state"] == "READY" and snap["screen_kw"]["plays"] == ["3200"]
    s.action("play", what="3200")
    got = b""
    while True:
        snap, pcm = s.tick(25)
        got += pcm
        if snap["status"]["state"] != "PLAYING":
            break
    assert len(got) // 2 == snap["status"]["total"] == (100 + 2) * 160
    assert snap["source"]["label"] == "SYNTHETIC"
    s.close()


@pytest.mark.parametrize("cfg,action,err", [
    (dict(pool="radio"), dict(name="record", kind="original"), "NO_MEMORY"),
    (dict(pool="none"), dict(name="record", kind="3200"), "NO_MEMORY"),
    (dict(pool="radio", codec_ok=False), dict(name="record", kind="1600"), "CODEC"),
])
def test_simulator_errors(cfg, action, err):
    s = _sim(**cfg)
    snap = s.action(action.pop("name"), **action)
    assert snap["status"]["state"] == "ERROR" and snap["status"]["err"] == err and snap["screen"] == "error"


def test_simulator_empty_silence_cancel_and_views():
    s = _sim(source={"type": "synthetic", "voice": "silence"})
    s.action("record", kind="3200")
    s.tick(5)
    assert s.action("stop")["status"]["err"] == "EMPTY"
    s.action("record", kind="3200")
    for _ in range(10):
        s.tick(10)
    s.action("stop")
    snap = _run(s)
    assert "silence" in snap["status"]["warnings"]
    s.action("play", what="3200")
    s.tick(5)
    assert s.action("cancel")["status"]["state"] == "READY"        # Back during playback keeps the take
    assert s.action("levels")["screen"] == "levels"
    d = s.action("diagnostics")
    assert d["screen"] == "diagnostics" and d["screen_kw"]["diag"]["capacity_ms"]["3200"] == 10000
    s.action("monitor")
    s.tick(5)
    assert s.action("cancel")["status"]["state"] == "IDLE"
    assert s.action("exit")["status"]["state"] == "IDLE"


def test_simulator_rejects_bad_input():
    s = selflisten.SelfListen()
    with pytest.raises(selflisten.SelfListenError):
        s.tick()
    for bad in (dict(pool="huge"), dict(source={"type": "synthetic", "level": "x"}),
                dict(source={"type": "synthetic", "step": 11}), dict(source={"type": "synthetic", "chain": "x"}),
                dict(source={"type": "lab"})):
        with pytest.raises(selflisten.SelfListenError):
            s.configure(engine="python", **bad)
    s.configure(engine="python")
    for name, kw in (("record", {"kind": "9600"}), ("play", {"what": "x"}), ("transmit", {})):
        with pytest.raises(selflisten.SelfListenError):
            s.action(name, **kw)
    assert s.tick(10 ** 6)[0]["status"]["state"] == "IDLE"          # clamped, and nothing to do when idle


def test_simulator_lab_source_is_used_as_codec_input():
    class A:
        samples = np.sin(np.arange(24000) * 0.2) * 0.3
        name = "mine.wav"
    s = selflisten.SelfListen()
    snap = s.configure(engine="python", source={"type": "lab"}, lab_audio=A())
    assert snap["source"]["type"] == "lab" and "user-loaded" in snap["source"]["label"]
    assert np.array_equal(s.raw, s.pcm) and s.pcm.size == 24000


def test_simulator_module_has_no_device_or_network_code():
    for f in ("selflisten.py", "radioscreen.py"):
        tree = ast.parse((LAB / "audiolab" / f).read_text(encoding="utf-8"))
        names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))
                 for a in n.names} | {(n.module or "").split(".")[0] for n in ast.walk(tree)
                                      if isinstance(n, ast.ImportFrom)}
        assert not names & {"socket", "serial", "sounddevice", "pyaudio", "urllib", "http", "requests",
                            "subprocess", "audio_io"}, (f, names)


# ------------------------------------------------------------------------------------------------ server
@pytest.fixture
def srv(tmp_path):
    s = make_server(0, tmp_path / "results", tmp_path / "recordings")
    th = threading.Thread(target=s.serve_forever, daemon=True)
    th.start()
    yield s
    s.lab_state.close_all()
    s.shutdown()
    s.server_close()


def _req(srv, method, path, body=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=60)
    h = dict(headers or {})
    if body is not None:
        body = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    c.request(method, path, body=body, headers=h)
    r = c.getresponse()
    data = r.read()
    c.close()
    try:
        return r.status, json.loads(data)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return r.status, data


def test_server_selflisten_flow(srv):
    st, body = _req(srv, "GET", "/selflisten")
    assert st == 200 and b"selflisten.js" in body
    st, j = _req(srv, "GET", "/api/selflisten/chains")
    assert st == 200 and any(c["id"] == "existing" and c["production"] for c in j["chains"])
    st, j = _req(srv, "POST", "/api/selflisten/tick", {})
    assert st == 400
    st, j = _req(srv, "POST", "/api/selflisten/configure", {"engine": "python", "pool": "radio", "lang": "he"})
    assert st == 200 and j["screen"] == "menu" and j["evidence"].startswith("SIMULATION")
    assert (j["screen_png"] or "").startswith("data:image/png;base64,") if HAVE_FONTS else j["screen_png"] is None
    st, j = _req(srv, "POST", "/api/selflisten/action", {"name": "record", "kind": "1600"})
    assert st == 200 and j["status"]["state"] == "RECORDING"
    for _ in range(8):
        st, j = _req(srv, "POST", "/api/selflisten/tick", {"blocks": 50})
    st, j = _req(srv, "POST", "/api/selflisten/action", {"name": "stop"})
    while j["status"]["state"] == "PROCESSING":
        st, j = _req(srv, "POST", "/api/selflisten/tick", {"blocks": 50})
    assert j["status"]["state"] == "READY"
    _req(srv, "POST", "/api/selflisten/action", {"name": "play", "what": "1600"})
    st, j = _req(srv, "POST", "/api/selflisten/tick", {"blocks": 5})
    import base64
    assert len(base64.b64decode(j["pcm_b64"])) == 5 * 160 * 2
    st, j = _req(srv, "POST", "/api/selflisten/action", {"name": "transmit"})
    assert st == 400
    st, j = _req(srv, "POST", "/api/selflisten/configure", {"source": {"type": "lab"}})
    assert st == 400 and "lab first" in j["error"]
    st, j = _req(srv, "POST", "/api/selflisten/action", {"name": "monitor"}, {"Origin": "http://evil.example"})
    assert st == 403
    st, j = _req(srv, "POST", "/api/selflisten/close", {})
    assert st == 200 and j["closed"]


# ------------------------------------------------------------------------------------------------ listening test
def _load_script(name):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, LAB / "scripts" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_listening_test_build_is_blinded_and_offline(tmp_path):
    lt = _load_script("make_listening_test")
    inp = tmp_path / "in"
    inp.mkdir()
    from audiolab.wavio import write_wav
    from audiolab import corpus
    write_wav(inp / "shalom.wav", corpus.synth_speech(2, seed=9) , 16000)
    write_wav(inp / "short.wav", np.zeros(100), 8000)
    out = tmp_path / "out"
    assert lt.main(["--in", str(inp), "--out", str(out), "--seed", "3"]) == 0
    s = (out / "manifest.js").read_text(encoding="utf-8")
    m = json.loads(s[s.index("=") + 1:].rstrip().rstrip(";"))
    assert len(m["items"]) == 1 and m["label"].startswith("HOST")
    clips = m["items"][0]["clips"]
    assert sorted(c["variant"] for c in clips) == sorted(lt.VARIANTS) and [c["letter"] for c in clips] == list("ABCDE")
    for c in clips:
        f = out / c["file"]
        assert f.exists() and not any(v in f.name for v in ("original", "3200", "1600", "processed"))
    js = (out / "test.js").read_text(encoding="utf-8") + (out / "index.html").read_text(encoding="utf-8")
    for bad in ("fetch(", "XMLHttpRequest", "WebSocket", "sendBeacon", "http://", "https://", "getUserMedia"):
        assert bad not in js, bad
    assert "connect-src 'none'" in js


def test_listening_variants_loudness_matched_and_candidate_differs():
    lt = _load_script("make_listening_test")
    from audiolab import corpus
    x = corpus.synth_speech(3, seed=4)
    v = lt.variants(x, "shout", 5, "reference")
    assert set(v["signals"]) == set(lt.VARIANTS)
    for k, y in v["signals"].items():
        z = lt.loudness_match(y)
        assert np.max(np.abs(z)) <= 0.971
    assert v["stats"]["processed_3200"]["codec_input_peak_dbfs"] < v["stats"]["3200"]["codec_input_peak_dbfs"]


# ------------------------------------------------------------------------------------------------ gallery
def test_gallery_scenarios_come_from_the_engine():
    g = _load_script("make_phase22b_gallery")
    eng = "native" if adiag.native_path() else "python"
    shots = {s["id"]: s for s in g.scenarios(eng)}
    assert len(shots) == 19
    want = {"02_monitor": ("MONITOR", "NONE"), "05_ready_3200": ("READY", "NONE"),
            "15_error_memory": ("ERROR", "NO_MEMORY"), "16_error_codec": ("ERROR", "CODEC"),
            "17_error_empty": ("ERROR", "EMPTY"), "09_ready_original": ("READY", "NONE")}
    for k, (state, err) in want.items():
        assert (shots[k]["st"]["state"], shots[k]["st"]["err"]) == (state, err), k
    assert "clipping" in shots["03_monitor_clip"]["st"]["warnings"]
    assert "silence" in shots["14_ready_silence"]["st"]["warnings"]
    # the radio's fixed-point decoders overshoot to full scale on the shouted take; the reference decoder used by the
    # Python model does not (research/audio-lab/phase22b/results/codec1600.md), so the warning is engine-specific
    assert ("output_clipping" in shots["12_playing_outclip"]["st"]["warnings"]) == (eng == "native")
    assert shots["13_levels"]["st"]["state"] == "READY"


def test_committed_gallery_is_consistent():
    d = ROOT / "docs" / "development" / "ui-previews" / "phase22b"
    meta = json.loads((d / "screens.json").read_text(encoding="utf-8"))
    html = (d / "index.html").read_text(encoding="utf-8")
    for s in meta["screens"]:
        for lang in ("en", "he"):
            assert (d / lang / f"{s['id']}.png").exists()
            assert f"{lang}/{s['id']}.png" in html
    man = json.loads((d / "audio" / "manifest.json").read_text())
    for f in man["files"]:
        assert (d / "audio" / f["file"]).exists()
    assert not re.search(r"https?://", html)

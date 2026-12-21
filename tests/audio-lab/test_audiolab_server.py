# SPDX-License-Identifier: MIT
import http.client
import json
import threading
import urllib.parse
from pathlib import Path

import numpy as np
import pytest
from conftest import make_wav

from audiolab import corpus
from audiolab.codecs import run_codec
from audiolab.server import make_server

STATIC = Path(__file__).resolve().parents[2] / "tools" / "audio-lab" / "audiolab" / "static"


@pytest.fixture
def srv(tmp_path):
    s = make_server(0, tmp_path / "results", tmp_path / "recordings")
    th = threading.Thread(target=s.serve_forever, daemon=True)
    th.start()
    yield s
    s.lab_state.close_all()
    s.shutdown()
    s.server_close()


def req(srv, method, path, body=None, headers=None, host=None):
    c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=60)
    h = dict(headers or {})
    if isinstance(body, (dict, list)):
        body = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    if host:
        h["Host"] = host
    c.request(method, path, body=body, headers=h)
    r = c.getresponse()
    data = r.read()
    hdrs = dict(r.getheaders())
    c.close()
    try:
        return r.status, json.loads(data), hdrs
    except (json.JSONDecodeError, UnicodeDecodeError):
        return r.status, data, hdrs


def test_status_and_index(srv):
    st, j, _ = req(srv, "GET", "/api/status")
    assert st == 200 and j["offline"] and j["evidence"] == "HOST" and "reference" in j["backends"]
    st, body, h = req(srv, "GET", "/")
    assert st == 200 and b"M17Link Audio Lab" in body and "default-src 'self'" in h["Content-Security-Policy"]


def test_static_assets_are_offline():
    for p in STATIC.iterdir():
        txt = p.read_text(encoding="utf-8")
        for bad in ("http://", "https://", "//cdn", "googleapis", "unpkg", "jsdelivr"):
            assert bad not in txt, f"{p.name} references an external resource ({bad})"


def test_rejects_foreign_host_and_origin(srv):
    assert req(srv, "GET", "/api/status", host="evil.example:8765")[0] == 403
    assert req(srv, "POST", "/api/source/corpus", {"id": "demo_male"}, {"Origin": "https://evil.example"})[0] == 403
    assert req(srv, "POST", "/api/source/corpus", {"id": "demo_male"}, {"Origin": "null"})[0] == 403
    assert req(srv, "POST", "/api/source/corpus", {"id": "demo_male"}, {"Origin": "http://127.0.0.1:1"})[0] == 200


def test_static_path_traversal(srv):
    assert req(srv, "GET", "/static/../server.py")[0] == 404
    assert req(srv, "GET", "/static/%2e%2e/server.py")[0] == 404


def test_full_flow_upload_analyze_audio_export(srv, tmp_path):
    x = corpus.generate("demo_male")
    name = urllib.parse.quote("הקלטה עם רווח.wav")
    st, j, _ = req(srv, "POST", "/api/source/upload", make_wav(x, rate=8000, channels=2), {"X-File-Name": name})
    assert st == 200 and j["source"]["name"] == "הקלטה עם רווח.wav" and j["source"]["channels"] == 2
    sid = j["sid"]
    st, rep, _ = req(srv, "POST", "/api/analyze", {"sid": sid, "modes": [3200, 1600], "stages": ["dc", "hpf"]})
    assert st == 200 and set(rep["tracks"]) == {"original", "processed", "c3200", "c1600"}
    assert rep["tracks"]["c3200"]["spectrogram"]["frames"] > 10
    for t in ("original", "processed", "c3200", "c1600"):
        st, wav, h = req(srv, "GET", f"/api/audio/{sid}/{t}.wav")
        assert st == 200 and wav[:4] == b"RIFF" and h["Content-Type"] == "audio/wav"
    assert req(srv, "GET", f"/api/audio/{sid}/nope.wav")[0] == 404
    st, ex, _ = req(srv, "POST", "/api/export", {"sid": sid})
    assert st == 200 and "codec2_1600.wav" in ex["files"] and "הקלטה עם רווח" in ex["path"]
    assert Path(ex["path"]).parent == tmp_path / "results"


def test_error_responses(srv):
    st, j, _ = req(srv, "POST", "/api/source/upload", b"not a wav", {"X-File-Name": "x.wav"})
    assert st == 400 and j["kind"] == "wav"
    st, j, _ = req(srv, "POST", "/api/source/upload", b"", {"X-File-Name": "x.wav"})
    assert st == 400 and "empty" in j["error"]
    st, j, _ = req(srv, "POST", "/api/source/upload", make_wav(np.zeros(0)))
    sid = j["sid"]
    st, j, _ = req(srv, "POST", "/api/analyze", {"sid": sid})
    assert st == 400 and "empty" in j["error"]
    assert req(srv, "POST", "/api/analyze", {"sid": "missing"})[0] == 404
    assert req(srv, "POST", "/api/analyze", {"sid": sid, "modes": [700]})[0] == 400
    assert req(srv, "POST", "/api/export", {"sid": sid})[0] == 400
    assert req(srv, "POST", "/api/source/corpus", {"id": "nope"})[0] == 404
    assert req(srv, "POST", "/api/analyze", b"{bad json")[0] == 400
    st, j, _ = req(srv, "POST", "/api/analyze", {"sid": sid, "backend": "warp"})
    assert st == 400


def test_codec_unavailable_is_503(srv, monkeypatch):
    from audiolab import codecs
    monkeypatch.setenv("AUDIOLAB_NATIVE", "/nonexistent")
    monkeypatch.setattr(codecs._Native, "lib", None)
    sid = req(srv, "POST", "/api/source/corpus", {"id": "short"})[1]["sid"]
    st, j, _ = req(srv, "POST", "/api/analyze", {"sid": sid, "backend": "radio-fx"})
    assert st == 503 and j["kind"] == "codec"


def test_recording_upload_requires_consent(srv, tmp_path):
    w = make_wav(corpus.generate("short"), rate=8000)
    st, j, _ = req(srv, "POST", "/api/source/recording", w)
    assert st == 403 and j["kind"] == "consent"
    st, j, _ = req(srv, "POST", "/api/source/recording", w, {"X-Consent": "yes"})
    assert st == 200 and j["saved"] is None and not (tmp_path / "recordings").exists()
    st, j, _ = req(srv, "POST", "/api/source/recording", w, {"X-Consent": "yes", "X-Save-Local": "yes"})
    assert st == 200 and Path(j["saved"]).parent == tmp_path / "recordings"


def test_recording_refusal_reaches_a_client_that_is_still_sending(srv):
    """the refusal used to leave the body unread, and closing then reset the connection (seen on Windows CI)"""
    for _ in range(5):
        st, j, _ = req(srv, "POST", "/api/source/recording", bytes(8 * 1024 * 1024))
        assert st == 403 and j["kind"] == "consent" and not srv.lab_state.sessions


def test_session_limit(srv):
    sids = [req(srv, "POST", "/api/source/corpus", {"id": "short"})[1]["sid"] for _ in range(12)]
    assert len(srv.lab_state.sessions) == 8
    assert req(srv, "POST", "/api/analyze", {"sid": sids[0]})[0] == 404


def test_open_results_refuses_other_paths(srv):
    st, j, _ = req(srv, "POST", "/api/open-results", {"path": "/etc"})
    assert st == 400
    st, j, _ = req(srv, "POST", "/api/open-results", {})
    assert st == 200       # AUDIOLAB_NO_GUI: no window is opened in tests


@pytest.mark.parametrize("mode", [3200, 1600])
def test_live_monitor_stream_matches_batch(srv, mode):
    x = (corpus.generate("demo_male")[:16000] * 32767).astype(np.int16)
    from conftest import backends_available
    backend = "radio-fx" if "radio-fx" in backends_available() else None
    st, m, _ = req(srv, "POST", "/api/monitor/open", {"mode": mode, "backend": backend})
    assert st == 200 and m["rate"] == 8000
    out = []
    for i in range(0, x.size, 1000):         # chunks that do not line up with codec frames
        st, y, h = req(srv, "POST", f"/api/monitor/{m['mid']}/chunk", x[i:i + 1000].tobytes())
        assert st == 200
        out.append(np.frombuffer(y, dtype="<i2"))
    y = np.concatenate(out)
    ref = run_codec(x.astype(np.float64) / 32768, mode, m["backend"], align=False).raw_decoded
    assert y.size == x.size // m["frame_samples"] * m["frame_samples"]
    if m["backend"] == "radio-fx":
        assert np.array_equal(y, ref[:y.size])    # streaming and offline processing give the same samples
    else:   # reference decoder noise is process-global (see test_reference_decoder_noise_is_process_global)
        e1 = np.sqrt(np.mean(y[:ref.size].astype(float).reshape(-1, 160) ** 2, axis=1))
        e2 = np.sqrt(np.mean(ref[:y.size].astype(float).reshape(-1, 160) ** 2, axis=1))
        assert np.corrcoef(e1, e2)[0, 1] > 0.98
    assert req(srv, "POST", f"/api/monitor/{m['mid']}/close", {})[1]["closed"] is True
    assert req(srv, "POST", f"/api/monitor/{m['mid']}/chunk", x[:320].tobytes())[0] == 404


def test_monitor_limits_and_cleanup(srv, monkeypatch):
    a = req(srv, "POST", "/api/monitor/open", {"mode": 3200})[1]
    req(srv, "POST", "/api/monitor/open", {"mode": 1600})
    st, j, _ = req(srv, "POST", "/api/monitor/open", {"mode": 3200})
    assert st == 400 and "Too many" in j["error"]
    assert req(srv, "POST", f"/api/monitor/{a['mid']}/chunk", b"\x00" * 3)[0] == 400
    from audiolab import server
    monkeypatch.setattr(server, "MONITOR_IDLE_S", -1)
    srv.lab_state.expire_monitors()
    assert srv.lab_state.monitors == {}

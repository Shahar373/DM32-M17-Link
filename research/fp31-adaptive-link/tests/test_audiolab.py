# SPDX-License-Identifier: MIT
"""The Audio Lab. Tests that need the real codecs build them (network on the first run) and are skipped when they cannot be built."""
import csv
import http.client
import io
import json
import random
import struct
import sys
import threading
from pathlib import Path

import numpy as np
import pytest

LAB = Path(__file__).resolve().parents[1] / "audiolab"
sys.path.insert(0, str(LAB))

from s5lab import audio, build, codecs, hebtext, home, loss, pilot, server, store  # noqa: E402


@pytest.fixture(scope="session")
def built():
    e = build.ensure()
    if e:
        pytest.skip(str(e))


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "home", lambda: tmp_path)
    return tmp_path


def tone(rate, f=440, secs=1.0):
    t = np.arange(int(rate * secs)) / rate
    return .3 * np.sin(2 * np.pi * f * t)


def riff(fmt, body, junk=b"LIST\x03\x00\x00\x00abc\x00"):
    return b"RIFF" + struct.pack("<I", 0) + b"WAVE" + junk + b"fmt " + struct.pack("<I", len(fmt)) + fmt + b"data" + struct.pack("<I", len(body)) + body


# ---------------------------------------------------------------- audio
@pytest.mark.parametrize("kind,bits", [(1, 8), (1, 16), (1, 24), (1, 32), (3, 32), (3, 64), (0xFFFE, 16)])
def test_wav_formats(kind, bits):
    x = np.repeat(tone(48000)[:, None], 2, 1)
    if kind == 3:
        b = x.astype(f"<f{bits // 8}").tobytes()
    elif bits == 8:
        b = np.round(x * 127 + 128).astype(np.uint8).tobytes()
    else:
        v = np.round(x * (2 ** (bits - 1) - 1)).astype("<i4")
        b = v.astype(f"<i{bits // 8}").tobytes() if bits != 24 else v.reshape(-1, 1).view(np.uint8)[:, :3].tobytes()
    fmt = struct.pack("<HHIIHH", kind, 2, 48000, 48000 * bits // 4, bits // 4, bits) + (struct.pack("<HHIH", 22, 16, 3, 1) + bytes(14) if kind == 0xFFFE else b"")
    y, rate = audio.read_wav(riff(fmt, b))
    assert rate == 48000 and np.abs(y - x[:, 0]).max() < .01


@pytest.mark.parametrize("bad", [b"", b"RIFFxxxxWAVE", b"ID3" + bytes(100), riff(struct.pack("<HHIIHH", 85, 1, 48000, 0, 1, 0), b"xx")])
def test_wav_refused(bad):
    with pytest.raises(ValueError):
        audio.read_wav(bad)


@pytest.mark.parametrize("rate", [16000, 22050, 44100, 48000, 11025])
def test_resample(rate):
    y = audio.to_8k(tone(rate, 1000), rate)
    assert len(y) == 8000 and np.abs(y[200:-200] - tone(8000, 1000)[200:-200]).max() < .005
    if rate > 16000:
        assert np.abs(audio.to_8k(tone(rate, 5000), rate)[200:-200]).max() < .003      # no alias


def test_level_and_split():
    p = audio.to_pcm(tone(8000, secs=2) * .01)
    assert abs(20 * np.log10(audio.active_level(p) / 32768) - audio.LEVEL_DB) < .3
    x = np.concatenate([np.concatenate([tone(8000, secs=4), np.zeros(4000)]) for _ in range(4)])
    s = audio.split(x, 8000)
    assert len(s) == 4 and all(3 <= (b - a) / 8000 <= 7.5 for a, b in s)
    assert len(audio.split(tone(8000, secs=30), 8000)) >= 4 and audio.split(x[:16000], 8000) == [(0, 16000)]


# ---------------------------------------------------------------- losses
@pytest.mark.parametrize("n", [25, 137, 250])
def test_loss_patterns(n):
    for seed in range(200):
        for r in (.05, .1, .2):
            p = loss.pattern(n, "isolated", r, seed)
            assert p.sum() == round(r * n) and not (p[1:] & p[:-1]).any()
            assert loss.pattern(n, "random", r, seed).sum() == round(r * n)
            b = loss.pattern(n, "burst", r, seed)
            assert b.sum() == 5 * max(1, round(round(r * n) / 5)) and loss.describe(b)["longest_ms"] == 200
    assert not loss.pattern(n, "none", 0, 1).any() and (loss.pattern(n, "burst", .1, 3) == loss.pattern(n, "burst", .1, 3)).all()


def test_loss_covers_the_clip():
    s = sum(loss.pattern(100, "isolated", .1, i).astype(int) for i in range(3000)) / 3000
    assert s.min() > .07 and s.max() < .14


# ---------------------------------------------------------------- Hebrew words
@pytest.mark.parametrize("ref,ans,want", [
    ("שלום", "שלום", 2), ("שָׁלוֹם", "שלום", 2), ("מים", "מימ", 2), ("צה״ל", "צהל", 2), ("ג'ירפה", "גירפה", 2), ("שלוש", "3", 2), ("7", "שבעה", 2), ("שלוש", "שלושה", 0),
    ("בית־ספר", "בית ספר", 2), ("שולחן", "שלחן", 1), ("טלפון", "תלפון", 1), ("קול", "כל", 1), ("ספר", "ספרי", 0), ("ספר", "שפר", 0), ("בד", "בת", 0), ("אור", "", 0), ("חם", "הם", 0)])
def test_hebrew_words(ref, ans, want):
    r = hebtext.score(ref, ans)
    assert (r["correct"] == r["words"]) == (want == 2) and (r["correct"] + r["review"] == r["words"]) == (want > 0)


def test_hebrew_sentence():
    r = hebtext.score("הילד הלך אל הבית הגדול", "ילד הלך הבית גדול מאוד")
    assert (r["words"], r["correct"]) == (5, 2) and [h[1] for h in r["heard"]][1] == "הלכ"
    assert hebtext.score("אחת שתיים שלוש", "שלוש שתיים אחת")["correct"] == 1 and hebtext.score("א ב", None)["correct"] == 0


# ---------------------------------------------------------------- codecs
def test_codecs_are_the_pinned_ones(built):
    s = {r["id"]: r for r in codecs.status()}
    assert all(r["verified"] for r in s.values())
    assert {k: r["state"] for k, r in s.items()} == {"imbe_4400": "radio", "codec2_3200": "radio", "codec2_1600": "radio", "mbe_2400": "host"}
    lock = (LAB.parents[2] / "firmware" / "upstream.lock").read_text()
    assert f"RF_PR_SHA={build.MANIFEST['groups']['mbe']['commit']}" in lock


@pytest.mark.parametrize("codec", codecs.CODECS)
def test_codec_output_lines_up(built, codec):
    x = store.load("b2")
    y = codecs.roundtrip(codec, x)
    assert len(y) == len(x)
    env = lambda v: np.convolve(np.abs(v.astype(float)), np.hanning(400), "same")      # noqa: E731
    a, b = env(x), env(y)
    d = max(range(-400, 401, 20), key=lambda k: np.corrcoef(a[400:-400], b[400 + k:len(b) - 400 + k])[0, 1])
    assert abs(d) <= 80 and np.corrcoef(a, b)[0, 1] > .8


@pytest.mark.parametrize("codec", codecs.CODECS)
def test_losses_reach_the_decoder(built, codec):
    x = store.load("b2")
    n = len(x) // 320
    lost = np.zeros(n, bool)
    lost[60:85] = True                              # one second
    a, b = codecs.roundtrip(codec, x), codecs.roundtrip(codec, x, lost)
    assert (a[:59 * 320 - 480] == b[:59 * 320 - 480]).all()
    assert np.abs(b[70 * 320:83 * 320].astype(int)).max() < 400 < np.abs(a[70 * 320:83 * 320].astype(int)).max()      # the codec itself goes quiet


def test_unavailable_codec_is_not_replaced(built, monkeypatch, data):
    monkeypatch.setattr(build, "library", lambda g: Path("/nonexistent") / g)
    codecs._lib.cache_clear(), codecs.fingerprint.cache_clear()
    try:
        assert {r["state"] for r in codecs.status()} == {"unavailable"} and codecs.available() == []
        with pytest.raises(ValueError):
            pilot.new(["b2"], ["imbe_4400"], ["clean"])
    finally:
        codecs._lib.cache_clear(), codecs.fingerprint.cache_clear()


# ---------------------------------------------------------------- the blind pilot
ALL = list(codecs.CODECS), list(pilot.CONDITIONS)


def test_plan_is_balanced(built, data):
    for seed in range(20):
        t, m = pilot.plan(["b2", "b3", "b4", "b5"], ALL[0], ["clean", "loss10", "burst"], 12, random.Random(seed))
        assert 10 <= m <= 15 and t[0]["practice"] and len({x["id"] for x in t}) == len(t)
        n = {}
        for x in t[1:]:
            n[x["codec"], x["condition"]] = n.get((x["codec"], x["condition"]), 0) + 1
        assert len(set(n.values())) == 1 and len(n) == 13
        for cond in ("clean", "loss10", "burst"):       # every codec on the same clips
            assert len({tuple(sorted(x["clip"] for x in t[1:] if (x["codec"], x["condition"]) == (c, cond))) for c in ALL[0]}) == 1
            assert len({x["clip"] for x in t[1:] if x["condition"] == cond and x["codec"]}) == 2          # another clip in the second round
        w = [x for x in t if x["words"]]
        assert len({x["clip"] for x in w}) == len(w) <= 2


def test_blindness_and_results(built, data):
    sid = pilot.new(["b2", "b3"], ALL[0], ["clean", "loss20"], 5, "=cmd()", "")
    d = data / "data" / "sessions" / sid
    pub = pilot.public(sid)
    seen = json.dumps(pub) + (d / "session.json").read_text() + " ".join(p.name for p in d.rglob("*")) + (d / "sealed.key").read_text()
    assert not any(w in seen for w in ("imbe", "mbe_", "codec2", "clean", "loss20", "original", "seed"))
    assert {p.stat().st_mtime for p in (d / "audio").iterdir()} == {0}
    key = pilot._key(sid)["trials"]
    size = {}
    for t in key:
        b = pilot.wav(sid, t["id"])
        assert b[36:40] == b"data" and len(b) == 44 + struct.unpack("<I", b[40:44])[0]
        size.setdefault(t["clip"], set()).add(len(b))
    assert all(len(v) == 1 for v in size.values())                  # length does not tell the codec
    for f in (lambda: pilot.rows(sid), lambda: pilot.export(sid, "csv")):
        with pytest.raises(PermissionError):
            f()
    for i, t in enumerate(key):
        pilot.answer(sid, t["id"], {"quality": None if i == 1 else 4, "intelligibility": 5, "effort": 3, "typed": t["text"] if t["words"] else None, "comment": "=1+1", "plays": 1})
    with pytest.raises(ValueError):
        pilot.answer(sid, key[0]["id"], {})
    pilot.finish(sid)
    r = pilot.rows(sid)
    assert len(r) == len(key) and r[1]["quality"] is None
    tab = pilot.table(r)
    assert sum(t["n"] for t in tab) == len(key) - 1 and sum(t["quality_n"] for t in tab) == len(key) - 2 and all(t["correct"] == t["words"] for t in tab)
    c = list(csv.DictReader(io.StringIO(pilot.export(sid, "csv").decode("utf-8-sig"))))
    assert len(c) == len(key) and c[0]["listener"] == "'=cmd()" and c[0]["comment"] == "'=1+1"
    j = json.loads(pilot.export(sid, "json"))
    assert "exploratory" in j["note"] and j["codecs"]["imbe_4400"]["commit"]


def test_levels_keep_the_damage(built, data):
    got, gains = pilot.render("b2", [("imbe_4400", "none", 0.0), ("imbe_4400", "burst", .2), ("codec2_1600", "none", 0.0), (None, "none", 0.0)], 7)
    lv = {k: audio.active_level(v[0]) for k, v in got.items()}
    ref = lv[None, "none", 0.0]
    assert all(abs(20 * np.log10(lv[c, "none", 0.0] / ref)) < .2 for c in ("imbe_4400", "codec2_1600"))
    e = [float((got["imbe_4400", *k][0].astype(float) ** 2).sum()) for k in (("none", 0.0), ("burst", .2))]
    assert e[1] < e[0] * .97 and set(gains) == {"imbe_4400", "codec2_1600"}


# ---------------------------------------------------------------- recordings and the server
def test_consent_and_storage(data):
    w = audio.wav_bytes(audio.to_pcm(tone(8000, secs=2)))
    with pytest.raises(ValueError):
        store.add(w, consent=False)
    cid, = store.add(w, "א  ב", "טקסט", consent=True, known=True)
    assert store.clips()[cid]["name"] == "א ב" and pilot.seconds(cid) > 2
    store.delete(cid)
    assert cid not in store.clips() and not list((data / "data" / "clips").iterdir())
    store.wipe()
    assert not (data / "data").exists()


def test_nothing_personal_inside_the_repository(monkeypatch):
    monkeypatch.delenv("M17LAB_HOME", raising=False)
    assert LAB.parents[2] not in [home(), *home().parents]


def test_server(data):
    srv, lab = server.serve(0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    assert srv.server_address[0] == "127.0.0.1"

    def ask(method, path, body=None, **head):
        c = http.client.HTTPConnection("127.0.0.1", port)
        c.request(method, path, body, {"X-Lab-Token": lab.token, **{k.replace("_", "-"): v for k, v in head.items()}})
        r = c.getresponse()
        return r.status, r.getheader("Content-Security-Policy"), r.read()
    try:
        s, csp, b = ask("GET", "/")
        assert s == 200 and lab.token.encode() in b and "default-src 'none'" in csp
        assert ask("GET", "/api/state", Host="evil.example")[0] == 403 and ask("GET", "/api/state", X_Lab_Token="x")[0] == 403
        for p in ("/../server.py", "/%2e%2e/server.py", "/nothing.js"):
            assert ask("GET", p)[0] == 404
        for p in ("/api/pilot/..%2f..", "/api/pilot/../x", "/api/clip/nope", "/api/clip", "/api/nope"):
            assert ask("GET", p)[0] == 404
        w = audio.wav_bytes(audio.to_pcm(tone(8000, secs=2)))
        s, _, b = ask("POST", "/api/clips?name=x", w)
        assert s == 400 and "הסכמה" in json.loads(b)["error"]
        s, _, b = ask("POST", "/api/clips?name=x&consent=1", w)
        assert s == 200 and ask("GET", "/api/clip/" + json.loads(b)["ids"][0])[2][:4] == b"RIFF"
        assert ask("POST", "/api/clips?consent=1", b"junk")[0] == 400
    finally:
        srv.shutdown()


def test_no_codec_material_or_recordings_in_the_lab_folder():
    names = [p.name for p in LAB.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    assert not [n for n in names if n.endswith((".wav", ".dll", ".so", ".dylib", ".bin", ".key"))] and [n for n in names if n.endswith((".c", ".h"))] == ["shim.c"]
    assert (LAB / "START_AUDIO_LAB.bat").read_bytes().count(b"\r\n") > 20

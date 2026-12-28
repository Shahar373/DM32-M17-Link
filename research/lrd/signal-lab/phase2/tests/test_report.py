# SPDX-License-Identifier: MIT
import http.client
import json
import re
import shutil
import subprocess
import sys
import threading
import urllib.parse
from pathlib import Path

import pytest

from lrdlab import __main__ as M, server, session as S

P2 = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def few(demo):
    return [S.analyse(demo / n) for n in ("04-carrier-short", "10-damaged")]


def test_report_is_one_file_that_calls_nobody_and_repeats(few, demo, tmp_path):
    a = S.report(few, tmp_path / "a.html").read_bytes()
    b = S.report([S.analyse(demo / n) for n in ("04-carrier-short", "10-damaged")], tmp_path / "b.html").read_bytes()
    assert a == b
    t = a.decode()
    assert not re.search(r"""(src|href)\s*=\s*["']?(https?:)?//|@import|fetch\(|XMLHttp|WebSocket|sendBeacon""", t)
    assert "default-src 'none'" in t and "SYNTHETIC" in t
    d = json.loads(re.search(r'id="data">(.*?)</script>', t, re.S)[1])
    assert set(d["names"]) == set(d["groups"][0]["judge"]) and [c["valid"] for c in d["captures"]] == [True, False]


def test_text_from_a_file_cannot_become_a_program(few, tmp_path):
    from copy import deepcopy
    r = deepcopy(few[0])
    r["meta"]["capture_id"] = r["id"] = "</script><script>alert(1)</script>"
    t = S.report([r], tmp_path / "x.html").read_text("utf-8")
    assert "<script>alert" not in t and t.count("</script>") == 2


def test_no_dbm_anywhere(few, tmp_path):
    def words(v):
        return [w for k in (v.values() if isinstance(v, dict) else v) for w in words(k)] if isinstance(v, (dict, list, tuple)) else [v] if isinstance(v, str) and len(v) < 2000 else []
    w = words(S.build(few)["captures"])
    assert len(w) > 50 and not any("dBm" in v for v in w)


def test_commands(demo, tmp_path, capsys):
    assert M.main(["check", str(demo / "04-carrier-short")]) == 0
    assert M.main(["check", str(demo / "10-damaged"), str(demo / "nowhere")]) == 1
    assert "REJECTED" in capsys.readouterr().out
    assert M.main(["analyse", str(demo / "04-carrier-short"), "-o", str(tmp_path / "r.html"), "--json", str(tmp_path / "r.json")]) == 0
    assert (tmp_path / "r.html").stat().st_size > 50_000 and json.loads((tmp_path / "r.json").read_text("utf-8"))["groups"][0]["label"] == "SYNTHETIC"
    assert M.main(["sdr", str(demo / "11-pair-sdr.wav"), "--offset", "9000"]) == 0
    assert "NOT dBm" in capsys.readouterr().out


@pytest.fixture
def lab(demo, tmp_path):
    root = tmp_path / "captures"
    for n in ("04-carrier-short", "10-damaged"):
        shutil.copytree(demo / n, root / n)
    s = server.make(root, tmp_path / "reports", 0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    port = s.server_address[1]

    def ask(method, path, body=None, **h):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
        h = {k.replace("_", "-"): v for k, v in h.items()}
        c.request(method, path, urllib.parse.urlencode(body, doseq=True) if body else None, {"Content-Type": "application/x-www-form-urlencoded", **h} if body else h)
        r = c.getresponse()
        return r.status, r.read().decode(), dict(r.getheaders())
    yield s, ask, tmp_path
    s.shutdown()
    s.server_close()


def test_server_is_for_this_computer_only(lab):
    s, ask, d = lab
    assert s.server_address[0] == "127.0.0.1"
    st, page, _ = ask("GET", "/")
    assert st == 200 and "04-carrier-short" in page and s.token in page
    assert ask("GET", "/", Host="evil.example")[0] == 403
    assert ask("GET", "/")[2]["Referrer-Policy"] == "same-origin"                    # with "no-referrer" browsers send "Origin: null" and the page could not order anything
    good = dict(token=s.token, c="04-carrier-short")
    assert ask("POST", "/analyse", good, Origin="null")[0] == 403
    assert ask("POST", "/analyse", good, Origin="http://evil.example")[0] == 403
    assert ask("POST", "/analyse", dict(good, token="x"))[0] == 403
    assert ask("POST", "/analyse", dict(good, c="../../etc"))[0] == 400
    (d / "secret.html").write_text("no")
    for p in ("/reports/../secret.html", "/reports/%2e%2e/secret.html", "/reports/..%5csecret.html", "/../secret.html", "/reports/", "/etc/passwd"):
        assert ask("GET", p)[0] == 404, p


def test_server_makes_reports_and_never_writes_over_one(lab):
    s, ask, d = lab
    for k in ("", "-2"):
        st, _, h = ask("POST", "/analyse", dict(token=s.token, c="04-carrier-short"))
        assert st == 303 and h["Location"] == f"/reports/04-carrier-short{k}.html"
    st, page, _ = ask("GET", h["Location"])
    assert st == 200 and "SYNTHETIC" in page
    assert ask("POST", "/analyse", dict(token=s.token, c="10-damaged"))[0] == 303
    assert ask("POST", "/analyse", dict(token=s.token))[0] == 400


def test_the_pages_show_the_numbers_of_the_result_files():
    r = subprocess.run([sys.executable, str(P2 / "experiments/tables.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_the_committed_example_is_synthetic_small_and_made_by_this_code():
    f = P2 / "examples/example-report-SYNTHETIC.html"
    was = f.read_bytes()
    assert len(was) < 3_000_000 and set(re.findall(rb'"label": ?"(\w+)"', was)) == {b"SYNTHETIC", b"UNKNOWN"}                      # UNKNOWN: the damaged file, whose words are not believed
    try:
        subprocess.run([sys.executable, str(P2 / "examples/make.py")], check=True, capture_output=True)
        assert f.read_bytes() == was
    finally:
        f.write_bytes(was)

# SPDX-License-Identifier: MIT
"""Phase 18B dashboard: generated from the JSON results, self-contained, offline, never shows reserved space as free."""
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools", "storage-analysis"))
import make_dashboard_18b as md  # noqa: E402


def _data(html):
    return json.loads(html.split("const D = ", 1)[1].split(";\nconst COLORS", 1)[0])


def test_dashboard_18b_generates_offline(tmp_path):
    out = tmp_path / "d.html"
    sys.argv = ["make_dashboard_18b.py", "--out", str(out)]
    assert md.main() == 0
    html = out.read_text(encoding="utf-8")
    assert html.startswith("<!DOCTYPE html>")
    assert not re.search(r'(src|href)\s*=\s*["\']?https?:', html)
    assert "fetch(" not in html and "XMLHttpRequest" not in html and "@import" not in html
    assert "עברית" in html and "No range of the data flash is documented as free" in html
    d = _data(html)
    assert "FREE" not in d["by_class"]
    assert sum(r["e"] - r["s"] for r in d["regions"]) == 16 * 1024 * 1024
    # the reserved table adds up to the CONFIRMED RESERVED class of the ownership map (8.20 MiB)
    assert sum(r["b"] for r in d["reserved"]) == d["by_class"]["CONFIRMED RESERVED"] == 8593408
    assert [s["rank"] for s in d["strategies"]] == ["1", "1", "2", "3", "4"]
    assert "NOT acceptable" in d["strategies"][3]["en"]


def test_dashboard_18b_hebrew_does_not_hide_the_page():
    # the language switch sets lang="he" on <html>; the hiding rule must only match elements inside <body>
    css = md.PAGE.split("<style>", 1)[1].split("</style>", 1)[0]
    assert "body [lang=he]{display:none}" in css
    n = css.count("[lang=he]{display:none}")
    assert n == css.count("body [lang=he]{display:none}") == 1


def test_committed_dashboard_18b_exists():
    p = os.path.join(ROOT, "docs", "phase18b", "STORAGE_DASHBOARD_18B.html")
    html = open(p, encoding="utf-8").read()
    assert html.startswith("<!DOCTYPE html>") and "make_dashboard_18b.py" in html
    d = _data(html)
    assert d["messenger"].get("pass") is True

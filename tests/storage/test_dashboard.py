# SPDX-License-Identifier: MIT
"""Phase 18A dashboard: generated from the JSON results, self-contained, offline, never shows unknown space as free."""
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools", "storage-analysis"))
import make_dashboard as md  # noqa: E402


def test_dashboard_generates_offline(tmp_path):
    out = tmp_path / "d.html"
    sys.argv = ["make_dashboard.py", "--out", str(out)]
    md.main()
    html = out.read_text(encoding="utf-8")
    assert not re.search(r'(src|href)\s*=\s*["\']?https?:', html)
    assert "fetch(" not in html and "XMLHttpRequest" not in html and "@import" not in html
    assert "עברית" in html and "No range of the data flash is documented as free" in html
    data = json.loads(html.split("const D = ", 1)[1].split(";\nconst T", 1)[0])
    assert data["by_class"].get("FREE") is None
    assert sum(r["e"] - r["s"] for r in data["regions"]) == 16 * 1024 * 1024
    assert {r["c"] for r in data["regions"]} <= {"CONFIRMED USED", "CONFIRMED RESERVED", "POTENTIALLY USED", "UNKNOWN",
                                                 "CANDIDATE FOR FUTURE REVIEW"}
    assert len(data["cap"]["plans"]) == 9


def test_committed_dashboard_is_current_shape():
    p = os.path.join(ROOT, "docs", "phase18a", "STORAGE_DASHBOARD.html")
    html = open(p, encoding="utf-8").read()
    assert html.startswith("<!DOCTYPE html>") and "make_dashboard.py" in html

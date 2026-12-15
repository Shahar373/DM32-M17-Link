# SPDX-License-Identifier: MIT
"""Phase 16.4: docs/development/PROJECT_DASHBOARD.html is generated from repository files, is current, and loads
nothing from the network. HOST only."""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
PAGE = ROOT / "docs" / "development" / "PROJECT_DASHBOARD.html"
GEN = ROOT / "tools" / "repo" / "make_project_dashboard.py"


def test_dashboard_is_current():
    r = subprocess.run([sys.executable, str(GEN), "--check"], capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stdout + r.stderr


def test_dashboard_is_offline():
    html = PAGE.read_text(encoding="utf-8")
    assert not re.search(r"""(src|href)\s*=\s*["']?(https?:)?//""", html, re.I), "a network reference in the page"
    assert "@import" not in html and "url(http" not in html and "fetch(" not in html
    assert "default-src 'none'" in html  # the CSP blocks any request the page might still try


def test_dashboard_bilingual_and_honest():
    html = PAGE.read_text(encoding="utf-8")
    assert html.count('class="en"') == html.count('class="he"') > 20
    assert "dir=" in html and "'rtl'" in html
    assert "data-theme" in html and "[data-theme=light]" in html
    assert "%" not in re.sub(r"(Flash|RAM) %|\d+\.\d\d %|width:[\d.]+%", "", re.sub(r"<style>.*?</style>", "", html, flags=re.S)), \
        "a percentage that is not a measured size ratio"
    for word in ("PAUSED", "HARDWARE_VERIFIED", "NOT_VERIFIED"):
        assert word in html

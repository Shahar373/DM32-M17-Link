# SPDX-License-Identifier: MIT
"""Phase 26A hardware validation kit (docs/phase26a/hardware_kit): the generated files are current, the form is offline
and exports the agreed JSON, and no test in the catalog asks the operator to transmit, flash or write the radio.
HOST: nothing here touches a radio. The browser round trip runs only where Playwright and Chromium are installed."""
from __future__ import annotations

import json
import pathlib
import re
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
KIT = ROOT / "docs" / "phase26a" / "hardware_kit"
sys.path.insert(0, str(ROOT / "tools" / "device-diagnostics"))
import make_kit  # noqa: E402

HEBREW = "[\u0590-\u05ff]"
FORBIDDEN = re.compile(r"\bPTT\b|key the transmitter|press (the )?transmit|flash (the |a )?(radio|firmware)|"
                       r"write (to )?the radio|program the radio|erase|codeplug write|change the frequency",
                       re.I)


@pytest.fixture(scope="module")
def cat() -> dict:
    return make_kit.load()


def test_generated_files_current():
    r = subprocess.run([sys.executable, str(ROOT / "tools/device-diagnostics/make_kit.py"), "--check"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_catalog_groups_and_languages(cat):
    assert [g["id"] for g in cat["groups"]] == list("ABCDEFGHI")
    for g in cat["groups"]:
        assert g["en"] and g["he"]
    for t in cat["tests"]:
        assert re.search(HEBREW, t["he"]["title"] + t["he"]["steps"]), t["id"]
    assert len(cat["tests"]) >= 27


def test_no_test_transmits_or_writes(cat):
    for t in cat["tests"]:
        for lang in ("en",):
            text = " ".join(t[lang].values())
            assert not FORBIDDEN.search(text), (t["id"], text)
    assert "never keys the transmitter" in " ".join(cat["equipment"]["en"])
    # the receive-only and no-transmission checks are in the plan
    ids = {t["id"] for t in cat["tests"]}
    assert {"B6", "F4", "G1"} <= ids


def test_results_template(cat):
    data = json.loads((KIT / "results_template.json").read_text(encoding="utf-8"))
    assert data["schema"] == make_kit.RESULT_SCHEMA and data["kind"] == "HARDWARE"
    assert [r["test_id"] for r in data["results"]] == [t["id"] for t in cat["tests"]]
    for r in data["results"]:
        assert tuple(r) == make_kit.FIELDS
        assert r["result"] == "NOT TESTED" and r["observed"] == "" and r["firmware_identity"] == ""
    raw = (KIT / "results_template.csv").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    header = raw.decode("utf-8-sig").splitlines()[0].split(",")
    assert header[:len(make_kit.FIELDS)] == list(make_kit.FIELDS)


def test_form_offline():
    page = (KIT / "results_form.html").read_text(encoding="utf-8")
    assert "default-src 'none'" in page
    assert not re.search(r"""(src|href)\s*=\s*["']?(https?:)?//""", page)
    for bad in ("fetch(", "XMLHttpRequest", "WebSocket", "sendBeacon", "localStorage", "sessionStorage",
                "innerHTML", "eval(", "document.cookie"):
        assert bad not in page, bad
    block = page.split("/* CATALOG:BEGIN */", 1)[1].split("/* CATALOG:END */", 1)[0]
    assert "<" not in block
    assert json.loads(block)["schema"] == "m17link.hwkit.catalog.v1"


def test_checklist_lists_every_test(cat):
    text = (KIT / "CHECKLIST.md").read_text(encoding="utf-8")
    for t in cat["tests"]:
        assert f"| {t['id']} |" in text
    assert "NOT TESTED" in text and "Kind: **HARDWARE**" in text


def _playwright() -> bool:
    if not shutil.which("node"):
        return False
    return subprocess.run(["node", "-e", "require('playwright')"], capture_output=True).returncode == 0


@pytest.mark.skipif(not _playwright(), reason="Playwright for Node is not installed")
def test_form_round_trip(tmp_path):
    script = tmp_path / "rt.js"
    out = tmp_path / "export.json"
    script.write_text(f"""
const {{ chromium }} = require('playwright');
(async () => {{
  const b = await chromium.launch(); const ctx = await b.newContext({{acceptDownloads: true}});
  const p = await ctx.newPage(); const errs = []; const reqs = [];
  p.on('pageerror', e => errs.push(e.message));
  p.on('request', r => {{ if (!/^(file|blob|data):/.test(r.url())) reqs.push(r.url()); }});
  await p.goto({json.dumps((KIT / 'results_form.html').as_uri())});
  await p.selectOption('#st-B2', 'PASS'); await p.fill('#ob-B2', 'ok'); await p.fill('#sn-B2', 'before.json');
  await p.selectOption('#st-D1', 'FAIL'); await p.fill('#no-D1', '<b>x</b>'); await p.fill('#m_fw', 'abc');
  const sum = await p.textContent('#summary');
  const [dl] = await Promise.all([p.waitForEvent('download'), p.click('#export')]);
  await dl.saveAs({json.dumps(str(out))});
  await p.click('#lang');
  const dir = await p.getAttribute('html', 'dir');
  const p2 = await ctx.newPage(); await p2.goto({json.dumps((KIT / 'results_form.html').as_uri())});
  await p2.setInputFiles('#importFile', {json.dumps(str(out))}); await p2.waitForTimeout(300);
  const back = [await p2.inputValue('#st-D1'), await p2.inputValue('#no-D1'), await p2.inputValue('#m_fw')];
  console.log(JSON.stringify({{sum, dir, back, errs, reqs, name: dl.suggestedFilename()}}));
  await b.close();
}})();
""")
    r = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=120, cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    res = json.loads(r.stdout.strip().splitlines()[-1])
    assert res["errs"] == [] and res["reqs"] == []
    assert res["sum"].startswith("PASS 1 · FAIL 1")
    assert res["dir"] == "rtl"
    assert res["back"] == ["FAIL", "<b>x</b>", "abc"]
    assert re.fullmatch(r"m17link-hwkit-results-\d{4}-\d{2}-\d{2}\.json", res["name"])
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["schema"] == make_kit.RESULT_SCHEMA
    b2 = next(x for x in data["results"] if x["test_id"] == "B2")
    assert (b2["result"], b2["observed"], b2["snapshot"], b2["firmware_identity"]) == ("PASS", "ok", "before.json", "abc")
    assert tuple(b2) == make_kit.FIELDS

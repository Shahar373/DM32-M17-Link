#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 25B offline dashboard (docs/phase25b/DASHBOARD.html) from the phase's data files.

Reads docs/phase25b/data/preview_matrix.json (BUILD), repro.json (BUILD), stress_*.json (SIMULATION) and the gallery
manifest (SIMULATION). One self-contained HTML file: no network, images referenced relative to the repository.

    python tools/phase25b/make_dashboard.py
"""
from __future__ import annotations

import html
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "phase25b"
GAL = "../development/ui-previews/phase25b"
FLASH_RESERVE, RAM_RESERVE, UI_MIN = 32768, 8192, 384


def main():
    m = json.loads((DOC / "data" / "preview_matrix.json").read_text())
    rep = json.loads((DOC / "data" / "repro.json").read_text())
    stress = {p.stem: json.loads(p.read_text()) for p in sorted((DOC / "data").glob("stress_*.json"))}
    man = json.loads((ROOT / "docs" / "development" / "ui-previews" / "phase25b" / "manifest.json").read_text())
    e = html.escape
    rows = []
    for c in m["configs"]:
        ui = c["tasks"]["ui"]["free"]
        ok = (c["stack_gate"] == "PASS" and c["flash_free"] >= FLASH_RESERVE and c["ram_free"] >= RAM_RESERVE
              and ui >= UI_MIN and not c["warnings"])
        hi = ' class="hi"' if c["name"] == "m17link-preview" else ""
        rows.append(f'<tr{hi}><td>{e(c["name"])}</td><td>{e(c["description"])}</td><td>{c["flash_used"]:,}</td>'
                    f'<td>{c["flash_pct"]}</td><td>{c["ram_used"]:,}</td><td>{c["ram_pct"]}</td><td>{ui}</td>'
                    f'<td>{c["stack_gate"]}</td><td>{len(c["warnings"])}</td>'
                    f'<td class="{"ok" if ok else "bad"}">{"PASS" if ok else "FAIL"}</td></tr>')
    srows = "".join(
        f'<tr><td>{e(k.replace("stress_", ""))}</td><td>{v["actions"]:,}</td><td>{len(v["failures"])}</td>'
        f'<td>{e(v.get("sanitizers", ""))}</td><td>{sum(int(c.get("sends") or 0) for c in v["chunks"])}</td>'
        f'<td>{"yes" if all(v["idle_frames_identical"].values()) else "NO"}</td></tr>' for k, v in stress.items())
    total = sum(v["actions"] for v in stress.values())
    fails = sum(len(v["failures"]) for v in stress.values())
    pick = ["home-normal", "home-receiving", "home-lastheard", "m17-menu", "chats", "boot-a"]
    thumbs = "".join(
        f'<figure><img src="{GAL}/native/{i}_{l}_dark.png" width="160" height="214" alt="{i}">'
        f'<figcaption>{e(i)} ({l.upper()})</figcaption></figure>' for i in pick for l in ("en", "he"))
    docs = ["EXECUTIVE_SUMMARY", "PREVIEW_PROFILE", "HOME_E3_FINAL", "MODE_SELECTION", "MENU_STRUCTURE",
            "MESSENGER_REVIEW", "HEBREW_AUDIT", "BOOT_SCREEN", "MEMORY_REPORT", "PERFORMANCE", "TEST_RESULTS",
            "KNOWN_ISSUES", "INTEGRATION_REQUESTS", "HARDWARE_VALIDATION_PLAN", "USER_GUIDE_HE", "MASTER_CHECKLIST",
            "HANDOFF", "REPORT_HE"]
    links = "".join(f'<li><a href="{d}.md">{d}</a></li>' for d in docs)
    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Phase 25B dashboard</title><style>
body{{font:14px system-ui,sans-serif;margin:20px;color:#111;background:#f6f6f6}}h1{{font-size:22px}}
table{{border-collapse:collapse;background:#fff;margin:8px 0 16px}}td,th{{border:1px solid #ccc;padding:4px 8px;
text-align:right}}td:first-child,td:nth-child(2),th{{text-align:left}}.hi{{background:#eef4ff;font-weight:600}}
.ok{{color:#1a7f37;font-weight:700}}.bad{{color:#b00020;font-weight:700}}.note{{background:#fff3cd;padding:8px;
border-radius:6px}}figure{{display:inline-block;margin:4px;text-align:center}}img{{image-rendering:pixelated;
border:1px solid #bbb}}figcaption{{font-size:11px}}.cols{{display:flex;gap:24px;flex-wrap:wrap}}</style></head><body>
<h1>M17Link Preview 1 (Phase 25B, Session 1): dashboard</h1>
<p class="note">BUILD and SIMULATION evidence only. Nothing was flashed, connected or transmitted: every hardware
result is NOT VERIFIED. Source commit {e(m["source_commit"][:7])}, RadioFoundry {e(m["radiofoundry_commit"][:8])}.</p>
<h2>Firmware matrix (BUILD)</h2><table><tr><th>Config</th><th>What</th><th>Flash B</th><th>%</th><th>RAM B</th>
<th>%</th><th>UI free</th><th>Stack gate</th><th>Warnings</th><th>Gates</th></tr>{''.join(rows)}</table>
<p>Gates: flash free ≥ {FLASH_RESERVE:,} B, RAM free ≥ {RAM_RESERVE:,} B, UI stack ≥ {UI_MIN} B, stack gate,
0 warnings. Planning targets for Preview: flash ≤ 82 %, RAM ≤ 85 %.</p>
<h2>Reproducibility (BUILD)</h2><p>{e(rep["config"])}: two clean worktrees,
<b class="{"ok" if rep["identical"] else "bad"}">{"identical" if rep["identical"] else "DIFFERENT"}</b>,
SHA-256 <code>{e(rep["runs"][0]["image_sha256"])}</code></p>
<h2>Stress campaign (SIMULATION)</h2><table><tr><th>Run</th><th>Actions</th><th>Failures</th><th>Sanitizers</th>
<th>Sends (from Send only)</th><th>Idle frames stable</th></tr>{srows}</table>
<p><b>{total:,}</b> actions, <b class="{"ok" if not fails else "bad"}">{fails} failures</b>.</p>
<div class="cols"><div><h2>Screens (SIMULATION, synthetic data)</h2>{thumbs}
<p>{len(man["shots"])} images, {len(man["failures"])} failed to draw.
<a href="{GAL}/index.html">Gallery and selector</a> · <a href="{GAL}/before_after.html">Before and after</a> ·
<a href="{GAL}/nav_map.html">Navigation map</a> · <a href="{GAL}/phase25b_gallery.pdf">PDF</a></p></div>
<div><h2>Documents</h2><ul>{links}</ul></div></div></body></html>"""
    (DOC / "DASHBOARD.html").write_text(page, encoding="utf-8")
    print("written", DOC / "DASHBOARD.html")


if __name__ == "__main__":
    main()

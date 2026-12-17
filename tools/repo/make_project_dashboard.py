#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Write docs/development/PROJECT_DASHBOARD.html: one offline page (no script, font or image from the network) with
the project's phases, feature defaults, firmware sizes and stack margins, memory budgets, integration requests,
hardware status, known issues, milestones and links, in English and Hebrew (RTL), dark and light.

Every figure comes from a file in the repository; a figure no file gives is shown as "unknown":
  docs/development/data/project_status.json   phases, defaults, measured sizes (with their commit and source)
  firmware/stack_floors.json                  stack floors the CI gate enforces
  firmware/memory/budgets.json                future feature budgets and scenarios
  docs/phase16-1/data/final_matrix.json       flash and RAM totals of the MCU
  docs/development/INTEGRATION_REQUESTS.md    the register (rows counted by status)
  docs/release/HARDWARE_VALIDATION_MATRIX.md  hardware rows counted by status
  .github/workflows/ci.yml, long.yml          CI job names
  docs/development/ui-previews/*/results.json gallery screens (how many passed their checks)

  python tools/repo/make_project_dashboard.py [--check]     --check: exit 1 if the page on disk is out of date
"""
import html
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "development" / "PROJECT_DASHBOARD.html"
UNKNOWN = {"en": "unknown", "he": "לא ידוע"}


def load(rel, default=None):
    p = ROOT / rel
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def text(rel):
    p = ROOT / rel
    return p.read_text(encoding="utf-8") if p.exists() else ""


def e(s):
    return html.escape(str(s), quote=True)


def bi(d):
    """A bilingual text: both spans are written, CSS shows the one of the page's language."""
    if d is None:
        d = UNKNOWN
    if isinstance(d, str):
        return f"<bdi>{e(d)}</bdi>"
    return f'<span class="en">{e(d.get("en", ""))}</span><span class="he">{e(d.get("he", d.get("en", "")))}</span>'


def num(v):
    return bi(UNKNOWN) if v is None else f"<bdi>{v:,}</bdi>"


def chip(s):
    cls = {"HARDWARE_VERIFIED": "ok", "PASS": "ok", "RESOLVED": "ok", "BUILD_VERIFIED": "info", "HOST_VERIFIED": "info",
           "SIMULATION_VERIFIED": "info", "IMPLEMENTED": "info", "DESIGN_ONLY": "muted", "PAUSED": "paused",
           "SUPERSEDED": "muted", "NOT_VERIFIED": "warn", "NOT VERIFIED": "warn", "OPEN": "warn",
           "IN_PROGRESS": "info", "BLOCKED": "bad", "BLOCKED_BY_HARDWARE": "bad", "FAIL": "bad", "PARTIAL": "warn",
           "PENDING": "warn", "BUG": "bad", "HARDWARE": "ok", "HOST": "info"}.get(s, "muted")
    return f'<span class="chip {cls}"><bdi>{e(s)}</bdi></span>'


def md_tables(md):
    """Every markdown table: (header cells, rows of cells)."""
    out, cur = [], None
    for line in md.splitlines():
        s = line.strip()
        if s.startswith("|") and s.endswith("|"):
            cells = [c.strip() for c in s.strip("|").split("|")]
            if cur is None:
                cur = [cells, []]
            elif not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                cur[1].append(cells)
        elif cur is not None:
            out.append(tuple(cur))
            cur = None
    if cur is not None:
        out.append(tuple(cur))
    return out


STATUS_WORDS = ("BLOCKED_BY_HARDWARE", "RESOLVED", "IN_PROGRESS", "OPEN", "PAUSED", "SUPERSEDED", "BLOCKED")


def register():
    md = text("docs/development/INTEGRATION_REQUESTS.md")
    if not md:
        return None
    rows, counts = [], {}
    for head, body in md_tables(md):
        low = [h.lower() for h in head]
        if not any("original id" in h for h in low) or "status" not in low:
            continue
        si, ii = low.index("status"), next(i for i, h in enumerate(low) if "original id" in h)
        di = next((i for i, h in enumerate(low) if h.startswith("description")), None)
        for r in body:
            if len(r) <= si:
                continue
            # the status is the cell's first word; the rest of the cell is evidence and may name other states
            lead = re.sub(r"[*`]", "", r[si]).strip().upper().replace(" ", "_")
            st = next((w for w in STATUS_WORDS if lead.startswith(w)), "OTHER")
            counts[st] = counts.get(st, 0) + 1
            rows.append({"id": re.sub(r"[`*]", "", r[ii]), "status": st,
                         "desc": re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", re.sub(r"[`*]", "", r[di])) if di is not None else ""})
    return {"rows": rows, "counts": counts}


def hardware():
    md = text("docs/release/HARDWARE_VALIDATION_MATRIX.md")
    counts, total = {}, 0
    for head, body in md_tables(md):
        low = [h.lower() for h in head]
        if "hardware status" not in low:
            continue
        hi = low.index("hardware status")
        for r in body:
            if len(r) <= hi:
                continue
            c = r[hi].upper()
            st = next((w for w in ("PAUSED", "BLOCKED", "PARTIAL", "FAIL", "BUG", "PENDING", "NOT VERIFIED", "PASS") if w in c), "OTHER")
            counts[st] = counts.get(st, 0) + 1
            total += 1
    return {"counts": counts, "total": total}


def ci_jobs(rel):
    jobs, in_jobs = [], False
    for line in text(rel).splitlines():
        if line.startswith("jobs:"):
            in_jobs = True
        elif in_jobs and re.match(r"^\S", line):
            in_jobs = False
        elif in_jobs:
            m = re.match(r"^  ([A-Za-z0-9_-]+):\s*$", line)
            if m:
                jobs.append(m.group(1))
    return jobs


def galleries():
    out = []
    for p in sorted((ROOT / "docs/development/ui-previews").glob("*/results.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            continue
        shots = d.get("screens") if isinstance(d, dict) else d
        if not isinstance(shots, list):
            continue
        ok = sum(1 for s in shots if isinstance(s, dict) and s.get("ok") is True)
        out.append({"name": p.parent.name, "screens": len(shots), "ok": ok,
                    "label": d.get("label") if isinstance(d, dict) else None,
                    "href": f"ui-previews/{p.parent.name}/index.html"})
    return out


def build():
    st = load("docs/development/data/project_status.json", {})
    floors = load("firmware/stack_floors.json", {})
    bud = load("firmware/memory/budgets.json", {})
    fm = load("docs/phase16-1/data/final_matrix.json", {})
    reg = register()
    hw = hardware()
    jobs = ci_jobs(".github/workflows/ci.yml")
    long_jobs = ci_jobs(".github/workflows/long.yml")
    gal = galleries()
    ftot, rtot = fm.get("flash_total"), fm.get("ram_total")
    sizes = st.get("firmware_sizes", {})

    S = []  # sections
    # phases
    rows = "".join(
        f'<tr><td><bdi>{e(p["id"])}</bdi></td><td>{bi(p["name"])}</td><td>{" ".join(chip(s) for s in p["status"])}</td>'
        f'<td><a href="{e(p["link"])}">{bi({"en": "report", "he": "דוח"})}</a></td></tr>' for p in st.get("phases", []))
    S.append(("phases", {"en": "Phases", "he": "שלבים"},
              f'<p class="note">{bi({"en": "Completion is given as evidence levels, not percentages.", "he": "ההתקדמות מוצגת כרמות ראיה, לא כאחוזים."})}</p>'
              f'<table><thead><tr><th>{bi({"en": "Phase", "he": "שלב"})}</th><th>{bi({"en": "Scope", "he": "תחום"})}</th>'
              f'<th>{bi({"en": "Status", "he": "מצב"})}</th><th></th></tr></thead><tbody>{rows}</tbody></table>'))
    # features
    rows = "".join(f'<tr><td>{bi(f["name"])}</td><td>{bi(f["default"])}</td><td>{" ".join(chip(s) for s in f["status"])}</td>'
                   f'<td>{chip(f["hardware"])}</td></tr>' for f in st.get("features", []))
    S.append(("features", {"en": "Feature availability (defaults)", "he": "זמינות תכונות (ברירות מחדל)"},
              f'<table><thead><tr><th>{bi({"en": "Feature", "he": "תכונה"})}</th><th>{bi({"en": "Default", "he": "ברירת מחדל"})}</th>'
              f'<th>{bi({"en": "Software", "he": "תוכנה"})}</th><th>{bi({"en": "Hardware", "he": "חומרה"})}</th></tr></thead><tbody>{rows}</tbody></table>'))
    # firmware
    rows = ""
    for name, p in sizes.get("profiles", {}).items():
        fl, ra, ui = p.get("flash"), p.get("ram"), p.get("ui_free")
        floor = floors.get("floors", {}).get(name, {}).get("ui")
        pf = f"{100 * fl / ftot:.2f} %" if fl and ftot else None
        pr = f"{100 * ra / rtot:.2f} %" if ra and rtot else None
        margin = ui - floor if ui is not None and floor is not None else None
        bar = f'<div class="bar"><i style="width:{100 * fl / ftot:.1f}%"></i></div>' if fl and ftot else ""
        rows += (f'<tr><td><bdi>{e(name)}</bdi><div class="sub">{bi(p.get("role"))}</div></td><td class="n">{num(fl)}{bar}</td>'
                 f'<td class="n">{bi(pf) if pf else bi(UNKNOWN)}</td><td class="n">{num(ra)}</td><td class="n">{bi(pr) if pr else bi(UNKNOWN)}</td>'
                 f'<td class="n">{num(ui)}</td><td class="n">{num(floor)}</td><td class="n">{num(margin)}</td></tr>')
    S.append(("firmware", {"en": "Firmware profiles: flash, RAM, stack", "he": "פרופילי קושחה: פלאש, RAM, מחסנית"},
              f'<p class="note">{chip(sizes.get("label", "unknown"))} <bdi>{e(sizes.get("commit", ""))}</bdi> · <bdi>{e(sizes.get("source", ""))}</bdi>. '
              f'{bi({"en": "Totals", "he": "סך הכול"})}: flash {num(ftot)} B, RAM {num(rtot)} B (<bdi>docs/phase16-1/data/final_matrix.json</bdi>). '
              f'{bi({"en": "UI floor: the CI stack gate (firmware/stack_floors.json); margin = free minus floor.", "he": "רצפת UI: שער המחסנית ב-CI (firmware/stack_floors.json); מרווח = פנוי פחות רצפה."})}</p>'
              f'<table><thead><tr><th>{bi({"en": "Profile", "he": "פרופיל"})}</th><th>Flash (B)</th><th>Flash %</th><th>RAM (B)</th><th>RAM %</th>'
              f'<th>{bi({"en": "UI stack free (B)", "he": "מחסנית UI פנויה (B)"})}</th><th>{bi({"en": "UI floor (B)", "he": "רצפת UI (B)"})}</th>'
              f'<th>{bi({"en": "Margin (B)", "he": "מרווח (B)"})}</th></tr></thead><tbody>{rows}</tbody></table>'))
    # budgets
    items = {i["id"]: i for i in bud.get("items", [])}
    rows = "".join(f'<tr><td><bdi>{e(i["id"])}</bdi></td><td><bdi>{e(i["name"])}</bdi></td><td class="n">{num(i.get("flash"))}</td>'
                   f'<td class="n">{num(i.get("ram"))}</td><td>{chip(i.get("label", ""))}</td></tr>' for i in items.values())
    sc = ""
    for name, ids in bud.get("scenarios", {}).items():
        fl = sum(items[i].get("flash") or 0 for i in ids if i in items)
        ra = sum(items[i].get("ram") or 0 for i in ids if i in items)
        sc += f'<tr><td><bdi>{e(name)}</bdi></td><td><bdi>{e(", ".join(ids))}</bdi></td><td class="n">{num(fl)}</td><td class="n">{num(ra)}</td></tr>'
    S.append(("budgets", {"en": "Memory budgets (firmware/memory/budgets.json)", "he": "תקציבי זיכרון: firmware/memory/budgets.json"},
              f'<table><thead><tr><th>ID</th><th>{bi({"en": "Item", "he": "פריט"})}</th><th>Flash (B)</th><th>RAM (B)</th><th>{bi({"en": "Label", "he": "תווית"})}</th></tr></thead><tbody>{rows}</tbody></table>'
              f'<h3>{bi({"en": "Scenarios (sum of items; L is the reserved margin)", "he": "תרחישים (סכום הפריטים; L הוא מרווח שמור)"})}</h3>'
              f'<table><thead><tr><th>{bi({"en": "Scenario", "he": "תרחיש"})}</th><th>{bi({"en": "Items", "he": "פריטים"})}</th><th>Flash (B)</th><th>RAM (B)</th></tr></thead><tbody>{sc}</tbody></table>'))
    # IRs
    if reg:
        cnt = " ".join(f'{chip(k)} <bdi>{v}</bdi>' for k, v in sorted(reg["counts"].items()))
        open_rows = "".join(f'<tr><td><bdi>{e(r["id"])}</bdi></td><td>{chip(r["status"])}</td><td><bdi>{e(r["desc"][:220])}</bdi></td></tr>'
                            for r in reg["rows"] if r["status"] not in ("RESOLVED", "SUPERSEDED"))
        body = (f'<p>{bi({"en": "Rows by status", "he": "שורות לפי מצב"})}: {cnt} · <a href="INTEGRATION_REQUESTS.md">INTEGRATION_REQUESTS.md</a></p>'
                f'<details><summary>{bi({"en": "Rows not resolved", "he": "שורות שלא נפתרו"})}</summary><table><thead><tr><th>ID</th>'
                f'<th>{bi({"en": "Status", "he": "מצב"})}</th><th>{bi({"en": "Description (English)", "he": "תיאור (באנגלית)"})}</th></tr></thead><tbody>{open_rows}</tbody></table></details>')
    else:
        body = f'<p>{bi(UNKNOWN)}</p>'
    S.append(("irs", {"en": "Integration requests", "he": "בקשות אינטגרציה"}, body))
    # hardware
    cnt = " ".join(f'{chip(k)} <bdi>{v}</bdi>' for k, v in sorted(hw["counts"].items())) or bi(UNKNOWN)
    S.append(("hardware", {"en": "Hardware status", "he": "מצב חומרה"},
              f'<p>{bi({"en": "Rows of the hardware validation matrix", "he": "שורות מטריצת אימות החומרה"})} (<bdi>{hw["total"]}</bdi>): {cnt} · '
              f'<a href="../release/HARDWARE_VALIDATION_MATRIX.md">HARDWARE_VALIDATION_MATRIX.md</a></p>'))
    # known issues
    rows = "".join(f'<li><bdi>{e(k["id"])}</bdi>: {bi(k["text"])} <a href="{e(k["link"])}">↗</a></li>' for k in st.get("known_issues", []))
    S.append(("issues", {"en": "Known issues", "he": "בעיות ידועות"}, f"<ul>{rows}</ul>"))
    # CI and galleries
    g = "".join(f'<li><a href="{e(x["href"])}"><bdi>{e(x["name"])}</bdi></a>: <bdi>{x["ok"]}/{x["screens"]}</bdi> '
                f'{bi({"en": "screens passed their checks", "he": "מסכים עברו את הבדיקות"})} {chip(x["label"]) if x["label"] else ""}</li>' for x in gal)
    S.append(("ci", {"en": "CI jobs and screenshot galleries", "he": "משימות CI וגלריות צילומי מסך"},
              f'<p>ci.yml (<bdi>{len(jobs)}</bdi>): <bdi>{e(", ".join(jobs))}</bdi></p><p>long.yml (<bdi>{len(long_jobs)}</bdi>): <bdi>{e(", ".join(long_jobs))}</bdi></p><ul>{g}</ul>'))
    # milestones
    rows = "".join(f'<li><bdi>{e(m["date"] or "")}</bdi>{"" if m["date"] else bi({"en": "(no date)", "he": "(ללא תאריך)"})} {chip(m["label"])} {bi(m["text"])}</li>'
                   for m in st.get("milestones", []))
    S.append(("milestones", {"en": "Milestones", "he": "אבני דרך"}, f"<ul>{rows}</ul>"))
    rows = "".join(f'<li><a href="{e(l["href"])}">{bi(l["text"])}</a></li>' for l in st.get("links", []))
    S.append(("links", {"en": "Reports and dashboards", "he": "דוחות ולוחות"}, f'<ul class="links">{rows}</ul>'))

    nav = "".join(f'<a href="#{k}">{bi(t)}</a>' for k, t, _ in S)
    secs = "".join(f'<section id="{k}"><h2>{bi(t)}</h2>{b}</section>' for k, t, b in S)
    return PAGE.replace("@@UPDATED@@", e(st.get("updated", "unknown"))).replace("@@NAV@@", nav).replace("@@BODY@@", secs)


PAGE = """<!DOCTYPE html>
<!-- SPDX-License-Identifier: MIT -->
<!-- Generated by tools/repo/make_project_dashboard.py; do not edit by hand. -->
<html lang="en" dir="ltr" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src 'self' data:">
<title>DM32-M17-Link project dashboard</title>
<style>
:root{--bg:#121212;--s1:#1b1b1b;--s2:#252525;--line:#363636;--t1:#ececec;--t2:#a3a3a3;--link:#6fb3ff;
--ok:#1f8f3a;--info:#2a64b8;--warn:#9a6a00;--bad:#b3322f;--muted:#555;--paused:#6b4fa3}
[data-theme=light]{--bg:#f7f7f5;--s1:#fff;--s2:#efefec;--line:#d6d6d2;--t1:#1c1c1c;--t2:#5c5c5c;--link:#0b5cad;
--ok:#1d7a33;--info:#245ca8;--warn:#8a5c00;--bad:#a52a26;--muted:#777;--paused:#5d4691}
*{box-sizing:border-box}html{background:var(--bg);color:var(--t1)}
body{margin:0;font:14px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,"Noto Sans Hebrew",Arial,sans-serif}
header{position:sticky;top:0;z-index:2;background:var(--s1);border-bottom:1px solid var(--line);padding:12px 20px;
display:flex;flex-wrap:wrap;gap:10px;align-items:center}
header h1{font-size:18px;margin:0;margin-inline-end:auto}
header button{background:var(--s2);color:var(--t1);border:1px solid var(--line);border-radius:6px;padding:5px 10px;cursor:pointer;font:inherit}
nav{display:flex;flex-wrap:wrap;gap:6px 14px;padding:8px 20px;border-bottom:1px solid var(--line);background:var(--s1)}
main{max-width:1200px;margin:0 auto;padding:10px 20px 40px}
section{background:var(--s1);border:1px solid var(--line);border-radius:8px;padding:12px 16px;margin:16px 0}
h2{font-size:16px;margin:4px 0 10px}h3{font-size:14px;margin:14px 0 6px}
a{color:var(--link)}table{width:100%;border-collapse:collapse}
th,td{border-bottom:1px solid var(--line);padding:6px 8px;text-align:start;vertical-align:top}
th{color:var(--t2);font-weight:600}td.n{text-align:end;font-variant-numeric:tabular-nums;white-space:nowrap}
.sub,.note{color:var(--t2);font-size:12px}
.chip{display:inline-block;border-radius:10px;padding:0 8px;font-size:11px;color:#fff;background:var(--muted);margin:1px 2px}
.chip.ok{background:var(--ok)}.chip.info{background:var(--info)}.chip.warn{background:var(--warn)}
.chip.bad{background:var(--bad)}.chip.paused{background:var(--paused)}
.bar{height:4px;background:var(--s2);border-radius:2px;margin-top:3px}.bar i{display:block;height:4px;background:var(--info);border-radius:2px}
html[lang=en] .he{display:none}html[lang=he] .en{display:none}
ul.links{columns:2}@media(max-width:700px){ul.links{columns:1}td,th{padding:4px}}
</style>
</head>
<body>
<header><h1><span class="en">DM32-M17-Link project dashboard</span><span class="he">לוח הפרויקט DM32-M17-Link</span></h1>
<span class="note"><span class="en">Data as of</span><span class="he">נתונים נכון ל-</span> <bdi>@@UPDATED@@</bdi> ·
<span class="en">offline page, no network</span><span class="he">דף לא מקוון, ללא רשת</span></span>
<button id="lang" type="button">עברית</button><button id="theme" type="button"><span class="en">Light</span><span class="he">בהיר</span></button></header>
<nav>@@NAV@@</nav>
<main>@@BODY@@
<p class="note"><span class="en">Labels: HARDWARE_VERIFIED only when the operator ran it on real equipment. Everything else is host, simulation, build or synthetic evidence. "unknown" marks a figure no repository file gives.</span><span class="he">HARDWARE_VERIFIED רק כשהמפעיל הריץ על ציוד אמיתי. כל השאר הוא ראיה ממחשב, סימולציה, בנייה או נתונים סינתטיים. "לא ידוע" מסמן נתון שאין לו מקור בקבצי המאגר.</span></p>
</main>
<script>
(function(){
  var h=document.documentElement;
  function get(k){try{return localStorage.getItem(k)}catch(e){return null}}
  function put(k,v){try{localStorage.setItem(k,v)}catch(e){}}
  function lang(l){h.lang=l;h.dir=l==='he'?'rtl':'ltr';document.getElementById('lang').textContent=l==='he'?'English':'עברית';put('m17pd-lang',l)}
  function theme(t){h.setAttribute('data-theme',t);put('m17pd-theme',t);
    document.getElementById('theme').innerHTML=t==='dark'?'<span class="en">Light</span><span class="he">בהיר</span>':'<span class="en">Dark</span><span class="he">כהה</span>'}
  lang(get('m17pd-lang')||'en');theme(get('m17pd-theme')||'dark');
  document.getElementById('lang').onclick=function(){lang(h.lang==='he'?'en':'he')};
  document.getElementById('theme').onclick=function(){theme(h.getAttribute('data-theme')==='dark'?'light':'dark')};
})();
</script>
</body>
</html>
"""


def main():
    page = build()
    if "--check" in sys.argv[1:]:
        cur = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
        if cur != page:
            print(f"{OUT.relative_to(ROOT)} is out of date: run python tools/repo/make_project_dashboard.py")
            return 1
        print("dashboard up to date")
        return 0
    OUT.write_text(page, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} ({len(page):,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

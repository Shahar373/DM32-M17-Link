#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Builds docs/phase18a/STORAGE_DASHBOARD.html from the Phase 18A JSON results. Self-contained and offline: no
external scripts, fonts or requests. English and Hebrew labels. Unknown space is never shown as free.

    make_dashboard.py [--out docs/phase18a/STORAGE_DASHBOARD.html]
"""
import argparse
import datetime
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
RES = os.path.join(ROOT, "research", "storage", "results")
sys.path.insert(0, HERE)
import capacity_model  # noqa: E402
import ownership  # noqa: E402


def jl(name):
    p = os.path.join(RES, name)
    if not os.path.exists(p) or not os.path.getsize(p):
        return []
    with open(p, encoding="utf-8") as fh:
        return [json.loads(x) for x in fh if x.strip()]


def jf(name):
    p = os.path.join(RES, name)
    if not os.path.exists(p) or not os.path.getsize(p):
        return None
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def commit():
    try:
        return subprocess.run(["git", "-C", ROOT, "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


OPEN_QUESTIONS = [
    ("Which physical range may M17Link use? None is free today; every candidate needs RadioFoundry and owner "
     "approval.", "באיזה טווח פיזי מותר ל-M17Link להשתמש? אף טווח אינו פנוי היום; כל מועמד דורש אישור של RadioFoundry "
     "ושל הבעלים."),
    ("Does the stock firmware write anywhere in 0x6DC000-0xFFFFFF after a return to stock?",
     "האם הקושחה המקורית כותבת בטווח 0x6DC000-0xFFFFFF אחרי חזרה אליה?"),
    ("What is the flash chip's partial-program limit (NOP) per 256-byte page? The simulator saw up to 29 programs of "
     "one page.", "מהי מגבלת התכנות החלקי (NOP) של שבב הפלאש לדף של 256 בתים? הסימולטור ראה עד 29 תכנותים לדף."),
    ("Real erase and program times of the four JEDEC parts (C84018, 852018, EF4018, 684018).",
     "זמני מחיקה ותכנות אמיתיים של ארבעת השבבים."),
    ("How large are real owners' DMR ID databases (offline backup statistics only)?",
     "מה גודל מסדי נתוני ה-ID של משתמשים אמיתיים (סטטיסטיקה מגיבוי בלבד)?"),
    ("Which task runs storage work, and with how much stack (worst path about 1.7 KB plus the driver)?",
     "איזו משימה תריץ את האחסון, ועם כמה מחסנית (המסלול הגרוע כ-1.7KB ועוד הדרייבר)?"),
    ("How is storage time-shared with audio (Session 3) so a 45 ms erase never stalls a voice frame?",
     "איך מתחלק הזמן בין אחסון לאודיו (סשן 3) כך שמחיקה של 45ms לא תעכב פריים קול?"),
]


def build():
    own = ownership.as_json()
    cap = capacity_model.build(os.path.join(RES, "capacity_measured.json"))
    ops = {r["kib"]: r for r in jl("ops_64k.jsonl") + jl("ops_128k.jsonl") + jl("ops_256k.jsonl")}
    pc = (jl("powercut.jsonl") or [{}])[0]
    rs = (jl("restarts.jsonl") or [{}])[0]
    co = (jl("corrupt.jsonl") or [{}])[0]
    sc = jl("scenarios.jsonl")
    emb = jf("embedded_size.json") or {}
    data = {
        "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "commit": commit(),
        "regions": [{"s": r["start"], "e": r["end"], "n": r["name"], "c": r["class"], "f": r["confidence"],
                     "o": r.get("owner", "")} for r in own["regions"]],
        "by_class": own["bytes_by_class"], "candidates": own["candidates"],
        "cap": {"plans": cap["plans"], "records": cap["records"], "assumptions": cap["assumptions"],
                "cross": cap.get("cross_check")},
        "ops": [{"kib": k, "ops": v["ops"], "wa": v["write_amplification"], "emin": v["erase_min"],
                 "emax": v["erase_max"], "erases": v["erase_counts"], "maxpp": v["max_page_programs"],
                 "errors": v["errors"], "lat": v["latency"], "ret": v["retention_deleted"]}
                for k, v in sorted(ops.items())],
        "powercut": pc, "restarts": rs, "corrupt": co,
        "scenarios": [{"n": s["name"], "p": s["pass"], "d": s.get("detail", "")} for s in sc],
        "embedded": {"objects": emb.get("objects"), "linked": emb.get("linked_app", {}).get("delta"),
                     "stack": {k: v["bytes"] for k, v in emb.get("stack", {}).items()},
                     "state": emb.get("state_bytes"), "compiler": emb.get("compiler")},
        "budget": {"flash_free": 901120 - 643304, "ram_free": 211456 - 164584, "flash_reserve": 32768,
                   "ram_reserve": 8192},
        "questions": OPEN_QUESTIONS,
    }
    return data


PAGE = r"""<!DOCTYPE html>
<html lang="en" dir="ltr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>M17Link Phase 18A storage dashboard</title>
<style>
.viz-root{color-scheme:light;--surface-0:#f6f7f9;--surface-1:#ffffff;--text-primary:#191919;--text-secondary:#666666;
 --grid:#e4e6ea;--border:#dfe2e7;--series-1:#257de0;--series-2:#f47230;--series-3:#00b894;--series-7:#6a4ce2;
 --neutral:#8d8d8d;--good:#0aac23;--critical:#dc3c3d;--warning:#fbb315}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;--surface-0:#111;
 --surface-1:#191919;--text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#2c2c2c;--border:#333;--series-1:#338ced;
 --series-2:#e76624;--series-3:#00a888;--series-7:#9887ef;--neutral:#7a7a7a}}
:root[data-theme="dark"] .viz-root{color-scheme:dark;--surface-0:#111;--surface-1:#191919;--text-primary:#efefef;
 --text-secondary:#9c9c9c;--grid:#2c2c2c;--border:#333;--series-1:#338ced;--series-2:#e76624;--series-3:#00a888;
 --series-7:#9887ef;--neutral:#7a7a7a}
body{margin:0}
.viz-root{font-family:system-ui,-apple-system,"Segoe UI",Arial,sans-serif;background:var(--surface-0);color:var(--text-primary);
 min-height:100vh;padding:20px 24px 60px;box-sizing:border-box}
.wrap{max-width:1180px;margin:0 auto}
header{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap}
h1{font-size:22px;margin:0} h2{font-size:17px;margin:0 0 10px} .sub{color:var(--text-secondary);font-size:13px;margin-top:4px}
.card{background:var(--surface-1);border:1px solid var(--border);border-radius:10px;padding:16px 18px;margin-top:16px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}
.tile{background:var(--surface-1);border:1px solid var(--border);border-radius:10px;padding:12px 14px}
.tile .v{font-size:26px;font-weight:600;font-variant-numeric:tabular-nums} .tile .l{font-size:12px;color:var(--text-secondary);margin-top:2px}
.badge{display:inline-block;font-size:11px;font-weight:600;letter-spacing:.04em;padding:2px 7px;border-radius:4px;border:1px solid var(--border);color:var(--text-secondary)}
button,select,input{font:inherit;color:inherit}
button{background:var(--surface-1);border:1px solid var(--border);border-radius:6px;padding:5px 10px;cursor:pointer}
table{border-collapse:collapse;width:100%;font-size:13px} th,td{padding:5px 8px;border-bottom:1px solid var(--grid);text-align:start;vertical-align:top}
th{color:var(--text-secondary);font-weight:600} td.n,th.n{text-align:end;font-variant-numeric:tabular-nums}
.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin-inline-end:6px;vertical-align:middle}
.legend{display:flex;flex-wrap:wrap;gap:14px;font-size:12px;color:var(--text-secondary);margin:8px 0}
.mapbar{display:flex;height:44px;border-radius:6px;overflow:hidden;gap:2px;background:var(--surface-1)}
.mapbar div{height:100%;min-width:2px;cursor:default}
.mapbar div:first-child{border-radius:4px 0 0 4px}.mapbar div:last-child{border-radius:0 4px 4px 0}
.axis{display:flex;justify-content:space-between;font-size:11px;color:var(--text-secondary);margin-top:4px;font-variant-numeric:tabular-nums}
#tip{position:fixed;pointer-events:none;background:var(--surface-1);color:var(--text-primary);border:1px solid var(--border);
 border-radius:6px;padding:7px 9px;font-size:12px;box-shadow:0 4px 14px rgba(0,0,0,.14);max-width:340px;display:none;z-index:9}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px} @media (max-width:860px){.grid2{grid-template-columns:1fr}}
.calc{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;align-items:end}
.calc label{font-size:12px;color:var(--text-secondary);display:block;margin-bottom:3px}
.warn{border-inline-start:4px solid var(--warning);padding:8px 12px;background:var(--surface-1);font-size:13px;margin-top:10px}
.mapbar,.axis,svg{direction:ltr} code{unicode-bidi:isolate;direction:ltr}
.small{font-size:12px;color:var(--text-secondary)} svg text{fill:var(--text-secondary);font-size:11px}
.he-only{display:none} [dir=rtl] .he-only{display:inline} [dir=rtl] .en-only{display:none}
.pass{color:var(--good);font-weight:600} .fail{color:var(--critical);font-weight:600}
details summary{cursor:pointer;color:var(--text-secondary);font-size:13px;margin-top:8px}
</style></head><body><div class="viz-root"><div class="wrap">
<header><div><h1 data-t="title"></h1><div class="sub" data-t="subtitle"></div><div class="sub" id="meta"></div></div>
<div><button id="lang">עברית</button> <button id="theme" data-t="theme"></button></div></header>

<div class="warn" data-t="nofree"></div>

<section class="tiles" style="margin-top:16px" id="tiles"></section>

<section class="card"><h2 data-t="own_h"></h2><div class="small" data-t="own_sub"></div>
<div class="legend" id="ownlegend"></div><div class="mapbar" id="map" role="img"></div>
<div class="axis"><span>0x000000</span><span>4 MiB</span><span>8 MiB</span><span>12 MiB</span><span>0xFFFFFF</span></div>
<div class="small" style="margin-top:10px" data-t="zoom"></div><div class="mapbar" id="zmap" role="img" style="margin-top:6px"></div>
<div class="axis"><span>0x700000</span><span>0x740000</span><span>0x780000</span><span>0x7C0000</span><span>0x7FFFFF</span></div>
<details><summary data-t="table"></summary><table id="owntable"></table></details>
<h2 style="margin-top:18px" data-t="cand_h"></h2><table id="cand"></table></section>

<section class="card"><h2 data-t="calc_h"></h2><div class="small" data-t="calc_sub"></div>
<div class="calc" style="margin-top:10px">
<div><label data-t="c_size"></label><select id="c_size"></select></div>
<div><label><span data-t="c_len"></span> <b id="c_len_v"></b></label><input type="range" id="c_len" min="1" max="255" value="48" style="width:100%"></div>
<div><label><input type="checkbox" id="c_he"> <span data-t="c_he"></span></label></div>
<div><label><span data-t="c_voice"></span> <b id="c_voice_v"></b></label><input type="range" id="c_voice" min="0" max="80" step="5" value="25" style="width:100%"></div>
</div><section class="tiles" style="margin-top:12px" id="calcout"></section>
<div class="small" style="margin-top:8px" id="calcnote"></div>
<h2 style="margin-top:18px" data-t="cap_h"></h2><div id="capchart"></div>
<details><summary data-t="table"></summary><table id="captable"></table></details>
<div class="small" id="crosscheck" style="margin-top:8px"></div></section>

<section class="card"><h2 data-t="rec_h"></h2><div class="small" data-t="sim_label"></div>
<section class="tiles" style="margin-top:10px" id="rectiles"></section>
<details><summary data-t="scen"></summary><table id="scen"></table></details></section>

<section class="card"><h2 data-t="wear_h"></h2><div class="small" data-t="wear_sub"></div><div class="grid2" id="wear"></div>
<table id="opstable" style="margin-top:12px"></table></section>

<section class="card"><h2 data-t="mem_h"></h2><div class="small" data-t="mem_sub"></div><div id="mem"></div>
<details><summary data-t="stack"></summary><table id="stacktable"></table></details></section>

<section class="card"><h2 data-t="q_h"></h2><ol id="questions"></ol></section>
<div class="small" style="margin-top:16px" data-t="footer"></div>
</div><div id="tip"></div></div>
<script>
const D = __DATA__;
const T = {
 title:["M17Link persistent storage, Phase 18A","אחסון קבוע ב-M17Link, שלב 18A"],
 subtitle:["DM-32UV external data flash: ownership, capacity, recovery, wear and memory","פלאש הנתונים החיצוני של DM-32UV: בעלות, קיבולת, התאוששות, שחיקה וזיכרון"],
 theme:["Light / dark","בהיר / כהה"],
 nofree:["<b>No range of the data flash is documented as free.</b> Erased-looking space is not free space: the stock firmware, RadioFoundry or the ID database may own it. Every capacity below is for a HYPOTHETICAL future allocation.","<b>אף טווח בפלאש אינו מתועד כפנוי.</b> מקום שנראה מחוק אינו מקום פנוי. כל הקיבולות כאן הן עבור הקצאה עתידית היפותטית."],
 own_h:["Who owns the 16 MiB data flash (from sources)","מי הבעלים של 16MiB פלאש הנתונים (לפי מקורות)"],
 own_sub:["STATIC ANALYSIS of RadioFoundry and stock-firmware documents. Hover a segment for its range, owner and confidence.","ניתוח סטטי של מסמכים. העבירו עכבר מעל קטע לפרטים."],
 zoom:["Zoom: the RadioFoundry window 0x700000-0x7FFFFF","הגדלה: חלון RadioFoundry 0x700000-0x7FFFFF"],
 table:["Show as a table","הצג כטבלה"],
 cand_h:["Candidates for future review (not free)","מועמדים לבדיקה עתידית (לא פנויים)"],
 calc_h:["Capacity calculator (hypothetical allocation)","מחשבון קיבולת (הקצאה היפותטית)"],
 calc_sub:["Same formulas as tools/storage-analysis/capacity_model.py: record headers, sector headers, two sectors for the collector, small-category quotas and 10% headroom.","אותן נוסחאות כמו capacity_model.py: כותרות רשומה וסקטור, שני סקטורים לאיסוף, מכסות ו-10% מרווח."],
 c_size:["Allocation","גודל הקצאה"], c_len:["Message length (characters)","אורך הודעה (תווים)"],
 c_he:["Hebrew text (2 bytes per letter)","טקסט עברי (2 בתים לאות)"], c_voice:["Share for voice recordings","חלק להקלטות קול"],
 cap_h:["Messages that fit, by allocation (whole allocation for messages)","הודעות שנכנסות, לפי גודל הקצאה (כל ההקצאה להודעות)"],
 rec_h:["Recovery results","תוצאות התאוששות"], sim_label:["SIMULATION on synthetic NOR flash, deterministic seed 18. Not a physical endurance result.","סימולציה על פלאש סינתטי, זרע 18. אינה תוצאת עמידות פיזית."],
 scen:["The named scenarios (power cuts, corruption and restarts are the campaigns above)","התרחישים בשמם (ניתוקים, שחיתות ואתחולים הם הקמפיינים למעלה)"],
 wear_h:["Wear: erases per sector after 100,000 operations","שחיקה: מחיקות לכל סקטור אחרי 100,000 פעולות"],
 wear_sub:["SIMULATION. Even bars mean wear levelling spreads erases; the device estimate uses 0.7 ms per page program and 45 ms per 4 KB erase.","סימולציה. עמודות שוות = פיזור שחיקה טוב."],
 mem_h:["Memory against the lean-profile reserve","זיכרון מול הרזרבה של פרופיל lean"],
 mem_sub:["BUILD with csky-elf-gcc for ck803s, -Os, LTO; not linked into firmware. Reserve to keep: 32 KiB flash, 8 KiB RAM.","בנייה עם csky-elf-gcc, לא מקושר לקושחה. רזרבה: 32KiB פלאש, 8KiB RAM."],
 stack:["Worst stack per entry point","מחסנית במקרה הגרוע לכל פונקציה"],
 q_h:["Open questions","שאלות פתוחות"],
 footer:["Generated from research/storage/results/*.json and research/storage/ownership_map.json by tools/storage-analysis/make_dashboard.py. Offline: no network requests.","נוצר מקובצי JSON על ידי make_dashboard.py. לא מקוון."],
};
const CLS = {"CONFIRMED USED":["var(--series-1)","Confirmed used","בשימוש (מאומת)"],
 "CONFIRMED RESERVED":["var(--series-7)","Confirmed reserved","שמור (מאומת)"],
 "POTENTIALLY USED":["var(--series-2)","Potentially used","ייתכן שבשימוש"],
 "UNKNOWN":["var(--neutral)","Unknown (not free)","לא ידוע (לא פנוי)"],
 "CANDIDATE FOR FUTURE REVIEW":["var(--series-3)","Candidate for review","מועמד לבדיקה"]};
let L = 0;
const fmt = n => n==null ? "–" : Number(n).toLocaleString("en-US");
const hex = n => "0x"+n.toString(16).toUpperCase().padStart(6,"0");
const ISO = t => "\u2066"+t+"\u2069";
const kb = n => ISO(n>=1048576 ? (n/1048576).toFixed(2)+" MiB" : (n/1024).toFixed(n%1024?1:0)+" KiB");
const esc = s => String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const tip = document.getElementById("tip");
function showTip(ev, html){tip.innerHTML=html; tip.style.display="block"; const x=Math.min(ev.clientX+14, innerWidth-tip.offsetWidth-8); tip.style.left=x+"px"; tip.style.top=(ev.clientY+14)+"px";}
function hideTip(){tip.style.display="none";}
function tile(v,l,cls){return `<div class="tile"><div class="v ${cls||""}"><bdi dir="ltr">${v}</bdi></div><div class="l">${l}</div></div>`;}

function applyLang(){
 document.documentElement.lang = L ? "he" : "en"; document.documentElement.dir = L ? "rtl" : "ltr";
 document.querySelectorAll("[data-t]").forEach(e => {const t=T[e.dataset.t]; if(t) e.innerHTML=t[L];});
 document.getElementById("lang").textContent = L ? "English" : "עברית";
 render();
}
function regionTip(r){return `<b>${esc(r.n)}</b><br>${hex(r.s)}–${hex(r.e-1)} (${kb(r.e-r.s)})<br><span class="sw" style="background:${CLS[r.c][0]}"></span>${CLS[r.c][1+L]} · ${L?"ביטחון":"confidence"} ${r.f}`;}
function drawMap(id, lo, hi){
 const el=document.getElementById(id); el.innerHTML="";
 D.regions.filter(r=>r.e>lo && r.s<hi).forEach(r=>{const s=Math.max(r.s,lo), e=Math.min(r.e,hi);
  const d=document.createElement("div"); d.style.flex=String(e-s); d.style.background=CLS[r.c][0];
  d.onmousemove=ev=>showTip(ev, regionTip(r)); d.onmouseleave=hideTip; el.appendChild(d);});
 el.setAttribute("aria-label", L?"מפת בעלות":"ownership map");
}
function renderOwnership(){
 document.getElementById("ownlegend").innerHTML = Object.entries(CLS).map(([k,v])=>`<span><span class="sw" style="background:${v[0]}"></span>${v[1+L]}: ${kb(D.by_class[k]||0)}</span>`).join("");
 drawMap("map",0,0x1000000); drawMap("zmap",0x700000,0x800000);
 document.getElementById("owntable").innerHTML = `<tr><th>${L?"טווח":"Range"}</th><th>${L?"אזור":"Region"}</th><th>${L?"סיווג":"Class"}</th><th>${L?"ביטחון":"Conf."}</th><th class="n">${L?"גודל":"Size"}</th></tr>`+
  D.regions.map(r=>`<tr><td><code>${hex(r.s)}–${hex(r.e-1)}</code></td><td>${esc(r.n)}</td><td><span class="sw" style="background:${CLS[r.c][0]}"></span>${CLS[r.c][1+L]}</td><td>${r.f}</td><td class="n">${kb(r.e-r.s)}</td></tr>`).join("");
 document.getElementById("cand").innerHTML = `<tr><th>${L?"מועמד":"Candidate"}</th><th>${L?"גודל":"Size"}</th><th>${L?"דרוש":"Needs"}</th><th>${L?"סיכון":"Risk"}</th></tr>`+
  D.candidates.map(c=>`<tr><td>${esc(c.name)}</td><td>${esc(c.bytes)}</td><td>${esc(c.needs)}</td><td>${esc(c.risk)}</td></tr>`).join("");
}
// capacity formulas (mirror capacity_model.py)
const A = D.cap.assumptions, ROOM = A.sector - 24, up = n => Math.ceil(n/4)*4, rec = p => 24 + up(p) + 8;
function fit(limit, sectors, r){return Math.max(0, Math.min(Math.floor(limit/r), (sectors-1)*Math.floor(ROOM/r)));}
function voiceFit(limit, sectors, sec){const b=sec*200, mp=A.max_payload, ch=Math.ceil(b/mp);
 const recs=Array(ch-1).fill(rec(mp)).concat([rec(b-(ch-1)*mp), rec(10+16+6)]), tot=recs.reduce((x,y)=>x+y,0);
 let us=1, f=0, live=0, n=0;
 for(;;){let u=us, g=f; for(const r of recs){if(g+r>ROOM){u++; g=0;} g+=r;} if(u>sectors-1 || live+tot>limit) return n; us=u; f=g; live+=tot; n++;}}
function renderCalc(){
 const sel=document.getElementById("c_size"); if(!sel.options.length){D.cap.plans.forEach((p,i)=>{const o=document.createElement("option"); o.value=i; o.textContent=kb(p.kib*1024); if(p.kib===256) o.selected=true; sel.appendChild(o);});}
 const p=D.cap.plans[+sel.value], len=+document.getElementById("c_len").value, he=document.getElementById("c_he").checked, vs=+document.getElementById("c_voice").value/100;
 document.getElementById("c_len_v").textContent=len; document.getElementById("c_voice_v").textContent=Math.round(vs*100)+"%";
 const tb=Math.min(255, he? len*2 : len), r=rec(9+6+tb+6), fixed=p.overhead.fixed_categories, head=p.overhead.headroom;
 const rest=Math.max(p.limit_bytes-fixed-head,0), vb=Math.floor(rest*vs), mb=rest-vb;
 const ms=Math.max(Math.floor(p.sectors*mb/p.limit_bytes)+2,2), vsec=Math.max(Math.floor(p.sectors*vb/p.limit_bytes)+2,2);
 const nm=mb? fit(mb, ms, r):0;
 document.getElementById("calcout").innerHTML = tile(fmt(nm), L?"הודעות (מתוכנן)":"messages (planned)")+
  tile(fmt(vb?voiceFit(vb,vsec,10):0), L?"הקלטות של 10 שניות":"10 s recordings")+tile(fmt(vb?voiceFit(vb,vsec,60):0), L?"הקלטות של 60 שניות":"60 s recordings")+
  tile(r+" B", L?"גודל רשומת הודעה":"bytes per message record")+tile(Math.round(100*(nm*tb)/(p.kib*1024))+"%", L?"טקסט מתוך ההקצאה":"text share of the allocation")+
  tile(fmt(p.ram_bytes)+" B", L?"RAM לניהול":"RAM for the index");
 const cut = he && len*2>255;
 document.getElementById("calcnote").innerHTML = (L? `מתוך ${kb(p.raw_bytes)}: כותרות סקטור ${ISO(fmt(p.overhead.sector_headers)+" B")}, איסוף ${ISO(fmt(p.overhead.gc_reserve)+" B")}, קטגוריות קטנות ${ISO(fmt(fixed)+" B")}, מרווח ${ISO(fmt(head)+" B")}.` :
  `Of ${kb(p.raw_bytes)}: sector headers ${ISO(fmt(p.overhead.sector_headers)+" B")}, collector reserve ${ISO(fmt(p.overhead.gc_reserve)+" B")}, small categories ${ISO(fmt(fixed)+" B")}, headroom ${ISO(fmt(head)+" B")}.`) +
  (cut? (L?" ההודעה נחתכת ל-127 אותיות (255 בתים).":" The message is cut at 127 letters (255 bytes).") : "") + (p.ram_bytes>8192? (L?" <b>אזהרה: ה-RAM עובר את רזרבת 8KiB.</b>":" <b>Warning: index RAM exceeds the 8 KiB reserve; use larger logical sectors.</b>"):"");
}
function renderCapChart(){
 const P=D.cap.plans, series=[["typical_48B","var(--series-1)","48 ASCII","48 תווים"],["hebrew_48ch","var(--series-2)","48 Hebrew letters","48 אותיות עבריות"],["max_255B","var(--series-3)","255 bytes","255 בתים"]];
 const W=1100,H=260,ml=60,mr=110,mt=10,mb=34, xs=i=>ml+i*(W-ml-mr)/(P.length-1);
 const mx=Math.log10(Math.max(...P.map(p=>p.messages_if_all_space.typical_48B))*1.2), mn=1;
 const ys=v=>mt+(H-mt-mb)*(1-(Math.log10(Math.max(v,10))-mn)/(mx-mn));
 let s=`<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="capacity chart">`;
 [10,100,1000,10000].forEach(v=>{s+=`<line x1="${ml}" x2="${W-mr}" y1="${ys(v)}" y2="${ys(v)}" stroke="var(--grid)"/><text x="${ml-6}" y="${ys(v)+4}" text-anchor="end">${fmt(v)}</text>`;});
 P.forEach((p,i)=>{s+=`<text x="${xs(i)}" y="${H-12}" text-anchor="middle">${kb(p.kib*1024)}</text>`;});
 const labels=[];
 series.forEach(([k,c,en,he])=>{const pts=P.map((p,i)=>`${xs(i)},${ys(p.messages_if_all_space[k])}`).join(" ");
  s+=`<polyline points="${pts}" fill="none" stroke="${c}" stroke-width="2"/>`;
  P.forEach((p,i)=>{s+=`<circle cx="${xs(i)}" cy="${ys(p.messages_if_all_space[k])}" r="4" fill="${c}" stroke="var(--surface-1)" stroke-width="2"/>`;});
  labels.push([ys(P[P.length-1].messages_if_all_space[k]), L?he:en]);});
 labels.sort((a,b)=>a[0]-b[0]); for(let i=1;i<labels.length;i++) labels[i][0]=Math.max(labels[i][0], labels[i-1][0]+14);
 labels.forEach(([y,t])=>{s+=`<text x="${W-mr+8}" y="${y+4}" style="fill:var(--text-primary)">${t}</text>`;});
 P.forEach((p,i)=>{const x0=i?(xs(i-1)+xs(i))/2:ml, x1=i<P.length-1?(xs(i)+xs(i+1))/2:W-mr; s+=`<rect class="hit" data-i="${i}" x="${x0}" y="${mt}" width="${x1-x0}" height="${H-mt-mb}" fill="transparent"/>`;});
 s+=`<line id="xh" y1="${mt}" y2="${H-mb}" stroke="var(--text-secondary)" stroke-dasharray="3 3" style="display:none"/></svg>`;
 const el=document.getElementById("capchart"); el.innerHTML=`<div class="small">${L?"ציר לוגריתמי. כל ההקצאה להודעות, ללא מכסות.":"Log scale. Whole allocation for messages, no quotas (the C fill measures the same case)."}</div>`+s;
 el.querySelectorAll(".hit").forEach(r=>{r.onmousemove=ev=>{const p=P[+r.dataset.i], xh=el.querySelector("#xh"); xh.style.display=""; xh.setAttribute("x1",xs(+r.dataset.i)); xh.setAttribute("x2",xs(+r.dataset.i));
  showTip(ev, `<b>${kb(p.kib*1024)}</b><br>`+series.map(([k,c,en,he])=>`<span class="sw" style="background:${c}"></span>${L?he:en}: ${fmt(p.messages_if_all_space[k])}`).join("<br>")+`<br>${L?"קול 60 שניות":"60 s voice"}: ${fmt(p.voice_if_all_space["60"])}`);};
  r.onmouseleave=()=>{hideTip(); el.querySelector("#xh").style.display="none";};});
 const V=["5","10","15","30","60"];
 document.getElementById("captable").innerHTML=`<tr><th>${L?"הקצאה":"Allocation"}</th><th class="n">16 B</th><th class="n">48 B</th><th class="n">${L?"48 אותיות":"48 He"}</th><th class="n">80 B</th><th class="n">160 B</th><th class="n">255 B</th>${V.map(v=>`<th class="n">${L?"קול":"voice"} ${v}s</th>`).join("")}<th class="n">${L?"מתוכנן 48B":"planned 48 B"}</th></tr>`+
  P.map(p=>{const m=p.messages_if_all_space; return `<tr><td>${kb(p.kib*1024)}</td>${["short_16B","typical_48B","hebrew_48ch","phase16_80B","long_160B","max_255B"].map(k=>`<td class="n">${fmt(m[k])}</td>`).join("")}${V.map(v=>`<td class="n">${fmt(p.voice_if_all_space[v])}</td>`).join("")}<td class="n">${fmt(p.messages_planned.typical_48B)}</td></tr>`;}).join("");
 const cc=D.cap.cross; document.getElementById("crosscheck").innerHTML = cc ? (L?`בדיקה מול מילוי בסימולטור: הפרש יחסי מרבי ${(cc.worst_relative_difference*100).toFixed(1)}%.`:`Cross-check against the C fill in the simulator: worst relative difference ${(cc.worst_relative_difference*100).toFixed(1)}% over ${cc.rows.length} cases.`) : (L?"מילוי הסימולטור לא זמין.":"The simulator fill is not available.");
}
function renderRecovery(){
 const pc=D.powercut, rs=D.restarts, co=D.corrupt;
 const ok = v => v===0 ? "pass" : "fail";
 document.getElementById("rectiles").innerHTML =
  tile(fmt(pc.cuts), L?"ניתוקי חשמל באמצע כתיבה":"power cuts during writes")+tile(fmt((pc.lost||0)+(pc.duplicate||0)+(pc.phantom||0)), L?"רשומות שאבדו/כפולות/רפאים":"lost, duplicated or phantom records", ok((pc.lost||0)+(pc.duplicate||0)+(pc.phantom||0)))+
  tile(fmt(rs.restarts), L?"אתחולים חוזרים":"restarts")+tile((rs.mount_device_ms_max_est||0).toFixed(1)+" ms", L?"זמן טעינה מרבי משוער במכשיר":"estimated device mount, worst")+
  tile(fmt(co.trials), L?"היפוכי ביט בודדים":"single-bit corruptions")+tile(fmt(co.isolated)+" / "+fmt(co.trials), L?"פגיעה נשארה ברשומה אחת":"damage stayed in one record", co.isolated===co.trials?"pass":"fail")+
  tile(fmt(co.wrong_data), L?"נתונים שגויים שהוחזרו":"wrong data returned", ok(co.wrong_data))+
  tile(D.scenarios.filter(s=>s.p).length+" / "+D.scenarios.length, L?"תרחישים שעברו":"scenarios passed", D.scenarios.every(s=>s.p)?"pass":"fail");
 document.getElementById("scen").innerHTML = D.scenarios.map(s=>`<tr><td>${esc(s.n)}</td><td class="${s.p?"pass":"fail"}">${s.p?"✓ PASS":"✗ FAIL"}</td><td>${esc(s.d)}</td></tr>`).join("");
}
function renderWear(){
 const el=document.getElementById("wear"); el.innerHTML="";
 D.ops.forEach(o=>{const n=o.erases.length, W=520,H=150,ml=34,mb=22,mt=8, max=Math.max(...o.erases)*1.15, bw=(W-ml-6)/n;
  let s=`<div><div class="small"><b>${kb(o.kib*1024)}</b> · ${n} ${L?"סקטורים":"sectors"} · ${L?"מחיקות":"erases"} ${o.emin}–${o.emax}</div><svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="erases per sector">`;
  [0,0.5,1].forEach(f=>{const v=Math.round(max*f/1.15), y=mt+(H-mt-mb)*(1-v/max); s+=`<line x1="${ml}" x2="${W}" y1="${y}" y2="${y}" stroke="var(--grid)"/><text x="${ml-4}" y="${y+4}" text-anchor="end">${v}</text>`;});
  o.erases.forEach((v,i)=>{const h=(H-mt-mb)*v/max, x=ml+i*bw+1, w=Math.max(bw-2,1), y=H-mb-h;
   s+=`<path d="M${x},${H-mb} V${y+Math.min(4,h)} Q${x},${y} ${x+Math.min(4,w/2)},${y} H${x+w-Math.min(4,w/2)} Q${x+w},${y} ${x+w},${y+Math.min(4,h)} V${H-mb} Z" fill="var(--series-1)"/>`;
   s+=`<rect class="wh" data-v="${v}" data-i="${i}" x="${ml+i*bw}" y="${mt}" width="${bw}" height="${H-mt-mb}" fill="transparent"/>`;});
  s+=`<text x="${ml}" y="${H-6}">${L?"סקטור 0":"sector 0"}</text><text x="${W}" y="${H-6}" text-anchor="end">${n-1}</text></svg></div>`;
  const d=document.createElement("div"); d.innerHTML=s; el.appendChild(d);
  d.querySelectorAll(".wh").forEach(r=>{r.onmousemove=ev=>showTip(ev,`${L?"סקטור":"sector"} ${r.dataset.i}: ${r.dataset.v} ${L?"מחיקות":"erases"}`); r.onmouseleave=hideTip;});});
 const lat=k=>D.ops.map(o=>`<td class="n">${o.lat[k]?o.lat[k].device_ms_mean_est.toFixed(1)+" / "+o.lat[k].device_ms_max_est.toFixed(0):"–"}</td>`).join("");
 document.getElementById("opstable").innerHTML = `<tr><th></th>${D.ops.map(o=>`<th class="n">${kb(o.kib*1024)}</th>`).join("")}</tr>`+
  `<tr><td>${L?"הגברת כתיבה":"write amplification"}</td>${D.ops.map(o=>`<td class="n">${o.wa.toFixed(2)}</td>`).join("")}</tr>`+
  `<tr><td>${L?"תכנותים מרביים לדף":"max programs of one page"}</td>${D.ops.map(o=>`<td class="n">${o.maxpp}</td>`).join("")}</tr>`+
  `<tr><td>${L?"שגיאות":"errors"}</td>${D.ops.map(o=>`<td class="n">${o.errors}</td>`).join("")}</tr>`+
  ["msg_add","msg_get","msg_set_state","msg_del","mount_open"].map(k=>`<tr><td>${k} ${L?"(ms ממוצע / מרבי, משוער)":"(ms mean / max, device estimate)"}</td>${lat(k)}</tr>`).join("");
}
function hbar(label, parts, total, reserveLabel){
 const W=1100, H=46, ml=230, w=W-ml-20; let x=ml, s=`<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="${esc(label)}"><text x="0" y="22" style="fill:var(--text-primary)">${esc(label)}</text>`;
 parts.forEach(([v,c,n])=>{const pw=w*v/total; s+=`<rect class="mh" data-t="${esc(n)}: ${ISO(fmt(v)+" B")}" x="${x}" y="8" width="${Math.max(pw-2,1)}" height="20" rx="3" fill="${c}"/>`; x+=pw;});
 s+=`<rect x="${ml}" y="8" width="${w}" height="20" rx="3" fill="none" stroke="var(--border)"/><text x="${ml}" y="42">0</text><text x="${ml+w}" y="42" text-anchor="end">${esc(reserveLabel)}</text></svg>`;
 return s;
}
function renderMem(){
 const e=D.embedded, b=D.budget, lk=e.linked||{text:0,rodata:0,bss:0}, st=Object.values(e.stack||{}), worst=Math.max(0,...st);
 let s=`<section class="tiles">`+tile(fmt(lk.text+lk.rodata)+" B", L?"קוד (מקושר, LTO)":"code, linked (LTO)")+tile(fmt(lk.bss)+" B", L?"RAM סטטי (טבלה ל-32 סקטורים)":"static RAM (32-sector table)")+
  tile(fmt(worst)+" B", L?"מחסנית מרבית + דרייבר":"worst stack + driver")+tile(fmt(b.flash_free)+" B", L?"פלאש פנוי בפרופיל lean":"lean-profile flash left")+tile(fmt(b.ram_free)+" B", L?"RAM פנוי בפרופיל lean":"lean-profile RAM left")+`</section>`;
 s+=hbar(L?"פלאש מול רזרבה 32KiB":"Flash vs the 32 KiB reserve",[[lk.text+lk.rodata,"var(--series-1)",L?"קוד":"code"]],b.flash_reserve,"32 KiB");
 s+=hbar(L?"RAM מול רזרבה 8KiB":"RAM vs the 8 KiB reserve",[[lk.bss,"var(--series-1)",L?"סטטי":"static"],[1024,"var(--series-2)",L?"חוצץ עבודה 1KB":"1 KB work buffer"],[worst,"var(--series-7)",L?"מחסנית":"stack"]],b.ram_reserve,"8 KiB");
 s+=`<div class="legend"><span><span class="sw" style="background:var(--series-1)"></span>${L?"קוד / סטטי":"code / static"}</span><span><span class="sw" style="background:var(--series-2)"></span>${L?"חוצץ עבודה":"work buffer"}</span><span><span class="sw" style="background:var(--series-7)"></span>${L?"מחסנית":"stack"}</span></div>`;
 const el=document.getElementById("mem"); el.innerHTML=s; el.querySelectorAll(".mh").forEach(r=>{r.onmousemove=ev=>showTip(ev,r.dataset.t); r.onmouseleave=hideTip;});
 document.getElementById("stacktable").innerHTML=`<tr><th>${L?"פונקציה":"Function"}</th><th class="n">${L?"בתים":"Bytes"}</th></tr>`+Object.entries(e.stack||{}).sort((a,b)=>b[1]-a[1]).map(([k,v])=>`<tr><td><code>${k}</code></td><td class="n">${v}</td></tr>`).join("");
}
function render(){
 const pc=D.powercut;
 document.getElementById("meta").innerHTML=`<span class="badge">STATIC ANALYSIS</span> <span class="badge">SIMULATION</span> <span class="badge">BUILD</span> · ${L?"נוצר":"generated"} ${esc(D.generated)} · commit ${esc(D.commit)}`;
 document.getElementById("tiles").innerHTML = tile("0 B", L?"מקום מתועד כפנוי בפלאש":"documented free data flash")+tile(kb(D.by_class["UNKNOWN"]||0), L?"לא ידוע (לא פנוי)":"unknown (not free)")+
  tile(fmt(pc.cuts), L?"ניתוקי חשמל בסימולציה":"simulated power cuts")+tile(fmt((pc.lost||0)+(pc.duplicate||0)), L?"איבודים או כפילויות":"losses or duplicates", ((pc.lost||0)+(pc.duplicate||0))?"fail":"pass")+
  tile(fmt((D.embedded.linked||{}).text)+" B", L?"קוד מקושר":"linked code");
 renderOwnership(); renderCalc(); renderCapChart(); renderRecovery(); renderWear(); renderMem();
 document.getElementById("questions").innerHTML = D.questions.map(q=>`<li>${esc(q[L])}</li>`).join("");
}
["c_size","c_len","c_he","c_voice"].forEach(id=>document.getElementById(id).addEventListener("input",renderCalc));
document.getElementById("lang").onclick=()=>{L=1-L; applyLang();};
document.getElementById("theme").onclick=()=>{const r=document.documentElement, dark=r.dataset.theme? r.dataset.theme==="dark" : matchMedia("(prefers-color-scheme: dark)").matches; r.dataset.theme=dark?"light":"dark";};
applyLang();
</script></body></html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "phase18a", "STORAGE_DASHBOARD.html"))
    a = ap.parse_args()
    data = build()
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as fh:
        fh.write(PAGE.replace("__DATA__", blob))
    print("wrote %s (%d bytes)" % (a.out, os.path.getsize(a.out)))


if __name__ == "__main__":
    main()

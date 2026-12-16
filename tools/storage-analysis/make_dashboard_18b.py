#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Builds docs/phase18b/STORAGE_DASHBOARD_18B.html from the Phase 18A and 18B JSON results.

Self-contained and offline: no external scripts, fonts or requests. English and Hebrew. Unknown or reserved space is
never shown as free. Every number carries its label (SIMULATION, BUILD, STATIC ANALYSIS, CALCULATION).

    make_dashboard_18b.py [--out docs/phase18b/STORAGE_DASHBOARD_18B.html]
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
RES_B = os.path.join(RES, "phase18b")
sys.path.insert(0, HERE)
import ownership  # noqa: E402

# A run without a result file shows NOT_DONE[name] (or "not run") in its row.
NOT_DONE = {"endurance_500k": ("stopped at 200,000 operations by the 2-hour job limit: no result (ENDURANCE 4)",
                               "נעצרה אחרי 200,000 פעולות בגלל מגבלת שעתיים: אין תוצאה (ENDURANCE 4)")}
LONG_RUNS = [("endurance_500k", "500,000 mixed operations, 2,000 restarts, 2,000 cuts, 64 KiB"),
             ("restarts_10k", "10,000 restarts, 60,000 operations, 128 KiB"),
             ("cuts_20k", "20,000+ power cuts landed, 80,000 operations, 64 KiB"),
             ("endurance_asan", "AddressSanitizer + UBSan: 12,000 operations, 300 restarts, 1,200 cuts, 64 KiB")]

# 18A figures (docs/phase18a/STRESS_TESTS.md, MEMORY_BUDGET.md; same scripts on the 18A baseline 9aab6e6)
P18A = {
    "stack": {"m17m_msg_migrate_all": 1716, "m17m_msg_set_flags": 1456, "m17m_loc_consent": 1412,
              "m17m_set_put": 1104, "m17m_msg_add": 1188, "m17s_format": 880, "m17s_mount": 732},
    "text": {"m17s": 8424, "m17s_model": 5466, "linked": 10102},
    "lat": {"64": {"add": [56, 292], "get": 13, "mount_open": 71, "msgs": 222},
            "256": {"add": [215, 1147], "get": 56, "mount_open": 459, "msgs": 974}},
    "max_page_programs": 29,
}

STRATEGIES = [
    {"rank": "1", "en": "RFKV keys in the codeplug settings area (settings only, a few hundred bytes)",
     "he": "מפתחות RFKV באזור ההגדרות (הגדרות בלבד, כמה מאות בתים)",
     "needs": "IR-18A-3: upstream key numbers"},
    {"rank": "1", "en": "256 KB application area at 0xEC0000-0xEFFFFF, with openfw_end lowered to 0xEC0000",
     "he": "אזור יישומים של 256KB בכתובת 0xEC0000-0xEFFFFF, עם הורדת openfw_end ל-0xEC0000",
     "needs": "IR-18B-2: apps_addr/apps_size upstream, owner approval, hardware validation"},
    {"rank": "2", "en": "An explicit upstream split of the native-codeplug megabyte (codeplug + staging + apps)",
     "he": "חלוקה מפורשת של מגה-בייט הקודפלאג המקורי (קודפלאג + אזור הכנה + יישומים)",
     "needs": "IR-18B-3: upstream decision on the native codeplug and DM32 staging"},
    {"rank": "3", "en": "Part of the native megabyte without that split: NOT acceptable",
     "he": "חלק מהמגה-בייט המקורי בלי חלוקה כזאת: לא מקובל", "needs": "-"},
    {"rank": "4", "en": "Satellite store 0x71B000 (12 KB) in builds without CONFIG_SATELLITE_TLE",
     "he": "אזור הלוויינים 0x71B000 (12KB) בבנייה ללא CONFIG_SATELLITE_TLE",
     "needs": "IR-18A-4c: upstream agreement; silent conflict when the feature is on"},
]

RESERVED = [  # RESERVED_SPACE_AUDIT 1
    ("0x70B000", 12 * 1024, "EEPROM image growth room", "מקום גדילה לתמונת ה-EEPROM", "F, O"),
    ("0x70F000", 4 * 1024, "RFKV continuation", "המשך RFKV", "F, O"),
    ("0x710000", 4 * 1024, "Calibration copy (protected)", "עותק כיול (מוגן)", "C, O"),
    ("0x71B000", 12 * 1024, "Satellite TLE (profile)", "לוויינים (לפי פרופיל)", "P, F"),
    ("0x71E000", 8 * 1024, "HIL write-test range", "טווח בדיקת כתיבה", "O"),
    ("0x7D8000", 0xF00000 - 0x7D8000, "DMR ID database area 2", "מסד נתוני ID, אזור 2", "D, F, O"),
    ("0xF00000", 1024 * 1024, "Native codeplug (draft); likely future staging", "קודפלאג מקורי (טיוטה); כנראה אזור הכנה עתידי",
     "F, O, U"),
]

DEFECTS = [
    ("D1", "Forged/exhausted message id floor wrapped next_id to 0", "test_id_space_exhausted"),
    ("D2", "Deleted newest conversation's id was reused", "test_conv_ids_not_reused"),
    ("D3", "Voice id floor could wrap", "test_m17a"),
    ("D4", "No free sector after a cut: FULL with 22 KB reclaimable", "m17b_endurance_regress_nofree"),
    ("D5", "Wear levelling chose an unplaceable cold sector: FULL with 3.3 KB live", "m17b_endurance_regress_wear"),
    ("D6", "Cut between delete and floor write let an id be reused", "endurance runs"),
    ("D7", "Torn writes closed sectors for good; the store could wedge", "endurance, cut every op"),
]


def jf(path):
    if not os.path.exists(path) or not os.path.getsize(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def commit():
    try:
        return subprocess.run(["git", "-C", ROOT, "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def build():
    own = ownership.as_json()
    emb = jf(os.path.join(RES_B, "embedded_size.json")) or {}
    long_runs = []
    for name, desc in LONG_RUNS:
        r = jf(os.path.join(RES_B, name + ".json"))
        long_runs.append({"name": name, "desc": desc, "r": r, "nd": NOT_DONE.get(name)})
    voice = jf(os.path.join(RES_B, "voice.json")) or {}
    return {
        "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "commit": commit(),
        "regions": [{"s": r["start"], "e": r["end"], "n": r["name"], "c": r["class"], "f": r["confidence"]}
                    for r in own["regions"]],
        "by_class": own["bytes_by_class"],
        "reserved": [{"a": a, "b": b, "en": en, "he": he, "o": o} for a, b, en, he, o in RESERVED],
        "strategies": STRATEGIES,
        "perf": (jf(os.path.join(RES_B, "perf.json")) or {}).get("areas", []),
        "voice_cap": voice.get("capacity", []),
        "voice_over": voice.get("overhead", []),
        "voice_checks": {k: voice.get(k) for k in ("interrupted", "cancel_releases_space", "independent_deletion",
                                                   "retention", "fragmentation")},
        "corrupt": jf(os.path.join(RES_B, "corrupt.json")) or {},
        "messenger": jf(os.path.join(RES_B, "messenger.json")) or {},
        "long": long_runs,
        "emb": {"objects": emb.get("objects"), "linked": emb.get("linked_app", {}).get("delta"),
                "stack": {k: v["bytes"] for k, v in emb.get("stack", {}).items()},
                "state": emb.get("state_bytes", {})},
        "p18a": P18A,
        "defects": [{"id": i, "t": t, "test": x} for i, t, x in DEFECTS],
    }


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>M17Link storage dashboard - Phase 18B</title>
<!-- generated by tools/storage-analysis/make_dashboard_18b.py; offline; do not edit by hand -->
<style>
:root{--bg:#f7f8fa;--card:#fff;--ink:#1d2330;--mute:#5c6577;--line:#dfe3ea;--used:#b5443b;--res:#d98b2b;--pot:#e8c46a;
--unk:#8a8f98;--cand:#2a9d8f;--ok:#2e7d4f;--bad:#b3261e;--acc:#2f5d9e}
*{box-sizing:border-box}body{margin:0;font:14px/1.5 system-ui,"Segoe UI",Arial,sans-serif;background:var(--bg);color:var(--ink)}
header{padding:16px 24px;background:#1f2a3d;color:#fff}header h1{margin:0;font-size:20px}header p{margin:4px 0 0;color:#c9d2e3}
nav{display:flex;flex-wrap:wrap;gap:6px;padding:10px 24px;background:#e9edf3;border-bottom:1px solid var(--line);position:sticky;top:0}
nav a{color:var(--acc);text-decoration:none;padding:2px 8px;border-radius:4px}nav a:hover{background:#d9e1ec}
.lang{margin-inline-start:auto}.lang button{font:inherit;padding:2px 10px;border:1px solid #9aa6b8;background:#fff;border-radius:4px;cursor:pointer}
main{padding:16px 24px;max-width:1200px}section{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px 18px;margin:0 0 16px}
h2{font-size:17px;margin:0 0 8px}h3{font-size:14px;margin:14px 0 6px}
table{border-collapse:collapse;margin:6px 0;font-size:13px}th,td{border:1px solid var(--line);padding:4px 8px;text-align:start;vertical-align:top}
th{background:#f0f3f7}td.n{font-variant-numeric:tabular-nums;direction:ltr;unicode-bidi:isolate;text-align:right}
.lbl{display:inline-block;font-size:11px;font-weight:600;padding:1px 6px;border-radius:3px;background:#e6ecf5;color:#2f4a73;margin-inline-start:6px}
.warn{background:#fff6e0;border:1px solid #e9c46a;border-radius:6px;padding:8px 12px}
.ok{color:var(--ok);font-weight:600}.bad{color:var(--bad);font-weight:600}.mute{color:var(--mute)}
.bar{display:flex;height:26px;border:1px solid var(--line);direction:ltr}.bar div{height:100%}
.legend span{display:inline-block;margin-inline-end:12px;font-size:12px}.legend i{display:inline-block;width:10px;height:10px;margin-inline-end:4px}
.calc{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:8px 16px;margin:8px 0}
.calc label{display:flex;flex-direction:column;font-size:12px;color:var(--mute)}.calc input,.calc select{font:inherit;padding:3px 6px}
.big{font-size:22px;font-weight:600;direction:ltr;unicode-bidi:isolate}body.he .big{text-align:right}.kpis{display:flex;flex-wrap:wrap;gap:12px}.kpi{border:1px solid var(--line);border-radius:6px;padding:8px 12px;min-width:150px}
.kpi .t{font-size:12px;color:var(--mute)}code{font-family:ui-monospace,Consolas,monospace;font-size:12px;direction:ltr;unicode-bidi:embed}
body [lang=he]{display:none}body.he [lang=en]{display:none}body.he [lang=he]{display:revert}body.he{direction:rtl}
</style></head>
<body>
<header><h1><span lang="en">M17Link persistent storage - Phase 18B dashboard</span><span lang="he">אחסון קבוע ב-M17Link - לוח שלב 18B</span></h1>
<p><span lang="en">Offline page. Results are SIMULATION, BUILD, STATIC ANALYSIS or CALCULATION. Nothing here was measured on a radio. No range of the data flash is approved for this storage.</span>
<span lang="he">דף לא מקוון. התוצאות הן סימולציה, בנייה, ניתוח סטטי או חישוב. דבר כאן לא נמדד על רדיו. אף טווח בזיכרון הפלאש אינו מאושר לאחסון הזה.</span>
<br><span class="mute" id="gen"></span></p></header>
<nav><a href="#calc"><span lang="en">Capacity</span><span lang="he">קיבולת</span></a>
<a href="#own"><span lang="en">Flash ownership</span><span lang="he">בעלות על הפלאש</span></a>
<a href="#mem"><span lang="en">Memory</span><span lang="he">זיכרון</span></a>
<a href="#stress"><span lang="en">Stress</span><span lang="he">עומס</span></a>
<a href="#rec"><span lang="en">Recovery</span><span lang="he">התאוששות</span></a>
<a href="#cmp"><span lang="en">vs 18A</span><span lang="he">מול 18A</span></a>
<a href="#demo"><span lang="en">Messaging demo</span><span lang="he">הדגמת הודעות</span></a>
<span class="lang"><button onclick="setLang('en')">English</button> <button onclick="setLang('he')">עברית</button></span></nav>
<main>
<section id="calc"><h2><span lang="en">Capacity calculator</span><span lang="he">מחשבון קיבולת</span><span class="lbl">CALCULATION</span></h2>
<p class="mute"><span lang="en">Same record layout as the store: 24-byte header, payload padded to 4 bytes, two 4-byte marks; records never span a 4 KiB sector; one sector stays free for garbage collection; each sector has a 24-byte header. Whole-area counts reproduce the measured table below; counts within a quota differ by up to about 3 % (the store counts quota in live record bytes).</span>
<span lang="he">אותו מבנה רשומה כמו בספרייה: כותרת של 24 בתים, מטען מרופד ל-4 בתים, שני סימונים של 4 בתים; רשומה לא חוצה סקטור של 4KiB; סקטור אחד נשאר פנוי לאיסוף זבל; לכל סקטור כותרת של 24 בתים. הספירה לכל האזור זהה לטבלה הנמדדת למטה; בתוך מכסה ההפרש עד כ-3% (הספרייה סופרת מכסה לפי בתי הרשומות החיות).</span></p>
<div class="calc">
<label><span lang="en">Area (KiB)</span><span lang="he">גודל אזור (KiB)</span><select id="c_area"><option>64</option><option>128</option><option selected>256</option><option>512</option><option>1024</option></select></label>
<label><span lang="en">Average text (bytes, UTF-8)</span><span lang="he">אורך הודעה ממוצע (בתים)</span><input id="c_text" type="number" value="48" min="1" max="255"></label>
<label><span lang="en">Message quota (%)</span><span lang="he">מכסת הודעות (%)</span><input id="c_mq" type="number" value="45" min="0" max="100"></label>
<label><span lang="en">Voice quota (%)</span><span lang="he">מכסת קול (%)</span><input id="c_vq" type="number" value="35" min="0" max="100"></label>
<label><span lang="en">Codec 2 mode</span><span lang="he">מצב Codec 2</span><select id="c_codec"><option value="200">1600 (200 B/s)</option><option value="400">3200 (400 B/s)</option></select></label>
<label><span lang="en">Clip length (s)</span><span lang="he">אורך הקלטה (שניות)</span><select id="c_sec"><option>5</option><option>10</option><option>15</option><option selected>30</option><option>60</option></select></label>
</div>
<div class="kpis" id="c_out"></div>
<h3><span lang="en">Measured clips that fit (whole area / with the 35% voice quota)</span><span lang="he">הקלטות שנכנסות, נמדד (כל האזור / עם מכסת קול 35%)</span><span class="lbl">SIMULATION</span></h3>
<div id="vcap"></div></section>

<section id="own"><h2><span lang="en">Flash ownership (16 MiB data flash)</span><span lang="he">בעלות על הפלאש (16MiB)</span><span class="lbl">STATIC ANALYSIS</span></h2>
<p class="warn"><span lang="en">No range of the data flash is documented as free. Erased-looking space is not free space.</span><span lang="he">אף טווח בפלאש אינו מתועד כפנוי. אזור שנראה מחוק אינו אזור פנוי.</span></p>
<div class="bar" id="ownbar"></div><div class="legend" id="ownleg"></div>
<div id="byclass"></div>
<h3><span lang="en">The 8.20 MiB of reserved space, by origin</span><span lang="he">8.20MiB של שטח שמור, לפי מקור</span></h3>
<div id="reserved"></div>
<p class="mute"><span lang="en">Origin: D documented feature, F future upstream development, P build profile, O explicit ownership, C compatibility protection, U needs upstream clarification.</span>
<span lang="he">מקור: D תכונה מתועדת, F פיתוח עתידי, P פרופיל בנייה, O בעלות מפורשת, C הגנת תאימות, U דורש הבהרה.</span></p>
<h3><span lang="en">Ranked allocation strategies (none may be used before its requirement is met)</span><span lang="he">אסטרטגיות הקצאה מדורגות (אף אחת לא לפני שהדרישה שלה מתקיימת)</span></h3>
<div id="strat"></div></section>

<section id="mem"><h2><span lang="en">Memory (C-SKY ck803s, -Os)</span><span lang="he">זיכרון (C-SKY ck803s, -Os)</span><span class="lbl">BUILD</span></h2>
<div class="kpis" id="memk"></div><h3><span lang="en">Worst stack path per entry point (bytes)</span><span lang="he">מסלול המחסנית הגרוע לכל פונקציה (בתים)</span></h3><div id="stack"></div></section>

<section id="stress"><h2><span lang="en">Stress and endurance</span><span lang="he">עומס ועמידות</span><span class="lbl">SIMULATION</span></h2>
<div id="long"></div>
<h3><span lang="en">Performance by area (device time estimated)</span><span lang="he">ביצועים לפי גודל אזור (זמן מכשיר משוער)</span></h3><div id="perf"></div></section>

<section id="rec"><h2><span lang="en">Recovery</span><span lang="he">התאוששות</span><span class="lbl">SIMULATION</span></h2>
<div class="kpis" id="reck"></div>
<h3><span lang="en">Corrupted records and indexes</span><span lang="he">רשומות ואינדקסים פגומים</span></h3><div id="corrupt"></div>
<h3><span lang="en">Defects found by 18B campaigns and fixed (each with a regression test)</span><span lang="he">תקלות שנמצאו ב-18B ותוקנו (לכל אחת בדיקת רגרסיה)</span></h3><div id="defects"></div></section>

<section id="cmp"><h2><span lang="en">Comparison with Phase 18A</span><span lang="he">השוואה לשלב 18A</span></h2><div id="cmpt"></div></section>

<section id="demo"><h2><span lang="en">Messaging demo (msgr_sim)</span><span lang="he">הדגמת הודעות (msgr_sim)</span><span class="lbl">SIMULATION</span></h2>
<p class="mute"><span lang="en">Run it yourself: tools/storage-analysis/RUN_MESSENGER_DEMO.bat (Windows) or run_messenger_demo.sh (Linux). Nothing is transmitted: the radio is a counter.</span>
<span lang="he">להרצה עצמית: tools/storage-analysis/RUN_MESSENGER_DEMO.bat (Windows) או run_messenger_demo.sh (Linux). דבר אינו משודר: הרדיו הוא מונה בלבד.</span></p>
<div id="demot"></div></section>
</main>
<script>
const D = __DATA__;
const COLORS = {"CONFIRMED USED":"var(--used)","CONFIRMED RESERVED":"var(--res)","POTENTIALLY USED":"var(--pot)","UNKNOWN":"var(--unk)","CANDIDATE FOR FUTURE REVIEW":"var(--cand)"};
function esc(s){return String(s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}
function fmt(n){return (n===null||n===undefined)?"-":Number(n).toLocaleString("en-US");}
function L(x){return '<span dir="ltr" style="unicode-bidi:isolate">'+esc(x)+'</span>';}
function hex(n){return "0x"+n.toString(16).toUpperCase().padStart(6,"0");}
function T(en,he){return '<span lang="en">'+en+'</span><span lang="he">'+(he||en)+'</span>';}
function table(head,rows,num){let h="<table><tr>"+head.map(x=>"<th>"+x+"</th>").join("")+"</tr>";
 for(const r of rows){h+="<tr>"+r.map((c,i)=>'<td'+(num&&num.includes(i)?' class="n"':'')+'>'+c+'</td>').join("")+"</tr>";}return h+"</table>";}
function setLang(l){document.body.classList.toggle("he",l==="he");document.documentElement.lang=l;try{localStorage.setItem("m17lang",l);}catch(e){}}
function ok(b){return b?'<span class="ok">PASS</span>':'<span class="bad">FAIL</span>';}
document.getElementById("gen").textContent="generated "+D.generated+" from commit "+D.commit;

/* ---- capacity calculator: same packing rules as the store ---- */
const SEC=4096, SHDR=24, RH=24, MARKS=8;
function up4(n){return Math.ceil(n/4)*4;}
function recBytes(payload){return RH+up4(payload)+MARKS;}
function pack(records, nsect){ /* records in order into sectors; returns how many fit */
 let used=0, s=0, cnt=0; const cap=SEC-SHDR;
 for(const r of records){ if(r>cap) return cnt; if(used+r>cap){s++;used=0;if(s>=nsect) return cnt;} used+=r; cnt++; }
 return cnt;}
function clipRecords(bytes){const out=[];let left=bytes;while(left>0){const c=Math.min(1024,left);out.push(recBytes(c));left-=c;}out.push(96);return out;}
function calc(){
 const kib=+c_area.value, text=Math.max(1,Math.min(255,+c_text.value||48)), mq=+c_mq.value, vq=+c_vq.value;
 const bps=+c_codec.value, secs=+c_sec.value, nsect=kib*1024/SEC-1, usable=kib*1024-2*SEC;
 const msg=recBytes(21+text), clip=bps*secs, cr=clipRecords(clip), clipFlash=cr.reduce((a,b)=>a+b,0);
 const msgsArea=pack(Array(100000).fill(msg),nsect);
 const msgsQuota=Math.min(msgsArea,Math.floor(usable*mq/100/msg));
 let clipsArea=0;{let recs=[];for(let i=0;i<5000;i++){recs=recs.concat(cr);if(pack(recs,nsect)<recs.length)break;clipsArea=i+1;if(recs.length>40000)break;}}
 const clipsQuota=Math.min(clipsArea,Math.floor(usable*vq/100/clipFlash));
 const k=(t,v,s)=>'<div class="kpi"><div class="t">'+t+'</div><div class="big">'+v+'</div><div class="mute">'+(s||"")+'</div></div>';
 c_out.innerHTML=k(T("Flash per message","הפלאש להודעה"),fmt(msg)+" B",T("text "+text+" B","טקסט "+text+" בתים"))
  +k(T("Messages, whole area","הודעות, כל האזור"),fmt(msgsArea))+k(T("Messages within quota","הודעות במכסה"),fmt(msgsQuota),mq+"%")
  +k(T("Flash per clip","הפלאש להקלטה"),fmt(clipFlash)+" B",fmt(clip)+" B "+T("audio","שמע"))
  +k(T("Clips, whole area","הקלטות, כל האזור"),fmt(clipsArea),(clipsArea*secs/60).toFixed(1)+" min")
  +k(T("Clips within quota","הקלטות במכסה"),fmt(clipsQuota),vq+"%");}
const c_area=document.getElementById("c_area"),c_text=document.getElementById("c_text"),c_mq=document.getElementById("c_mq"),
 c_vq=document.getElementById("c_vq"),c_codec=document.getElementById("c_codec"),c_sec=document.getElementById("c_sec"),c_out=document.getElementById("c_out");
for(const e of [c_area,c_text,c_mq,c_vq,c_codec,c_sec]) e.addEventListener("input",calc);
calc();
{const kibs=[...new Set(D.voice_cap.map(r=>r.kib))], rows=[];
 for(const codec of [1600,3200]) for(const s of [5,15,30,60]){const r=[codec+" × "+s+" s"];
  for(const k of kibs){const x=D.voice_cap.find(v=>v.kib===k&&v.codec===codec&&v.seconds===s);r.push(x?fmt(x.clips)+" / "+fmt(x.clips_with_quota):"-");}rows.push(r);}
 document.getElementById("vcap").innerHTML=D.voice_cap.length?table([T("Clip","הקלטה")].concat(kibs.map(k=>k+" KiB")),rows,[1,2,3,4,5]):"-";}

/* ---- ownership ---- */
{const total=16*1024*1024;let h="";for(const r of D.regions){h+='<div title="'+esc(hex(r.s)+"-"+hex(r.e-1)+" "+r.n+" ("+r.c+")")+'" style="width:'+((r.e-r.s)/total*100)+'%;background:'+(COLORS[r.c]||"#ccc")+'"></div>';}
 document.getElementById("ownbar").innerHTML=h;
 document.getElementById("ownleg").innerHTML=Object.keys(COLORS).map(c=>'<span><i style="background:'+COLORS[c]+'"></i>'+c+'</span>').join("")+'<span class="mute">0 → 16 MiB</span>';
 document.getElementById("byclass").innerHTML=table([T("Class","סיווג"),T("Bytes","בתים"),"MiB"],
  Object.entries(D.by_class).map(([c,b])=>[esc(c),fmt(b),(b/1048576).toFixed(2)]),[1,2]);
 document.getElementById("reserved").innerHTML=table([T("Start","התחלה"),T("Size","גודל"),T("Use","שימוש"),T("Origin","מקור")],
  D.reserved.map(r=>["<code>"+r.a+"</code>",fmt(r.b),T(esc(r.en),esc(r.he)),r.o]),[1]);
 document.getElementById("strat").innerHTML=table([T("Rank","דירוג"),T("Strategy","אסטרטגיה"),T("Needs","דרוש")],
  D.strategies.map(s=>[s.rank,T(esc(s.en),esc(s.he)),L(s.needs)]));}

/* ---- memory ---- */
{const e=D.emb, k=(t,v,s)=>'<div class="kpi"><div class="t">'+t+'</div><div class="big">'+v+'</div><div class="mute">'+(s||"")+'</div></div>';
 const st=e.stack||{}, worst=Math.max(...Object.values(st).concat([0]));
 document.getElementById("memk").innerHTML=k(T("Code: m17s + model","קוד: m17s + מודל"),e.objects?fmt(e.objects.m17s.text+e.objects.m17s_model.text)+" B":"-",T("18A: ","18A: ")+fmt(D.p18a.text.m17s+D.p18a.text.m17s_model)+" B")
  +k(T("Linked program, text","תוכנית מקושרת, קוד"),e.linked?fmt(e.linked.text)+" B":"-",T("18A: ","18A: ")+fmt(D.p18a.text.linked)+" B")
  +k(T("Worst stack path","מסלול מחסנית גרוע"),fmt(worst)+" B",T("18A: 1,716 B; task stack ≥ 2.5 KB","18A: 1,716; מחסנית משימה ≥ 2.5KB"))
  +k(T("Store state, 64 sectors","מצב הספרייה, 64 סקטורים"),e.state&&e.state.max_sectors_64?fmt(e.state.max_sectors_64.m17s_t)+" B":"-");
 const rows=Object.entries(st).sort((a,b)=>b[1]-a[1]).map(([f,b])=>["<code>"+f+"</code>",fmt(b),D.p18a.stack[f]?fmt(D.p18a.stack[f]):"-"]);
 document.getElementById("stack").innerHTML=table([T("Entry point","פונקציה"),"18B","18A"],rows,[1,2]);}

/* ---- stress ---- */
{const rows=D.long.map(l=>{const r=l.r;if(!r) return [L(l.desc),'<span class="mute">'+(l.nd?T(l.nd[0],l.nd[1]):T("not run in this build of the page","לא הורץ בגרסה זו של הדף"))+'</span>',"","","","","",""];
  return [L(l.desc),ok(r.pass),fmt(r.ops),fmt(r.restarts),fmt(r.cuts)+(r.cuts_in_recovery?" ("+fmt(r.cuts_in_recovery)+" "+T("in recovery","בהתאוששות")+")":""),
   fmt(r.lost+r.mismatches+r.phantoms)+" / "+fmt(r.errors),fmt(r.max_page_programs)+" / "+fmt(r.bytes_programmed_twice),
   (r.write_amplification!==undefined?r.write_amplification.toFixed(2):"-")+" / "+fmt(r.erase_min)+"–"+fmt(r.erase_max)];});
 document.getElementById("long").innerHTML=table([T("Run","הרצה"),T("Result","תוצאה"),T("Ops","פעולות"),T("Restarts","הפעלות מחדש"),T("Power cuts","ניתוקי חשמל"),
  T("Lost or wrong / errors","אבד או שגוי / שגיאות"),T("Max programs per page / bytes programmed twice","מקס' תכנותים לדף / בתים שתוכנתו פעמיים"),T("Write ampl. / erases min–max","הגברת כתיבה / מחיקות")],rows,[2,3,4,5,6,7]);
 document.getElementById("perf").innerHTML=table(["KiB",T("Messages","הודעות"),T("Add mean / max (ms)","הוספה ממוצע / מקס' (ms)"),T("Get (ms)","קריאה (ms)"),
  T("List 16 (ms)","רשימת 16 (ms)"),T("Mount + open (ms)","טעינה + פתיחה (ms)"),T("Index RAM","RAM לאינדקס")],
  D.perf.map(p=>[p.kib,fmt(p.messages),p.add_avg_ms.toFixed(0)+" / "+p.add_max_ms.toFixed(0),p.get_avg_ms.toFixed(1),p.list16_avg_ms.toFixed(1),
   p.mount_ms.toFixed(0)+" + "+p.open_ms.toFixed(0),fmt(p.index_ram_bytes)+" B"]),[0,1,2,3,4,5,6])
  +'<p class="mute">'+T("Linear in the area (no persistent index). Recommended: 256 KiB, or a RAM index before going larger.","ליניארי בגודל האזור (אין אינדקס קבוע). מומלץ: 256KiB, או אינדקס ב-RAM לפני הגדלה.")+'</p>';}

/* ---- recovery ---- */
{const m=D.messenger, v=D.voice_checks, c=D.corrupt, k=(t,val,s)=>'<div class="kpi"><div class="t">'+t+'</div><div class="big">'+val+'</div><div class="mute">'+(s||"")+'</div></div>';
 let a=0,bad=m.firmware_image_bad||0;for(const s of (m.sweeps||[])){a+=s.cuts||0;bad+=s.bad||0;}
 document.getElementById("reck").innerHTML=k(T("Messenger cuts (part A + B)","ניתוקים בהדגמה (חלק A + B)"),fmt(a)+" + "+fmt(m.firmware_image_cuts),fmt(bad)+" "+T("bad states","מצבים שגויים"))
  +k(T("Interrupted 15 s recording","הקלטה של 15 שניות שנקטעה"),v.interrupted?fmt(v.interrupted.cuts)+" "+T("cuts","ניתוקים"):"-",v.interrupted?T("clip absent every time; "+v.interrupted.bad+" bad","ההקלטה נעדרת בכל פעם; "+v.interrupted.bad+" שגויים"):"")
  +k(T("Corruption cases","מקרי השחתה"),c.cases?fmt(c.cases.length):"-",c.cases?fmt(c.bad)+" "+T("bad","שגויים"):"");
 document.getElementById("corrupt").innerHTML=c.cases?table([T("Case","מקרה"),T("Mount","טעינה"),T("Readable","קריא"),T("Write","כתיבה"),T("Result","תוצאה")],
  c.cases.map(x=>[L(x.case),esc(x.mount),x.readable+"/"+x.readable_before,x.write_ok?"ok":T("refused","נדחתה"),ok(x.ok)]),[2]):"-";
 document.getElementById("defects").innerHTML=table(["#",T("Defect","תקלה"),T("Regression test","בדיקת רגרסיה")],D.defects.map(d=>[d.id,L(d.t),"<code>"+esc(d.test)+"</code>"]));}

/* ---- 18A comparison ---- */
{const p=D.p18a, perf=k=>D.perf.find(x=>x.kib===k)||{}, s=D.emb.stack||{}, mx=Math.max(0,...D.long.filter(l=>l.r).map(l=>l.r.max_page_programs));
 const rows=[
  [T("Add a message, 64 KiB, mean / max (ms)","הוספת הודעה, 64KiB, ממוצע / מקס'"),p.lat["64"].add.join(" / "),perf(64).add_avg_ms!==undefined?perf(64).add_avg_ms.toFixed(0)+" / "+perf(64).add_max_ms.toFixed(0):"-"],
  [T("Add a message, 256 KiB, mean / max (ms)","הוספת הודעה, 256KiB"),p.lat["256"].add.join(" / "),perf(256).add_avg_ms!==undefined?perf(256).add_avg_ms.toFixed(0)+" / "+perf(256).add_max_ms.toFixed(0):"-"],
  [T("Mount + open, 256 KiB (ms)","טעינה + פתיחה, 256KiB"),p.lat["256"].mount_open,perf(256).mount_ms!==undefined?(perf(256).mount_ms+perf(256).open_ms).toFixed(0):"-"],
  [T("Worst stack path (B)","מסלול מחסנית גרוע"),fmt(p.stack.m17m_msg_migrate_all),fmt(Math.max(0,...Object.values(s)))],
  [T("Code m17s + model (B)","קוד m17s + מודל"),fmt(p.text.m17s+p.text.m17s_model),D.emb.objects?fmt(D.emb.objects.m17s.text+D.emb.objects.m17s_model.text):"-"],
  [T("Max programs of one page between erases","מקס' תכנותים לדף בין מחיקות"),p.max_page_programs,mx?mx:"-"],
  [T("Application contract","חוזה יישום"),"m17m@0.1","m17a@1.0"],
  [T("Areas measured","גדלים שנמדדו"),"64-256 KiB","64 KiB - 1 MiB"]];
 document.getElementById("cmpt").innerHTML=table([T("Metric","מדד"),"18A","18B"],rows,[1,2])+'<p class="mute">'+T("Workloads differ between the phases; compare orders of magnitude.","עומסי העבודה שונים בין השלבים; יש להשוות סדרי גודל.")+'</p>';}

/* ---- demo ---- */
{const m=D.messenger;document.getElementById("demot").innerHTML=m.steps?('<p>'+ok(m.pass)+" "+fmt(m.checks_passed)+" "+T("checks passed","בדיקות עברו")+", "+fmt(m.checks_failed)+" "+T("failed","נכשלו")+" · "+esc(m.contract)+" · "+m.area_kib+" KiB</p>"
 +table([T("Part","חלק"),"#",T("Step","שלב"),T("Result","תוצאה"),T("Detail","פירוט")],m.steps.map(s=>[s.part,s.step,L(s.name),ok(s.ok),'<span class="mute">'+L(s.detail)+'</span>'])))
 :T("Run the demo to fill this table.","הריצו את ההדגמה כדי למלא את הטבלה.");}
try{const l=localStorage.getItem("m17lang");if(l)setLang(l);}catch(e){}
</script></body></html>
"""


def render(data):
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return PAGE.replace("__DATA__", blob)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "phase18b", "STORAGE_DASHBOARD_18B.html"))
    a = ap.parse_args()
    data = build()
    with open(a.out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render(data))
    print("wrote %s (%d bytes)" % (a.out, os.path.getsize(a.out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())

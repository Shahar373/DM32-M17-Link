#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Regenerate the Phase 15A memory reports from measured data.

    python3 tools/memory/make_reports.py [--work firmware/_work/memory] [--docs docs/memory]

Reads firmware/_work/memory/matrix.json (tools/memory/collect_matrix.py), the per-build analyses of B00, B18 and B19
(tools/memory/analyze_firmware.py), firmware/memory/budgets.json and, if present, firmware/_work/memory/menus/ and
firmware/memory/regression.json. Writes:

  docs/memory/BUILD_MATRIX.md         every matrix row, bundles and interactions, targets
  docs/memory/data/*.json, *.csv      the data behind them (matrix, top objects, groups, stacks, budgets)
  docs/memory/MEMORY_DASHBOARD.html   one self-contained file, no server, no network

Every number here comes from a build; budget items keep the label from budgets.json (MEASURED, ESTIMATED, MIXED,
POLICY). Nothing is invented: a row that did not build is shown as BUILD FAILED, one not built as NOT TESTED.
"""
import argparse
import csv
import html
import json
import os

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PROFILES = {"B00": "m17link-integration", "B18": "m17link-lean", "B19": "m17link-lean-net"}
TARGETS = [  # name, RAM % max, FLASH % max
	("Target A", 82.0, 78.0),
	("Target B", 80.0, 75.0),
	("Stretch", 75.0, 65.0),
]
ABS_STRETCH = (50 * 1024, 300 * 1024)  # free RAM, free flash
BUNDLES = {  # bundle -> the single rows it combines (for the interaction check)
	"B03": ["B03a", "B03b"],
	"B04": ["B04a", "B04b"],
	"B09": ["B02", "B03", "B04", "B05", "B06", "B07", "B08"],
	"B12": ["B12a", "B12b", "B12c"],
	"B18": ["B01", "B16", "B09", "B15", "B14c"],
	"B19": ["B01", "B16", "B09", "B10", "B11", "B12", "B13", "B14b", "B14c"],
}
# what a user loses with a switch off (for the "lost capabilities" column)
LOST = {
	"M17LINK_SCOPE": "Band scope", "M17LINK_SCOPE_ON": "Band scope at power-on",
	"M17LINK_INBOX_ALL": "combined M17+DMR inbox",
	"DMR_SMS": "DMR SMS", "DMR_TMS": "DMR TMS", "DMR_GPS": "DMR GPS position", "DMR_LRRP": "DMR LRRP",
	"DMR_ARS": "DMR ARS", "DMR_SIGNALING": "DMR call alert / radio check", "DMR_ROAMING": "DMR roaming",
	"DMR_PRIVACY": "DMR basic/enhanced privacy", "DMR_AES": "DMR AES", "DMR_TALKER_ALIAS": "DMR talker alias",
	"IDDB_COMPACT": "compact DMR ID database format", "DMR_IP_GATEWAY": "DMR IP gateway",
	"DMR_UDP_COMPRESS": "DMR UDP header compression", "DMR_CONTROL_STATION": "DMR control station",
	"NET_PPP": "PPP on the host port", "NET_TCP": "TCP", "NET_HTTP": "HTTP status server",
	"NET_HTTP_GZIP": "gzip for HTTP", "NET_WEBCTL": "web control UI", "NET_RIGCTL": "rigctld",
	"SNMP": "SNMP", "TFTP": "TFTP", "TFTP_IDDB": "TFTP ID database upload", "MDNS": "mDNS",
	"DMR_EMERGENCY": "DMR emergency (MANDATORY)", "CRASH_REPORT": "crash report over DMR data (safety)",
	"DMR_DATA_CORE": "DMR data core", "DEBUG_MEM": "debug link memory reads", "GPS_SKY": "GPS sky view",
	"CPS_FAST": "fast CPS transfer", "FONT_BIG": "big font", "DIAG": "Diagnostics screen",
}
FIELDS = ["flash_text", "flash_rodata", "flash_ramfunc_load", "flash_data_load", "flash_used", "flash_free",
          "flash_percent", "ram_vectors", "ram_ramfunc", "ram_lo", "ram_data", "ram_bss", "ram_heap", "ram_used",
          "ram_free", "ram_percent", "modem_bss_used"]


def n(v):
	return "" if v is None else f"{v:,}"


def d(v):
	if v is None:
		return ""
	return f"{v:+,}".replace("-", "−")


def load(p, default=None):
	return json.load(open(p)) if os.path.exists(p) else default


def lost_of(row):
	return [LOST.get(s, s) for s in row.get("turned_off", [])]


def target_eval(s):
	out = []
	for name, ram, fl in TARGETS:
		out.append({"target": name, "ram_max": ram, "flash_max": fl, "ram_ok": s["ram_percent"] <= ram,
		            "flash_ok": s["flash_percent"] <= fl})
	out.append({"target": "Absolute stretch", "ram_free_min": ABS_STRETCH[0], "flash_free_min": ABS_STRETCH[1],
	            "ram_ok": s["ram_free"] >= ABS_STRETCH[0], "flash_ok": s["flash_free"] >= ABS_STRETCH[1]})
	return out


def interactions(by):
	res = []
	for b, parts in BUNDLES.items():
		rb = by.get(b)
		if not rb or "summary" not in rb or any("summary" not in by.get(p, {}) for p in parts):
			res.append({"bundle": b, "parts": parts, "status": "NOT TESTED"})
			continue
		ref = "vs_b00"
		sf = sum(by[p][ref]["flash_used"] for p in parts)
		sr = sum(by[p][ref]["ram_used"] for p in parts)
		res.append({"bundle": b, "parts": parts, "status": "MEASURED", "bundle_flash": rb[ref]["flash_used"],
		            "bundle_ram": rb[ref]["ram_used"], "sum_flash": sf, "sum_ram": sr,
		            "interaction_flash": rb[ref]["flash_used"] - sf, "interaction_ram": rb[ref]["ram_used"] - sr})
	return res


def budgets(bud, by):
	items = {i["id"]: dict(i) for i in bud["items"]}
	e = items.get("E")
	if e:
		r21, r21l = by.get("B21", {}), by.get("B21L", {})
		if "vs_b00" in r21:
			e["flash"], e["ram"] = r21["vs_b00"]["flash_used"], r21["vs_b00"]["ram_used"]
		if "vs_base" in r21l:
			e["flash_lean"], e["ram_lean"] = r21l["vs_base"]["flash_used"], r21l["vs_base"]["ram_used"]
		if e["flash"] is None:
			e["label"] = "NOT TESTED"
	out = {"items": list(items.values()), "scenarios": {}}
	for sc, ids in bud["scenarios"].items():
		per = {}
		for bid, prof in PROFILES.items():
			s = by.get(bid, {}).get("summary")
			if not s:
				continue
			lean = bid != "B00"
			fl = ra = 0
			for i in ids:
				it = items[i]
				f = it.get("flash_lean") if lean and it.get("flash_lean") is not None else it.get("flash")
				r = it.get("ram_lean") if lean and it.get("ram_lean") is not None else it.get("ram")
				fl += f or 0
				ra += r or 0
			per[prof] = {"flash_needed": fl, "ram_needed": ra, "flash_free": s["flash_free"], "ram_free": s["ram_free"],
			             "flash_left": s["flash_free"] - fl, "ram_left": s["ram_free"] - ra,
			             "fits": s["flash_free"] - fl >= 0 and s["ram_free"] - ra >= 0}
		out["scenarios"][sc] = {"items": ids, "profiles": per}
	return out


def top(analysis, region, k=100):
	objs = [o for o in analysis["objects"] if o["region"] == region]
	objs.sort(key=lambda o: -o["size"])
	return [{"symbol": o.get("symbol") or "", "object": o["object"], "section": o["section"], "size": o["size"],
	         "group": o["group"], "categories": o.get("categories", [])} for o in objs[:k]]


def write_csv(p, rows, keys):
	with open(p, "w", newline="") as f:
		w = csv.writer(f)
		w.writerow(keys)
		for r in rows:
			w.writerow([r.get(k) if not isinstance(r.get(k), list) else " ".join(map(str, r.get(k))) for k in keys])


def matrix_md(m, inter, tg, menus, reg):
	rows = m["rows"]
	L = ["<!-- SPDX-License-Identifier: MIT -->",
	     "<!-- Generated by tools/memory/make_reports.py from firmware/_work/memory/matrix.json. Do not edit by hand. -->",
	     "# Build matrix (Phase 15A)", "",
	     "Every row was built from the pinned RadioFoundry tree (PR 1593) with all M17Link overlays, `csky-elf-gcc "
	     "14.2.0`, `-Os`, LTO and `--gc-sections`, by `tools/memory/build_matrix.sh`. All rows use one **measurement "
	     "identity**, `RFOUNDRY_GIT_TIME=1797270058`, the commit time of the physically verified image 8636788. So B00 "
	     "reproduces that image bit for bit, and rows differ only by their switches. These SHA256 values identify "
	     "measurement builds, **not** candidate artifacts. The candidates are in [HANDOFF.md](HANDOFF.md).", "",
	     "FLASH = `.text + .rodata + .ramfunc load + .data load` of the 901,120 B application region. RAM = the "
	     "highest used address of the 211,456 B RAM region, so it includes the 33,152 B FreeRTOS heap that holds "
	     "every task stack. Each row's analysis reconciles sections, input objects, fills and region use with the "
	     "linker map and `csky-elf-size` (column *acct*).", "",
	     "Status: **MEASURED** built and measured; **BUILD FAILED** did not link; **NOT TESTED** not built; "
	     "**UNAVAILABLE** no switch exists.", ""]
	meta0 = next((r.get("meta") for r in rows if r.get("meta")), {}) or {}
	L += ["| Identity | Value |", "|---|---|",
	      f"| Repository commit measured | `{meta0.get('repo_commit', '?')}` |",
	      f"| RadioFoundry tree | `{meta0.get('radiofoundry_commit', '?')}` |",
	      f"| Compiler | {meta0.get('compiler', '?')} |",
	      "| Build command | `meta.json` of each row: `make BOARD=dm32 BUILD=build/mx-<ID> ... <profile vars> <row vars>` |",
	      ""]
	L += ["## 1. Summary", "",
	      "| ID | Kind | Status | Change (make variables) | FLASH | Δ vs B00 | RAM | Δ vs B00 | Δ FLASH vs base | Δ RAM vs base | "
	      "Least stack (B) | Warn | acct |",
	      "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
	for r in rows:
		s, v0, vb = r.get("summary", {}), r.get("vs_b00", {}), r.get("vs_base", {})
		ls = r.get("least_stack") or {}
		chg = f"`{r['extra']}`" if r["extra"] else (r["base"] if r["kind"] in ("profile", "baseline") else "")
		if r["id"] in PROFILES and r["id"] != "B00":
			chg = f"profile `{r['base']}`"
		fl = f"{n(s.get('flash_used'))} ({s.get('flash_percent')} %)" if s else ""
		ra = f"{n(s.get('ram_used'))} ({s.get('ram_percent')} %)" if s else ""
		vbf = d(vb.get("flash_used")) if r["base"] != "m17link-integration" and vb else ""
		vbr = d(vb.get("ram_used")) if r["base"] != "m17link-integration" and vb else ""
		L.append(f"| {r['id']} | {r['kind']} | {r['status']} | {chg} | {fl} | {d(v0.get('flash_used')) if v0 else ''} | "
		         f"{ra} | {d(v0.get('ram_used')) if v0 else ''} | {vbf} | {vbr} | "
		         f"{(ls.get('task', '') + ' ' + str(ls.get('free', ''))).strip()} | "
		         f"{len(r.get('warnings', [])) if r['status'] == 'MEASURED' else ''} | "
		         f"{'OK' if r.get('accounting_ok') else ('' if r['status'] != 'MEASURED' else 'NO')} |")
	L += ["", "*Δ vs base* is against the row's own profile: experiments on `m17link-lean` against B18, on "
	      "`m17link-lean-net` against B19.", ""]
	L += ["## 2. Sections and regions (bytes)", "",
	      "| ID | .text | .rodata | .ramfunc | .data | .ram_lo | .bss | heap | MODEM_BSS | FLASH free | RAM free |",
	      "|---|---|---|---|---|---|---|---|---|---|---|"]
	for r in rows:
		s = r.get("summary")
		if not s:
			continue
		L.append(f"| {r['id']} | {n(s['flash_text'])} | {n(s['flash_rodata'])} | {n(s['ram_ramfunc'])} | "
		         f"{n(s['ram_data'])} | {n(s['ram_lo'])} | {n(s['ram_bss'])} | {n(s['ram_heap'])} | "
		         f"{n(s['modem_bss_used'])} / {n(s['modem_bss_length'])} | {n(s['flash_free'])} | {n(s['ram_free'])} |")
	L += ["", "## 3. Bundles and interactions", "",
	      "A bundle is reported as a bundle. *Interaction* = the bundle's change minus the sum of its parts' "
	      "changes (all vs B00). A negative interaction means the bundle saves more than its parts: code shared by "
	      "several services drops only when all of them are off.", "",
	      "| Bundle | Parts | ΔFLASH bundle | ΔFLASH sum of parts | Interaction | ΔRAM bundle | ΔRAM sum | Interaction |",
	      "|---|---|---|---|---|---|---|---|"]
	for i in inter:
		if i["status"] != "MEASURED":
			L.append(f"| {i['bundle']} | {', '.join(i['parts'])} | NOT TESTED | | | | | |")
			continue
		L.append(f"| {i['bundle']} | {', '.join(i['parts'])} | {d(i['bundle_flash'])} | {d(i['sum_flash'])} | "
		         f"{d(i['interaction_flash'])} | {d(i['bundle_ram'])} | {d(i['sum_ram'])} | {d(i['interaction_ram'])} |")
	L += ["", "B18 and B19 overlap their parts (B15 already contains B10-B14, and B09's parts share helpers), "
	      "so their sum of parts double-counts. Read those two lines only as a check that nothing unexpected was "
	      "added.", ""]
	L += ["## 4. Targets", "", "| Profile | RAM % | FLASH % | Free RAM | Free FLASH | Target A (≤82/≤78) | "
	      "Target B (≤80/≤75) | Stretch (≤75/≤65) | Absolute stretch (≥50 KiB / ≥300 KiB free) |",
	      "|---|---|---|---|---|---|---|---|---|"]
	for prof, t in tg.items():
		s = t["summary"]

		def ok(e):
			return ("RAM ✔" if e["ram_ok"] else "RAM ✘") + " " + ("FLASH ✔" if e["flash_ok"] else "FLASH ✘")
		L.append(f"| {prof} | {s['ram_percent']} | {s['flash_percent']} | {n(s['ram_free'])} | {n(s['flash_free'])} | "
		         + " | ".join(ok(e) for e in t["eval"]) + " |")
	L += ["", "## 5. Per-row detail", ""]
	for r in rows:
		L.append(f"### {r['id']}: {r['description']}")
		L.append("")
		meta = r.get("meta") or {}
		L.append(f"- Status: **{r['status']}**. Profile: `{r['base']}`. Kind: {r['kind']}.")
		if r["extra"]:
			L.append(f"- Row variables: `{r['extra']}`")
		if r.get("turned_off"):
			L.append(f"- Switches off vs B00 (resolved by make): {', '.join('`' + x + '`' for x in r['turned_off'])}")
		if r.get("turned_on"):
			L.append(f"- Switches on vs B00: {', '.join('`' + x + '`' for x in r['turned_on'])}")
		if r.get("turned_off"):
			L.append(f"- Lost capabilities: {', '.join(lost_of(r))}")
		if r.get("sha256"):
			L.append(f"- SHA256 (measurement identity): `{r['sha256']}`")
		if meta.get("command"):
			L.append(f"- Command: `{meta['command'].strip()}`")
		L.append(f"- Warnings: {len(r.get('warnings', []))}; errors: {len(r.get('errors', []))}")
		for w in r.get("errors", [])[:5]:
			L.append(f"  - `{w.strip()[:200]}`")
		if r.get("stacks"):
			L.append("- Static stacks (free bytes): " + ", ".join(f"{t['task']} {t['free']}" for t in r["stacks"]))
		tests = (reg or {}).get(r["id"])
		L.append(f"- Tests: {tests if tests else 'build, link, image and stack checks only (see REGRESSION_REPORT.md)'}")
		L.append("")
	if menus:
		L += ["## 6. Menu audit", "", "| Image | Screens | \"not in this build\" rows |", "|---|---|---|"]
		for k, v in menus.items():
			L.append(f"| {k} | {v.get('screens', '')} | {v.get('na_rows', '')} |")
		L.append("")
	return "\n".join(L) + "\n"


CSS = """
:root{--bg:#121212;--s1:#191919;--s2:#222;--line:#333;--t1:#efefef;--t2:#9c9c9c;--blue:#338ced;--orange:#e76624;
--good:#0aac23;--warn:#fbb315;--serious:#f18a59;--crit:#dc3c3d;--mono:ui-monospace,SFMono-Regular,Consolas,monospace}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--t1);font:14px/1.45 system-ui,-apple-system,
"Segoe UI",Roboto,Arial,sans-serif}header{padding:18px 24px;border-bottom:1px solid var(--line);background:var(--s1)}
h1{margin:0;font-size:20px}h2{font-size:16px;margin:22px 0 8px}.sub{color:var(--t2)}nav{display:flex;flex-wrap:wrap;
gap:6px;padding:10px 24px;background:var(--s1);border-bottom:1px solid var(--line);position:sticky;top:0;z-index:2}
nav button,.btn{background:var(--s2);color:var(--t1);border:1px solid var(--line);border-radius:6px;padding:6px 12px;
cursor:pointer;font:inherit}nav button.on{border-color:var(--blue);color:#fff}main{padding:16px 24px;max-width:1500px}
section{display:none}section.on{display:block}table{border-collapse:collapse;width:100%;margin:6px 0 14px;
font-size:12.5px}th,td{border-bottom:1px solid var(--line);padding:4px 8px;text-align:left;vertical-align:top}
th{color:var(--t2);font-weight:600;cursor:pointer;position:sticky;top:46px;background:var(--s1)}td.num,th.num{
text-align:right;font-family:var(--mono)}.tag{display:inline-block;padding:1px 7px;border-radius:9px;font-size:11px;
font-weight:600;border:1px solid}.MEASURED{color:var(--good);border-color:var(--good)}.ESTIMATED,.MIXED{
color:var(--warn);border-color:var(--warn)}.NOT{color:var(--t2);border-color:var(--t2)}.FAILED{color:var(--crit);
border-color:var(--crit)}.UNAVAILABLE{color:var(--serious);border-color:var(--serious)}.POLICY{color:var(--blue);
border-color:var(--blue)}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:12px}
.card{background:var(--s1);border:1px solid var(--line);border-radius:8px;padding:12px 14px}.card .big{font-size:24px;
font-family:var(--mono)}.bar{position:relative;height:16px;background:var(--s2);border-radius:4px;margin:4px 0 2px;
overflow:hidden}.bar i{position:absolute;left:0;top:0;bottom:0;background:var(--blue);border-radius:0 4px 4px 0}
.bar b{position:absolute;top:-2px;bottom:-2px;width:2px;background:var(--t1)}.bar.ram i{background:var(--orange)}
.hb{display:flex;align-items:center;gap:8px;margin:3px 0}.hb span.l{width:210px;flex:none;overflow:hidden;
text-overflow:ellipsis;white-space:nowrap;color:var(--t2)}.hb .bar{flex:1;margin:0}.hb span.v{width:90px;
text-align:right;font-family:var(--mono)}.ok{color:var(--good)}.no{color:var(--crit)}.ctl{display:flex;gap:8px;
flex-wrap:wrap;align-items:center;margin:8px 0}input,select{background:var(--s2);color:var(--t1);
border:1px solid var(--line);border-radius:6px;padding:5px 8px;font:inherit}.mono{font-family:var(--mono)}
.he{direction:rtl;text-align:right;font-size:15px}.he table{direction:rtl}.he td,.he th{text-align:right}
.note{color:var(--t2);font-size:12.5px}#tip{position:fixed;pointer-events:none;background:#000;color:#fff;
border:1px solid var(--line);padding:4px 8px;border-radius:4px;font-size:12px;display:none;z-index:9}
"""

JS = r"""
const D=JSON.parse(document.getElementById('data').textContent);
const $=(s,e=document)=>e.querySelector(s), fmt=v=>v==null?'':Number(v).toLocaleString('en-US'),
 sg=v=>v==null?'':(v>0?'+':'')+Number(v).toLocaleString('en-US');
function tag(s){const c=s.split(' ').pop();return `<span class="tag ${c=='TESTED'?'NOT':c}">${s}</span>`}
document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>{document.querySelectorAll('nav button,section')
 .forEach(x=>x.classList.remove('on'));b.classList.add('on');$('#'+b.dataset.s).classList.add('on')});
const tip=$('#tip');document.addEventListener('mousemove',e=>{const t=e.target.closest('[data-tip]');
 if(t){tip.style.display='block';tip.textContent=t.dataset.tip;tip.style.left=(e.clientX+12)+'px';
 tip.style.top=(e.clientY+12)+'px'}else tip.style.display='none'});
function sortable(t){t.querySelectorAll('th').forEach((th,i)=>th.onclick=()=>{const tb=t.tBodies[0],
 rs=[...tb.rows],asc=th.dataset.o!='a';th.dataset.o=asc?'a':'d';rs.sort((a,b)=>{let x=a.cells[i].dataset.v??
 a.cells[i].textContent,y=b.cells[i].dataset.v??b.cells[i].textContent;const nx=parseFloat(x),ny=parseFloat(y);
 if(!isNaN(nx)&&!isNaN(ny)){x=nx;y=ny}return(x>y?1:x<y?-1:0)*(asc?1:-1)});rs.forEach(r=>tb.appendChild(r))})}
function td(v,num){return num?`<td class="num" data-v="${v??''}">${typeof v=='number'?fmt(v):(v??'')}</td>`:`<td>${v??''}</td>`}
function dl(name,text,type){const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([text],{type}));
 a.download=name;a.click()}
function toCSV(rows,keys){const q=v=>{v=v==null?'':Array.isArray(v)?v.join(' '):String(v);
 return /[",\n]/.test(v)?'"'+v.replace(/"/g,'""')+'"':v};return[keys.join(','),...rows.map(r=>keys.map(k=>q(r[k])).join(','))].join('\n')}
// overview
(function(){const P=D.profiles,L=D.limits;let h='';for(const [id,p] of Object.entries(P)){const s=p.summary;
 h+=`<div class="card"><div class="sub">${id} · ${p.name}</div>
 <div>FLASH <span class="big">${s.flash_percent}%</span> <span class="sub">${fmt(s.flash_used)} / ${fmt(L.flash)} B</span></div>
 <div class="bar" data-tip="FLASH ${fmt(s.flash_used)} B; free ${fmt(s.flash_free)} B"><i style="width:${s.flash_percent}%"></i>
 <b style="left:75%" title="Target B 75%"></b></div>
 <div>RAM <span class="big">${s.ram_percent}%</span> <span class="sub">${fmt(s.ram_used)} / ${fmt(L.ram)} B</span></div>
 <div class="bar ram" data-tip="RAM ${fmt(s.ram_used)} B; free ${fmt(s.ram_free)} B"><i style="width:${s.ram_percent}%"></i>
 <b style="left:80%"></b></div>
 <div class="sub">vs integration: FLASH ${sg(p.vs_b00?.flash_used)} B, RAM ${sg(p.vs_b00?.ram_used)} B · ${tag('MEASURED')}</div>
 <div class="sub mono" style="font-size:11px">sha256 ${p.sha256.slice(0,16)}… (measurement identity)</div></div>`}
 $('#cards').innerHTML=h;
 let t='<table><thead><tr><th>Profile</th>'+D.targets_cols.map(c=>`<th>${c}</th>`).join('')+'</tr></thead><tbody>';
 for(const [prof,tv] of Object.entries(D.targets)){t+=`<tr><td>${prof}</td>`+tv.eval.map(e=>`<td>
 <span class="${e.ram_ok?'ok':'no'}">RAM ${e.ram_ok?'✔':'✘'}</span> <span class="${e.flash_ok?'ok':'no'}">FLASH ${e.flash_ok?'✔':'✘'}</span></td>`).join('')+'</tr>'}
 $('#targets').innerHTML=t+'</tbody></table>';$('#rec').innerHTML=D.recommendation})();
// matrix
(function(){const keys=['id','kind','status','description','extra','flash_used','d_flash','ram_used','d_ram','d_flash_base',
 'd_ram_base','least','warnings','lost'];const R=D.rows;function draw(){const f=$('#mf').value.toLowerCase(),
 k=$('#mk').value;let h='<table id="mt"><thead><tr><th>ID</th><th>Kind</th><th>Status</th><th>Change</th>'+
 '<th class="num">FLASH</th><th class="num">Δ FLASH vs B00</th><th class="num">RAM</th><th class="num">Δ RAM vs B00</th>'+
 '<th class="num">Δ FLASH vs base</th><th class="num">Δ RAM vs base</th><th>Least stack</th><th class="num">Warn</th>'+
 '<th>Lost capabilities</th></tr></thead><tbody>';for(const r of R){if(k&&r.kind!=k)continue;
 if(f&&!JSON.stringify(r).toLowerCase().includes(f))continue;h+=`<tr><td>${r.id}</td><td>${r.kind}</td><td>${tag(r.status)}</td>
 <td><span data-tip="${r.description}">${r.extra||r.description}</span></td>${td(r.flash_used,1)}${td(r.d_flash,1)}${td(r.ram_used,1)}
 ${td(r.d_ram,1)}${td(r.d_flash_base,1)}${td(r.d_ram_base,1)}<td>${r.least}</td>${td(r.warnings,1)}<td>${(r.lost||[]).join(', ')}</td></tr>`}
 $('#mx').innerHTML=h+'</tbody></table>';sortable($('#mt'))}$('#mf').oninput=draw;$('#mk').onchange=draw;draw();
 $('#xcsv').onclick=()=>dl('m17link_memory_matrix.csv',toCSV(R,keys),'text/csv');
 $('#xjson').onclick=()=>dl('m17link_memory_matrix.json',JSON.stringify(D,null,1),'application/json');
 let h='<table><thead><tr><th>Bundle</th><th>Parts</th><th class="num">Δ FLASH</th><th class="num">Sum of parts</th>'+
 '<th class="num">Interaction</th><th class="num">Δ RAM</th><th class="num">Sum of parts</th><th class="num">Interaction</th></tr></thead><tbody>';
 for(const i of D.interactions)h+=`<tr><td>${i.bundle}</td><td>${i.parts.join(', ')}</td>${td(i.bundle_flash,1)}${td(i.sum_flash,1)}
 ${td(i.interaction_flash,1)}${td(i.bundle_ram,1)}${td(i.sum_ram,1)}${td(i.interaction_ram,1)}</tr>`;$('#inter').innerHTML=h+'</tbody></table>'})();
// symbols
(function(){function draw(){const p=$('#sp').value,reg=$('#sr').value,f=$('#sf').value.toLowerCase(),
 L=D.profiles[p]['top_'+reg.toLowerCase()];let h='<table id="st"><thead><tr><th class="num">#</th><th class="num">Bytes</th>'+
 '<th>Symbol</th><th>Object</th><th>Section</th><th>Subsystem</th></tr></thead><tbody>';L.forEach((o,i)=>{
 if(f&&!(o.symbol+o.object+o.group).toLowerCase().includes(f))return;h+=`<tr>${td(i+1,1)}${td(o.size,1)}<td class="mono">${o.symbol}</td>
 <td class="mono">${o.object}</td><td>${o.section}</td><td>${o.group}</td></tr>`});$('#syms').innerHTML=h+'</tbody></table>';
 sortable($('#st'))}['#sp','#sr'].forEach(s=>$(s).onchange=draw);$('#sf').oninput=draw;draw()})();
// subsystems
(function(){function draw(){const p=$('#gp').value,m=$('#gm').value,G=D.profiles[p].groups,B=D.profiles.B00.groups;
 const e=Object.entries(G).filter(([k,v])=>v[m]>0).sort((a,b)=>b[1][m]-a[1][m]),mx=Math.max(...e.map(x=>x[1][m]),1);
 $('#groups').innerHTML=e.map(([k,v])=>`<div class="hb"><span class="l">${k}</span><div class="bar ${m=='ram'?'ram':''}"
 data-tip="${k}: ${fmt(v[m])} B (integration ${fmt(B[k]?.[m])} B)"><i style="width:${100*v[m]/mx}%"></i></div>
 <span class="v">${fmt(v[m])}</span><span class="v sub">${p=='B00'?'':sg(v[m]-(B[k]?.[m]||0))}</span></div>`).join('')}
 $('#gp').onchange=draw;$('#gm').onchange=draw;draw()})();
// stacks
(function(){const T=D.profiles.B00.stacks;let h='<table id="skt"><thead><tr><th>Task</th><th class="num">Stack</th>'+
 Object.keys(D.profiles).map(p=>`<th class="num">Free ${p}</th>`).join('')+'<th>Deepest path entry</th></tr></thead><tbody>';
 for(const t of T){h+=`<tr><td>${t.task}</td>${td(t.stack,1)}`+Object.values(D.profiles).map(p=>{const x=p.stacks.find(s=>s.task==t.task);
 const v=x?x.free:null;return `<td class="num ${v!=null&&v<128?'no':''}" data-v="${v??''}">${fmt(v)}${v!=null&&v<128?' ⚠':''}</td>`}).join('')+
 `<td class="mono">${t.where}</td></tr>`}$('#stacks').innerHTML=h+'</tbody></table>';sortable($('#skt'))})();
// regions
(function(){let h='<table><thead><tr><th>Profile</th><th>Region</th><th class="num">Origin</th><th class="num">Length</th>'+
 '<th class="num">Used</th><th class="num">Free</th><th class="num">%</th></tr></thead><tbody>';for(const [id,p] of Object.entries(D.profiles))
 for(const [r,v] of Object.entries(p.regions))h+=`<tr><td>${id}</td><td>${r}</td><td class="num">0x${v.origin.toString(16)}</td>
 ${td(v.length,1)}${td(v.used,1)}${td(v.free,1)}${td(v.percent,1)}</tr>`;h+='</tbody></table>';
 h+='<h2>Sections</h2><table><thead><tr><th>Profile</th><th>Section</th><th>Region</th><th class="num">Size</th>'+
 '<th class="num">Fill</th><th class="num">Strings merged away</th></tr></thead><tbody>';for(const [id,p] of Object.entries(D.profiles))
 for(const s of p.sections)h+=`<tr><td>${id}</td><td class="mono">${s.name}</td><td>${s.region}</td>${td(s.size,1)}${td(s.fill_and_align,1)}${td(s.merged_away,1)}</tr>`;
 $('#regions').innerHTML=h+'</tbody></table>'})();
// budgets
(function(){let h='<table><thead><tr><th>ID</th><th>Item</th><th>Label</th><th class="num">FLASH</th><th class="num">RAM</th>'+
 '<th class="num">Stack</th><th>Basis</th></tr></thead><tbody>';for(const i of D.budgets.items)h+=`<tr><td>${i.id}</td><td>${i.name}</td>
 <td>${tag(i.label)}</td>${td(i.flash,1)}${td(i.ram,1)}${td(i.stack,1)}<td class="note">${i.basis}</td></tr>`;h+='</tbody></table>';
 for(const [sc,v] of Object.entries(D.budgets.scenarios)){h+=`<h2>${sc} <span class="sub">(${v.items.join(', ')})</span></h2>
 <table><thead><tr><th>Profile</th><th class="num">FLASH needed</th><th class="num">FLASH free now</th><th class="num">FLASH left</th>
 <th class="num">RAM needed</th><th class="num">RAM free now</th><th class="num">RAM left</th><th>Fits?</th></tr></thead><tbody>`;
 for(const [p,x] of Object.entries(v.profiles))h+=`<tr><td>${p}</td>${td(x.flash_needed,1)}${td(x.flash_free,1)}${td(x.flash_left,1)}
 ${td(x.ram_needed,1)}${td(x.ram_free,1)}${td(x.ram_left,1)}<td class="${x.fits?'ok':'no'}">${x.fits?'✔ yes':'✘ no'}</td></tr>`;h+='</tbody></table>'}
 $('#budgets').innerHTML=h})();
$('#limits').innerHTML='<ul>'+D.known_limitations.map(x=>`<li>${x}</li>`).join('')+'</ul>';
"""


def dashboard(data, he_html):
	tcols = ["Target A (RAM ≤82 %, FLASH ≤78 %)", "Target B (≤80 %, ≤75 %)", "Stretch (≤75 %, ≤65 %)",
	         "Absolute stretch (≥50 KiB, ≥300 KiB free)"]
	data["targets_cols"] = tcols
	blob = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
	opts = "".join(f'<option value="{k}">{k} {html.escape(v["name"])}</option>' for k, v in data["profiles"].items())
	return f"""<!DOCTYPE html>
<!-- SPDX-License-Identifier: MIT -->
<!-- Generated by tools/memory/make_reports.py. Offline: no server, no network, no external files. -->
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>M17Link firmware memory dashboard (Phase 15A)</title><style>{CSS}</style></head><body>
<header><h1>M17Link firmware memory dashboard <span class="sub">Phase 15A · DM32 (HRC7000, C-SKY CK803S)</span></h1>
<div class="sub">Generated from measured builds. Labels: {''.join(
		f'<span class="tag {c}">{t}</span> ' for c, t in [("MEASURED", "MEASURED"), ("ESTIMATED", "ESTIMATED"),
		                                                 ("NOT", "NOT TESTED"), ("FAILED", "BUILD FAILED"),
		                                                 ("UNAVAILABLE", "UNAVAILABLE")])}</div></header>
<nav><button class="on" data-s="ov">Overview</button><button data-s="mxs">Feature matrix</button>
<button data-s="sy">Largest symbols</button><button data-s="gr">Subsystems</button><button data-s="sk">Stacks</button>
<button data-s="rg">Regions</button><button data-s="bu">Future budgets</button><button data-s="li">Known limitations</button>
<button data-s="he">תקציר בעברית</button>
<span style="flex:1"></span><button class="btn" id="xcsv">Export CSV</button><button class="btn" id="xjson">Export JSON</button></nav>
<main>
<section id="ov" class="on"><h2>Profiles</h2><div class="cards" id="cards"></div>
<p class="note">Bars: share of the 880 KB application flash (blue) and the 206.5 KB RAM region (orange). The white
tick marks Target B (FLASH 75 %, RAM 80 %). RAM includes the 33,152 B FreeRTOS heap with every task stack.</p>
<h2>Targets</h2><div id="targets"></div><h2>Recommended profile</h2><div id="rec"></div></section>
<section id="mxs"><h2>Feature matrix (B00-B21)</h2><div class="ctl"><input id="mf" placeholder="filter: id, switch, text">
<select id="mk"><option value="">all kinds</option><option>baseline</option><option>single</option><option>bundle</option>
<option>profile</option><option>experiment</option><option>none</option></select><span class="note">Click a column to sort.
Δ in bytes; negative is a saving.</span></div><div id="mx"></div><h2>Bundles and interactions</h2><div id="inter"></div></section>
<section id="sy"><h2>Largest symbols (top 100)</h2><div class="ctl"><select id="sp">{opts}</select><select id="sr">
<option>RAM</option><option>FLASH</option></select><input id="sf" placeholder="filter"></div><div id="syms"></div></section>
<section id="gr"><h2>Subsystem breakdown</h2><div class="ctl"><select id="gp">{opts}</select><select id="gm">
<option value="flash">FLASH</option><option value="ram">RAM</option></select><span class="note">Right column: change vs
integration (B00).</span></div><div id="groups"></div></section>
<section id="sk"><h2>Static stack margins (make stack-check)</h2><p class="note">Free bytes at the deepest static path, after the checker's 68 B port
overhead and its 128 B safety margin. ⚠ marks headroom under 128 B beyond that margin. No stack size or priority was
changed in this phase.</p>
<div id="stacks"></div></section>
<section id="rg"><h2>Memory regions</h2><div id="regions"></div></section>
<section id="bu"><h2>Future feature budgets</h2><p class="note">Item L (the safety margin) is reserved in every scenario
and is never spent to make a scenario fit.</p><div id="budgets"></div></section>
<section id="li"><h2>Known limitations</h2><div id="limits"></div></section>
<section id="he" class="he">{he_html}</section>
</main><div id="tip"></div>
<script type="application/json" id="data">{blob}</script><script>{JS}</script></body></html>
"""


HE_SUMMARY = """<h2>תקציר מנהלים</h2>
<p>שלב 15A מוסיף שני פרופילי קושחה רזים לצד הפרופילים הקיימים, שלא שונו: <b>m17link-lean</b> (ללא IP על המכשיר) ו-<b>m17link-lean-net</b> (עם PPP ושרת HTTP לקריאה בלבד).
כל המספרים נמדדו בבנייה אמיתית עם אותו מהדר ואותה זהות בנייה.</p>
<table><thead><tr><th>פרופיל</th><th>Flash</th><th>RAM</th><th>חיסכון Flash</th><th>חיסכון RAM</th></tr></thead><tbody>{rows}</tbody></table>
<p>הוסרו בפרופיל הרזה: סורק הלהקה (Band Scope), התיבה המשולבת, שירותי DMR מתקדמים (SMS, ARS, LRRP, GPS, איתות, נדידה, פרטיות/AES, כינוי דובר) ושירותי הרשת האופציונליים.
נשמרו: M17 המלא (קול 3200/1600, מנות, הודעות, תשובות מהירות, עברית), כל האנלוגי (FM, שידור FM, תעופה AM), DMR בסיסי כולל חירום, GPS, KISS, DebugLink, CPS, וכל מנגנוני הבטיחות (TX guard, TX inhibit, watchdog, יומן קריסות).</p>
<p><b>יעדים:</b> {targets}</p>
<p><b>המלצה:</b> m17link-lean כפרופיל יומי למי שלא משתמש בממשק ה-HTTP; m17link-lean-net למי שצריך את תצוגות הסטטוס דרך PPP. שניהם עדיין לא נבדקו על חומרה.</p>
<p class="note">פירוט מלא: docs/memory/REPORT_HE.md</p>"""


def main():
	ap = argparse.ArgumentParser()
	ap.add_argument("--work", default=os.path.join(ROOT, "firmware/_work/memory"))
	ap.add_argument("--docs", default=os.path.join(ROOT, "docs/memory"))
	a = ap.parse_args()
	m = load(os.path.join(a.work, "matrix.json"))
	if not m:
		raise SystemExit("no matrix.json: run tools/memory/build_matrix.sh (or collect_matrix.py) first")
	by = {r["id"]: r for r in m["rows"]}
	bud = load(os.path.join(ROOT, "firmware/memory/budgets.json"))
	reg = load(os.path.join(ROOT, "firmware/memory/regression.json"), {})
	menus = load(os.path.join(a.work, "menus", "summary.json"), {})
	data_dir = os.path.join(a.docs, "data")
	os.makedirs(data_dir, exist_ok=True)

	inter = interactions(by)
	tg = {}
	profiles = {}
	for bid, name in PROFILES.items():
		r = by.get(bid)
		if not r or "summary" not in r:
			continue
		an = load(os.path.join(a.work, bid, "analysis.json"))
		tg[name] = {"summary": r["summary"], "eval": target_eval(r["summary"])}
		profiles[bid] = {"name": name, "summary": r["summary"], "vs_b00": r.get("vs_b00"), "sha256": r["sha256"],
		                 "groups": r["groups"], "stacks": r["stacks"], "regions": an["regions"],
		                 "sections": [{k: s[k] for k in ("name", "region", "size", "fill_and_align", "merged_away")}
		                              for s in an["sections"]],
		                 "top_ram": top(an, "RAM"), "top_flash": top(an, "FLASH")}
		for reg_name in ("RAM", "FLASH"):
			write_csv(os.path.join(data_dir, f"top_{reg_name.lower()}_{bid}.csv"), profiles[bid]["top_" + reg_name.lower()],
			          ["size", "symbol", "object", "section", "group", "categories"])
		write_csv(os.path.join(data_dir, f"groups_{bid}.csv"),
		          [dict(group=k, **v) for k, v in r["groups"].items()],
		          ["group", "flash", "text", "rodata", "data", "ram", "bss", "modem_ram"])
		write_csv(os.path.join(data_dir, f"stacks_{bid}.csv"), r["stacks"], ["task", "stack", "deepest", "free", "status", "where"])
	bd = budgets(bud, by)

	slim = []
	for r in m["rows"]:
		s, v0, vb = r.get("summary") or {}, r.get("vs_b00") or {}, r.get("vs_base") or {}
		ls = r.get("least_stack") or {}
		slim.append({"id": r["id"], "kind": r["kind"], "status": r["status"], "description": r["description"],
		             "base": r["base"], "extra": r["extra"], **{k: s.get(k) for k in FIELDS},
		             "d_flash": v0.get("flash_used"), "d_ram": v0.get("ram_used"),
		             "d_flash_base": vb.get("flash_used") if r["base"] != "m17link-integration" else None,
		             "d_ram_base": vb.get("ram_used") if r["base"] != "m17link-integration" else None,
		             "least": (f"{ls.get('task')} {ls.get('free')}" if ls else ""),
		             "warnings": len(r.get("warnings", [])) if r["status"] == "MEASURED" else None,
		             "errors": len(r.get("errors", [])), "accounting_ok": r.get("accounting_ok"),
		             "turned_off": r.get("turned_off", []), "turned_on": r.get("turned_on", []), "lost": lost_of(r),
		             "sha256": r.get("sha256"), "repo_commit": (r.get("meta") or {}).get("repo_commit"),
		             "compiler": (r.get("meta") or {}).get("compiler"), "command": (r.get("meta") or {}).get("command")})
	keys = list(slim[0].keys())
	write_csv(os.path.join(data_dir, "matrix.csv"), slim, keys)
	json.dump({"rows": slim, "interactions": inter}, open(os.path.join(data_dir, "matrix.json"), "w"), indent=1)
	json.dump(bd, open(os.path.join(data_dir, "budgets.json"), "w"), indent=1)
	json.dump(tg, open(os.path.join(data_dir, "targets.json"), "w"), indent=1)

	open(os.path.join(a.docs, "BUILD_MATRIX.md"), "w").write(matrix_md(m, inter, tg, menus, reg))

	known = load(os.path.join(ROOT, "firmware/memory/known_limitations.json"), [])
	rec = load(os.path.join(ROOT, "firmware/memory/recommendation.json"), {"html": ""})["html"]
	he_rows = ""
	for bid, p in profiles.items():
		s, v = p["summary"], p["vs_b00"] or {}
		he_rows += (f"<tr><td>{p['name']}</td><td>{s['flash_used']:,} ({s['flash_percent']}%)</td>"
		            f"<td>{s['ram_used']:,} ({s['ram_percent']}%)</td><td>{-v.get('flash_used', 0):,}</td>"
		            f"<td>{-v.get('ram_used', 0):,}</td></tr>")
	tparts = []
	for prof, t in tg.items():
		met = [e["target"] for e in t["eval"] if e["ram_ok"] and e["flash_ok"]]
		tparts.append(f"{prof}: {', '.join(met) if met else 'אף יעד לא הושג במלואו'}")
	he = HE_SUMMARY.format(rows=he_rows, targets="; ".join(tparts))
	data = {"profiles": profiles, "rows": slim, "interactions": inter, "targets": tg, "budgets": bd,
	        "limits": {"flash": 901120, "ram": 211456}, "known_limitations": known, "recommendation": rec}
	open(os.path.join(a.docs, "MEMORY_DASHBOARD.html"), "w").write(dashboard(data, he))
	print(f"{len(slim)} rows; profiles {', '.join(profiles)}; wrote {a.docs}/BUILD_MATRIX.md, MEMORY_DASHBOARD.html, data/")


if __name__ == "__main__":
	main()

# SPDX-License-Identifier: MIT
"""Build docs/phase22a/RESEARCH_DASHBOARD.html: one self-contained, offline page (no network, no external assets)
from the study results in research/audio-lab/results/*.json. Run after run_studies.py.

    python research/audio-lab/make_dashboard.py
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "research" / "audio-lab" / "results"
OUT = ROOT / "docs" / "phase22a" / "RESEARCH_DASHBOARD.html"


def load() -> dict:
    cmp_ = json.loads((RES / "codec_comparison.json").read_text("utf-8"))
    proc = json.loads((RES / "processing_study.json").read_text("utf-8"))
    bench = json.loads((RES / "benchmarks.json").read_text("utf-8"))
    store = json.loads((RES / "storage.json").read_text("utf-8"))
    rows = [{k: r.get(k) for k in ("item", "category", "input", "backend", "mode", "stoi", "lsd_db", "envelope_corr",
                                   "out_peak_dbfs", "out_clipping_pct")} for r in cmp_["rows"]]
    nat = []
    for r in bench["native"]["results"]:
        for op in ("init", "encode", "decode", "round_trip"):
            if op in r:
                s = r[op]
                nat.append({"impl": r["impl"], "mode": r["mode"], "op": op, **{k: s.get(k) for k in
                            ("mean_us", "median_us", "p95_us", "p99_us", "max_us")}})
    return {"evidence": cmp_["evidence"], "env": bench["native"].get("environment") or bench.get("environment"),
            "summary": cmp_["summary_speech"], "rows": rows, "proc": proc["summary"], "proc_backend": proc["backend"], "stages": proc["stages"],
            "native": nat, "storage": store["rows"]}


PAGE = r"""<!DOCTYPE html>
<html lang="en" dir="ltr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>Phase 22A – Codec 2 research dashboard</title>
<style>
.viz-root{color-scheme:dark;--surface-0:#111214;--surface-1:#191919;--line:#2c2d30;--text-primary:#efefef;
 --text-secondary:#9c9c9c;--series-1:#338ced;--series-2:#e76624;--div-pos:#338ced;--div-neg:#e76624;--grid:#2a2a2a}
*{box-sizing:border-box}
body{margin:0;background:var(--surface-0);color:var(--text-primary);font:14px/1.5 system-ui,"Segoe UI",Arial,sans-serif}
header{padding:20px 28px;border-bottom:1px solid var(--line);display:flex;gap:16px;align-items:center;flex-wrap:wrap}
h1{font-size:20px;margin:0;flex:1}
h2{font-size:16px;margin:0 0 4px}
.sub{color:var(--text-secondary);font-size:13px;margin:0 0 12px}
main{padding:20px 28px;display:grid;gap:20px;max-width:1200px;margin:auto}
section{background:var(--surface-1);border:1px solid var(--line);border-radius:10px;padding:18px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px}
.tile{border:1px solid var(--line);border-radius:8px;padding:12px}
.tile .v{font-size:26px;font-weight:600;direction:ltr;unicode-bidi:isolate}
.tile .l{color:var(--text-secondary);font-size:12px}
.badge{display:inline-block;border:1px solid var(--line);border-radius:999px;padding:2px 10px;font-size:12px;color:var(--text-secondary)}
button{background:transparent;color:var(--text-primary);border:1px solid var(--line);border-radius:6px;padding:4px 10px;cursor:pointer;font:inherit}
button[aria-pressed=true]{border-color:var(--series-1);background:#1d2a3a}
.controls{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px;align-items:center}
.legend{display:flex;gap:16px;font-size:12px;color:var(--text-secondary);margin:4px 0 8px}
.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin-inline-end:6px;vertical-align:middle}
svg{direction:ltr;unicode-bidi:isolate}
svg text{fill:var(--text-secondary);font-size:11px}
svg .lbl{fill:var(--text-primary)}
table{border-collapse:collapse;width:100%;font-size:12.5px}
th,td{border-bottom:1px solid var(--line);padding:4px 8px;text-align:start}
td.n{text-align:end;font-variant-numeric:tabular-nums;direction:ltr;unicode-bidi:isolate}
th{color:var(--text-secondary);font-weight:500}
details summary{cursor:pointer;color:var(--text-secondary);font-size:12px;margin-top:8px}
#tip{position:fixed;pointer-events:none;background:#000c;border:1px solid var(--line);border-radius:6px;padding:6px 8px;font-size:12px;display:none;z-index:9}
.note{color:var(--text-secondary);font-size:12.5px}
.warn{border-inline-start:3px solid var(--series-2);padding-inline-start:10px}
.scroll{max-height:340px;overflow:auto}
</style>
</head>
<body class="viz-root">
<header>
 <h1 data-t="title">Phase 22A – Codec 2 research dashboard</h1>
 <span class="badge" data-t="evidence">Evidence: HOST · SYNTHETIC inputs unless marked · not the radio</span>
 <button id="lang">עברית</button>
</header>
<main>
<section>
 <h2 data-t="h_summary">Summary (mean over synthetic speech items)</h2>
 <p class="sub" data-t="s_summary">STOI estimates intelligibility (0–1, higher is better). It is not a quality score and does not replace listening.</p>
 <div class="tiles" id="tiles"></div>
</section>
<section>
 <h2 data-t="h_items">STOI per item: 3200 vs 1600</h2>
 <p class="sub" data-t="s_items">Each item encoded and decoded on this host; STOI against the input. codec2:* are Codec 2's own real-speech samples, used locally.</p>
 <div class="controls"><span data-t="backend">Backend</span> <span id="bk"></span></div>
 <div class="legend"><span><i class="sw" style="background:var(--series-1)"></i>Codec 2 3200</span><span><i class="sw" style="background:var(--series-2)"></i>Codec 2 1600</span></div>
 <div id="items"></div>
 <details><summary data-t="table">Table view</summary><div class="scroll" id="items-t"></div></details>
</section>
<section>
 <h2 data-t="h_proc">Pre-processing: mean change in STOI</h2>
 <p class="sub" data-t="s_proc">Mean over 8 synthetic items and both modes, __PBK__ backend. Right of zero helps, left hurts. "Worst" shows where a stage hurt most.</p>
 <div id="proc"></div>
 <details><summary data-t="table">Table view</summary><div id="proc-t"></div></details>
</section>
<section>
 <h2 data-t="h_bench">Native codec timing (x86-64 host, µs per frame)</h2>
 <p class="sub" data-t="s_bench">HOST-x86 only. Says nothing about the DM-32UV's C-SKY CPU; see CODEC_AUDIT.md for radio categories.</p>
 <div id="bench-t"></div>
</section>
<section>
 <h2 data-t="h_store">Voice message size (codec payload)</h2>
 <p class="sub" data-t="s_store">Exact arithmetic. RAM prototype pool: 6,144 B (15.36 s at 3200, 30.72 s at 1600).</p>
 <div id="store-t"></div>
</section>
<section class="note warn" data-t="limits">Limits: synthetic speech is not real speech; no Hebrew speech in the corpus; numbers are from a shared cloud host; nothing here was measured on the radio or over the air.</section>
</main>
<div id="tip"></div>
<script>
const D = __DATA__;
const HE = {title:"שלב 22A – לוח מחקר Codec 2", evidence:"ראיות: מחשב מארח · קלט סינתטי אלא אם צוין · לא הרדיו",
 h_summary:"סיכום (ממוצע על פריטי דיבור סינתטיים)", s_summary:"STOI מעריך מובנות (⁦0–1⁩, גבוה יותר עדיף). זה לא ציון איכות, ולא תחליף להאזנה.",
 h_items:"STOI לכל פריט: 3200 מול 1600", s_items:"כל פריט קודד ופוענח במחשב הזה; STOI מול הקלט. הפריטים ⁦codec2:*⁩ הם הקלטות הדיבור של פרויקט Codec 2, בשימוש מקומי.",
 backend:"מקודד", table:"תצוגת טבלה", h_proc:"עיבוד מקדים: שינוי ממוצע ב-STOI", s_proc:"ממוצע על 8 פריטים סינתטיים ושני המצבים, מקודד __PBK__. ימינה מאפס עוזר, שמאלה פוגע.",
 h_bench:"זמני קודק מקומיים (מחשב x86-64, מיקרו-שניות לפריים)", s_bench:"מחשב מארח בלבד. לא אומר דבר על מעבד C-SKY של DM-32UV.",
 h_store:"גודל הודעה קולית (מטען הקודק)", s_store:"חשבון מדויק. מאגר RAM של האב-טיפוס: 6,144 בתים (15.36 שניות ב-3200, 30.72 ב-1600).",
 limits:"מגבלות: דיבור סינתטי אינו דיבור אמיתי; אין דיבור עברי במאגר; המספרים ממחשב ענן משותף; שום דבר כאן לא נמדד ברדיו או בשידור."};
const EN = {}; document.querySelectorAll("[data-t]").forEach(e => EN[e.dataset.t] = e.textContent);
let lang = "en";
document.getElementById("lang").onclick = () => {
  lang = lang === "en" ? "he" : "en"; const T = lang === "he" ? HE : EN;
  document.documentElement.lang = lang; document.documentElement.dir = lang === "he" ? "rtl" : "ltr";
  document.querySelectorAll("[data-t]").forEach(e => { if (T[e.dataset.t]) e.textContent = T[e.dataset.t]; });
  document.getElementById("lang").textContent = lang === "he" ? "English" : "עברית";
};
const tip = document.getElementById("tip");
function hover(el, html) {
  el.addEventListener("mousemove", ev => { tip.innerHTML = html; tip.style.display = "block";
    tip.style.left = (ev.clientX + 12) + "px"; tip.style.top = (ev.clientY + 12) + "px"; });
  el.addEventListener("mouseleave", () => tip.style.display = "none");
}
const NS = "http://www.w3.org/2000/svg";
function el(tag, attrs, parent) { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); if (parent) parent.appendChild(e); return e; }
function f(v, d = 3) { return v == null ? "–" : Number(v).toFixed(d); }
function table(cols, rows) {
  return "<table><thead><tr>" + cols.map(c => "<th>" + c[0] + "</th>").join("") + "</tr></thead><tbody>" +
    rows.map(r => "<tr>" + cols.map(c => { const v = c[1](r); return typeof v === "number" ? "<td class=n>" + v + "</td>" : "<td>" + v + "</td>"; }).join("") + "</tr>").join("") + "</tbody></table>";
}
// tiles
(function () {
  const t = document.getElementById("tiles");
  D.summary.forEach(s => {
    t.insertAdjacentHTML("beforeend", `<div class="tile"><div class="l">${s.backend} · ${s.mode} bit/s</div><div class="v">${f(s.stoi)}</div><div class="l">STOI · LSD ${f(s.lsd_db, 2)} dB · env r ${f(s.envelope_corr)}</div></div>`);
  });
})();
// grouped horizontal bars
const backends = [...new Set(D.rows.map(r => r.backend))];
let bk = backends.includes("radio-fx") ? "radio-fx" : backends[0];
function drawItems() {
  const box = document.getElementById("items"); box.innerHTML = "";
  const rows = D.rows.filter(r => r.backend === bk && r.stoi != null);
  const items = [...new Set(rows.map(r => r.item))];
  const W = Math.min(box.clientWidth || 900, 1100), L = 150, R = 50, bh = 9, gap = 4, gh = bh * 2 + gap + 10;
  const H = items.length * gh + 24, x = v => L + v * (W - L - R);
  const svg = el("svg", {width: W, height: H, role: "img", "aria-label": "STOI per item"}, box);
  [0, .25, .5, .75, 1].forEach(v => { el("line", {x1: x(v), x2: x(v), y1: 0, y2: H - 18, stroke: "var(--grid)"}, svg);
    el("text", {x: x(v), y: H - 4, "text-anchor": "middle"}, svg).textContent = v; });
  items.forEach((it, i) => {
    const y0 = i * gh + 4;
    el("text", {x: L - 8, y: y0 + bh + 3, "text-anchor": "end", class: "lbl"}, svg).textContent = it;
    [3200, 1600].forEach((m, k) => {
      const r = rows.find(q => q.item === it && q.mode === m); if (!r) return;
      const y = y0 + k * (bh + gap), w = Math.max(0, x(r.stoi) - L);
      const g = el("g", {}, svg);
      el("path", {d: `M${L},${y}h${Math.max(0, w - 4)}a4,4 0 0 1 4,4v0a4,4 0 0 1 -4,4h${-Math.max(0, w - 4)}z`, fill: k ? "var(--series-2)" : "var(--series-1)"}, g);
      el("rect", {x: L, y: y - 1, width: W - L - R, height: bh + 2, fill: "transparent"}, g);
      el("text", {x: L + w + 6, y: y + bh - 1}, g).textContent = f(r.stoi, 2);
      hover(g, `<b>${it}</b> · ${m}<br>STOI ${f(r.stoi)}<br>LSD ${f(r.lsd_db, 2)} dB<br>peak ${f(r.out_peak_dbfs, 1)} dBFS<br>input ${r.input}`);
    });
  });
  document.getElementById("items-t").innerHTML = table([["item", r => r.item], ["input", r => r.input], ["mode", r => r.mode],
    ["STOI", r => f(r.stoi)], ["LSD dB", r => f(r.lsd_db, 2)], ["env r", r => f(r.envelope_corr)], ["peak dBFS", r => f(r.out_peak_dbfs, 1)],
    ["clip %", r => f(r.out_clipping_pct, 3)]], D.rows.filter(r => r.backend === bk));
}
(function () {
  const c = document.getElementById("bk");
  backends.forEach(b => { const btn = document.createElement("button"); btn.textContent = b; btn.setAttribute("aria-pressed", b === bk);
    btn.onclick = () => { bk = b; c.querySelectorAll("button").forEach(x => x.setAttribute("aria-pressed", x.textContent === bk)); drawItems(); }; c.appendChild(btn); });
  drawItems();
})();
// processing diverging bars
(function () {
  const box = document.getElementById("proc");
  const rows = D.proc, W = Math.min(box.clientWidth || 900, 1100), L = 150, R = 60, bh = 14, gh = 22;
  const m = Math.max(0.01, ...rows.map(r => Math.abs(r.mean_d_stoi))) * 1.15, mid = L + (W - L - R) / 2;
  const x = v => mid + v / m * (W - L - R) / 2, H = rows.length * gh + 24;
  const svg = el("svg", {width: W, height: H, role: "img", "aria-label": "mean STOI change"}, box);
  el("line", {x1: mid, x2: mid, y1: 0, y2: H - 18, stroke: "var(--text-secondary)"}, svg);
  [-m / 1.15, m / 1.15].forEach(v => el("text", {x: x(v), y: H - 4, "text-anchor": "middle"}, svg).textContent = (v > 0 ? "+" : "") + v.toFixed(3));
  rows.forEach((r, i) => {
    const y = i * gh + 4, g = el("g", {}, svg), v = r.mean_d_stoi;
    el("text", {x: L - 8, y: y + bh - 3, "text-anchor": "end", class: "lbl"}, g).textContent = r.config;
    const a = Math.min(x(0), x(v)), w = Math.abs(x(v) - x(0));
    el("rect", {x: a, y, width: Math.max(w, 1), height: bh, rx: 3, fill: v >= 0 ? "var(--div-pos)" : "var(--div-neg)"}, g);
    el("rect", {x: L, y: y - 2, width: W - L - R, height: bh + 4, fill: "transparent"}, g);
    el("text", {x: v >= 0 ? x(v) + 6 : x(v) - 6, y: y + bh - 3, "text-anchor": v >= 0 ? "start" : "end"}, g).textContent = (v > 0 ? "+" : "") + f(v, 4);
    hover(g, `<b>${r.config}</b><br>mean ΔSTOI ${f(v, 4)}<br>worst ${f(r.worst_d_stoi, 4)} (${r.worst_at})<br>mean ΔLSD ${f(r.mean_d_lsd, 3)} dB`);
  });
  document.getElementById("proc-t").innerHTML = table([["config", r => r.config], ["mean ΔSTOI", r => f(r.mean_d_stoi, 4)],
    ["worst ΔSTOI", r => f(r.worst_d_stoi, 4)], ["worst at", r => r.worst_at], ["mean ΔLSD dB", r => f(r.mean_d_lsd, 3)]], rows);
})();
document.getElementById("bench-t").innerHTML = table([["impl", r => r.impl === "fx" ? "radio-fx (c2fx / c2x1600)" : "reference"], ["mode", r => r.mode], ["op", r => r.op],
  ["mean", r => f(r.mean_us, 2)], ["median", r => f(r.median_us, 2)], ["p95", r => f(r.p95_us, 2)], ["p99", r => f(r.p99_us, 2)], ["max", r => f(r.max_us, 2)]], D.native);
document.getElementById("store-t").innerHTML = table([["s", r => r.seconds], ["PCM 8 kHz 16-bit B", r => r.pcm_8k_16bit.toLocaleString("en")],
  ["Codec 2 3200 B", r => r.codec2_3200.toLocaleString("en")], ["Codec 2 1600 B", r => r.codec2_1600.toLocaleString("en")],
  ["3200 frames", r => r.frames_3200], ["1600 frames", r => r.frames_1600]], D.storage);
</script>
</body>
</html>
"""


def main() -> None:
    d = load()
    data = json.dumps(d, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    OUT.write_text(PAGE.replace("__PBK__", d["proc_backend"]).replace("__DATA__", data), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size:,} B)")


if __name__ == "__main__":
    main()

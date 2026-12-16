#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 22C: the standalone offline audio dashboard (docs/phase22c/AUDIO_DASHBOARD.html).

One HTML file, no network, no script beyond the page itself: firmware cost per level (C-SKY BUILD), recording time
per mode (ARITHMETIC), playback peaks and clipping per synthetic input (HOST/SYNTHETIC, from
docs/development/ui-previews/phase22c/audio/results.json), the start-up click, and the test totals.

  python tools/audio-lab/scripts/make_phase22c_dashboard.py [--check]
"""
import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RES = ROOT / "docs" / "development" / "ui-previews" / "phase22c" / "audio" / "results.json"
OUT = ROOT / "docs" / "phase22c" / "AUDIO_DASHBOARD.html"

# C-SKY BUILD, m17link-lean, docs/phase22c/MEMORY_REPORT.md (base = the same tree without overlay 1300)
BASE = (643768, 164584)
LEVELS = [("0 disabled", 643968, 164584), ("1 level meter", 654476, 165096), ("2 recording", 659604, 173720),
          ("3 full", 659748, 173720)]
STACK = [("radio", 736, 716, 704), ("ui", 640, 640, 608), ("audio", 1620, 1620, 1588)]   # free L0, free L3, floor
TESTS = [("Glue, level 3, 1000 cycles", "3,968 checks"), ("Fuzz, 12,000 random operations per level", "8.3 M checks"),
         ("ASan + UBSan", "1.40 M checks"), ("Valgrind", "281 k checks, 0 errors"),
         ("m17VoiceAtestTest", "1,771 checks"), ("uiSim flows", "8"), ("Gallery shots with checks", "84"),
         ("Python tests (test_phase22c_atest.py)", "23")]


def bars(rows, unit, maxv=None, fmt="{:,}"):
    """Horizontal single-series bars: rows of (label, value, note). Thin bars, value labels in text ink."""
    maxv = maxv or max(v for _, v, _ in rows) or 1
    h, w, lw = 26, 700, 260
    svg = [f'<svg viewBox="0 0 {w} {len(rows) * h + 6}" role="img" class="chart" width="{w}">']
    for i, (lab, v, note) in enumerate(rows):
        y = i * h + 4
        bw = max(0.0, (w - lw - 140) * v / maxv)
        tip = html.escape(f"{lab}: {fmt.format(v)} {unit}" + (f" ({note})" if note else ""))
        svg.append(f'<g><title>{tip}</title><rect class="hit" x="0" y="{y - 2}" width="{w}" height="{h}"/>'
                   f'<text class="lab" x="{lw - 8}" y="{y + 14}" text-anchor="end">{html.escape(lab)}</text>'
                   f'<rect class="bar" x="{lw}" y="{y + 4}" width="{bw:.1f}" height="12" rx="4"/>'
                   f'<text class="val" x="{lw + bw + 6:.1f}" y="{y + 14}">{fmt.format(v)} {unit}'
                   f'{" · " + html.escape(note) if note else ""}</text></g>')
    svg.append("</svg>")
    return "".join(svg)


def table(head, rows):
    th = "".join(f"<th>{html.escape(h)}</th>" for h in head)
    tr = "".join("<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><tr>{th}</tr>{tr}</table>"


def build():
    res = json.loads(RES.read_text(encoding="utf-8"))
    cap = res["radio_capacity_ms"]
    titles = {"original_pcm16": "Original, 16-bit PCM", "original_alaw": "Original, A-law", "c3200": "Codec 2 3200",
              "c1600": "Codec 2 1600", "c1600_fix": "1600 with click fix"}
    S = []
    S.append("<h2>Firmware cost per level (Lean, C-SKY BUILD)</h2>")
    S.append("<h3>Flash added over the base</h3>" +
             bars([(l, f - BASE[0], "") for l, f, _ in LEVELS], "B"))
    S.append("<h3>RAM added over the base</h3>" + bars([(l, r - BASE[1], "") for l, _, r in LEVELS], "B"))
    S.append(table(["Level", "Flash B", "RAM B", "Flash %", "RAM %"],
                   [(l, f"{f:,}", f"{r:,}", f"{100 * f / 901120:.1f}", f"{100 * r / 211456:.1f}") for l, f, r in LEVELS]))
    S.append("<h3>Stack, bytes free (static worst case)</h3>" +
             table(["Task", "Level 0", "Levels 1-3", "Floor", "Result"],
                   [(t, a, b, fl, "pass" if b >= fl else "FAIL") for t, a, b, fl in STACK]))
    S.append("<h2>Recording time on the radio (8 KB pool, ARITHMETIC)</h2>")
    S.append(bars([(titles[k], cap[k] / 1000, "not offered, under 1 s" if cap[k] == 0 else "")
                   for k in titles], "s", 10, "{:.1f}"))
    S.append("<h2>Playback, synthetic inputs (HOST/SYNTHETIC)</h2>")
    rows = []
    for inp in res["inputs"]:
        for m in inp["report"]["modes"]:
            pk = "--" if m["out_peak_dbfs"] is None else f'{m["out_peak_dbfs"] + 0.0:.1f}'   # no "-0.0"
            rows.append((inp["title"], titles[m["mode"]], pk, m["out_clipped_samples"]))
    S.append("<h3>Clipped playback samples in 2.5 s (decoder overshoot)</h3>" +
             bars([(f'{i["title"].replace(" voice", "")}, {titles[m["mode"]]}', m["out_clipped_samples"], "")
                   for i in res["inputs"] if i["id"] in ("male_normal", "female_normal", "male_loud")
                   for m in i["report"]["modes"] if m["mode"] in ("c3200", "c1600")], "samples"))
    S.append(table(["Input", "Mode", "Output peak dBFS", "Clipped samples"], rows))
    sil = {m["mode"]: m["out_peak_dbfs"] for i in res["inputs"] if i["id"] == "silence" for m in i["report"]["modes"]}
    S.append("<h2>Start-up click on silence (HOST/SYNTHETIC)</h2>" +
             table(["Mode", "Output peak dBFS"], [(titles[k], "--" if sil[k] is None else sil[k])
                                                  for k in ("c3200", "c1600", "c1600_fix")]))
    S.append("<h2>Tests (HOST, SIMULATION)</h2>" + table(["Run", "Result"], TESTS))
    return f"""<!DOCTYPE html>
<!-- SPDX-License-Identifier: MIT -->
<html lang="en"><head><meta charset="utf-8"><title>Phase 22C Audio Test dashboard</title>
<style>
:root{{--surface:#ffffff;--ink:#1a1a1a;--muted:#5c5c5c;--grid:#dcdcdc;--series:#257de0}}
@media (prefers-color-scheme: dark){{:root{{--surface:#191919;--ink:#ececec;--muted:#a8a8a8;--grid:#3a3a3a;
--series:#338ced}}}}
body{{font-family:system-ui,sans-serif;margin:24px;max-width:1000px;background:var(--surface);color:var(--ink)}}
table{{border-collapse:collapse;margin:8px 0 18px}} td,th{{border:1px solid var(--grid);padding:4px 8px;font-size:13px}}
.chart .bar{{fill:var(--series)}} .chart .lab{{fill:var(--ink);font-size:12px}}
.chart .val{{fill:var(--muted);font-size:12px}} .chart .hit{{fill:transparent}} .chart g:hover .lab{{font-weight:600}}
.banner{{border:1px solid var(--grid);padding:10px;margin-bottom:18px}} h3{{font-size:15px;margin-bottom:4px}}
</style></head><body>
<h1>Phase 22C: on-device Audio Test</h1>
<div class="banner"><b>Not validated on a radio.</b> Evidence is C-SKY BUILD (sizes, static stack), ARITHMETIC
(recording time), HOST/SYNTHETIC (audio) and SIMULATION (screens). Engine: <code>{html.escape(res["engine"])}</code>.
The feature is off by default (<code>CONFIG_M17LINK_AUDIO_TEST=0</code>). Regenerate with
<code>python tools/audio-lab/scripts/make_phase22c_dashboard.py</code>.</div>
{''.join(S)}
</body></html>
"""


def main():
    page = build()
    if "--check" in sys.argv:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != page:
            print(f"{OUT.relative_to(ROOT)} is out of date", file=sys.stderr)
            return 1
        print("dashboard up to date")
        return 0
    OUT.write_text(page, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

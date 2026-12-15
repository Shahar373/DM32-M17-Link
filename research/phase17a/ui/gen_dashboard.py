#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Generate docs/phase17a/RESEARCH_DASHBOARD.html (offline, self-contained) from the benchmark results.

Measured values come from research/phase17a/bench/results/*.csv; estimates and repository figures are typed here
with their labels. Palette: the dataviz reference categorical slots 1-3 (validated set) and the status palette with
icon + label. Every chart has a table view below it.
"""
import csv
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RES = ROOT / "research" / "phase17a" / "bench" / "results"
OUT = ROOT / "docs" / "phase17a" / "RESEARCH_DASHBOARD.html"

size = list(csv.DictReader((RES / "csky_size.csv").open()))
run1 = list(csv.DictReader((RES / "host_bench.csv").open()))
run2 = {(r["lib"], r["op"], r["len_bytes"]): r for r in csv.DictReader((RES / "host_bench_run2.csv").open())}

NAMES = {"bearssl_ct": "BearSSL aes_ct (constant-time)", "bearssl_small": "BearSSL aes_small",
         "bearssl_big": "BearSSL aes_big", "mbedtls_default": "Mbed TLS default (RAM tables)",
         "mbedtls_rom": "Mbed TLS ROM tables", "mbedtls_rom_fewer": "Mbed TLS ROM + fewer tables",
         "tinyaes": "tiny-AES-c (reference only)", "wolf_default": "wolfCrypt default",
         "wolf_small": "wolfCrypt small tables", "wolf_bitsliced": "wolfCrypt bitsliced"}
HOSTNAME = {"bearssl-aes_ct": "bearssl_ct", "bearssl-aes_small": "bearssl_small", "bearssl-aes_big": "bearssl_big",
            "mbedtls-3.6.8-mbedtls_ctr_default": "mbedtls_default", "mbedtls-3.6.8-mbedtls_ctr_rom": "mbedtls_rom",
            "mbedtls-3.6.8-mbedtls_ctr_rom_fewer": "mbedtls_rom_fewer", "tiny-aes-c": "tinyaes",
            "wolfcrypt-5.9.4-default": "wolf_default", "wolfcrypt-5.9.4-small": "wolf_small",
            "wolfcrypt-5.9.4-bitsliced": "wolf_bitsliced"}

PROFILES = [  # name, flash used, flash free, ram used, ram free  (docs/phase16/MEMORY_REPORT.md, REPOSITORY)
    ("m17link-lean", 642520, 258600, 164632, 46824),
    ("m17link-lean-net", 670080, 231040, 172688, 38768),
    ("m17link-integration", 758716, 142404, 184520, 26936),
]
FLASH_REGION, RAM_REGION, RES_FLASH, RES_RAM = 901120, 211456, 32768, 8192
FEAT_FLASH, FEAT_RAM = 11000, 1550  # upper estimates, MEMORY_FEASIBILITY §3 (ESTIMATED)

HW = [  # item, status, text
    ("CPU: C-SKY CK803S @ 168 MHz", "good", "Supported by repository; toolchain confirmed"),
    ("App flash 901,120 B / app RAM 211,456 B", "good", "Confirmed (linker script, reports)"),
    ("Hardware AES engine", "serious", "None documented: assume none"),
    ("Hardware RNG", "serious", "None documented: assume none"),
    ("Entropy sources (ADC, RSSI, jitter)", "warning", "Requires hardware validation"),
    ("Secure key storage / readout protection", "critical", "None: both flash chips readable"),
    ("DebugLink READ_MEM over the cable", "critical", "All SRAM readable, unauthenticated"),
    ("RTC with coin cell", "warning", "Documented; behaviour across power loss unverified"),
    ("eFuse (SPI master 3)", "warning", "Unknown function"),
    ("AES speed / stack high-water on the radio", "warning", "Unknown: needs the radio"),
]
RISKS = [("RK1 Counter reuse (reboot, restore, clone)", 20), ("RK3 Encryption not permitted on the band", 20),
         ("RK2 Key extracted from a radio", 15), ("RK8 Stack overflow in calling task", 12),
         ("RK14 Retroactive exposure after key loss", 12), ("RK6 Key in logs / diagnostics", 10),
         ("RK15 Host compromise leaks key", 10), ("RK5 Plaintext to Telegram / exports", 9),
         ("RK13 [P] read as 'verified'", 9), ("RK4 Location altered (malleability)", 8),
         ("RK7 Silent cleartext fallback", 8), ("RK11 Interoperability confusion", 8)]
QUESTIONS = ["D1 CTR only, or CTR + MAC / AEAD?", "D2 Which licence category and band (written confirmation)?",
             "D3 Accept that a radio in hand yields the key?", "D4 DebugLink in protected profiles?",
             "D5 Persist a counter reservation in the settings record?", "D6 Forward protected content to Telegram?",
             "D7 BearSSL aes_ct or Mbed TLS LTS?", "D8 Who decrypts: SDR, Home Station, both?",
             "Q1 AES cycles/byte and stack high-water on the CK803S", "Q2 Any hardware entropy source?",
             "Q13 How is a restore or clone detected?", "Q9 A safe key check value for operators"]
DOCS = ["EXECUTIVE_SUMMARY", "REQUIREMENTS", "REPOSITORY_AUDIT", "AES256_CTR_RESEARCH", "HARDWARE_CAPABILITIES",
        "MEMORY_FEASIBILITY", "LIBRARY_COMPARISON", "BENCHMARK_METHODOLOGY", "BENCHMARK_RESULTS",
        "SECURITY_LIMITATIONS", "KEY_MANAGEMENT_REVIEW", "APPLICATION_BOUNDARIES", "M17_STANDARD_REVIEW",
        "REGULATORY_REVIEW", "UX_CONCEPTS", "OPEN_QUESTIONS", "RISK_REGISTER", "FEASIBILITY_CONCLUSION",
        "INTEGRATION_REQUESTS", "REFERENCES", "HANDOFF", "REPORT_HE", "MASTER_CHECKLIST"]

e = html.escape


def nice(v):
    import math
    m = 10 ** math.floor(math.log10(v))
    for f in (1, 2, 2.5, 5, 10):
        if v <= f * m:
            return f * m
    return 10 * m


def hbars(rows, unit, maxv=None, series=1, note="", lw=230):
    """Horizontal bar chart (one series): rows = [(label, value, tip)]."""
    maxv = maxv or nice(max(v for _, v, _ in rows))
    W, LW, H, GAP = 720, lw, 18, 8
    h = len(rows) * (H + GAP) + 30
    out = [f'<svg viewBox="0 0 {W} {h}" width="100%" role="img" aria-label="{e(note)}">']
    for t in range(0, 5):
        x = LW + (W - LW - 70) * t / 4
        out.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="0" y2="{h - 22}" class="grid"/>'
                   f'<text x="{x:.1f}" y="{h - 6}" class="axis" text-anchor="middle">{maxv * t / 4:,.0f}</text>')
    for i, (lab, v, tip) in enumerate(rows):
        y = i * (H + GAP) + 4
        w = max(2.0, (W - LW - 70) * v / maxv)
        out.append(f'<text x="{LW - 8}" y="{y + 13}" class="lab" text-anchor="end">{e(lab)}</text>'
                   f'<rect x="{LW}" y="{y}" width="{w:.1f}" height="{H}" rx="4" class="s{series}" data-tip="{e(tip)}"/>'
                   f'<text x="{LW + w + 6:.1f}" y="{y + 13}" class="val">{v:,.0f} {unit}</text>')
    out.append("</svg>")
    return "".join(out)


def grouped(rows, unit):
    """Two series per row (run 1, run 2)."""
    maxv = nice(max(max(a, b) for _, a, b in rows))
    W, LW, H = 720, 230, 10
    step = 2 * H + 12
    h = len(rows) * step + 30
    out = [f'<svg viewBox="0 0 {W} {h}" width="100%" role="img" aria-label="host timing">']
    for t in range(0, 5):
        x = LW + (W - LW - 70) * t / 4
        out.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="0" y2="{h - 22}" class="grid"/>'
                   f'<text x="{x:.1f}" y="{h - 6}" class="axis" text-anchor="middle">{maxv * t / 4:,.1f}</text>')
    for i, (lab, a, b) in enumerate(rows):
        y = i * step + 4
        out.append(f'<text x="{LW - 8}" y="{y + 15}" class="lab" text-anchor="end">{e(lab)}</text>')
        for j, (v, cls, rn) in enumerate(((a, "s1", "run 1"), (b, "s2", "run 2"))):
            w = max(2.0, (W - LW - 70) * v / maxv)
            yy = y + j * (H + 2)
            out.append(f'<rect x="{LW}" y="{yy}" width="{w:.1f}" height="{H}" rx="3" class="{cls}" '
                       f'data-tip="{e(lab)}, {rn}: {v:.1f} {unit}"/>')
        out.append(f'<text x="{LW + (W - LW - 70) * max(a, b) / maxv + 6:.1f}" y="{y + 15}" class="val">{a:.1f} / {b:.1f}</text>')
    out.append("</svg>")
    return "".join(out)


def budget(kind):
    W, LW, H = 1240, 170, 26
    rows = []
    for name, fu, ff, ru, rf in PROFILES:
        if kind == "flash":
            rows.append((name, fu, FEAT_FLASH, RES_FLASH, ff - FEAT_FLASH - RES_FLASH, FLASH_REGION))
        else:
            rows.append((name, ru, FEAT_RAM, RES_RAM, rf - FEAT_RAM - RES_RAM, RAM_REGION))
    h = len(rows) * (H + 14) + 8
    out = [f'<svg viewBox="0 0 {W} {h}" width="100%" role="img" aria-label="{kind} budget">']
    for i, (name, used, feat, res, left, region) in enumerate(rows):
        y = i * (H + 14) + 4
        x = LW
        out.append(f'<text x="{LW - 8}" y="{y + 17}" class="lab" text-anchor="end">{e(name)}</text>')
        out.append(f'<rect x="{LW}" y="{y}" width="{W - LW - 10}" height="{H}" rx="4" class="track"/>')
        for v, cls, lab in ((used, "s1", "used (measured, Phase 16)"), (feat, "s2", "AES-CTR feature (upper estimate)"),
                            (res, "s3", "engineering reserve (policy)")):
            w = (W - LW - 10) * v / region
            out.append(f'<rect x="{x:.1f}" y="{y}" width="{max(w - 2, 1):.1f}" height="{H}" rx="3" class="{cls}" '
                       f'data-tip="{e(name)}: {lab} {v:,} B ({100 * v / region:.1f} %)"/>')
            x += w
        out.append(f'<rect x="{x:.1f}" y="{y}" width="{max(W - 10 - x, 1):.1f}" height="{H}" class="hit" '
                   f'data-tip="{e(name)}: still free after all of these {left:,} B ({100 * left / region:.1f} %)"/>')
    out.append("</svg>")
    return "".join(out)


def badge(status):
    icon = {"good": "✓", "warning": "!", "serious": "▲", "critical": "✕"}[status]
    label = {"good": "Confirmed", "warning": "Unknown / to validate", "serious": "Absent (documented)",
             "critical": "Exposure"}[status]
    return f'<span class="badge {status}">{icon} {label}</span>'


def main():
    sz = {r["variant"]: r for r in size}
    order = ["tinyaes", "bearssl_small", "bearssl_ct", "bearssl_big", "mbedtls_default", "wolf_small",
             "mbedtls_rom_fewer", "mbedtls_rom", "wolf_default"]
    flash_rows = [(NAMES[v], int(sz[v]["flash_total"]), f'{NAMES[v]}: {int(sz[v]["flash_total"]):,} B flash (MEASURED-BUILD, ck803s -Os)')
                  for v in order]
    ram_rows = [(NAMES[v], int(sz[v]["ram_static"]), f'{NAMES[v]}: {int(sz[v]["ram_static"]):,} B static RAM (MEASURED-BUILD)')
                for v in order]
    stack_rows = [(NAMES[v], int(sz[v]["stack_max_frame"]), f'{NAMES[v]}: largest frame {sz[v]["stack_max_frame"]} B (static)')
                  for v in order]
    t_rows = []
    for r in run1:
        if r["op"] == "ctr" and r["len_bytes"] == "823" and HOSTNAME[r["lib"]] != "wolf_bitsliced":
            r2 = run2[(r["lib"], "ctr", "823")]
            t_rows.append((NAMES[HOSTNAME[r["lib"]]], float(r["median_ns_per_byte"]), float(r2["median_ns_per_byte"])))
    t_rows.sort(key=lambda x: x[1])

    size_table = "".join(
        f"<tr><td>{e(NAMES[r['variant']])}</td><td>{int(r['text']):,}</td><td>{int(r['rodata']):,}</td>"
        f"<td>{int(r['flash_total']):,}</td><td>{int(r['ram_static']):,}</td><td>{int(r['ctx_bytes']):,}</td>"
        f"<td>{r['stack_max_frame']}</td></tr>" for r in size)
    t_table = "".join(f"<tr><td>{e(a)}</td><td>{b:.1f}</td><td>{c:.1f}</td></tr>" for a, b, c in t_rows)
    bud_table = "".join(
        f"<tr><td>{n}</td><td>{fu:,}</td><td>{FEAT_FLASH:,}</td><td>{RES_FLASH:,}</td><td>{ff - FEAT_FLASH - RES_FLASH:,}</td>"
        f"<td>{ru:,}</td><td>{FEAT_RAM:,}</td><td>{RES_RAM:,}</td><td>{rf - FEAT_RAM - RES_RAM:,}</td></tr>"
        for n, fu, ff, ru, rf in PROFILES)
    hw = "".join(f"<tr><td>{e(a)}</td><td>{badge(s)}</td><td>{e(t)}</td></tr>" for a, s, t in HW)
    risk_rows = [(n, s, f"{n}: score {s} of 25") for n, s in RISKS]
    risks = "".join(f'<tr><td>{e(n)}</td><td>{s}</td><td>{badge("critical" if s >= 15 else "serious" if s >= 10 else "warning")}</td></tr>'
                    for n, s in RISKS)
    qs = "".join(f"<li>{e(q)}</li>" for q in QUESTIONS)
    docs = " · ".join(f'<a href="{d}.md">{d}</a>' for d in DOCS)

    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Phase 17A research dashboard: AES-256-CTR feasibility</title>
<style>
.viz-root{{color-scheme:light;--surface-1:#ffffff;--surface-0:#f4f4f2;--text-primary:#191919;--text-secondary:#666666;--grid:#e3e3e0;
--series-1:#257de0;--series-2:#f47230;--series-3:#00b894;--track:#eeeeec;--good:#0aac23;--warning:#fbb315;--serious:#f18a59;--critical:#dc3c3d}}
@media (prefers-color-scheme: dark){{:root:where(:not([data-theme="light"])) .viz-root{{color-scheme:dark;--surface-1:#191919;--surface-0:#111;
--text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#333;--series-1:#338ced;--series-2:#e76624;--series-3:#00a888;--track:#262626}}}}
:root[data-theme="dark"] .viz-root{{color-scheme:dark;--surface-1:#191919;--surface-0:#111;--text-primary:#efefef;--text-secondary:#9c9c9c;
--grid:#333;--series-1:#338ced;--series-2:#e76624;--series-3:#00a888;--track:#262626}}
body{{margin:0}} .viz-root{{background:var(--surface-0);color:var(--text-primary);font:14px/1.45 system-ui,-apple-system,"Segoe UI",Arial,sans-serif;min-height:100vh}}
header{{padding:22px 28px 10px}} h1{{font-size:22px;margin:0 0 4px}} h2{{font-size:16px;margin:0 0 6px}}
.sub{{color:var(--text-secondary);max-width:1000px}} main{{display:grid;grid-template-columns:repeat(auto-fit,minmax(560px,1fr));gap:16px;padding:12px 28px 28px}}
section{{background:var(--surface-1);border:1px solid var(--grid);border-radius:8px;padding:14px 16px}}
.lbl{{display:inline-block;font-size:11px;font-weight:700;border:1px solid var(--text-secondary);border-radius:3px;padding:0 5px;margin-inline-end:4px;color:var(--text-secondary)}}
.grid{{stroke:var(--grid);stroke-width:1}} .axis,.val{{fill:var(--text-secondary);font-size:11px}} .lab{{fill:var(--text-primary);font-size:12px}}
.s1{{fill:var(--series-1)}} .s2{{fill:var(--series-2)}} .s3{{fill:var(--series-3)}} .track{{fill:var(--track)}} .hit{{fill:transparent}}
rect[data-tip]:hover{{opacity:.8}} .legend{{display:flex;gap:14px;flex-wrap:wrap;font-size:12px;color:var(--text-secondary);margin:4px 0}}
.sw{{display:inline-block;width:10px;height:10px;border-radius:2px;margin-inline-end:5px;vertical-align:-1px}}
details{{margin-top:6px}} summary{{cursor:pointer;color:var(--text-secondary);font-size:12px}}
table{{border-collapse:collapse;width:100%;font-size:12.5px}} th,td{{text-align:start;padding:4px 6px;border-top:1px solid var(--grid);vertical-align:top}}
td:not(:first-child){{font-variant-numeric:tabular-nums}} .badge{{font-size:11.5px;font-weight:600;padding:1px 6px;border-radius:10px;white-space:nowrap;color:#191919}}
.badge.good{{background:var(--good);color:#fff}} .badge.warning{{background:var(--warning)}} .badge.serious{{background:var(--serious)}} .badge.critical{{background:var(--critical);color:#fff}}
#tip{{position:fixed;pointer-events:none;background:var(--surface-1);color:var(--text-primary);border:1px solid var(--grid);border-radius:6px;padding:5px 8px;font-size:12px;box-shadow:0 2px 8px rgba(0,0,0,.2);display:none;max-width:340px}}
.wide{{grid-column:1/-1}} footer{{padding:0 28px 24px;color:var(--text-secondary);font-size:12px}} a{{color:var(--series-1)}}
</style></head><body><div class="viz-root">
<header><h1>Phase 17A: AES-256-CTR feasibility, research dashboard</h1>
<div class="sub">Research only: nothing implemented, flashed or transmitted. Labels:
<span class="lbl">MEASURED</span> this session (host or ck803s build) · <span class="lbl">REPOSITORY</span> earlier project measurement ·
<span class="lbl">ESTIMATED</span> reasoning · <span class="lbl">UNKNOWN</span> needs the radio. x86 timings are not DM-32UV performance.
Offline page: no network resources.</div></header>
<main>
<section class="wide"><h2>Memory budget with the feature's upper estimate</h2>
<div class="legend"><span><i class="sw s1" style="background:var(--series-1)"></i>Used, Phase 16 <span class="lbl">REPOSITORY</span></span>
<span><i class="sw" style="background:var(--series-2)"></i>AES-CTR feature, upper <span class="lbl">ESTIMATED</span></span>
<span><i class="sw" style="background:var(--series-3)"></i>Reserve 32 KiB / 8 KiB (policy)</span><span><i class="sw" style="background:var(--track)"></i>Still free</span></div>
<b style="font-size:12px">Flash (region 901,120 B)</b>{budget("flash")}
<b style="font-size:12px">RAM (region 211,456 B; the feature includes 1 KB of possible stack from the heap)</b>{budget("ram")}
<details><summary>Table view</summary><table><tr><th>Profile</th><th>Flash used</th><th>Feature</th><th>Reserve</th><th>Left</th><th>RAM used</th><th>Feature</th><th>Reserve</th><th>Left</th></tr>{bud_table}</table></details>
<p class="sub">Static flash and RAM are not the constraint. The binding resources are task stack (UI task 416 B free) and heap (one reading: 6,776 B free), not shown here.</p></section>

<section><h2>Library flash on ck803s <span class="lbl">MEASURED</span></h2><div class="sub">Partial link, -Os, only what AES-256-CTR reaches. Bytes.</div>
{hbars(flash_rows, "B", note="flash per library")}</section>
<section><h2>Library static RAM on ck803s <span class="lbl">MEASURED</span></h2><div class="sub">Context plus static data. Mbed TLS default builds its tables in RAM. wolfCrypt bitsliced (123,176 B) is off the scale and omitted.</div>
{hbars(ram_rows, "B", note="RAM per library")}</section>
<section><h2>Largest single stack frame <span class="lbl">MEASURED</span> (static)</h2><div class="sub">GCC -fstack-usage. Deepest chains by hand: BearSSL ct ≈ 720 B, Mbed TLS ROM+FEWER ≈ 212 B. UI task has 416 B free.</div>
{hbars(stack_rows, "B", note="stack")}
<details><summary>Table view: all sizes</summary><table><tr><th>Variant</th><th>.text</th><th>.rodata</th><th>Flash</th><th>RAM</th><th>Context</th><th>Max frame</th></tr>{size_table}</table></details></section>
<section><h2>Host timing, 823-byte buffer <span class="lbl">MEASURED (HOST x86)</span></h2>
<div class="legend"><span><i class="sw" style="background:var(--series-1)"></i>Run 1</span><span><i class="sw" style="background:var(--series-2)"></i>Run 2</span></div>
<div class="sub">ns per byte, median of 31. Shared VM: only large differences mean anything. wolfCrypt bitsliced (≈ 650 ns/B) omitted.</div>
{grouped(t_rows, "ns/B")}
<details><summary>Table view</summary><table><tr><th>Variant</th><th>Run 1 ns/B</th><th>Run 2 ns/B</th></tr>{t_table}</table></details></section>

<section><h2>Library comparison</h2><table>
<tr><th>Library</th><th>Licence</th><th>Constant time</th><th>Flash / RAM</th><th>Verdict</th></tr>
<tr><td>BearSSL aes_ct</td><td>MIT</td><td>Yes</td><td>2,278 / 248</td><td>1st, conditional (release 0.6 from 2018; ≈ 0.7 KB stack)</td></tr>
<tr><td>Mbed TLS 3.6 / 4.x LTS</td><td>Apache-2.0 OR GPL-2.0+</td><td>No (tables)</td><td>3,552 / 280</td><td>2nd (best security process)</td></tr>
<tr><td>RadioFoundry AES core</td><td>MIT</td><td>No</td><td>760 / 240 <span class="lbl">REPOSITORY</span></td><td>Not primary (unreviewed, integration only)</td></tr>
<tr><td>wolfCrypt 5.9.4</td><td>GPL-3.0 / commercial</td><td>Bitsliced: yes (123 KB RAM)</td><td>2,896 / 300</td><td>Excluded (licence)</td></tr>
<tr><td>tiny-AES-c</td><td>Unlicense</td><td>No</td><td>993 / 256</td><td>Reference only</td></tr>
<tr><td>TinyCrypt / libsodium / Monocypher / Oberon</td><td>–</td><td>–</td><td>–</td><td>Excluded (AES-128 only, archived / no software AES / no AES / licence)</td></tr>
</table><p class="sub">All built variants pass FIPS 197 C.3 and SP 800-38A F.5.5/F.5.6 and match pyca/cryptography on 200 synthetic cases. BearSSL's API increments a 32-bit counter, the others 128-bit.</p></section>

<section><h2>Hardware capability status</h2><table><tr><th>Item</th><th>Status</th><th>Detail</th></tr>{hw}</table></section>
<section><h2>Risk assessment (likelihood × impact, of 25)</h2>{hbars(risk_rows, "", maxv=25, note="risk scores", lw=300)}
<details><summary>Table view</summary><table><tr><th>Risk</th><th>Score</th><th>Band</th></tr>{risks}</table></details></section>
<section><h2>Outstanding questions</h2><ol>{qs}</ol><p class="sub">Full list: OPEN_QUESTIONS.md; regulatory questions: REGULATORY_REVIEW.md §5.</p></section>
<section class="wide"><h2>Source documents</h2><p>{docs} · <a href="ui-concepts/index.html">UI concepts</a> ·
<a href="../../research/phase17a/bench/results/">raw results</a></p></section>
</main><footer>Generated by research/phase17a/ui/gen_dashboard.py from research/phase17a/bench/results. Phase 17A, 2026-12-15.</footer>
<div id="tip"></div></div>
<script>
const tip=document.getElementById('tip');
document.querySelectorAll('[data-tip]').forEach(el=>{{
 el.addEventListener('mousemove',ev=>{{tip.textContent=el.dataset.tip;tip.style.display='block';
  tip.style.left=Math.min(ev.clientX+14,innerWidth-360)+'px';tip.style.top=(ev.clientY+14)+'px';}});
 el.addEventListener('mouseleave',()=>{{tip.style.display='none';}});}});
</script></body></html>"""
    OUT.write_text(page, encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()

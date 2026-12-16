#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""M17Link storage tools, Phase 18B. READ-ONLY. OFFLINE. Nothing is uploaded; no radio is contacted.

    storage_tools.py analyze BACKUP [--out DIR]
    storage_tools.py compare FIRST SECOND [--out DIR]
    storage_tools.py compare --folder DIR [--out DIR]     finds DIR/read1/q128.bin and DIR/read2/q128.bin
    storage_tools.py open [--out DIR]                     opens the latest report in the default browser
    storage_tools.py gui                                  small window (Hebrew / English) for the same actions
    storage_tools.py selftest                             SYNTHETIC images only: proves the tool works and writes nothing

What it adds to the Phase 18A analyzer (analyze_backup.py, reused here):
  * input checks: missing, empty, truncated or oversized files, with the expected size per file name
  * comparison per 4 KB sector: bytes changed, bits programmed (1->0) and erased (0->1), what kind of change
  * coarse utilization per MiB and per region; ownership overlay from the source-based map (ownership.py)
  * repeated structures: identical sectors, and sectors laid out as fixed-size records (counts and strides only)
  * conflicts between the map and what is observed, and data in regions of unknown ownership
  * privacy warnings: counts of text-like runs per region, never the text itself
  * outputs: report.html (Hebrew / English switch), summary.json, regions.csv, sectors.csv, changes.csv, memory_map.svg

Observed contents are not ownership: an erased sector is not free space. Reports go to a folder OUTSIDE any git working
tree by default (~/M17Link-storage-reports), so a backup's analysis is not committed by mistake.
"""
import argparse
import csv
import datetime
import hashlib
import html
import json
import math
import os
import re
import sys
import tempfile
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import analyze_backup as ab  # noqa: E402
import ownership  # noqa: E402

VERSION = "2.0"
SECTOR = ab.SECTOR
EXPECTED = {"q128.bin": ab.DATA_SIZE, "progmem.bin": ab.PROG_SIZE}
REPORTS_ROOT = os.path.join(os.path.expanduser("~"), "M17Link-storage-reports")


def T(en, he):
    """One text in both languages; the report shows one of them (switch at the top)."""
    return "<span lang='en'>%s</span><span lang='he' dir='rtl'>%s</span>" % (en, he)


def esc(s):
    return html.escape(str(s))


# ------------------------------------------------------------------------------------------------------------------ #
# Inputs                                                                                                              #
# ------------------------------------------------------------------------------------------------------------------ #
def in_git_tree(path):
    d = os.path.dirname(os.path.abspath(path))
    while True:
        if os.path.exists(os.path.join(d, ".git")):
            return d
        nd = os.path.dirname(d)
        if nd == d:
            return None
        d = nd


def check_input(path):
    """What can be said about a file before reading it. status: ok, missing, empty, truncated, oversized, unexpected."""
    name = os.path.basename(path).lower()
    exp = EXPECTED.get(name)
    r = {"path": path, "file": os.path.basename(path), "expected_size": exp, "status": "ok", "warnings": []}
    if not os.path.exists(path):
        r["status"] = "missing"
        r["en"] = "File not found: %s" % path
        r["he"] = "הקובץ לא נמצא: %s" % path
        return r
    if not os.path.isfile(path):
        r["status"] = "missing"
        r["en"] = "Not a file: %s" % path
        r["he"] = "זה אינו קובץ: %s" % path
        return r
    size = os.path.getsize(path)
    r["size"] = size
    if size == 0:
        r["status"] = "empty"
        r["en"], r["he"] = "The file is empty.", "הקובץ ריק."
    elif exp and size < exp:
        r["status"] = "truncated"
        r["en"] = "Truncated: %d of %d bytes (%.1f%%). Only the bytes present are analysed; read the radio again." % (
            size, exp, 100.0 * size / exp)
        r["he"] = "הקובץ קטוע: %d מתוך %d בתים (%.1f%%). נותחו רק הבתים הקיימים; כדאי לקרוא שוב מהמכשיר." % (
            size, exp, 100.0 * size / exp)
    elif exp and size > exp:
        r["status"] = "oversized"
        r["en"] = "Larger than expected: %d bytes, expected %d. This may not be a %s." % (size, exp, name)
        r["he"] = "גדול מהצפוי: %d בתים במקום %d. ייתכן שזה אינו %s." % (size, exp, name)
    elif not exp and size not in (ab.DATA_SIZE, ab.PROG_SIZE):
        r["status"] = "unexpected"
        r["en"] = "Unknown file name and size (%d bytes): analysed as raw bytes, without the flash map." % size
        r["he"] = "שם וגודל לא מוכרים (%d בתים): נותח כבתים גולמיים, ללא מפת הזיכרון." % size
    else:
        r["en"], r["he"] = "Size as expected.", "הגודל תקין."
    if size and size % SECTOR:
        r["warnings"].append({"en": "The size is not a whole number of 4 KB sectors; the last sector is partial.",
                              "he": "הגודל אינו מספר שלם של סקטורים בני 4KB; הסקטור האחרון חלקי."})
    g = in_git_tree(path)
    if g:
        r["warnings"].append({"en": "This backup is inside a git working tree (%s). Move it out so it is never "
                                    "committed or uploaded." % g,
                              "he": "הגיבוי נמצא בתוך תיקיית git (%s). העבר אותו החוצה כדי שלא יישלח בטעות." % g})
    return r


def find_pair(folder):
    """read1/q128.bin and read2/q128.bin (any letter case), or the two newest q128*.bin directly in the folder."""
    def find(sub, name):
        for d in os.listdir(folder):
            if d.lower() == sub and os.path.isdir(os.path.join(folder, d)):
                for f in os.listdir(os.path.join(folder, d)):
                    if f.lower() == name:
                        return os.path.join(folder, d, f)
        return None
    if not os.path.isdir(folder):
        return None, None
    a, b = find("read1", "q128.bin"), find("read2", "q128.bin")
    if a or b:
        return a or os.path.join(folder, "read1", "q128.bin"), b or os.path.join(folder, "read2", "q128.bin")
    cands = sorted((f for f in os.listdir(folder) if f.lower().startswith("q128") and f.lower().endswith(".bin")),
                   key=lambda f: os.path.getmtime(os.path.join(folder, f)))
    if len(cands) >= 2:
        return os.path.join(folder, cands[-2]), os.path.join(folder, cands[-1])
    return os.path.join(folder, "read1", "q128.bin"), os.path.join(folder, "read2", "q128.bin")


def read_only(path):
    """Read once, read-only; refuse a file that changes while it is read."""
    return ab.read_input(path)


# ------------------------------------------------------------------------------------------------------------------ #
# Analysis                                                                                                            #
# ------------------------------------------------------------------------------------------------------------------ #
def region_of(addr, kind):
    if kind == "data":
        return ownership.classify(addr)
    if kind == "program":
        for r in ownership.PROGRAM_FLASH:
            if r["start"] <= addr < r["end"]:
                return r
    return None


def utilization(obs):
    """Share of sectors that are not erased, per MiB."""
    per = SECTOR and (1 << 20) // SECTOR
    out = []
    for i in range(0, len(obs), per):
        band = obs[i:i + per]
        used = sum(1 for c in band if c != ab.ERASED)
        out.append({"mib": i // per, "start": "0x%06X" % (i * SECTOR), "sectors": len(band), "not_erased": used,
                    "percent": round(100.0 * used / len(band), 1) if band else 0.0})
    return out


def record_stride(sec):
    """The spacing of fixed-size records in a sector: the most common 4-byte value at 16-byte offsets (not erased,
    not zero) must occur at least 4 times, and the gcd of its spacing must cover most slots of the span."""
    pos = {}
    for o in range(0, len(sec) - 3, 16):
        h = sec[o:o + 4]
        if h != b"\xff\xff\xff\xff" and h != b"\x00\x00\x00\x00":
            pos.setdefault(h, []).append(o)
    if not pos:
        return 0
    top = max(pos.values(), key=len)
    if len(top) < 4:
        return 0
    g = 0
    for a, b in zip(top, top[1:]):
        g = math.gcd(g, b - a)
    if g < 16:
        return 0
    slots = (top[-1] - top[0]) // g + 1
    return g if len(top) >= 0.6 * slots else 0


def repeated_structures(d, obs, kind):
    """Identical non-erased sectors, and sectors laid out as fixed-size records. Counts, strides and addresses only."""
    seen = {}
    for i, c in enumerate(obs):
        if c in (ab.ERASED,):
            continue
        h = hashlib.sha256(d[i * SECTOR:(i + 1) * SECTOR]).digest()
        seen.setdefault(h, []).append(i)
    groups = []
    for idx in seen.values():
        if len(idx) >= 2:
            c = obs[idx[0]]
            groups.append({"copies": len(idx), "class": c, "first": ["0x%06X" % (i * SECTOR) for i in idx[:8]],
                           "regions": sorted({(region_of(i * SECTOR, kind) or {"name": "?"})["name"] for i in idx})})
    groups.sort(key=lambda g: -g["copies"])
    periodic = {}
    for i, c in enumerate(obs):
        if c in (ab.ERASED, ab.ZERO, ab.UNIFORM):
            continue
        stride = record_stride(d[i * SECTOR:(i + 1) * SECTOR])
        if stride:
            reg = (region_of(i * SECTOR, kind) or {"name": "outside the map"})["name"]
            k = (reg, stride)
            periodic.setdefault(k, {"region": reg, "stride": stride, "sectors": 0, "first": "0x%06X" % (i * SECTOR)})
            periodic[k]["sectors"] += 1
    return {"identical_sector_groups": len(groups), "identical_sectors": sum(g["copies"] for g in groups),
            "groups": groups[:40], "record_layouts": sorted(periodic.values(), key=lambda p: -p["sectors"])[:40]}


def runs(indices):
    out = []
    for i in indices:
        if out and out[-1][1] == i:
            out[-1][1] = i + 1
        else:
            out.append([i, i + 1])
    return out


def map_conflicts(obs, kind):
    """Where the observation and the source-based map disagree, and data in regions nobody is known to own."""
    if kind != "data":
        return {"applies": False}
    unknown_data, used_but_erased, candidates_with_data = [], [], []
    for r in ownership.regions():
        s0, s1 = r["start"] // SECTOR, min(r["end"] // SECTOR, len(obs))
        if s0 >= len(obs):
            continue
        data = [i for i in range(s0, s1) if obs[i] != ab.ERASED]
        if r["class"] in (ownership.UK, ownership.PU) and data:
            for a, b in runs(data):
                unknown_data.append({"region": r["name"], "class": r["class"], "start": "0x%06X" % (a * SECTOR),
                                     "end": "0x%06X" % (b * SECTOR - 1), "sectors": b - a})
        if r["class"] == ownership.CF and data:
            candidates_with_data.append({"region": r["name"], "sectors_with_data": len(data),
                                         "sectors": s1 - s0})
        if r["class"] == ownership.CU and not data and s1 > s0:
            used_but_erased.append({"region": r["name"], "sectors": s1 - s0})
    return {"applies": True, "data_in_unknown_or_potentially_used": unknown_data,
            "candidate_regions_with_data": candidates_with_data, "confirmed_used_but_all_erased": used_but_erased}


_TEXT = re.compile(rb"[\x20-\x7e]{6,}")
_HEB = re.compile(rb"(?:\xd7[\x90-\xaa]){3,}")
_CALL = re.compile(rb"(?<![A-Z0-9])[A-Z0-9]{1,2}[0-9][A-Z]{1,4}(?![A-Z0-9])")
_DIGITS = re.compile(rb"(?<![0-9])[0-9]{7}(?![0-9])")


def privacy_scan(d, kind):
    """Counts of text-like runs per region. NEVER returns or prints the text."""
    per = {}

    def add(key, region):
        per.setdefault(region, {"ascii_runs": 0, "hebrew_runs": 0, "callsign_like": 0, "seven_digit_numbers": 0})
        per[region][key] += 1
    for pat, key in ((_TEXT, "ascii_runs"), (_HEB, "hebrew_runs"), (_CALL, "callsign_like"),
                     (_DIGITS, "seven_digit_numbers")):
        for m in pat.finditer(d):
            reg = (region_of(m.start(), kind) or {"name": "outside the map"})["name"]
            add(key, reg)
    total = {k: sum(v[k] for v in per.values()) for k in ("ascii_runs", "hebrew_runs", "callsign_like",
                                                          "seven_digit_numbers")}
    likely = total["callsign_like"] > 0 or total["hebrew_runs"] > 0 or total["seven_digit_numbers"] > 0
    return {"likely_personal_data": likely, "totals": total, "by_region": per,
            "en": "This backup very likely holds personal data (callsigns, names, contacts, IDs). Keep it private: do "
                  "not upload, e-mail, share or commit it. This report shows counts only, never the text.",
            "he": "הגיבוי כמעט בוודאות מכיל מידע אישי (אותות קריאה, שמות, אנשי קשר, מזהים). שמור אותו פרטי: אל תעלה, "
                  "אל תשלח ואל תשתף אותו. הדוח מציג ספירות בלבד, לעולם לא את הטקסט."}


def sector_changes(a, b, kind, obs_a, obs_b):
    """One row per 4 KB sector that differs."""
    n = min(len(a), len(b))
    rows = []
    for base in range(0, n, SECTOR):
        x, y = a[base:base + SECTOR], b[base:base + SECTOR]
        if x == y:
            continue
        xi, yi = int.from_bytes(x, "little"), int.from_bytes(y, "little")
        prog = bin(xi & ~yi).count("1")
        era = bin(~xi & yi & ((1 << (8 * len(x))) - 1)).count("1")
        changed = sum(1 for i in range(min(len(x), len(y))) if x[i] != y[i])
        i = base // SECTOR
        ca, cb = obs_a[i], obs_b[i]
        if ca == ab.ERASED:
            what = "written (was erased)"
        elif cb == ab.ERASED:
            what = "erased"
        elif era == 0:
            what = "programmed only (no erase between the reads: log or append)"
        else:
            what = "rewritten (erased and programmed again)"
        reg = region_of(base, kind)
        rows.append({"sector": i, "address": "0x%06X" % base, "changed_bytes": changed, "bits_1to0": prog,
                     "bits_0to1": era, "before": ca, "after": cb, "change": what,
                     "region": reg["name"] if reg else "", "ownership": reg["class"] if reg else ""})
    if len(a) != len(b):
        rows.append({"sector": n // SECTOR, "address": "0x%06X" % n, "changed_bytes": abs(len(a) - len(b)),
                     "bits_1to0": 0, "bits_0to1": 0, "before": "", "after": "", "change": "size differs from here",
                     "region": "", "ownership": ""})
    return rows


def analyze_file(path):
    chk = check_input(path)
    if chk["status"] in ("missing", "empty"):
        return chk, None, None
    d = read_only(path)
    kind = ab.kind_of(d, "auto")
    if chk["status"] == "truncated" and os.path.basename(path).lower() in EXPECTED:
        kind = "data" if EXPECTED[os.path.basename(path).lower()] == ab.DATA_SIZE else "program"
    obs, counts = ab.sector_map(d)
    total = len(obs)
    parent = os.path.basename(os.path.dirname(os.path.abspath(path)))
    info = {"file": (parent + "/" if parent else "") + os.path.basename(path), "size": len(d), "sha256": hashlib.sha256(d).hexdigest(), "kind": kind,
            "input_check": chk, "sectors": total, "observed_sectors": counts,
            "observed_percent": {k: round(100.0 * v / total, 2) if total else 0 for k, v in counts.items()},
            "regions": ab.region_rows(obs, kind),
            "markers": (ab.markers_data(d) if kind == "data" and len(d) == ab.DATA_SIZE else
                        ab.markers_program(d) if kind == "program" and len(d) == ab.PROG_SIZE else ab.markers_ours(d)),
            "utilization_per_mib": utilization(obs), "repeated": repeated_structures(d, obs, kind),
            "map_conflicts": map_conflicts(obs, kind), "privacy": privacy_scan(d, kind),
            "sector_codes": "".join(ab.OBS_CODE[c] for c in obs)}
    return chk, d, (info, obs)


# ------------------------------------------------------------------------------------------------------------------ #
# Outputs                                                                                                             #
# ------------------------------------------------------------------------------------------------------------------ #
OWN_COLORS = dict(ab.OWN_COLORS)
OBS_COLORS = dict(ab.OBS_COLORS)


def memory_map_svg(files, width=980):
    """Two bands per file over the whole address range: ownership from sources and what was observed. Inline SVG."""
    rows = []
    y = 40
    for f, obs in files:
        n = len(obs)
        if not n:
            continue
        sx = width / n
        rows.append("<text x='0' y='%d' font-size='13' font-weight='600'>%s</text>" % (y - 8, esc(f["file"])))
        if f["kind"] == "data":
            for r in ownership.regions():
                x0, x1 = r["start"] // SECTOR * sx, min(r["end"] // SECTOR, n) * sx
                if x1 <= x0:
                    continue
                rows.append("<rect x='%.2f' y='%d' width='%.2f' height='18' fill='%s'><title>%s 0x%06X-0x%06X: %s"
                            "</title></rect>" % (x0, y, max(x1 - x0, 0.5), OWN_COLORS.get(r["class"], "#fff"),
                                                 esc(r["name"]), r["start"], r["end"] - 1, esc(r["class"])))
            rows.append("<text x='%d' y='%d' font-size='11'>ownership (sources)</text>" % (width + 6, y + 13))
            y += 22
        run_start, run_c = 0, obs[0]
        for i in range(1, n + 1):
            c = obs[i] if i < n else None
            if c != run_c:
                rows.append("<rect x='%.2f' y='%d' width='%.2f' height='18' fill='%s'><title>0x%06X-0x%06X %s"
                            "</title></rect>" % (run_start * sx, y, max((i - run_start) * sx, 0.5), OBS_COLORS[run_c],
                                                 run_start * SECTOR, i * SECTOR - 1, run_c))
                run_start, run_c = i, c
        rows.append("<text x='%d' y='%d' font-size='11'>observed</text>" % (width + 6, y + 13))
        # MiB ticks
        for m in range(0, n * SECTOR // (1 << 20) + 1):
            x = m * ((1 << 20) // SECTOR) * sx
            rows.append("<line x1='%.1f' x2='%.1f' y1='%d' y2='%d' stroke='#5b6478' stroke-width='0.6'/>" %
                        (x, x, y + 18, y + 24))
            if m % 2 == 0:
                rows.append("<text x='%.1f' y='%d' font-size='9' fill='#5b6478'>%dM</text>" % (x + 1, y + 33, m))
        y += 56
    leg_y = y
    lx = 0
    for k, c in list(OWN_COLORS.items()) + [(None, None)] + list(OBS_COLORS.items()):
        if k is None:
            lx += 20
            continue
        label = k if k in OWN_COLORS else ab.OBS_LABEL[k][0]
        rows.append("<rect x='%d' y='%d' width='10' height='10' fill='%s'/><text x='%d' y='%d' font-size='10'>%s"
                    "</text>" % (lx, leg_y, c, lx + 13, leg_y + 9, esc(label)))
        lx += 14 + int(6.4 * len(label)) + 16
        if lx > width - 120:
            lx = 0
            leg_y += 16
    h = leg_y + 24
    return ("<svg xmlns='http://www.w3.org/2000/svg' width='%d' height='%d' direction='ltr' "
            "style='direction:ltr' font-family='Segoe UI,Arial,sans-serif'>"
            "%s</svg>" % (width + 130, h, "".join(rows)))


REGION_FIELDS = ["file", "start", "end", "name", "ownership", "confidence", "sectors", "erased", "zero", "uniform",
                 "sparse", "data", "dense"]


def write_csvs(out, infos, changes):
    with open(os.path.join(out, "regions.csv"), "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(REGION_FIELDS)
        for f in infos:
            for r in f["regions"]:
                o = r["observed"]
                w.writerow([f["file"], r["start"], r["end"], r["name"], r["ownership"], r["confidence"], r["sectors"],
                            o[ab.ERASED], o[ab.ZERO], o[ab.UNIFORM], o[ab.LOWENT], o[ab.DATA], o[ab.HIGHENT]])
    with open(os.path.join(out, "sectors.csv"), "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["file", "sector", "address", "observed", "region", "ownership"])
        inv = {v: k for k, v in ab.OBS_CODE.items()}
        for f in infos:
            for i, ch in enumerate(f["sector_codes"]):
                reg = region_of(i * SECTOR, f["kind"])
                w.writerow([f["file"], i, "0x%06X" % (i * SECTOR), inv[ch], reg["name"] if reg else "",
                            reg["class"] if reg else ""])
    if changes is not None:
        with open(os.path.join(out, "changes.csv"), "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            keys = ["sector", "address", "changed_bytes", "bits_1to0", "bits_0to1", "before", "after", "change",
                    "region", "ownership"]
            w.writerow(keys)
            for r in changes:
                w.writerow([r[k] for k in keys])


CSS = """
body{font-family:system-ui,-apple-system,"Segoe UI",Arial,sans-serif;margin:24px;color:#1d2433;background:#fbfbfd;max-width:1200px}
h1{font-size:22px;margin:0 0 4px} h2{font-size:17px;margin:26px 0 8px;border-bottom:1px solid #dfe3ea;padding-bottom:4px}
table{border-collapse:collapse;font-size:13px;margin:6px 0} th,td{border:1px solid #dfe3ea;padding:4px 6px;text-align:start;vertical-align:top}
th{background:#f1f3f7} code{font-size:12px;direction:ltr;unicode-bidi:embed}
.warn{background:#fff6e0;border:1px solid #e9c46a;padding:10px 12px;border-radius:6px;margin:8px 0}
.bad{background:#fde8e6;border:1px solid #d9776b;padding:10px 12px;border-radius:6px;margin:8px 0}
.ok{background:#e7f5ee;border:1px solid #7cc19b;padding:10px 12px;border-radius:6px;margin:8px 0}
.small{font-size:12px;color:#5b6478} .bar{display:inline-block;height:10px;background:#3a78b5;vertical-align:middle}
.k{display:inline-block;width:12px;height:12px;border-radius:2px;margin:0 4px;vertical-align:middle}
#lang{position:fixed;top:12px;inset-inline-end:16px} #lang button{font-size:13px;padding:4px 10px}
html[data-lang=en] [lang=he]{display:none} html[data-lang=he] [lang=en]{display:none}
.svgwrap{overflow-x:auto;border:1px solid #dfe3ea;background:#fff;padding:8px}
"""


def render_html(rep, infos_obs):
    o = ["<!DOCTYPE html><html lang='he' data-lang='he' dir='rtl'><head><meta charset='utf-8'><title>M17Link storage "
         "report</title><style>%s</style></head><body>" % CSS]
    o.append("<div id='lang'><button onclick=\"setLang('he')\">עברית</button> <button onclick=\"setLang('en')\">"
             "English</button></div>")
    o.append("<h1>%s</h1>" % T("M17Link storage report (offline, read-only)", "דוח אחסון M17Link (לא מקוון, קריאה בלבד)"))
    o.append("<p class='small'>%s %s · %s</p>" % (T("Tool", "כלי"), VERSION, esc(rep["generated"])))
    o.append("<div class='warn'>%s</div>" % T(
        "<b>Observed contents are not ownership.</b> An erased sector is <b>not</b> free space: the stock firmware, "
        "RadioFoundry or a future feature may own it. The files were only read; nothing was written to them, nothing "
        "was uploaded and no radio was contacted.",
        "<b>תוכן שנצפה אינו בעלות.</b> סקטור מחוק <b>אינו</b> מקום פנוי: הקושחה המקורית, RadioFoundry או תכונה עתידית "
        "עשויים להשתמש בו. הקבצים נקראו בלבד; לא נכתב אליהם דבר, לא הועלה דבר ולא נוצר קשר עם מכשיר."))
    for f, obs in infos_obs:
        p = f["privacy"]
        if p["likely_personal_data"]:
            o.append("<div class='bad'><code>%s</code>: %s</div>" % (esc(f["file"]), T(esc(p["en"]), esc(p["he"]))))
    o.append("<h2>%s</h2><div class='svgwrap'>%s</div>" % (T("Memory map", "מפת זיכרון"), memory_map_svg(infos_obs)))
    for f, obs in infos_obs:
        c = f["input_check"]
        cls = "ok" if c["status"] == "ok" else "bad" if c["status"] in ("truncated", "oversized") else "warn"
        o.append("<h2>%s: <code>%s</code></h2>" % (T("File", "קובץ"), esc(f["file"])))
        o.append("<div class='%s'>%s</div>" % (cls, T(esc(c["en"]), esc(c["he"]))))
        for wmsg in c["warnings"]:
            o.append("<div class='warn'>%s</div>" % T(esc(wmsg["en"]), esc(wmsg["he"])))
        o.append("<table><tr><th>%s</th><td><bdi dir='ltr'>%d (%.2f MiB)</bdi></td></tr><tr><th>SHA-256</th><td><code>%s</code></td></tr>"
                 "<tr><th>%s</th><td>%s</td></tr></table>" % (T("Size (bytes)", "גודל (בתים)"), f["size"],
                                                               f["size"] / 1048576, f["sha256"], T("Kind", "סוג"),
                                                               esc(f["kind"])))
        o.append("<h2>%s</h2><table><tr><th>%s</th><th>%s</th><th>%%</th></tr>" % (
            T("Observed sectors", "סקטורים לפי מה שנצפה"), T("Class", "סיווג"), T("Sectors", "סקטורים")))
        for k in ab.OBS_ORDER:
            o.append("<tr><td><span class='k' style='background:%s'></span>%s</td><td>%d</td><td>%.2f</td></tr>" % (
                OBS_COLORS[k], T(esc(ab.OBS_LABEL[k][0]), esc(ab.OBS_LABEL[k][1])), f["observed_sectors"][k],
                f["observed_percent"][k]))
        o.append("</table>")
        o.append("<h2>%s</h2><table><tr><th>MiB</th><th>%s</th><th></th></tr>" % (
            T("Coarse utilization per MiB (not erased)", "ניצולת גסה לכל MiB (לא מחוק)"), T("Sectors", "סקטורים")))
        for u in f["utilization_per_mib"]:
            o.append("<tr><td><code>%s</code></td><td>%d / %d</td><td><span class='bar' style='width:%dpx'></span> "
                     "%.1f%%</td></tr>" % (u["start"], u["not_erased"], u["sectors"], int(u["percent"] * 2),
                                           u["percent"]))
        o.append("</table>")
        if f["regions"]:
            o.append("<h2>%s</h2><table><tr><th>%s</th><th>%s</th><th>%s</th><th>%s</th><th>%s</th></tr>" % (
                T("Regions: ownership beside observation", "אזורים: בעלות לצד מה שנצפה"), T("Range", "טווח"),
                T("Region", "אזור"), T("Ownership (sources)", "בעלות (מקורות)"), T("Sectors", "סקטורים"),
                T("erased / data / dense / other", "מחוק / נתונים / דחוס / אחר")))
            for r in f["regions"]:
                ob = r["observed"]
                o.append("<tr><td><code>%s-%s</code></td><td>%s</td><td><span class='k' style='background:%s'>"
                         "</span>%s (%s)</td><td>%d</td><td>%d / %d / %d / %d</td></tr>" % (
                             r["start"], r["end"], esc(r["name"]), OWN_COLORS.get(r["ownership"], "#fff"),
                             esc(r["ownership"]), esc(r["confidence"]), r["sectors"], ob[ab.ERASED], ob[ab.DATA],
                             ob[ab.HIGHENT], ob[ab.ZERO] + ob[ab.UNIFORM] + ob[ab.LOWENT]))
            o.append("</table>")
        mc = f["map_conflicts"]
        if mc.get("applies"):
            o.append("<h2>%s</h2>" % T("Unknown regions and map conflicts", "אזורים לא ידועים וסתירות במפה"))
            if mc["data_in_unknown_or_potentially_used"]:
                o.append("<p>%s</p><table><tr><th>%s</th><th>%s</th><th>%s</th></tr>" % (
                    T("Data observed where ownership is unknown or only potential:",
                      "נמצאו נתונים במקום שבעלותו לא ידועה או אפשרית בלבד:"), T("Range", "טווח"), T("Region", "אזור"),
                    T("Sectors", "סקטורים")))
                for u in mc["data_in_unknown_or_potentially_used"][:200]:
                    o.append("<tr><td><code>%s-%s</code></td><td>%s (%s)</td><td>%d</td></tr>" % (
                        u["start"], u["end"], esc(u["region"]), esc(u["class"]), u["sectors"]))
                o.append("</table>")
            else:
                o.append("<p>%s</p>" % T("No data in regions of unknown ownership.", "אין נתונים באזורים שבעלותם לא ידועה."))
            for cnd in mc["candidate_regions_with_data"]:
                o.append("<div class='warn'>%s</div>" % T(
                    "Candidate region <b>%s</b> holds data in %d of %d sectors: it is NOT free on this radio." % (
                        esc(cnd["region"]), cnd["sectors_with_data"], cnd["sectors"]),
                    "באזור המועמד <b>%s</b> יש נתונים ב-%d מתוך %d סקטורים: הוא אינו פנוי במכשיר זה." % (
                        esc(cnd["region"]), cnd["sectors_with_data"], cnd["sectors"])))
            if mc["confirmed_used_but_all_erased"]:
                o.append("<p class='small'>%s %s</p>" % (T(
                    "Regions in use by the firmware but erased in this file (the feature is unused on this radio, "
                    "which does not make them free):", "אזורים שבשימוש הקושחה אך מחוקים בקובץ זה (התכונה לא בשימוש "
                    "במכשיר, וזה לא הופך אותם לפנויים):"), esc(", ".join(u["region"] for u in
                                                                       mc["confirmed_used_but_all_erased"]))))
        rp = f["repeated"]
        o.append("<h2>%s</h2><p>%s</p>" % (T("Repeated structures", "מבנים חוזרים"), T(
            "%d groups of identical sectors (%d sectors); %d region/stride pairs laid out as fixed-size records." % (
                rp["identical_sector_groups"], rp["identical_sectors"], len(rp["record_layouts"])),
            "%d קבוצות של סקטורים זהים (%d סקטורים); %d צירופי אזור/צעד במבנה רשומות בגודל קבוע." % (
                rp["identical_sector_groups"], rp["identical_sectors"], len(rp["record_layouts"])))))
        if rp["record_layouts"]:
            o.append("<table><tr><th>%s</th><th>%s</th><th>%s</th><th>%s</th></tr>" % (
                T("Region", "אזור"), T("Record stride (bytes)", "צעד רשומה (בתים)"), T("Sectors", "סקטורים"),
                T("First", "ראשון")))
            for pr in rp["record_layouts"]:
                o.append("<tr><td>%s</td><td>%d</td><td>%d</td><td><code>%s</code></td></tr>" % (
                    esc(pr["region"]), pr["stride"], pr["sectors"], pr["first"]))
            o.append("</table>")
        o.append("<h2>%s</h2><table><tr><th>%s</th><th>%s</th><th>%s</th></tr>" % (
            T("Structure markers (source-documented)", "סמנים מבניים (לפי מקורות)"), T("Marker", "סמן"),
            T("Found", "נמצא"), T("Detail (counts and offsets only)", "פירוט (ספירות וכתובות בלבד)")))
        for mk in f["markers"]:
            o.append("<tr><td>%s</td><td>%s</td><td>%s</td></tr>" % (esc(mk["name"]), T("yes", "כן") if mk["found"]
                                                                    else T("no", "לא"), esc(mk["detail"])))
        o.append("</table>")
        pv = f["privacy"]["totals"]
        o.append("<p class='small'>%s</p>" % T(
            "Privacy scan (counts only): %d text runs, %d Hebrew runs, %d callsign-like, %d seven-digit numbers." % (
                pv["ascii_runs"], pv["hebrew_runs"], pv["callsign_like"], pv["seven_digit_numbers"]),
            "סריקת פרטיות (ספירות בלבד): %d רצפי טקסט, %d רצפים בעברית, %d דמויי אות קריאה, %d מספרים בני 7 ספרות." % (
                pv["ascii_runs"], pv["hebrew_runs"], pv["callsign_like"], pv["seven_digit_numbers"])))
    cmp_ = rep.get("comparison")
    if cmp_:
        o.append("<h2>%s</h2>" % T("Comparison", "השוואה"))
        if cmp_["identical"]:
            o.append("<div class='ok'>%s</div>" % T("The two reads are identical (same SHA-256). The read is "
                                                    "repeatable.", "שתי הקריאות זהות (אותו SHA-256). הקריאה יציבה."))
        else:
            o.append("<div class='warn'>%s</div>" % T(
                "%d bytes differ in %d ranges, %d sectors; %d bits 1&rarr;0 (programmed), %d bits 0&rarr;1 (erased)."
                % (cmp_["changed_bytes"], cmp_["range_count"], cmp_["changed_sectors"], cmp_["bits_programmed_1to0"],
                   cmp_["bits_erased_0to1"]),
                "%d בתים שונים ב-%d טווחים, %d סקטורים; %d ביטים 1&larr;0 (נכתבו), %d ביטים 0&larr;1 (נמחקו)." % (
                    cmp_["changed_bytes"], cmp_["range_count"], cmp_["changed_sectors"],
                    cmp_["bits_programmed_1to0"], cmp_["bits_erased_0to1"])))
            o.append("<p class='small'>%s</p>" % T(
                "Expected between two reads of the same radio: changes only in the settings ring and journal (the "
                "radio saves settings when it is used). Changes elsewhere: read again; if they repeat, keep both "
                "reports.", "צפוי בין שתי קריאות של אותו מכשיר: שינויים רק בטבעת ההגדרות וביומן (המכשיר שומר "
                "הגדרות בשימוש). שינויים במקום אחר: קרא שוב; אם הם חוזרים, שמור את שני הדוחות."))
            o.append("<table><tr><th>%s</th><th>%s</th><th>%s</th><th>1&rarr;0</th><th>0&rarr;1</th><th>%s</th>"
                     "<th>%s</th></tr>" % (T("Address", "כתובת"), T("Region", "אזור"), T("Bytes", "בתים"),
                                           T("Change", "שינוי"), T("Ownership", "בעלות")))
            for r in rep["sector_changes"][:400]:
                o.append("<tr><td><code>%s</code></td><td>%s</td><td>%d</td><td>%d</td><td>%d</td><td>%s</td>"
                         "<td>%s</td></tr>" % (r["address"], esc(r["region"]), r["changed_bytes"], r["bits_1to0"],
                                               r["bits_0to1"], esc(r["change"]), esc(r["ownership"])))
            o.append("</table>")
            if len(rep["sector_changes"]) > 400:
                o.append("<p class='small'>%s</p>" % T("More rows in changes.csv.", "שורות נוספות ב-changes.csv."))
    o.append("<p class='small'>%s</p>" % T(
        "Files written next to this report: summary.json, regions.csv, sectors.csv, changes.csv (comparisons), "
        "memory_map.svg.", "קבצים שנכתבו ליד הדוח: summary.json, regions.csv, sectors.csv, changes.csv (בהשוואה), "
        "memory_map.svg."))
    o.append("<script>function setLang(l){document.documentElement.setAttribute('data-lang',l);"
             "document.documentElement.dir=l==='he'?'rtl':'ltr';try{localStorage.setItem('m17l-lang',l)}catch(e){}}"
             "try{const l=localStorage.getItem('m17l-lang');if(l)setLang(l)}catch(e){}</script></body></html>")
    return "".join(o)


# ------------------------------------------------------------------------------------------------------------------ #
# Commands                                                                                                            #
# ------------------------------------------------------------------------------------------------------------------ #
def default_out(tag):
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    return os.path.join(REPORTS_ROOT, "%s-%s" % (stamp, tag))


def run(paths, out=None, quiet=False, record_latest=True):
    """Analyse one file or compare two. Returns (exit code, output folder, report dict)."""
    out = os.path.abspath(out or default_out("compare" if len(paths) == 2 else "analyze"))
    for p in paths:
        if os.path.abspath(p).startswith(out + os.sep) or os.path.abspath(p) == out:
            print("refused: the output folder would contain an input", file=sys.stderr)
            return 2, out, None
    checks, datas, infos = [], [], []
    for p in paths:
        chk, d, io_ = analyze_file(p)
        checks.append(chk)
        if d is None:
            print("%s\n%s" % (chk["en"], chk["he"]), file=sys.stderr)
            return 4, out, None
        datas.append(d)
        infos.append(io_)
    rep = {"schema": "m17link-storage-report/2", "tool_version": VERSION,
           "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
           "label": "OFFLINE ANALYSIS of owner-selected files (read-only); observations, not ownership",
           "privacy": "counts, offsets and hashes only; no stored text, identifiers or contents",
           "files": [{k: v for k, v in i.items() if k != "sector_codes"} for i, _ in infos]}
    changes = None
    if len(datas) == 2:
        rep["comparison"] = ab.compare(datas[0], datas[1])
        rep["comparison"]["same_sha256"] = infos[0][0]["sha256"] == infos[1][0]["sha256"]
        changes = sector_changes(datas[0], datas[1], infos[0][0]["kind"], infos[0][1], infos[1][1])
        rep["sector_changes"] = changes
        by = {}
        for r in changes:
            by[r["change"]] = by.get(r["change"], 0) + 1
        rep["comparison"]["changes_by_kind"] = by
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "summary.json"), "w", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    write_csvs(out, [i for i, _ in infos], changes)
    svg = memory_map_svg([(i, o) for i, o in infos])
    with open(os.path.join(out, "memory_map.svg"), "w", encoding="utf-8") as fh:
        fh.write(svg)
    with open(os.path.join(out, "report.html"), "w", encoding="utf-8") as fh:
        fh.write(render_html(rep, [(i, o) for i, o in infos]))
    # the inputs must be exactly as they were
    for p, (i, _) in zip(paths, infos):
        with open(p, "rb") as fh:
            if hashlib.sha256(fh.read()).hexdigest() != i["sha256"]:
                print("WARNING: %s changed during the run (not by this tool)" % p, file=sys.stderr)
                return 3, out, rep
    try:
        if not record_latest:
            raise OSError
        os.makedirs(REPORTS_ROOT, exist_ok=True)
        with open(os.path.join(REPORTS_ROOT, "LATEST.txt"), "w", encoding="utf-8") as fh:
            fh.write(out + "\n")
    except OSError:
        pass
    if not quiet:
        for i, _ in infos:
            c = i["input_check"]
            print("%s: %d bytes, sha256 %s, %s" % (i["file"], i["size"], i["sha256"], c["status"]))
            print("  " + ", ".join("%s %.1f%%" % (k, i["observed_percent"][k]) for k in ab.OBS_ORDER))
            if i["privacy"]["likely_personal_data"]:
                print("  PRIVACY: " + i["privacy"]["en"])
        if "comparison" in rep:
            c = rep["comparison"]
            print("compare: " + ("IDENTICAL" if c["identical"] else "%d bytes differ in %d sectors" % (
                c["changed_bytes"], c["changed_sectors"])))
        print("report: %s" % os.path.join(out, "report.html"))
    return 0, out, rep


def latest_report():
    try:
        with open(os.path.join(REPORTS_ROOT, "LATEST.txt"), encoding="utf-8") as fh:
            p = os.path.join(fh.read().strip(), "report.html")
        return p if os.path.isfile(p) else None
    except OSError:
        return None


def selftest():
    """SYNTHETIC images only. Builds two reads in a temporary folder, analyses and compares them, and checks that
    the inputs are untouched and that no fake private marker reaches any output."""
    sys.path.insert(0, os.path.join(HERE, "..", "..", "tests", "storage"))
    try:
        import synth_images as si
    except ImportError:
        print("selftest needs tests/storage/synth_images.py (run it from the repository)", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "read1"))
        os.makedirs(os.path.join(td, "read2"))
        a = si.data_image(seed=1)
        b = bytearray(a)
        b[0x711000 + 256 * 5:0x711000 + 256 * 5 + 4] = b"\x4f\x53\x45\x54"   # one more settings slot programmed
        p1, p2 = os.path.join(td, "read1", "q128.bin"), os.path.join(td, "read2", "q128.bin")
        for p, d in ((p1, a), (p2, b)):
            with open(p, "wb") as fh:
                fh.write(d)
        before = [os.stat(p).st_mtime_ns for p in (p1, p2)]
        x, y = find_pair(td)
        rc, out, rep = run([x, y], out=os.path.join(td, "report"), quiet=True, record_latest=False)
        ok = rc == 0 and [os.stat(p).st_mtime_ns for p in (p1, p2)] == before
        blob = b""
        for fn in os.listdir(out):
            with open(os.path.join(out, fn), "rb") as fh:
                blob += fh.read()
        leaks = [m for m in (si.FAKE_CALLSIGN, si.FAKE_NAME, si.FAKE_PIN) if m in blob]
        ok = ok and not leaks and rep["comparison"]["changed_sectors"] == 1
        print("selftest (SYNTHETIC): %s; inputs unchanged; private markers in outputs: %d; outputs: %s" % (
            "PASS" if ok else "FAIL", len(leaks), ", ".join(sorted(os.listdir(out)))))
        return 0 if ok else 1


def gui():
    try:
        import threading
        import tkinter as tk
        from tkinter import filedialog, messagebox
    except ImportError:
        print("tkinter is not available; use the command line (analyze / compare / open)", file=sys.stderr)
        return 2
    root = tk.Tk()
    root.title("M17Link storage tools / כלי אחסון")
    lang = {"v": "he"}
    texts = {
        "he": ["ניתוח גיבוי (קריאה בלבד)", "השוואת שתי קריאות", "השוואת תיקייה (read1/read2)", "פתיחת הדוח האחרון",
               "English", "הכלי קורא קבצים בלבד. לא נשלח דבר ולא נוצר קשר עם מכשיר."],
        "en": ["Analyze a backup (read-only)", "Compare two reads", "Compare a folder (read1/read2)",
               "Open the latest report", "עברית", "The tool only reads files. Nothing is sent; no radio is contacted."],
    }
    status = tk.StringVar(value="")
    buttons = []

    def go(paths):
        def work():
            rc, out, _ = run(paths, quiet=True)
            status.set(("OK: " if rc == 0 else "Error %d: " % rc) + out)
            if rc == 0:
                webbrowser.open("file://" + os.path.join(out, "report.html"))
        threading.Thread(target=work, daemon=True).start()
        status.set("…")

    def one():
        p = filedialog.askopenfilename(filetypes=[("flash backup", "*.bin"), ("all", "*.*")])
        if p:
            go([p])

    def two():
        a = filedialog.askopenfilename(title="1", filetypes=[("flash backup", "*.bin"), ("all", "*.*")])
        b = a and filedialog.askopenfilename(title="2", filetypes=[("flash backup", "*.bin"), ("all", "*.*")])
        if a and b:
            go([a, b])

    def folder():
        d = filedialog.askdirectory()
        if d:
            a, b = find_pair(d)
            missing = [p for p in (a, b) if not os.path.isfile(p)]
            if missing:
                messagebox.showerror("M17Link", "\n".join(missing))
                return
            go([a, b])

    def latest():
        p = latest_report()
        if p:
            webbrowser.open("file://" + p)
        else:
            status.set("no report yet / אין עדיין דוח")

    def relabel():
        t = texts[lang["v"]]
        for btn, s in zip(buttons, t[:5]):
            btn.config(text=s)
        note.config(text=t[5])

    def toggle():
        lang["v"] = "en" if lang["v"] == "he" else "he"
        relabel()
    for fn in (one, two, folder, latest, toggle):
        b = tk.Button(root, width=34, command=fn)
        b.pack(padx=12, pady=4)
        buttons.append(b)
    note = tk.Label(root, wraplength=300)
    note.pack(padx=12, pady=6)
    tk.Label(root, textvariable=status, wraplength=300, fg="#2a5d9f").pack(padx=12, pady=6)
    relabel()
    root.mainloop()
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="M17Link storage tools (Phase 18B): read-only, offline analysis of "
                                             "flash backups. Nothing is uploaded; inputs are never modified.")
    sub = ap.add_subparsers(dest="cmd")
    a1 = sub.add_parser("analyze")
    a1.add_argument("backup")
    a1.add_argument("--out")
    a2 = sub.add_parser("compare")
    a2.add_argument("first", nargs="?")
    a2.add_argument("second", nargs="?")
    a2.add_argument("--folder")
    a2.add_argument("--out")
    a3 = sub.add_parser("open")
    a3.add_argument("--print-only", action="store_true")
    sub.add_parser("gui")
    sub.add_parser("selftest")
    a = ap.parse_args(argv)
    if a.cmd == "analyze":
        return run([a.backup], a.out)[0]
    if a.cmd == "compare":
        if a.folder:
            x, y = find_pair(a.folder)
            if x is None:
                print("not a folder: %s\nהתיקייה לא נמצאה: %s" % (a.folder, a.folder), file=sys.stderr)
                return 4
        elif a.first and a.second:
            x, y = a.first, a.second
        else:
            print("compare needs two files or --folder", file=sys.stderr)
            return 2
        return run([x, y], a.out)[0]
    if a.cmd == "open":
        p = latest_report()
        if not p:
            print("no report yet: run ANALYZE_BACKUP or COMPARE_BACKUPS first\nאין עדיין דוח: הרץ קודם ניתוח או "
                  "השוואה", file=sys.stderr)
            return 4
        print(p)
        if not a.print_only:
            webbrowser.open("file://" + p)
        return 0
    if a.cmd == "gui":
        return gui()
    if a.cmd == "selftest":
        return selftest()
    ap.print_help()
    return 2


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())

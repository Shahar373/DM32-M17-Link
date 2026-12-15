#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""M17Link offline backup analyzer (Phase 18A). READ-ONLY. OFFLINE.

Inspects a backup file the owner selects (q128.bin: 16 MiB data flash; progmem.bin: 1 MiB program flash; or any
file) and, optionally, compares it with a second one. It never modifies, moves or renames an input, never connects
to a network and never prints stored text: no callsigns, names, contact entries, DMR IDs, PINs or message text.
It reports sizes, SHA-256, which 4 KB sectors are erased or hold data, structure markers documented in the
RadioFoundry sources, and the ranges that differ between two files.

    analyze_backup.py BACKUP [OTHER_BACKUP] [--out DIR] [--kind auto|data|program|raw] [--no-html]

Output (in DIR, default ./m17link-storage-report): report.html (self-contained, English and Hebrew), summary.json.

What the observed contents show is NOT ownership. An erased sector is not a free sector. Ownership comes from the
source-based map (ownership.py, docs/phase18a/FLASH_OWNERSHIP.md), which the report shows beside the observations.
"""
import argparse
import datetime
import hashlib
import html
import json
import math
import os
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ownership  # noqa: E402

SECTOR = 4096
DATA_SIZE = 0x1000000
PROG_SIZE = 0x100000
VERSION = "1.0"

# Observed sector classes (what the bytes look like, nothing more)
ERASED, ZERO, UNIFORM, LOWENT, DATA, HIGHENT = "erased", "zero", "uniform", "sparse", "data", "dense"
OBS_ORDER = [ERASED, ZERO, UNIFORM, LOWENT, DATA, HIGHENT]
OBS_CODE = {ERASED: "e", ZERO: "z", UNIFORM: "u", LOWENT: "s", DATA: "d", HIGHENT: "h"}


class InputChanged(Exception):
    pass


def stat_key(path):
    st = os.stat(path)
    return (st.st_size, st.st_mtime_ns)


def read_input(path):
    """Read the whole file once, read-only, and confirm it did not change while it was read."""
    before = stat_key(path)
    with open(path, "rb") as fh:
        data = fh.read()
    if stat_key(path) != before or len(data) != before[0]:
        raise InputChanged(path)
    return data


def entropy(block):
    counts = [0] * 256
    for b in block:
        counts[b] += 1
    n = len(block)
    e = 0.0
    for c in counts:
        if c:
            p = c / n
            e -= p * math.log2(p)
    return e


def classify_sector(block):
    if block.count(0xFF) == len(block):
        return ERASED, 0.0
    if block.count(0) == len(block):
        return ZERO, 0.0
    if block.count(block[0]) == len(block):
        return UNIFORM, 0.0
    ff = block.count(0xFF)
    if ff > len(block) * 0.85:
        return LOWENT, 0.0
    # entropy on a sample keeps a 16 MiB image fast
    e = entropy(block[::4])
    return (HIGHENT if e >= 7.2 else DATA), e


def crc32(b):
    return zlib.crc32(b) & 0xFFFFFFFF


def kind_of(data, forced):
    if forced != "auto":
        return forced
    if len(data) == DATA_SIZE:
        return "data"
    if len(data) == PROG_SIZE:
        return "program"
    return "raw"


# ---- structure markers with source evidence (counts and positions only, never contents) ----
def markers_data(d):
    m = []

    def add(name, found, detail, source):
        m.append({"name": name, "found": bool(found), "detail": detail, "source": source})

    # stock codeplug translation layer: last byte of each page is its logical block id (hardware-dm32.md 10.1, 11.1)
    ids = [d[a + 0xFFF] for a in range(0x1000, 0xC9000, SECTOR)]
    cal = [0x1000 + i * SECTOR for i, v in enumerate(ids) if v == 2]
    used = sum(1 for v in ids if v != 0xFF)
    add("stock codeplug pages with a block id", used, "%d of 200 pages carry a block id" % used,
        "RF docs/spec/hardware-dm32.md 10.1")
    add("factory calibration page (block id 2)", len(cal) == 1,
        ("at 0x%06X" % cal[0]) if len(cal) == 1 else ("%d pages tagged 2" % len(cal)),
        "RF docs/spec/hardware-dm32.md 11.1 (offset only; contents are not shown)")
    add("decoded calibration copy header at 0x710000", d[0x710000:0x710008] == bytes.fromhex("00400047FFFFFFFF"), "header 00 40 00 47 FF FF FF FF", "RF docs/spec/hardware-dm32.md 10.1")
    # RFKV
    h = d[0x70E000:0x70E010]
    if h[:4] == b"RFKV":
        ver, hl, dl = h[4], h[5], struct.unpack_from("<H", h, 6)[0]
        crc_ok = hl == 16 and dl <= 4096 - 16 and crc32(d[0x70E010:0x70E010 + dl]) == struct.unpack_from("<I", h, 8)[0]
        add("RFKV codeplug settings area", True, "version %d, %d bytes of entries, CRC %s" %
            (ver, dl, "good" if crc_ok else "BAD"), "RF docs/spec/codeplug-settings.md 2.1")
    else:
        add("RFKV codeplug settings area", False, "no magic at 0x70E000", "RF docs/spec/codeplug-settings.md 2.1")
    # settings ring
    valid, free, other, seqs = 0, 0, 0, []
    for a in range(0x711000, 0x719000, 256):
        s = d[a:a + 256]
        if s.count(0xFF) == 256:
            free += 1
            continue
        magic, seq, lay, n = struct.unpack_from("<IIHH", s, 0)
        if magic == 0x5445534F and n <= 236 and struct.unpack_from("<I", s, 252)[0] == 0 and \
                crc32(s[:12 + n]) == struct.unpack_from("<I", s, 12 + n)[0]:
            valid += 1
            seqs.append(seq)
        else:
            other += 1
    add("settings ring records ('OSET')", valid, "%d valid, %d free, %d other slots%s" %
        (valid, free, other, (", sequence %d..%d" % (min(seqs), max(seqs))) if seqs else ""),
        "RF docs/spec/settings-store.md 2")
    j0 = d[0x719000:0x719004]
    jstate = {b"OJNL": "sector rewrite header", b"OJN2": "patch header", b"\xff\xff\xff\xff": "blank"}.get(j0,
                                                                                                         "other bytes")
    add("sector journal J0", j0 in (b"OJNL", b"OJN2"), jstate, "RF docs/spec/settings-store.md 4")
    add("open-firmware custom data ('OpenGD77')", d[0x720000:0x720008] == b"OpenGD77", "at 0x720000",
        "RF docs/spec/open-firmware-cps.md 7.4")
    idh = d[0x750000:0x75000C]
    if idh[:2] == b"Id":
        cnt = struct.unpack_from("<I", idh, 8)[0]
        add("DMR ID database header", True, "format byte 0x%02X, %d records (contents not shown)" % (idh[2], cnt),
            "RF docs/spec/open-firmware-cps.md 7.5")
    else:
        add("DMR ID database header", False, "no 'Id' header at 0x750000", "RF docs/spec/open-firmware-cps.md 7.5")
    vp = d[0x7AF400:0x7AF408]
    add("voice prompts file ('VP')", vp[:2] == b"VP", ("version %d" % struct.unpack_from("<I", vp, 4)[0])
        if vp[:2] == b"VP" else "no header at 0x7AF400", "RF docs/spec/open-firmware-cps.md 7.6")
    add("native codeplug header ('ODRN')", d[0xF00000:0xF00004] == b"ODRN", "at 0xF00000",
        "RF docs/spec/codeplug-native.md 4; RF core/storage/storage.h:97")
    # zones / channels in use: counts only
    zb = d[0x700000 + 0x8010:0x700000 + 0x8030]
    cb = d[0x700000 + 0x3780:0x700000 + 0x3790]
    if zb.count(0xFF) != len(zb):
        add("open-firmware zones in use", True, "%d zone slots" % sum(bin(x).count("1") for x in zb),
            "RF docs/spec/open-firmware-cps.md 7.2")
    if cb.count(0xFF) != len(cb):
        add("open-firmware channels 1-128 in use", True, "%d channels" % sum(bin(x).count("1") for x in cb),
            "RF docs/spec/open-firmware-cps.md 7.2")
    m.extend(markers_ours(d))
    return m


def markers_ours(d):
    """M17Link formats: the Phase 18A research container (M17P) and the Phase 7 log (M17G). Expected: none."""
    m17p = m17g = 0
    for a in range(0, len(d) - 24, SECTOR):
        h = d[a:a + 24]
        if h[:4] == b"M17P" and crc32(h[:20]) == struct.unpack_from("<I", h, 20)[0]:
            m17p += 1
        elif h[:4] == b"M17G":
            m17g += 1
    return [{"name": "M17Link research store sectors ('M17P')", "found": m17p > 0, "detail": "%d sectors" % m17p,
             "source": "research/storage/lib/m17s.h"},
            {"name": "M17Link Phase 7 log sectors ('M17G')", "found": m17g > 0, "detail": "%d sectors" % m17g,
             "source": "firmware/apps/m17l_log.h"}]


def markers_program(d):
    m = []
    boot = d[0:0xC000]
    m.append({"name": "bootloader range holds data", "found": boot.count(0xFF) != len(boot),
              "detail": "0x000000-0x00BFFF", "source": "RF docs/spec/hardware-dm32.md 17"})
    app = d[0xC000:0xE8000]
    used = sum(1 for a in range(0, len(app), SECTOR) if app[a:a + SECTOR].count(0xFF) != SECTOR)
    m.append({"name": "application sectors with data", "found": used > 0, "detail": "%d of %d" % (used, len(app) //
                                                                                                SECTOR),
              "source": "RF boards/dm32/memory.ld"})
    hdr = d[0xE8000:0xE8004]
    m.append({"name": "codec slot header ('DDRC')", "found": hdr == b"DDRC", "detail": "at 0xE8000",
              "source": "ML docs/memory/EXTERNAL_FLASH.md 2; RF docs/spec/codec-dm32.md"})
    return m


def sector_map(d):
    obs = []
    counts = {k: 0 for k in OBS_ORDER}
    for a in range(0, len(d), SECTOR):
        c, _ = classify_sector(d[a:a + SECTOR])
        obs.append(c)
        counts[c] += 1
    return obs, counts


def region_rows(obs, kind):
    rows = []
    if kind == "data":
        for r in ownership.regions():
            s0, s1 = r["start"] // SECTOR, r["end"] // SECTOR
            c = {k: 0 for k in OBS_ORDER}
            for i in range(s0, min(s1, len(obs))):
                c[obs[i]] += 1
            rows.append({"start": "0x%06X" % r["start"], "end": "0x%06X" % (r["end"] - 1), "name": r["name"],
                         "ownership": r["class"], "confidence": r["confidence"], "sectors": s1 - s0, "observed": c})
    elif kind == "program":
        for r in ownership.PROGRAM_FLASH:
            s0, s1 = r["start"] // SECTOR, r["end"] // SECTOR
            c = {k: 0 for k in OBS_ORDER}
            for i in range(s0, min(s1, len(obs))):
                c[obs[i]] += 1
            rows.append({"start": "0x%06X" % r["start"], "end": "0x%06X" % (r["end"] - 1), "name": r["name"],
                         "ownership": r["class"], "confidence": r["confidence"], "sectors": s1 - s0, "observed": c})
    return rows


def compare(a, b, gap=16, limit=2000):
    """Ranges that differ (merged across gaps shorter than `gap`), counted bits programmed (1->0) and erased (0->1)."""
    n = min(len(a), len(b))
    ranges = []
    changed = prog_bits = erase_bits = 0
    cur = None
    for base in range(0, n, SECTOR):
        x, y = a[base:base + SECTOR], b[base:base + SECTOR]
        if x == y:
            continue
        for i in range(min(len(x), len(y))):
            if x[i] != y[i]:
                p = base + i
                changed += 1
                prog_bits += bin(x[i] & ~y[i] & 0xFF).count("1")
                erase_bits += bin(~x[i] & y[i] & 0xFF).count("1")
                if cur and p - cur[1] <= gap:
                    cur[1] = p + 1
                else:
                    if cur:
                        ranges.append(cur)
                    cur = [p, p + 1]
    if cur:
        ranges.append(cur)
    sectors = sorted({s // SECTOR for r0, r1 in ranges for s in range(r0 - r0 % SECTOR, r1, SECTOR)})
    out = {"size_a": len(a), "size_b": len(b), "identical": a == b, "changed_bytes": changed,
           "bits_programmed_1to0": prog_bits, "bits_erased_0to1": erase_bits, "changed_sectors": len(sectors),
           "range_count": len(ranges), "ranges": [{"start": "0x%06X" % r0, "end": "0x%06X" % (r1 - 1),
                                                    "bytes": r1 - r0} for r0, r1 in ranges[:limit]],
           "ranges_truncated": len(ranges) > limit}
    if len(a) == DATA_SIZE and len(b) == DATA_SIZE:
        per = {}
        for r0, r1 in ranges:
            p = r0
            while p < r1:  # split a range at region boundaries
                reg = ownership.classify(p)
                end = min(r1, reg["end"]) if reg else r1
                key = reg["name"] if reg else "?"
                per[key] = per.get(key, 0) + (end - p)
                p = end
        out["changed_bytes_by_region"] = per
    if len(a) != len(b):
        out["note"] = "sizes differ: only the first %d bytes were compared" % n
    return out


def analyze_one(path, kind_opt):
    d = read_input(path)
    sha = hashlib.sha256(d).hexdigest()
    kind = kind_of(d, kind_opt)
    obs, counts = sector_map(d)
    markers = markers_data(d) if kind == "data" and len(d) == DATA_SIZE else \
        markers_program(d) if kind == "program" and len(d) == PROG_SIZE else markers_ours(d)
    total = len(obs)
    return d, {
        "file": os.path.basename(path), "size": len(d), "sha256": sha, "kind": kind,
        "sectors": total, "observed_sectors": counts,
        "observed_percent": {k: round(100.0 * v / total, 2) if total else 0 for k, v in counts.items()},
        "regions": region_rows(obs, kind), "markers": markers, "sector_codes": "".join(OBS_CODE[c] for c in obs),
    }


HTML_HEAD = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>M17Link backup analysis</title>
<style>
body{font-family:system-ui,-apple-system,"Segoe UI",Arial,sans-serif;margin:24px;color:#1d2433;background:#fbfbfd;max-width:1180px}
h1{font-size:22px;margin:0 0 4px} h2{font-size:17px;margin:28px 0 8px;border-bottom:1px solid #dfe3ea;padding-bottom:4px}
.he{direction:rtl;unicode-bidi:isolate;color:#46506a;font-size:14px}
.warn{background:#fff6e0;border:1px solid #e9c46a;padding:10px 12px;border-radius:6px}
table{border-collapse:collapse;font-size:13px;margin:6px 0} th,td{border:1px solid #dfe3ea;padding:4px 6px;text-align:left;vertical-align:top}
th{background:#f1f3f7} code{font-size:12px} .k{display:inline-block;width:12px;height:12px;border-radius:2px;margin-right:4px;vertical-align:middle}
canvas{border:1px solid #dfe3ea;image-rendering:pixelated} .grid{display:flex;gap:24px;flex-wrap:wrap}
.small{font-size:12px;color:#5b6478}
</style></head><body>
"""

OBS_COLORS = {ERASED: "#e8ecf2", ZERO: "#9aa5b8", UNIFORM: "#c3cad6", LOWENT: "#8fb8de", DATA: "#3a78b5",
              HIGHENT: "#173e6b"}
OWN_COLORS = {ownership.CU: "#b5473a", ownership.CR: "#d98b2b", ownership.PU: "#e9c46a", ownership.UK: "#8d8d8d",
              ownership.CF: "#2a9d8f"}
OBS_LABEL = {ERASED: ("erased (all 0xFF)", "מחוק"), ZERO: ("all zero", "אפסים"), UNIFORM: ("one repeated byte",
             "בית חוזר"), LOWENT: ("mostly erased, some data", "רוב מחוק"), DATA: ("data", "נתונים"),
             HIGHENT: ("dense data (compressed / audio-like)", "נתונים דחוסים")}
OWN_LABEL = {ownership.CU: "בשימוש (מאומת)", ownership.CR: "שמור (מאומת)", ownership.PU: "ייתכן שבשימוש",
             ownership.UK: "לא ידוע", ownership.CF: "מועמד לבדיקה עתידית"}


def e(s):
    return html.escape(str(s))


def render_html(rep):
    out = [HTML_HEAD]
    out.append("<h1>M17Link offline backup analysis</h1><div class='he'>ניתוח גיבוי לא מקוון — קריאה בלבד</div>")
    out.append("<p class='small'>Tool %s, generated %s. SYNTHETIC/OWNER DATA analysed offline; nothing was uploaded."
               "</p>" % (VERSION, e(rep["generated"])))
    out.append("<div class='warn'><b>Observed contents are not ownership.</b> An erased sector is <b>not</b> free "
               "space: the stock firmware, RadioFoundry or a future feature may own it. Ownership comes from the "
               "source-based map (FLASH_OWNERSHIP.md). No stored text (callsigns, names, contacts, IDs, PINs, "
               "messages) is shown in this report."
               "<div class='he'>תוכן שנצפה אינו בעלות. סקטור מחוק אינו מקום פנוי. הדוח אינו מציג טקסט שמור.</div>"
               "</div>")
    for f in rep["files"]:
        out.append("<h2>%s <span class='he'>קובץ</span></h2>" % e(f["file"]))
        out.append("<table><tr><th>Size <span class='he'>גודל</span></th><td>%d bytes (%.2f MiB)</td></tr>"
                   "<tr><th>SHA-256</th><td><code>%s</code></td></tr><tr><th>Kind <span class='he'>סוג</span></th>"
                   "<td>%s</td></tr></table>" % (f["size"], f["size"] / 1048576, e(f["sha256"]), e(f["kind"])))
        out.append("<table><tr><th>Observed sector class</th><th class='he'>סיווג נצפה</th><th>Sectors</th><th>%</th>"
                   "</tr>")
        for k in OBS_ORDER:
            out.append("<tr><td><span class='k' style='background:%s'></span>%s</td><td class='he'>%s</td><td>%d</td>"
                       "<td>%.2f</td></tr>" % (OBS_COLORS[k], e(OBS_LABEL[k][0]), OBS_LABEL[k][1],
                                               f["observed_sectors"][k], f["observed_percent"][k]))
        out.append("</table>")
        cid = "c%d" % rep["files"].index(f)
        out.append("<div class='grid'><div><b>Observed (4 KB sectors)</b> <span class='he'>נצפה</span><br>"
                   "<canvas id='%s_o' width='256' height='256'></canvas></div>" % cid)
        if f["kind"] == "data":
            out.append("<div><b>Ownership from sources</b> <span class='he'>בעלות לפי מקורות</span><br>"
                       "<canvas id='%s_w' width='256' height='256'></canvas></div>" % cid)
        out.append("<div class='small'>")
        for k in OBS_ORDER:
            out.append("<div><span class='k' style='background:%s'></span>%s</div>" % (OBS_COLORS[k],
                                                                                   e(OBS_LABEL[k][0])))
        if f["kind"] == "data":
            out.append("<hr>")
            for k, c in OWN_COLORS.items():
                out.append("<div><span class='k' style='background:%s'></span>%s / <span class='he'>%s</span></div>"
                           % (c, e(k), OWN_LABEL[k]))
        out.append("<p>Each square is one 4 KB sector, row by row from address 0. Hover for the address.</p>"
                   "</div></div>")
        if f["regions"]:
            out.append("<h2>Regions: ownership beside observation <span class='he'>אזורים</span></h2><table><tr>"
                       "<th>Range</th><th>Region</th><th>Ownership (sources)</th><th>Conf.</th><th>Sectors</th>"
                       "<th>Observed: erased / data / dense / other</th></tr>")
            for r in f["regions"]:
                o = r["observed"]
                other = o[ZERO] + o[UNIFORM] + o[LOWENT]
                out.append("<tr><td><code>%s-%s</code></td><td>%s</td><td><span class='k' style='background:%s'>"
                           "</span>%s</td><td>%s</td><td>%d</td><td>%d / %d / %d / %d</td></tr>" %
                           (r["start"], r["end"], e(r["name"]), OWN_COLORS.get(r["ownership"], "#fff"),
                            e(r["ownership"]), e(r["confidence"]), r["sectors"], o[ERASED], o[DATA], o[HIGHENT],
                            other))
            out.append("</table>")
        out.append("<h2>Structure markers (source-documented) <span class='he'>סמנים מבניים</span></h2><table><tr>"
                   "<th>Marker</th><th>Found</th><th>Detail (counts and offsets only)</th><th>Source</th></tr>")
        for mk in f["markers"]:
            out.append("<tr><td>%s</td><td>%s</td><td>%s</td><td class='small'>%s</td></tr>" %
                       (e(mk["name"]), "yes" if mk["found"] else "no", e(mk["detail"]), e(mk["source"])))
        out.append("</table>")
    if rep.get("comparison"):
        c = rep["comparison"]
        out.append("<h2>Comparison <span class='he'>השוואה</span></h2>")
        if c["identical"]:
            out.append("<p><b>The two files are identical</b> (same SHA-256). <span class='he'>הקבצים זהים.</span></p>")
        else:
            out.append("<p>%d bytes differ in %d ranges across %d sectors; %d bits went 1&rarr;0 (programmed), %d "
                       "bits 0&rarr;1 (erased). %s</p>" % (c["changed_bytes"], c["range_count"], c["changed_sectors"],
                                                           c["bits_programmed_1to0"], c["bits_erased_0to1"],
                                                           e(c.get("note", ""))))
            if c.get("changed_bytes_by_region"):
                out.append("<table><tr><th>Region</th><th>Changed bytes</th></tr>")
                for k, v in sorted(c["changed_bytes_by_region"].items(), key=lambda kv: -kv[1]):
                    out.append("<tr><td>%s</td><td>%d</td></tr>" % (e(k), v))
                out.append("</table>")
            out.append("<table><tr><th>Start</th><th>End</th><th>Bytes</th></tr>")
            for r in c["ranges"][:300]:
                out.append("<tr><td><code>%s</code></td><td><code>%s</code></td><td>%d</td></tr>" %
                           (r["start"], r["end"], r["bytes"]))
            out.append("</table>")
            if c["range_count"] > 300:
                out.append("<p class='small'>%d more ranges in summary.json.</p>" % (c["range_count"] - 300))
    # canvases
    own = ""
    if any(f["kind"] == "data" for f in rep["files"]):
        codes = []
        keys = list(OWN_COLORS)
        for a in range(0, DATA_SIZE, SECTOR):
            r = ownership.classify(a)
            codes.append(str(keys.index(r["class"])) if r else "9")
        own = "".join(codes)
    out.append("<script>\nconst OC=%s, WC=%s, OWN=%s, FILES=%s;\n" % (
        json.dumps({OBS_CODE[k]: v for k, v in OBS_COLORS.items()}), json.dumps(list(OWN_COLORS.values())),
        json.dumps(own), json.dumps([[f["sector_codes"], f["kind"]] for f in rep["files"]])))
    out.append("""function draw(id, codes, color){const c=document.getElementById(id); if(!c) return;
 const n=codes.length, w=Math.ceil(Math.sqrt(n)), s=Math.max(1, Math.floor(256/w)); c.width=w*s; c.height=Math.ceil(n/w)*s;
 const g=c.getContext('2d'); for(let i=0;i<n;i++){g.fillStyle=color(codes[i]); g.fillRect((i%w)*s, Math.floor(i/w)*s, s, s);}
 c.title='sector grid'; c.onmousemove=ev=>{const r=c.getBoundingClientRect(); const x=Math.floor((ev.clientX-r.left)/s), y=Math.floor((ev.clientY-r.top)/s);
 const i=y*w+x; if(i<n) c.title='0x'+(i*4096).toString(16).toUpperCase().padStart(6,'0');};}
FILES.forEach((f,k)=>{draw('c'+k+'_o', f[0], ch=>OC[ch]||'#fff'); if(f[1]==='data') draw('c'+k+'_w', OWN, ch=>WC[+ch]||'#fff');});
</script></body></html>
""")
    return "".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Read-only, offline analysis of a radio flash backup (M17Link Phase "
                                             "18A). Nothing is uploaded; inputs are never modified.")
    ap.add_argument("backup", help="backup file, e.g. q128.bin (16 MiB data flash) or progmem.bin (1 MiB)")
    ap.add_argument("other", nargs="?", help="optional second backup to compare with")
    ap.add_argument("--out", default="m17link-storage-report", help="output folder (created if needed)")
    ap.add_argument("--kind", default="auto", choices=["auto", "data", "program", "raw"])
    ap.add_argument("--no-html", action="store_true")
    a = ap.parse_args(argv)
    inputs = [a.backup] + ([a.other] if a.other else [])
    for p in inputs:
        if not os.path.isfile(p):
            print("not a file: %s" % p, file=sys.stderr)
            return 2
    out = os.path.abspath(a.out)
    for p in inputs:
        if os.path.abspath(p) in (out, os.path.join(out, "summary.json"), os.path.join(out, "report.html")):
            print("the output would overwrite an input: %s" % p, file=sys.stderr)
            return 2
    hashes_before = []
    rep = {"schema": "m17link-backup-analysis/1", "tool_version": VERSION,
           "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
           "label": "OFFLINE ANALYSIS of owner-selected files; observations, not ownership",
           "privacy": "no stored text, identifiers or contents are included; counts, offsets and hashes only",
           "files": []}
    datas = []
    for p in inputs:
        try:
            d, info = analyze_one(p, a.kind)
        except InputChanged:
            print("the file changed while it was read: %s" % p, file=sys.stderr)
            return 3
        datas.append(d)
        rep["files"].append(info)
        hashes_before.append(info["sha256"])
    if len(datas) == 2:
        rep["comparison"] = compare(datas[0], datas[1])
        rep["comparison"]["same_sha256"] = hashes_before[0] == hashes_before[1]
    os.makedirs(out, exist_ok=True)
    js = os.path.join(out, "summary.json")
    with open(js, "w", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    if not a.no_html:
        with open(os.path.join(out, "report.html"), "w", encoding="utf-8") as fh:
            fh.write(render_html(rep))
    # inputs unchanged?
    for p, h in zip(inputs, hashes_before):
        with open(p, "rb") as fh:
            if hashlib.sha256(fh.read()).hexdigest() != h:
                print("WARNING: %s changed during the run (not by this tool)" % p, file=sys.stderr)
                return 3
    for f in rep["files"]:
        print("%s: %d bytes, sha256 %s, kind %s" % (f["file"], f["size"], f["sha256"], f["kind"]))
        print("  observed: " + ", ".join("%s %.1f%%" % (k, f["observed_percent"][k]) for k in OBS_ORDER))
        for mk in f["markers"]:
            print("  [%s] %s: %s" % ("x" if mk["found"] else " ", mk["name"], mk["detail"]))
    if "comparison" in rep:
        c = rep["comparison"]
        print("compare: %s" % ("IDENTICAL" if c["identical"] else "%d bytes differ in %d ranges" %
                               (c["changed_bytes"], c["range_count"])))
    print("report: %s" % out)
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())

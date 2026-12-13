#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Rasterize the Hebrew face of the DM32 screen into C data (firmware/rf_tree/core/ui/m17h_font_data.inc).

    tools/radio_ui/hebfont.py [--font FONT.ttf] [--preview PNG] > firmware/rf_tree/core/ui/m17h_font_data.inc

One cell per character in each of RadioFoundry's anti-aliased fixed-cell sizes (6x12, 8x16, 9x18, 12x24, 16x32, the
JetBrains Mono Bold cells of core/ui/fonts), so a Hebrew letter takes the same cell as a Latin one and the existing
width arithmetic holds. A glyph is scaled so its letter height matches the Latin font's capital height in that cell,
narrowed to the cell when wider, centered, put on the same baseline, and kept at 2 bits a pixel (coverage 0..3), the
format of core/ui/font.h: first inked row, number of rows, then the rows.

The source face is Liberation Mono Bold 2.1 (SIL OFL 1.1, Reserved Font Name "Liberation"). The bitmaps are a
derivative of it and carry its license; they are named "M17Link Hebrew bitmap", never "Liberation".
"""
import argparse
import hashlib
import pathlib
import sys

from PIL import Image, ImageDraw, ImageFont

DEFAULT_FONT = "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf"
LATIN_FONT = "/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Bold.ttf"
# (cell width, height, ascent): RadioFoundry's core/ui/fonts/jbmono_*.inc
SIZES = [(6, 12, 9), (8, 16, 12), (9, 18, 14), (12, 24, 19), (16, 32, 26)]
# The face: the 27 letters, maqaf, geresh, gershayim, the sheqel sign (core/ui/m17h_text.h m17h_drawn)
CODES = sorted(list(range(0x05D0, 0x05EB)) + [0x05BE, 0x05F3, 0x05F4, 0x20AA])   # sorted: binary search
SS = 8          # supersampling


def cap_height(path, cw):
    """The capital height, in pixels, of the Latin font scaled to a cw-pixel advance (as tools/fontconv.py does)"""
    probe = ImageFont.truetype(path, 100)
    f = ImageFont.truetype(path, cw * 100 / probe.getlength("0"))
    l, t, r, b = f.getbbox("H", anchor="ls")
    return -t


def glyph(font_path, code, cw, ch, ascent, cap):
    """Coverage rows (0..3) of one cell"""
    big = ImageFont.truetype(font_path, 200)
    l, t, r, b = big.getbbox("ה", anchor="ls")          # he: a letter of full height, no descender
    size = 200 * cap / (-t)
    f = ImageFont.truetype(font_path, size * SS)
    gl, gt, gr, gb = f.getbbox(chr(code), anchor="ls")
    pad = 2 * SS
    img = Image.new("L", (gr - gl + 2 * pad, gb - gt + 2 * pad), 0)
    ImageDraw.Draw(img).text((pad - gl, pad - gt), chr(code), font=f, fill=255, anchor="ls")
    # the baseline in img is at pad - gt; scale down to the cell, narrowing a wide glyph to the cell less a column
    gw = (gr - gl) / SS
    room = cw - (1 if cw >= 8 else 0)
    sx = min(1.0, room / gw) if gw > 0 else 1.0
    w_px = max(1, round(img.width / SS * sx))
    h_px = max(1, round(img.height / SS))
    small = img.resize((w_px, h_px), Image.LANCZOS)
    cell = Image.new("L", (cw, ch), 0)
    x0 = round((cw - (gw * sx)) / 2 - pad / SS * sx)
    y0 = round(ascent - (pad - gt) / SS)
    cell.paste(small, (x0, y0))
    px = cell.load()
    return [[min(3, (px[x, y] * 3 + 100) // 255) for x in range(cw)] for y in range(ch)]


def pack(rows, cw):
    stride = (cw * 2 + 7) // 8
    out = []
    for row in rows:
        for b in range(stride):
            v = 0
            for k in range(4):
                x = b * 4 + k
                if x < cw:
                    v |= row[x] << (6 - 2 * k)
            out.append(v)
    return out


def trimmed(rows):
    inked = [i for i, r in enumerate(rows) if any(r)]
    if not inked:
        return 0, []
    return inked[0], rows[inked[0]:inked[-1] + 1]


def license_text(font_path):
    p = pathlib.Path("/usr/share/doc/fonts-liberation/copyright")
    holders = ["Digitized data copyright (c) 2010 Google Corporation with Reserved Font Arimo, Tinos and Cousine.",
               "Copyright (c) 2012 Red Hat, Inc. with Reserved Font Name Liberation."]
    ofl = ""
    if p.exists():
        t = p.read_text()
        if "SIL OPEN FONT LICENSE" in t:
            body = t[t.index("SIL OPEN FONT LICENSE"):]
            body = body.split("\nFiles:", 1)[0]
            ofl = "\n".join(line[1:] if line.startswith(" ") else line for line in body.splitlines())
            ofl = "\n".join("" if line == "." else line for line in ofl.splitlines())
    return holders, ofl.strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--font", default=DEFAULT_FONT)
    ap.add_argument("--latin", default=LATIN_FONT)
    ap.add_argument("--preview", help="also write a PNG of every glyph at every size, enlarged")
    a = ap.parse_args()
    sha = hashlib.sha256(pathlib.Path(a.font).read_bytes()).hexdigest()
    holders, ofl = license_text(a.font)
    o = []
    o.append("// SPDX-License-Identifier: OFL-1.1")
    for h in holders:
        o.append("// SPDX-FileCopyrightText: " + h)
    o.append("//")
    o.append("// The M17Link Hebrew bitmap face, generated by tools/radio_ui/hebfont.py from Liberation Mono Bold "
             "2.1 (SHA-256")
    o.append("// " + sha + "). Do not edit: regenerate. It is a derivative of that font, under its license (below),")
    o.append("// and is not called Liberation (a Reserved Font Name). The code that draws it is MIT (m17h_font.c).")
    o.append("// %d characters in %d cell sizes, 2 bits a pixel, glyph format of core/ui/font.h." %
             (len(CODES), len(SIZES)))
    o.append("//")
    o.append("// License of the font data:")
    o.append("//")
    for line in ofl.splitlines():
        o.append(("//   " + line).rstrip())
    o.append("")
    o.append("static const uint16_t m17h_font_cp[%d] = {" % len(CODES))
    o.append("\t" + ", ".join("0x%04X" % c for c in CODES))
    o.append("};")
    total = 0
    previews = []
    for cw, ch, asc in SIZES:
        cap = cap_height(a.latin, cw)
        bits, index = [], []
        cells = []
        for c in CODES:
            rows = glyph(a.font, c, cw, ch, asc, cap)
            cells.append(rows)
            top, kept = trimmed(rows)
            index.append(len(bits))
            bits += [top, len(kept)] + pack(kept, cw)
        previews.append((cw, ch, cells))
        name = "m17h_%dx%d" % (cw, ch)
        o.append("")
        o.append("static const uint8_t %s_bits[%d] = {" % (name, len(bits)))
        for i in range(0, len(bits), 16):
            o.append("\t" + ", ".join("0x%02X" % v for v in bits[i:i + 16]) + ",")
        o.append("};")
        o.append("static const uint16_t %s_index[%d] = {" % (name, len(index)))
        o.append("\t" + ", ".join(str(v) for v in index))
        o.append("};")
        total += len(bits) + 2 * len(index)
    o.append("")
    o.append("static const m17h_face_t m17h_faces[%d] = {" % len(SIZES))
    for cw, ch, _ in SIZES:
        o.append("\t{%d, %d, m17h_%dx%d_bits, m17h_%dx%d_index}," % (cw, ch, cw, ch, cw, ch))
    o.append("};")
    o.append("// %d bytes of glyph data and index, %d of code points" % (total, 2 * len(CODES)))
    sys.stdout.write("\n".join(o) + "\n")
    if a.preview:
        scale = 4
        W = sum((cw + 2) * len(CODES) for cw, _, _ in previews[:1])
        width = max((cw + 2) * len(CODES) for cw, _, _ in previews) * scale
        height = sum((ch + 4) for _, ch, _ in previews) * scale
        img = Image.new("L", (width, height), 255)
        y = 0
        for cw, ch, cells in previews:
            for i, rows in enumerate(cells):
                for yy, r in enumerate(rows):
                    for xx, v in enumerate(r):
                        if v:
                            x0 = ((cw + 2) * i + xx) * scale
                            img.paste(255 - v * 85, (x0, (y + yy) * scale, x0 + scale, (y + yy + 1) * scale))
            y += ch + 4
        del W
        img.save(a.preview)


if __name__ == "__main__":
    main()

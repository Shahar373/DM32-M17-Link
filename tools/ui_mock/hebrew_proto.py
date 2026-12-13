#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Hebrew message screens for the DM32 (240x320), a DESIGN PROTOTYPE rendered with Pillow, not RadioFoundry uiSim.

It shows the intended pipeline for the firmware: text stays in logical order (UTF-8) -> logical word wrap ->
per-line bidi reordering (m17link.bidi, the reference for the C port) -> right alignment for RTL paragraphs -> glyphs.
It also measures what a 1-bit-per-pixel Hebrew glyph set costs in flash at the chosen size.

    python3 tools/ui_mock/hebrew_proto.py --out docs/ui-ux/screens/hebrew
Needs a TrueType font with Hebrew glyphs (DejaVu Sans; pass --font on Windows, e.g. C:\\Windows\\Fonts\\arial.ttf).
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host" / "sdk" / "python"))
from m17link import bidi  # noqa: E402

W, H = 240, 320
BG, FG, DIM, ACC, BAR, OK = (10, 12, 16), (225, 230, 235), (120, 128, 140), (64, 170, 255), (28, 32, 40), (80, 200, 120)
FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "DejaVuSans.ttf", "C:/Windows/Fonts/arial.ttf"]
SAMPLES = [("4X1ABC", "שלום עולם", "18:31", "✓✓"), ("4X1ABC", "אני בדרך לנקודה 12", "18:29", "✓"),
           ("N0AAA", "Radio A התקבל בשעה 18:30", "18:30", ""), ("4Z5XYZ", "המרחק הוא 1500 מטר", "18:12", ""),
           ("N0BBB", "בדיקה ABC 123 שלום", "17:55", "")]
HEBREW = "אבגדהוזחטיכלמנסעפצקרשתךםןףץ"


def font(path: str | None, size: int):
    for p in ([path] if path else []) + FONTS:
        try:
            # BASIC layout: no shaping/bidi inside Pillow, the text we pass is already in display order
            return ImageFont.truetype(p, size, layout_engine=ImageFont.Layout.BASIC)
        except OSError:
            continue
    raise SystemExit("no TrueType font with Hebrew glyphs found: pass --font")


def draw_line(d, f, y, logical, x0=6, x1=W - 6, fill=FG, lvl=None):
    """Draw one already-wrapped logical line at y, reordered and aligned by its PARAGRAPH's direction."""
    lvl = bidi.paragraph_level(logical) if lvl is None else lvl
    vis = bidi.visual(logical, lvl)
    w = d.textlength(vis, font=f)
    d.text((x1 - w if lvl else x0, y), vis, font=f, fill=fill)


def header(d, f, title):
    d.rectangle((0, 0, W, 22), fill=BAR)
    d.text((6, 4), "M17 DATA", font=f, fill=ACC)
    d.text((W - 56, 4), "▮▮▮▯ 7.4V", font=f, fill=DIM)
    tw = d.textlength(bidi.visual(title), font=f)
    d.text(((W - tw) / 2, 4), bidi.visual(title), font=f, fill=FG)


def inbox(fs, fm):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    header(d, fs, "הודעות")
    y = 28
    for i, (src, text, t, st) in enumerate(SAMPLES):
        if i == 0:
            d.rectangle((0, y - 2, W, y + 38), fill=(40, 70, 110))
        d.text((6, y), src, font=fs, fill=ACC)
        d.text((W - 6 - d.textlength(t, font=fs), y), t, font=fs, fill=DIM)
        line = bidi.wrap(text, W - 12, lambda s: d.textlength(s, font=fm))[0]
        draw_line(d, fm, y + 16, line)
        y += 44
    d.text((6, H - 18), "OK: open   BACK: back", font=fs, fill=DIM)
    return img


def read(fs, fm, text, src="4X1ABC"):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    header(d, fs, "הודעה")
    d.text((6, 28), f"From {src}  18:31", font=fs, fill=ACC)
    y = 50
    lvl = bidi.paragraph_level(text)
    for line in bidi.wrap(text, W - 12, lambda s: d.textlength(s, font=fm)):
        draw_line(d, fm, y, line, lvl=lvl)
        y += fm.size + 6
    d.text((6, H - 36), "RSSI -97 dBm   CRC OK", font=fs, fill=OK)
    d.text((6, H - 18), "OK: reply   ▼: quick reply", font=fs, fill=DIM)
    return img


def glyph_cost(f) -> dict:
    """Bytes for the 27 Hebrew letters as 1-bpp bitmaps (row-padded), plus a 4-byte header per glyph."""
    total, h_max, w_max = 0, 0, 0
    for ch in HEBREW:
        box = f.getbbox(ch)
        w, h = box[2] - box[0], box[3] - box[1]
        w_max, h_max = max(w_max, w), max(h_max, h)
        total += ((w + 7) // 8) * h + 4
    return {"size_px": f.size, "glyphs": len(HEBREW), "max_w": w_max, "max_h": h_max, "bytes_1bpp": total}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default="docs/ui-ux/screens/hebrew")
    ap.add_argument("--font")
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    fs, fm = font(a.font, 12), font(a.font, 16)
    inbox(fs, fm).save(out / "hebrew_inbox.png")
    read(fs, fm, "אני בדרך לנקודה 12, המרחק הוא 1500 מטר. נגיע בשעה 18:30 (בערך). בדיקה ABC 123 שלום").save(
        out / "hebrew_read_wrap.png")
    read(fs, fm, "Radio A התקבל בשעה 18:30", "N0AAA").save(out / "hebrew_read_mixed.png")
    costs = [glyph_cost(font(a.font, s)) for s in (12, 16, 20)]
    (out / "glyph_cost.json").write_text(json.dumps(costs, indent=1), encoding="utf-8")
    for c in costs:
        print(c)
    return 0


if __name__ == "__main__":
    sys.exit(main())

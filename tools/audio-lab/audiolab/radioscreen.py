# SPDX-License-Identifier: MIT
"""240x320 "Audio Test" screens in the radio's visual language (Phase 22B.7). SIMULATION.

Pixels are drawn with the radio's own bitmap fonts, read at run time from their C sources:
  Latin    RadioFoundry core/ui/fonts/jbmono_{6x12,8x16,12x24}.inc (JetBrains Mono Bold cells, OFL-1.1), from the
           pinned RadioFoundry tree (tools/audio-lab/fetch_rf_reference.sh, firmware/_work/pr or AUDIOLAB_RF_TREE);
  Hebrew   this repository's firmware/rf_tree/core/ui/m17h_font_data.inc (OFL-1.1, from Liberation Mono Bold).
Both are 2-bit anti-aliased cells (core/ui/font.h). Nothing from them is copied into this repository.

Layout and colours were measured from the Phase 19A RadioFoundry-simulator screenshots (status bar 0-16, title 17-33,
22-pixel rows, selection #2061CD, soft keys 304-319). This is a design simulator, not the radio's UI code: the radio
would draw these screens with its own gfx/ui layer. Every number shown comes from the diagnostic engine's status
(no invented measurement); the status bar shows no battery or signal because the simulator has none.

No Pillow: PNGs are written with zlib.
"""
from __future__ import annotations

import os
import re
import struct
import unicodedata
import zlib
from pathlib import Path

import numpy as np

W, H = 240, 320
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]

# colours (RGB888 as the screenshots show them; the radio uses RGB565)
C = {
    "bg": (0, 0, 0), "fg": (255, 255, 255), "dim": (172, 170, 172), "status_bg": (222, 218, 222),
    "status_fg": (0, 0, 0), "tab_bg": (0, 0, 0), "rule": (74, 72, 74), "sel": (32, 97, 205), "keys_bg": (32, 32, 32),
    "keys_fg": (172, 170, 172), "warn": (255, 190, 40), "bad": (240, 70, 70), "ok": (80, 200, 120),
    "meter_bg": (57, 56, 57), "meter": (80, 200, 120), "meter_hot": (255, 190, 40), "meter_clip": (240, 70, 70),
    "rec": (240, 70, 70),
}


class FontsUnavailable(RuntimeError):
    pass


def rf_tree() -> Path | None:
    cands = [os.environ.get("AUDIOLAB_RF_TREE"), ROOT / "firmware" / "_work" / "pr", HERE.parent / "build" / "rf"]
    for c in cands:
        if c and (Path(c) / "core" / "ui" / "fonts" / "jbmono_8x16.inc").exists():
            return Path(c)
    return None


def _ints(text: str) -> list[int]:
    return [int(v, 0) for v in re.findall(r"0x[0-9A-Fa-f]+|\b\d+\b", text)]


def _array(src: str, name: str) -> list[int]:
    m = re.search(name + r"\[[^\]]*\]\s*=\s*\{(.*?)\};", src, re.S)
    if not m:
        raise FontsUnavailable(f"array {name} not found")
    body = re.sub(r"//[^\n]*", "", m.group(1))
    body = re.sub(r"^#.*$", "", body, flags=re.M)
    return _ints(body)


class Font:
    def __init__(self, w: int, h: int, ascent: int, bits: list[int], index: list[int], latin1: bool, heb=None):
        self.w, self.h, self.ascent = w, h, ascent
        self.bits, self.index, self.latin1 = bits, index, latin1
        self.heb = heb            # (cps, bits, index)

    def glyph(self, ch: str) -> np.ndarray:
        """Coverage 0..3, h x w."""
        cp = ord(ch)
        cell = np.zeros((self.h, self.w), dtype=np.uint8)
        data = None
        if 0x20 <= cp <= 0x7E:
            k = cp - 0x20
            data = (self.bits, self.index[k])
        elif self.latin1 and 0xA0 <= cp <= 0xFF:
            k = 0x7F - 0x20 + 4 + (cp - 0xA0)
            if k < len(self.index):
                data = (self.bits, self.index[k])
        elif self.heb is not None and cp in self.heb[0]:
            i = self.heb[0].index(cp)
            data = (self.heb[1], self.heb[2][i])
        if data is None:
            if ch.strip():                                      # a box, as the radio draws a missing glyph
                cell[2:self.h - 2, 1] = cell[2:self.h - 2, self.w - 2] = 3
                cell[2, 1:self.w - 1] = cell[self.h - 3, 1:self.w - 1] = 3
            return cell
        b, off = data
        top, rows = b[off], b[off + 1]
        bpr = (self.w * 2 + 7) // 8
        p = off + 2
        for r in range(rows):
            row = b[p:p + bpr]
            p += bpr
            for x in range(self.w):
                byte = row[(x * 2) // 8]
                cov = (byte >> (6 - (x * 2) % 8)) & 3
                if top + r < self.h:
                    cell[top + r, x] = cov
        return cell


_FONTS: dict = {}


def fonts() -> dict:
    if _FONTS:
        return _FONTS
    t = rf_tree()
    if t is None:
        raise FontsUnavailable("RadioFoundry fonts not found: run tools/audio-lab/fetch_rf_reference.sh "
                               "(or set AUDIOLAB_RF_TREE)")
    hsrc = (ROOT / "firmware" / "rf_tree" / "core" / "ui" / "m17h_font_data.inc").read_text()
    cps = _array(hsrc, "m17h_font_cp")
    for size in ("6x12", "8x16", "12x24"):
        src = (t / "core" / "ui" / "fonts" / f"jbmono_{size}.inc").read_text()
        up = size.upper()
        g = lambda k: int(re.search(rf"#define JBMONO_{up}_{k}\s+(\d+)", src).group(1))  # noqa: E731
        heb = (cps, _array(hsrc, f"m17h_{size}_bits"), _array(hsrc, f"m17h_{size}_index"))
        _FONTS[size] = Font(g("W"), g("H"), g("ASCENT"), _array(src, f"jbmono_{size}_bits"),
                            _array(src, f"jbmono_{size}_index"), bool(g("LATIN1")), heb)
    return _FONTS


# ------------------------------------------------------------------------------------------------ bidi (simplified)
def _is_rtl(ch: str) -> bool:
    return unicodedata.bidirectional(ch) in ("R", "AL")


def _is_ltr(ch: str) -> bool:
    return unicodedata.bidirectional(ch) == "L" or unicodedata.bidirectional(ch) in ("EN", "AN")


_MIRROR = {"(": ")", ")": "(", "[": "]", "]": "[", "<": ">", ">": "<"}


def visual(s: str) -> str:
    """Logical -> visual order for one line in an RTL paragraph: runs of Latin/digits keep their order and stay
    together (with the spaces, dots, signs and units between them); Hebrew runs are reversed; run order is reversed."""
    if not any(_is_rtl(c) for c in s):
        return s
    runs: list[tuple[bool, str]] = []
    i = 0
    while i < len(s):
        if _is_ltr(s[i]) or (s[i] in "-+" and i + 1 < len(s) and s[i + 1].isdigit()):
            j = i
            while j < len(s) and (_is_ltr(s[j]) or s[j] in ".,:/%-+ " and j + 1 < len(s)
                                  and (_is_ltr(s[j + 1]) or s[j + 1] in ".,:/%-+ ")):
                j += 1
            # trailing spaces/punct belong to the RTL paragraph
            k = j
            while k > i and s[k - 1] == " ":
                k -= 1
            runs.append((False, s[i:k]))
            i = k
        else:
            j = i
            while j < len(s) and not (_is_ltr(s[j]) or (s[j] in "-+" and j + 1 < len(s) and s[j + 1].isdigit())):
                j += 1
            runs.append((True, "".join(_MIRROR.get(c, c) for c in reversed(s[i:j]))))
            i = j
    return "".join(r for _, r in reversed(runs))


# ------------------------------------------------------------------------------------------------ canvas
class Canvas:
    def __init__(self, rtl: bool = False):
        self.img = np.zeros((H, W, 3), dtype=np.uint8)
        self.rtl = rtl
        self.f = fonts()

    def rect(self, x, y, w, h, col):
        x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
        if x1 > x0 and y1 > y0:
            self.img[y0:y1, x0:x1] = C[col] if isinstance(col, str) else col

    def text_w(self, s: str, size: str = "8x16") -> int:
        return len(s) * self.f[size].w

    def text(self, x, y, s, col="fg", size="8x16", bg=None, align="left", maxw=None):
        """Draw s at (x, y) (top of the cell). align: left/right/center within maxw from x (mirrored in RTL)."""
        f = self.f[size]
        s = visual(s) if self.rtl else s
        if maxw is not None and len(s) * f.w > maxw:
            n = max(0, maxw // f.w - 1)
            s = (s[:n] + "…") if not self.rtl else ("…" + s[len(s) - n:])
        tw = len(s) * f.w
        if align == "right":
            x = x - tw
        elif align == "center":
            x = x - tw // 2
        fg = np.array(C[col] if isinstance(col, str) else col, dtype=np.float64)
        for i, ch in enumerate(s):
            if ch == "…":
                g = np.zeros((f.h, f.w), np.uint8)
                for dx in (1, f.w // 2, f.w - 2):
                    g[f.ascent - 1:f.ascent + 1, dx:dx + 1] = 3
            else:
                g = f.glyph(ch)
            gx = x + i * f.w
            if gx >= W or gx + f.w <= 0:
                continue
            ys, xs = np.nonzero(g)
            for yy, xx in zip(ys, xs):
                px, py = gx + xx, y + yy
                if 0 <= px < W and 0 <= py < H:
                    a = g[yy, xx] / 3.0
                    base = self.img[py, px].astype(np.float64) if bg is None else np.array(
                        C[bg] if isinstance(bg, str) else bg, dtype=np.float64)
                    self.img[py, px] = np.round(base + (fg - base) * a).astype(np.uint8)
        return tw

    # layout helpers, mirrored for RTL
    def lx(self, x):
        return W - x if self.rtl else x

    def label_value(self, y, label, value, col="fg", vcol="dim", size="8x16", h=22):
        pad = 3
        oy = y + (h - self.f[size].h) // 2
        vw = self.text_w(value, size)
        room = W - 2 * pad - vw - (self.f[size].w if value else 0)
        if self.rtl:
            self.text(W - pad, oy, label, col, size, align="right", maxw=room)
            self.text(pad, oy, value, vcol, size, align="left")
        else:
            self.text(pad, oy, label, col, size, maxw=room)
            self.text(W - pad, oy, value, vcol, size, align="right")

    def png(self) -> bytes:
        raw = b"".join(b"\x00" + self.img[y].tobytes() for y in range(H))
        def chunk(t, d):
            return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)) +
                chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


# ------------------------------------------------------------------------------------------------ text
T = {
    "en": {
        "tab": "TEST", "mode": "M17", "notx": "NO TX", "title": "Audio Test", "local": "Local only. Never transmits.",
        "menu": ["Test microphone", "Original playback", "Codec2 3200", "Codec2 1600", "Audio levels",
                 "Audio diagnostics", "Exit"],
        "select": "OK Select", "back": "Back", "record": "OK Record", "stop": "OK Stop", "cancel": "Cancel",
        "play": "OK Play", "again": "Record again", "playrow": "Play", "exit": "Exit",
        "mic": "Test microphone", "peak": "Peak", "rms": "RMS", "hold": "Peak hold", "raw": "Mic (raw) peak", "rawclip": "Raw clipped",
        "spk_muted": "Speaker off while mic is on", "mic_off": "Mic off while playing",
        "rec": "REC", "recorded": "Recorded", "left": "Remaining", "of": "of",
        "encoding": "Encoding", "playing": "Playing", "take": "Take", "codec": "Codec", "original": "Original (A-law)",
        "c3200": "Codec2 3200", "c1600": "Codec2 1600", "out_peak": "Output peak",
        "clip_warn": "CLIPPING: input too loud", "silence_warn": "SILENCE: no input heard",
        "outclip_warn": "Output hit full scale", "full": "Recording limit reached",
        "e_mem": "Memory unavailable", "e_mem2": "This build has no recording", "e_mem3": "memory for this test.",
        "e_codec": "Codec unavailable", "e_codec2": "Codec memory is in use", "e_codec3": "by the voice path.",
        "e_empty": "Empty recording", "e_empty2": "Shorter than 0.3 s.", "e_empty3": "Hold OK and speak.",
        "retry": "OK Retry",
        "levels": "Audio levels", "no_take": "No recording yet", "clipped": "Clipped samples", "take_peak": "Take peak",
        "take_rms": "Take RMS", "diag": "Audio diagnostics", "pool": "Recording memory", "ctx": "State memory",
        "cap": "Capacity", "fixed": "fixed-pt", "engine": "Engine", "cycles": "Completed tests", "last_err": "Last error",
        "none": "none", "dbfs": "dBFS", "s": "s", "B": "B",
        "native": "radio fixed-point", "python": "reference model",
    },
    "he": {
        "tab": "בדיקה", "mode": "M17", "notx": "ללא שידור", "title": "בדיקת שמע", "local": "מקומי בלבד. לא משדר.",
        "menu": ["בדיקת מיקרופון", "השמעת מקור", "Codec2 3200", "Codec2 1600", "רמות שמע", "אבחון שמע", "יציאה"],
        "select": "OK בחירה", "back": "חזרה", "record": "OK הקלטה", "stop": "OK עצירה", "cancel": "ביטול",
        "play": "OK השמעה", "again": "הקלטה חוזרת", "playrow": "השמעה", "exit": "יציאה",
        "mic": "בדיקת מיקרופון", "peak": "שיא", "rms": "RMS", "hold": "שיא מוחזק", "raw": "שיא גולמי", "rawclip": "קיטום גולמי",
        "spk_muted": "הרמקול כבוי בזמן הקלטה", "mic_off": "המיקרופון כבוי בהשמעה",
        "rec": "REC", "recorded": "הוקלט", "left": "נותר", "of": "מתוך",
        "encoding": "קידוד", "playing": "משמיע", "take": "הקלטה", "codec": "קודק", "original": "מקור (A-law)",
        "c3200": "Codec2 3200", "c1600": "Codec2 1600", "out_peak": "שיא יציאה",
        "clip_warn": "קיטום: הכניסה חזקה מדי", "silence_warn": "שקט: לא נשמע קול",
        "outclip_warn": "היציאה הגיעה לקצה", "full": "הגעת למגבלת ההקלטה",
        "e_mem": "אין זיכרון זמין", "e_mem2": "בגרסה זו אין זיכרון", "e_mem3": "הקלטה לבדיקה זו.",
        "e_codec": "הקודק אינו זמין", "e_codec2": "זיכרון הקודק בשימוש", "e_codec3": "של מסלול הקול.",
        "e_empty": "הקלטה ריקה", "e_empty2": "פחות מ 0.3 שניות.", "e_empty3": "החזק OK ודבר.",
        "retry": "OK שוב",
        "levels": "רמות שמע", "no_take": "אין הקלטה עדיין", "clipped": "דגימות קטומות", "take_peak": "שיא ההקלטה",
        "take_rms": "RMS ההקלטה", "diag": "אבחון שמע", "pool": "זיכרון הקלטה", "ctx": "זיכרון מצב",
        "cap": "קיבולת", "fixed": "נקודה קבועה", "engine": "מנוע", "cycles": "בדיקות שהושלמו", "last_err": "שגיאה אחרונה",
        "none": "אין", "dbfs": "dBFS", "s": "s", "B": "B",
        "native": "נקודה קבועה (רדיו)", "python": "מודל ייחוס",
    },
}


def fmt_db(d10: int) -> str:
    return "--" if d10 is None or d10 <= -999 else f"{d10 / 10:.1f}"


def fmt_s(samples: int) -> str:
    return f"{samples / 8000:.1f}"


# ------------------------------------------------------------------------------------------------ chrome
def chrome(cv: Canvas, t: dict, title: str, left_key: str, right_key: str):
    cv.rect(0, 0, W, 17, "status_bg")
    tab = t["tab"]
    tw = cv.text_w(visual(tab) if cv.rtl else tab) + 6
    if cv.rtl:
        cv.rect(W - tw, 0, tw, 17, "tab_bg")
        cv.text(W - 3, 0, tab, "fg", align="right")
        cv.text(W - tw - 3, 0, t["mode"], "status_fg", align="right")
        cv.text(3, 0, t["notx"], "status_fg")
    else:
        cv.rect(0, 0, tw, 17, "tab_bg")
        cv.text(3, 0, tab, "fg")
        cv.text(tw + 3, 0, t["mode"], "status_fg")
        cv.text(W - 3, 0, t["notx"], "status_fg", align="right")
    cv.text(W // 2, 17, title, "fg", align="center")
    cv.rect(0, 34, W, 1, "rule")
    cv.rect(0, 304, W, 16, "keys_bg")
    if cv.rtl:
        cv.text(W - 3, 304, left_key, "keys_fg", align="right")
        cv.text(3, 304, right_key, "keys_fg")
    else:
        cv.text(3, 304, left_key, "keys_fg")
        cv.text(W - 3, 304, right_key, "keys_fg", align="right")


def meter(cv: Canvas, y: int, d10: int, hold10: int | None = None, h: int = 12):
    """Horizontal level bar, -60..0 dBFS, ticks at -40/-20/-6/0 (dBFS scale printed under it)."""
    x0, x1 = 8, W - 8
    cv.rect(x0, y, x1 - x0, h, "meter_bg")

    def px(db):                       # a numeric axis: left to right in both languages
        db = max(-60.0, min(0.0, db))
        return int(round(x0 + (db + 60) / 60 * (x1 - x0)))
    if d10 is not None and d10 > -600:
        db = d10 / 10
        a, b = px(-60), px(db)
        col = "meter_clip" if db >= -0.3 else ("meter_hot" if db >= -6 else "meter")
        cv.rect(min(a, b), y, abs(b - a), h, col)
    if hold10 is not None and hold10 > -600:
        hx = px(hold10 / 10)
        cv.rect(hx - 1, y, 2, h, "fg")
    for db in (-40, -20, -6, 0):
        tx = px(db)
        cv.rect(tx, y + h, 1, 3, "dim")
    for db in (-60, -40, -20, -6, 0):
        lab = f"{db}"
        tx = px(db)
        tx = min(max(tx, 2 + cv.text_w(lab, "6x12") // 2), W - 2 - cv.text_w(lab, "6x12") // 2)
        cv.text(tx, y + h + 3, lab, "dim", "6x12", align="center")


def progress(cv: Canvas, y: int, frac: float, col="sel", h: int = 10):
    x0, x1 = 8, W - 8
    cv.rect(x0, y, x1 - x0, h, "meter_bg")
    n = int(round(max(0.0, min(1.0, frac)) * (x1 - x0)))
    if cv.rtl:
        cv.rect(x1 - n, y, n, h, col)
    else:
        cv.rect(x0, y, n, h, col)


def rows(cv: Canvas, y: int, items: list, sel: int | None = None, h: int = 22):
    for i, it in enumerate(items):
        label, value = (it if isinstance(it, tuple) else (it, ""))
        yy = y + i * h
        if sel == i:
            cv.rect(0, yy, W, h, "sel")
        cv.label_value(yy, label, value, "fg", "fg" if sel == i else "dim", h=h)


def warn_line(cv: Canvas, y: int, text: str, col="warn"):
    cv.rect(0, y, W, 20, (60, 44, 0) if col == "warn" else (70, 16, 16))
    cv.text(W // 2, y + 2, text, col, align="center")


# ------------------------------------------------------------------------------------------------ screens
def render(screen: str, lang: str = "en", st: dict | None = None, **kw) -> bytes:
    """One screen as PNG bytes. st: an adiag Status.as_dict() (every figure shown comes from it or from kw)."""
    t = T[lang]
    cv = Canvas(rtl=(lang == "he"))
    st = st or {}
    kind_label = {"original": t["original"], "3200": t["c3200"], "1600": t["c1600"], "compare": t["take"]}
    if screen == "menu":
        chrome(cv, t, t["title"], t["select"], t["back"])
        cv.text(cv.lx(3), 37, t["local"], "dim", align="right" if cv.rtl else "left")
        cv.rect(0, 55, W, 1, "rule")
        rows(cv, 58, t["menu"], kw.get("sel", 0))
    elif screen == "monitor":
        chrome(cv, t, t["mic"], t["record"], t["back"])
        cv.text(W // 2, 42, f"{fmt_db(st.get('peak_db10'))} {t['dbfs']}", "fg", "12x24", align="center")
        cv.text(W // 2, 68, t["peak"], "dim", "6x12", align="center")
        meter(cv, 86, st.get("peak_db10"), st.get("hold_db10"))
        rows(cv, 124, [(t["rms"], f"{fmt_db(st.get('rms_db10'))} {t['dbfs']}"),
                       (t["hold"], f"{fmt_db(st.get('hold_db10'))} {t['dbfs']}"),
                       (t["raw"], f"{fmt_db(st.get('raw_peak_db10'))} {t['dbfs']}")])
        y = 196
        if "clipping" in st.get("warnings", []):
            warn_line(cv, y, t["clip_warn"], "bad")
            y += 24
        cv.text(W // 2, 282, t["spk_muted"], "dim", "6x12", align="center")
    elif screen == "recording":
        chrome(cv, t, kind_label.get(st.get("kind"), t["take"]), t["stop"], t["cancel"])
        cv.rect(cv.lx(14) - (8 if cv.rtl else 0), 46, 8, 8, "rec")
        cv.text(cv.lx(28), 41, f"{t['rec']} {fmt_s(st.get('rec_samples', 0))} {t['s']}", "fg", "12x24",
                align="right" if cv.rtl else "left")
        cap = max(1, st.get("cap_samples", 1))
        progress(cv, 74, st.get("rec_samples", 0) / cap, "rec")
        rows(cv, 90, [(t["left"], f"{st.get('remaining_ms', 0) / 1000:.1f} {t['s']}"),
                      (t["peak"], f"{fmt_db(st.get('peak_db10'))} {t['dbfs']}")])
        meter(cv, 140, st.get("peak_db10"), st.get("hold_db10"))
        y = 178
        if "clipping" in st.get("warnings", []):
            warn_line(cv, y, t["clip_warn"], "bad")
        cv.text(W // 2, 282, t["spk_muted"], "dim", "6x12", align="center")
    elif screen == "processing":
        chrome(cv, t, kind_label.get(st.get("kind"), t["take"]), "", t["cancel"])
        tot = max(1, st.get("total", 1))
        pct = int(100 * st.get("pos", 0) / tot)
        cv.text(W // 2, 80, f"{t['encoding']} {pct} %", "fg", "12x24", align="center")
        progress(cv, 112, st.get("pos", 0) / tot)
    elif screen == "ready":
        chrome(cv, t, kind_label.get(st.get("kind"), t["take"]), t["select"], t["back"])
        items = [(t["take"], f"{fmt_s(st.get('rec_samples', 0))} {t['s']}"),
                 (t["take_peak"], f"{fmt_db(st.get('take_peak_db10'))} {t['dbfs']}"),
                 (t["take_rms"], f"{fmt_db(st.get('take_rms_db10'))} {t['dbfs']}")]
        rows(cv, 38, items)
        y = 106
        for w, key, col in (("clipping", "clip_warn", "bad"), ("silence", "silence_warn", "warn"),
                            ("full", "full", "warn")):
            if w in st.get("warnings", []):
                warn_line(cv, y, t[key], col)
                y += 22
        cv.rect(0, y + 2, W, 1, "rule")
        plays = kw.get("plays", [])
        opts = [f"{t['playrow']}: {kind_label[p]}" for p in plays] + [t["again"]]
        rows(cv, y + 5, opts, kw.get("sel", 0))
    elif screen == "playing":
        chrome(cv, t, f"{t['playing']}", t["stop"], t["back"])
        what = st.get("play", "original")
        cv.text(W // 2, 42, kind_label.get(what, what), "fg", "12x24", align="center")
        tot = max(1, st.get("total", 1))
        progress(cv, 74, st.get("pos", 0) / tot)
        rows(cv, 90, [(t["playing"], f"{fmt_s(st.get('pos', 0))} / {fmt_s(tot)} {t['s']}"),
                      (t["peak"], f"{fmt_db(st.get('peak_db10'))} {t['dbfs']}"),
                      (t["out_peak"], f"{fmt_db(st.get('out_peak_db10'))} {t['dbfs']}")])
        meter(cv, 162, st.get("peak_db10"), st.get("out_peak_db10"))
        if "output_clipping" in st.get("warnings", []):
            warn_line(cv, 200, t["outclip_warn"], "warn")
        cv.text(W // 2, 282, t["mic_off"], "dim", "6x12", align="center")
    elif screen == "error":
        e = st.get("err", "NONE")
        key = {"NO_MEMORY": "e_mem", "CODEC": "e_codec", "EMPTY": "e_empty"}.get(e, "e_mem")
        chrome(cv, t, t["title"], t["retry"], t["back"])
        cv.rect(0, 60, W, 30, (70, 16, 16))
        cv.text(W // 2, 63, t[key], "bad", "12x24", align="center")
        cv.text(W // 2, 110, t[key + "2"], "fg", align="center")
        cv.text(W // 2, 130, t[key + "3"], "fg", align="center")
        if kw.get("detail"):
            cv.text(W // 2, 160, kw["detail"], "dim", "6x12", align="center")
    elif screen == "levels":
        chrome(cv, t, t["levels"], "", t["back"])
        if not st.get("rec_samples"):
            cv.text(W // 2, 100, t["no_take"], "dim", align="center")
        else:
            n = st.get("rec_samples", 1)
            pct = 100.0 * st.get("clip_samples", 0) / max(1, n)
            rows(cv, 38, [(t["take"], f"{fmt_s(n)} {t['s']}"),
                          (t["take_peak"], f"{fmt_db(st.get('take_peak_db10'))} {t['dbfs']}"),
                          (t["take_rms"], f"{fmt_db(st.get('take_rms_db10'))} {t['dbfs']}"),
                          (t["clipped"], f"{st.get('clip_samples', 0)} ({pct:.2f} %)"),
                          (t["rawclip"], f"{st.get('raw_clip_samples', 0)}")])
            meter(cv, 160, st.get("take_peak_db10"), st.get("take_peak_db10"))
            cv.text(W // 2, 192, f"{t['peak']} / {t['rms']}", "dim", "6x12", align="center")
            meter(cv, 210, st.get("take_rms_db10"))
    elif screen == "diagnostics":
        chrome(cv, t, t["diag"], "", t["back"])
        d = kw.get("diag", {})
        cap = d.get("capacity_ms", {})
        rows(cv, 38, [(t["pool"], f"{d.get('pool', 0):,} {t['B']}"),
                      (t["ctx"], f"{d.get('ctx', 0):,} {t['B']}"),
                      (f"{t['cap']} A-law", f"{cap.get('original', 0) / 1000:g} {t['s']}"),
                      (f"{t['cap']} 3200", f"{cap.get('3200', 0) / 1000:g} {t['s']}"),
                      (f"{t['cap']} 1600", f"{cap.get('1600', 0) / 1000:g} {t['s']}"),
                      (t["engine"], t.get(d.get("engine", ""), d.get("engine", ""))),
                      (t["cycles"], f"{st.get('cycles', 0)}"),
                      (t["last_err"], t["none"] if st.get("err", "NONE") == "NONE" else st.get("err"))], h=20)
    else:
        raise ValueError(f"unknown screen {screen!r}")
    return cv.png()

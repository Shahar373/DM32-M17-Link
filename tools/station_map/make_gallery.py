#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build the self-contained screenshot gallery (HTML with embedded images) and a PDF from ui_check.js output.

    python tools/station_map/make_gallery.py --metrics ui-metrics.json

Reads the screenshots in docs/development/ui-previews/station-map/ and writes gallery.html and gallery.pdf there.
The HTML has no external references (images are embedded as JPEG data URLs), so it opens offline and can be
mailed as one file. Needs Pillow; the PDF also needs reportlab (skipped with a note if it is missing).
"""
from __future__ import annotations

import argparse
import base64
import html
import io
import json
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
DIR = ROOT / "docs" / "development" / "ui-previews" / "station-map"

HE = {
    "01-main-map.png": "המפה הראשית, ערכת נושא כהה, אנגלית: תחנה נייחת אחת וחמש תחנות נעות מדומות עם שובלים",
    "02-five-moving-stations.png": "חמש התחנות הנעות עם חצי כיוון, תוויות ושובלים",
    "03-hebrew-rtl.png": "עברית, פריסה מימין לשמאל; אותות קריאה וקואורדינטות נשארים משמאל לימין",
    "04-english-light-legend.png": "אנגלית, ערכת נושא בהירה, עם מקרא מצבי המיקום",
    "05-mobile.png": "תצוגת נייד (הדמיית Pixel 7)",
    "06-selected-station.png": "תחנה נבחרת: חלונית פרטים עם זמן שמיעה אחרון, זמן קבלת מיקום, זמן קיבוע, מקלטים ואיכות קישור",
    "07-station-history.png": "תחנה נעה נבחרת: מסלול ההיסטוריה השמור שלה (נתונים מדומים)",
    "08-offline-maps-settings.png": "הגדרות: מפות MBTiles לא מקוונות עם כיסוי, טווח זום, מספר אריחים וייחוס",
    "08b-offline-map-detail.png": "מפת ההדגמה הלא מקוונת המצורפת (Natural Earth, נחלת הכלל) בזום 10, בלי אינטרנט",
    "09-replay-timeline.png": "הפעלה חוזרת: ציר זמן עם צפיפות אירועים, ניגון/השהיה, מהירות וקפיצה",
    "10-distance-measurement.png": "סרגל בין שתי תחנות: מרחק גאודזי (WGS-84) וכיוון התחלתי",
    "11-100-stations.png": "100 תחנות מדומות, מקובצות לפי אזור",
    "12-500-stations.png": "500 תחנות מדומות, מקובצות לפי אזור",
    "13-edge-cases.png": "תרחיש מקרי קצה: תחנות ישנות, בלי קיבוע, בלי מיקום ועם שיתוף מושבת, כל אחת מסומנת אחרת",
}


def jpeg_data_url(p: Path, width: int = 1600, quality: int = 84) -> tuple[str, tuple[int, int]]:
    im = Image.open(p).convert("RGB")
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=quality, optimize=True, progressive=True)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode(), im.size


def build_html(shots: list[dict], meta: dict) -> str:
    env = meta.get("environment", {})
    cards = []
    for s in shots:
        name = Path(s["file"]).name
        url, (w, h) = jpeg_data_url(ROOT / s["file"])
        cards.append(f"""<figure id="{html.escape(name)}"><a href="{url}" target="_blank" rel="noopener"><img src="{url}" width="{w}" height="{h}" alt="{html.escape(s['what'])}" loading="lazy"></a>
<figcaption><b>{html.escape(name)}</b><br>{html.escape(s['what'])}<br><span dir="rtl" lang="he">{html.escape(HE.get(name, ''))}</span></figcaption></figure>""")
    checks = meta.get("checks", [])
    passed = sum(c["ok"] for c in checks)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>M17Link Station Map — screenshots (Phase 13A)</title>
<style>
:root {{ color-scheme: dark; }}
body {{ margin: 0; font: 15px/1.5 "Segoe UI", system-ui, sans-serif; background: #0b1016; color: #dbe5ef; }}
header {{ padding: 24px 32px; border-bottom: 1px solid #243243; }}
h1 {{ margin: 0 0 4px; font-size: 22px; }} .muted {{ color: #8fa1b5; }}
main {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(520px, 1fr)); gap: 24px; padding: 24px 32px; }}
figure {{ margin: 0; background: #111821; border: 1px solid #243243; border-radius: 8px; overflow: hidden; }}
img {{ display: block; width: 100%; height: auto; }}
figcaption {{ padding: 10px 14px; }} figcaption span {{ display: block; color: #8fa1b5; }}
</style></head><body>
<header><h1>M17Link Station Map — screenshots</h1>
<div class="muted">Phase 13A, Session 2. Real screenshots of the running application (headless Chromium via Playwright),
taken {html.escape(meta.get('started_utc', '')[:16].replace('T', ' '))} UTC on {html.escape(str(env.get('platform', '')))}.
All stations are <b>simulated</b> (SIM-…) around a synthetic desert point; no real operator data. Base map: bundled
Natural Earth demonstration map (public domain). Browser checks: {passed}/{len(checks)} passed.</div>
<div class="muted" dir="rtl" lang="he">צילומי מסך אמיתיים של היישום הפועל. כל התחנות מדומות; אין נתוני מפעילים אמיתיים.</div></header>
<main>
{chr(10).join(cards)}
</main></body></html>
"""


def build_pdf(shots: list[dict], meta: dict, out: Path) -> bool:
    try:
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.utils import ImageReader
        from reportlab.pdfgen import canvas
    except ImportError:
        print("reportlab not installed: PDF skipped")
        return False
    W, H = landscape(A4)
    c = canvas.Canvas(str(out), pagesize=(W, H))
    c.setTitle("M17Link Station Map - screenshots (Phase 13A)")
    c.setFont("Helvetica-Bold", 22)
    c.drawString(48, H - 80, "M17Link Station Map - screenshots")
    c.setFont("Helvetica", 12)
    y = H - 110
    for line in ["Phase 13A, Session 2. Real screenshots of the running application (headless Chromium).",
                 f"Taken {meta.get('started_utc', '')[:16].replace('T', ' ')} UTC on {meta.get('environment', {}).get('platform', '')}.",
                 "All stations are simulated (SIM-...) around a synthetic desert point; no real operator data.",
                 "Base map: bundled Natural Earth demonstration map (public domain), offline."]:
        c.drawString(48, y, line)
        y -= 18
    y -= 10
    for s in shots:
        c.drawString(64, y, "- " + Path(s["file"]).name + ": " + s["what"][:110])
        y -= 16
    c.showPage()
    for s in shots:
        im = Image.open(ROOT / s["file"]).convert("RGB")
        im.thumbnail((2000, 2000))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=85)
        buf.seek(0)
        iw, ih = im.size
        scale = min((W - 72) / iw, (H - 110) / ih)
        dw, dh = iw * scale, ih * scale
        c.drawImage(ImageReader(buf), (W - dw) / 2, H - 40 - dh, dw, dh)
        c.setFont("Helvetica-Bold", 11)
        c.drawString(36, 46, Path(s["file"]).name)
        c.setFont("Helvetica", 10)
        c.drawString(36, 30, s["what"][:150])
        c.showPage()
    c.save()
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--metrics", required=True, help="JSON written by ui_check.js --metrics")
    a = ap.parse_args()
    meta = json.loads(Path(a.metrics).read_text(encoding="utf-8"))
    shots = sorted(meta["screenshots"], key=lambda s: Path(s["file"]).name)
    (DIR / "gallery.html").write_text(build_html(shots, meta), encoding="utf-8")
    env = meta.get("environment", {})
    rows = "\n".join(f"| [`{Path(x['file']).name}`]({Path(x['file']).name}) | {x['what']} |" for x in shots)
    checks = "\n".join(f"- {'PASS' if c['ok'] else 'FAIL'} {c['name']}" for c in meta.get("checks", []))
    (DIR / "README.md").write_text(f"""# Station Map screenshots (Phase 13A)

Real screenshots of the running application, taken by `tools/station_map/ui_check.js` (headless Chromium,
device scale 2) on {env.get('platform', '')}, {env.get('cpus', '')} CPUs, {meta.get('started_utc', '')[:16]} UTC.
All stations are simulated (`SIM-…`) around a synthetic desert point; no real operator data. Base map: the bundled
Natural Earth demonstration map (public domain).

Open [`gallery.html`](gallery.html) (self-contained, works offline) or [`gallery.pdf`](gallery.pdf).

| File | Shows |
|---|---|
{rows}

Browser checks in the same run (`ui-metrics.json`):

{checks}
""", encoding="utf-8")
    print("wrote", DIR / "gallery.html", f"{(DIR / 'gallery.html').stat().st_size / 1e6:.1f} MB")
    if build_pdf(shots, meta, DIR / "gallery.pdf"):
        print("wrote", DIR / "gallery.pdf", f"{(DIR / 'gallery.pdf').stat().st_size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

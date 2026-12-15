#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Phase 16.2J screenshot gallery: real screenshots of Studio (offscreen Qt) and of the Station Map, Home Station and
Gateway started THROUGH Studio's service manager (the K11 path), all in their offline SIMULATION.

    python tools/phase16_2/gallery.py      # docs/development/ui-previews/phase16-2/*.png + index.html (offline)

No hardware, no Telegram, nothing transmitted. One synthetic station is put in the Station Map's archive so the
K18 archive and Restore can be shown.
"""
from __future__ import annotations

import html
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path[:0] = [os.path.join(ROOT, "studio"), os.path.join(ROOT, "host", "sdk", "python")]
from m17link_studio import services as SV  # noqa: E402

OUT = os.path.join(ROOT, "docs", "development", "ui-previews", "phase16-2")


def wait_file(p: str, t: float = 60) -> str:
    end = time.time() + t
    while time.time() < end:
        if os.path.exists(p) and open(p).read().strip():
            return open(p).read().strip().splitlines()[0]
        time.sleep(0.3)
    raise RuntimeError(f"no {p}")


def seed_archived(db: str) -> None:
    """Copy one simulated station's record as an archived synthetic station, last heard 40 days ago."""
    c = sqlite3.connect(db, timeout=10)
    row = c.execute("SELECT data FROM stations WHERE archived = 0 LIMIT 1").fetchone()
    if not row:
        return
    d = json.loads(row[0])
    old = time.time() - 40 * 86400
    sid = "M17:ARCH1VE"
    # not simulated: simulated stations are deleted 24 h after they are archived (that policy ran in the first try)
    d.update(station_id=sid, callsign="ARCH1VE", favorite=False, simulation=False)
    now = time.time()

    def age(o):                           # every recent timestamp, nested ones too, moves 40 days back
        if isinstance(o, dict):
            return {k: age(v) for k, v in o.items()}
        if isinstance(o, (int, float)) and not isinstance(o, bool) and abs(o - now) < 86400:
            return o - 40 * 86400
        return o
    d = age(d)
    c.execute("INSERT OR REPLACE INTO stations (station_id, data, updated, archived) VALUES (?, ?, ?, 1)",
              (sid, json.dumps(d), old))
    c.commit()
    c.close()


def main() -> int:
    os.makedirs(OUT, exist_ok=True)
    for f in os.listdir(OUT):
        if f.endswith(".png"):
            os.remove(os.path.join(OUT, f))
    tmp = tempfile.mkdtemp(prefix="m17link-gallery162-")
    shots: list[list[str]] = []
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR="1")
    r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "phase16_2", "studio_shots.py"), OUT,
                        os.path.join(tmp, "studio")], env=env, capture_output=True, text=True, timeout=300)
    sys.stderr.write(r.stderr[-3000:])
    if r.returncode == 0:
        shots += json.loads(r.stdout.strip().splitlines()[-1])["shots"]
    else:
        print("Studio shots failed (see above); continuing with the web applications", file=sys.stderr)

    m = SV.ServiceManager(os.path.join(tmp, "web"), mode="simulation", language="en")
    try:
        m.start_simulation()
        if not m.wait_until(list(SV.START_ORDER), timeout=120):
            raise RuntimeError(f"services did not start: {m.poll_all()}")
        urls = {k: s.url for k, s in m.services.items()}
        hm_tok = wait_file(os.path.join(m.services["home"].data_dir, "demo-admin.token"))
        gw_tok = wait_file(os.path.join(m.services["gateway"].data_dir, "gateway-admin.token"))
        time.sleep(45)                    # let the simulations produce traffic
        seed_archived(os.path.join(m.services["map"].data_dir, "station_map.sqlite3"))
        cfg = os.path.join(tmp, "gallery.json")
        with open(cfg, "w") as fh:
            json.dump({"gw": urls["gateway"], "mp": urls["map"], "hm": urls["home"], "gwTok": gw_tok,
                       "hmTok": hm_tok, "out": OUT, "n0": len(shots) + 1}, fh)
        res = subprocess.run(["node", os.path.join(ROOT, "tools", "phase16_2", "gallery_shots.cjs"), cfg],
                             cwd=ROOT, capture_output=True, text=True, timeout=900)
        sys.stderr.write(res.stderr[-4000:])
        if res.returncode:
            raise RuntimeError("gallery_shots.cjs failed")
        shots += json.loads(res.stdout.strip().splitlines()[-1])["shots"]
    finally:
        m.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)

    rows = "\n".join(
        f'<figure><a href="{html.escape(f)}"><img src="{html.escape(f)}" alt="{html.escape(en)}" loading="lazy"></a>'
        f'<figcaption><b>{html.escape(f)}</b><br>{html.escape(en)}<br><span dir="rtl" lang="he">{html.escape(he)}</span>'
        f'</figcaption></figure>' for f, en, he in shots)
    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>M17Link Phase 16.2 screenshots</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body{{font:15px/1.45 system-ui,sans-serif;margin:24px;background:#111;color:#eee}}
h1{{font-size:20px}} p{{max-width:72em;color:#bbb}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(420px,1fr));gap:18px}}
figure{{margin:0;background:#1c1c1c;border:1px solid #333;border-radius:8px;padding:8px}}
img{{width:100%;height:auto;border-radius:4px;display:block}} figcaption{{margin-top:6px;font-size:13px;color:#ccc}}
</style></head><body>
<h1>M17Link — Phase 16.2 screenshots ({len(shots)})</h1>
<p>Real screenshots taken by <code>tools/phase16_2/gallery.py</code>: Studio (offscreen Qt) and the Station Map, Home
Station and Gateway started <em>through Studio's service manager</em>. <strong>Everything shown is SIMULATED</strong>:
simulated radio and receiver, mock Telegram, synthetic positions; one synthetic station was placed in the map's
archive. No hardware was connected. This page needs no network.</p>
<p dir="rtl" lang="he">צילומי מסך אמיתיים של Studio ושל מפת התחנות, תחנת הבית והשער שהופעלו דרך מנהל השירותים של Studio. כל
הנתונים מדומים; לא חובר שום ציוד; הדף עובד בלי רשת.</p>
<div class="grid">
{rows}
</div></body></html>
"""
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    print(f"{len(shots)} screenshots, gallery {os.path.join(OUT, 'index.html')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Phase 16J screenshot gallery: real screenshots of the three applications running their offline demos side by side
(SIMULATED data only: simulated radio and receiver, mock Telegram, synthetic positions). Software only.

    python tools/phase16/gallery.py            # writes docs/development/ui-previews/phase16/*.png and index.html

Starts Gateway, Station Map and Home Station with tools/demo/launch_demo.apps on free loopback ports in a temporary
folder, drives them with Playwright (Chromium, via the Node script gallery_shots.cjs), then stops them. The gallery page references the PNG files next to
it, so the folder opens offline.
"""
from __future__ import annotations

import html
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools", "demo"))
import launch_demo  # noqa: E402

OUT = os.path.join(ROOT, "docs", "development", "ui-previews", "phase16")
SHOTS: list[tuple[str, str, str]] = []   # file, English caption, Hebrew caption


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def wait_file(p: str, t: float = 60) -> str:
    end = time.time() + t
    while time.time() < end:
        if os.path.exists(p) and open(p).read().strip():
            return open(p).read().strip()
        time.sleep(0.3)
    raise RuntimeError(f"no {p}")


def main() -> int:
    os.makedirs(OUT, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="m17link-gallery-")
    ports = {"gateway": free_port(), "map": free_port(), "home": free_port()}
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(os.path.join(ROOT, p) for p in launch_demo.PATHS)
    env["M17LINK_RUN_DIR"] = os.path.join(tmp, "run")
    procs = []
    for name, (cmd, url) in launch_demo.apps(tmp, "en", ports).items():
        log = open(os.path.join(tmp, f"{name}.log"), "w")
        procs.append((subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT), log))
    gw, mp, hm = (f"http://127.0.0.1:{ports[k]}" for k in ("gateway", "map", "home"))
    try:
        for u in (gw, mp, hm):
            end = time.time() + 90
            while not launch_demo.answers(u + "/") and time.time() < end:
                time.sleep(0.5)
        gw_tok = wait_file(os.path.join(tmp, "gateway-admin.token"))
        hm_tok = wait_file(os.path.join(tmp, "home", "demo-admin.token"))
        time.sleep(45)      # let the simulated receiver, gateway scenario and map simulation produce some traffic

        cfg = os.path.join(tmp, "gallery.json")
        with open(cfg, "w") as fh:
            json.dump({"gw": gw, "mp": mp, "hm": hm, "gwTok": gw_tok, "hmTok": hm_tok, "out": OUT}, fh)
        res = subprocess.run(["node", os.path.join(ROOT, "tools", "phase16", "gallery_shots.cjs"), cfg],
                             cwd=ROOT, capture_output=True, text=True, timeout=600)
        sys.stderr.write(res.stderr)
        if res.returncode:
            raise RuntimeError("gallery_shots.cjs failed")
        SHOTS.extend(tuple(x) for x in json.loads(res.stdout.strip().splitlines()[-1])["shots"])
    finally:
        for pr, log in procs:
            pr.terminate()
        for pr, log in procs:
            try:
                pr.wait(10)
            except subprocess.TimeoutExpired:
                pr.kill()
            log.close()
        shutil.rmtree(tmp, ignore_errors=True)

    rows = "\n".join(
        f'<figure><a href="{html.escape(f)}"><img src="{html.escape(f)}" alt="{html.escape(en)}" loading="lazy"></a>'
        f'<figcaption>{html.escape(en)}<br><span dir="rtl" lang="he">{html.escape(he)}</span></figcaption></figure>'
        for f, en, he in SHOTS)
    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>M17Link Phase 16 screenshots</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body{{font:15px/1.45 system-ui,sans-serif;margin:24px;background:#111;color:#eee}}
h1{{font-size:20px}} p{{max-width:70em;color:#bbb}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(420px,1fr));gap:18px}}
figure{{margin:0;background:#1c1c1c;border:1px solid #333;border-radius:8px;padding:8px}}
img{{width:100%;height:auto;border-radius:4px;display:block}} figcaption{{margin-top:6px;font-size:13px;color:#ccc}}
</style></head><body>
<h1>M17Link — Phase 16 screenshots</h1>
<p>Real screenshots of the Gateway, Station Map and Home Station running their offline demos side by side
(<code>tools/phase16/gallery.py</code>). <strong>Everything shown is SIMULATED</strong>: simulated radio and receiver,
mock Telegram, synthetic positions. No hardware was connected.</p>
<p dir="rtl" lang="he">צילומי מסך אמיתיים של השער, מפת התחנות ותחנת הבית בהדגמה לא מקוונת. כל הנתונים מדומים; לא חובר שום ציוד.</p>
<div class="grid">
{rows}
</div></body></html>
"""
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    print(f"{len(SHOTS)} screenshots, gallery {os.path.join(OUT, 'index.html')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

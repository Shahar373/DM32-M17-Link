# SPDX-License-Identifier: MIT
"""The laboratory in a browser, on this computer only: 127.0.0.1, no other address. Lists the recordings of one folder, analyses the chosen ones, keeps the reports.
Nothing is sent anywhere; a page from another site can neither read nor start anything here (Host and Origin are checked, every order needs this run's token)."""
from __future__ import annotations

import html as H
import os
import secrets
import threading
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import session as S

PAGE = """<!DOCTYPE html><html lang="he" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>מעבדת LRD</title><style>
:root{color-scheme:light dark;--bg:#f6f6f4;--card:#fff;--ink:#191919;--mute:#666;--line:#ddddd8}@media(prefers-color-scheme:dark){:root{--bg:#111;--card:#191919;--ink:#efefef;--mute:#9c9c9c;--line:#363636}}
body{font:16px/1.5 "Segoe UI",system-ui,Arial,sans-serif;background:var(--bg);color:var(--ink);max-width:1000px;margin:24px auto;padding:0 16px}section{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin-block-end:16px}h1{font-size:22px}h2{font-size:17px;margin-top:0}
td,th{padding:6px 8px;text-align:start}table{border-collapse:collapse;width:100%}tr{border-block-end:1px solid var(--line)}code{direction:ltr;unicode-bidi:isolate;overflow-wrap:anywhere}button,select,input{font:inherit;padding:6px 12px;border-radius:6px;border:1px solid var(--line);background:var(--card);color:inherit;max-width:100%}button.go{background:#257de0;color:#fff;border-color:#257de0;font-weight:600}.mute{color:var(--mute)}label{display:block;margin-block:8px}
</style><h1>מעבדת אותות LRD <span class="mute">· LRD signal lab</span></h1><p class="mute">הכול רץ במחשב הזה. שום קובץ לא נשלח החוצה. · Everything runs on this computer; nothing is sent anywhere.</p>
<form method="post" action="/analyse"><input type="hidden" name="token" value="@TOKEN@"><section><h2>1. הקלטות מה-DM32 · DM32 captures</h2>@CAPTURES@</section>
<section><h2>2. הקלטת SDR של אותו זמן, לא חובה · SDR recording of the same time, optional</h2><label>קובץ · File <select name="sdr"><option value="">ללא · none</option>@SDR@</select></label><label>מרחק הערוץ ממרכז ההקלטה, Hz (ריק = לפי הקבצים) · Channel offset from the SDR's center <input name="offset" dir="ltr" inputmode="decimal" pattern="-?[0-9.]*" size="12"></label><label><input type="checkbox" name="one"> שני המקלטים על אנטנה אחת דרך מפצל · both on one antenna through a splitter</label></section>
<p><button class="go">ניתוח · Analyse</button> <span class="mute">עד כמה שניות לכל הקלטה · a few seconds each</span></p></form>
<section><h2>דוחות · Reports</h2>@REPORTS@</section><section><h2>תיקיית ההקלטות · Folder</h2><code>@FOLDER@</code><form method="post" action="/demo"><input type="hidden" name="token" value="@TOKEN@"><p><button>יצירת נתוני הדגמה · Make demo data</button> <span class="mute">כ-10 מגה-בייט, מלאכותי · about 10 MB, synthetic</span></p></form></section></html>"""


def captures(root):
    return sorted(p.parent for p in root.rglob("capture.json"))


def sdrs(root):
    out = [p for p in root.rglob("*") if p.suffix.lower() in (".wav", ".rf64", ".sigmf-meta") and p.is_file()]
    return sorted(out + [p for p in root.rglob("*") if p.suffix in (".cs16", ".cf32", ".iq", ".raw") and p.name != "capture.raw" and (p.with_suffix(".json").exists() or Path(str(p) + ".json").exists())])


def make(root, reports, port):
    root, reports, token, lock = Path(root).resolve(), Path(reports).resolve(), secrets.token_urlsafe(24), threading.Lock()
    root.mkdir(parents=True, exist_ok=True)
    reports.mkdir(parents=True, exist_ok=True)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def out(self, code, body, kind="text/html; charset=utf-8", **h):
            b = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(code)
            for k, v in {"Content-Type": kind, "Content-Length": str(len(b)), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "same-origin", **h}.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(b)

        def fail(self, code, text):
            self.out(code, f'<!DOCTYPE html><meta charset="utf-8"><body style="font:16px sans-serif;margin:40px;max-width:800px"><h1 dir="auto">{H.escape(text)}</h1><p><a href="/">חזרה · Back</a></p>')

        def local(self):
            p = self.server.server_address[1]
            return self.headers.get("Host") in (f"127.0.0.1:{p}", f"localhost:{p}")

        def do_GET(self):
            if not self.local():
                return self.fail(403, "only for this computer")
            u = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
            if u.startswith("/reports/"):
                p = {q.name: q for q in reports.glob("*.html")}.get(u[9:])                   # looked up, never built from the address: \\\\host\\share would make Windows call that host
                return self.out(200, p.read_bytes()) if p else self.fail(404, "no such report")
            if u != "/":
                return self.fail(404, "not found")
            rel = lambda p: H.escape(p.relative_to(root).as_posix())                      # noqa: E731
            c = "".join(f'<tr><td><label style="margin:0"><input type="checkbox" name="c" value="{rel(p)}"> <code>{rel(p)}</code></label></td><td>{(p / "capture.raw").stat().st_size / 16000 if (p / "capture.raw").exists() else 0:.1f} s</td></tr>' for p in captures(root))
            s = "".join(f'<option value="{rel(p)}">{rel(p)}</option>' for p in sdrs(root))
            r = "".join(f'<li><a href="/reports/{urllib.parse.quote(p.name)}">{H.escape(p.name)}</a></li>' for p in sorted(reports.glob("*.html"), key=lambda p: -p.stat().st_mtime))
            page = PAGE
            for k, v in dict(TOKEN=token, CAPTURES=f"<table>{c}</table>" if c else '<p class="mute">אין עדיין הקלטות בתיקייה · none yet</p>', SDR=s, REPORTS=f"<ul>{r}</ul>" if r else '<p class="mute">אין עדיין · none yet</p>', FOLDER=H.escape(str(root))).items():
                page = page.replace(f"@{k}@", v)
            self.out(200, page)

        def do_POST(self):
            o, p = self.headers.get("Origin"), self.server.server_address[1]
            if not self.local() or (o is not None and o not in (f"http://127.0.0.1:{p}", f"http://localhost:{p}")):
                return self.fail(403, "only from this page")
            n = int(self.headers.get("Content-Length") or 0)
            if n > 1_000_000:
                return self.fail(413, "too much")
            f = urllib.parse.parse_qs(self.rfile.read(n).decode("utf-8", "replace"), keep_blank_values=True)
            if not secrets.compare_digest(f.get("token", [""])[0], token):
                return self.fail(403, "this page is from an earlier run: load it again")
            try:
                with lock:
                    if self.path == "/demo":
                        from . import synth
                        synth.make(root / "demo")
                        return self.out(303, "", Location="/")
                    if self.path != "/analyse":
                        return self.fail(404, "not found")
                    known, ks = {q.relative_to(root).as_posix(): q for q in captures(root)}, {q.relative_to(root).as_posix(): q for q in sdrs(root)}
                    pick = [known[c] for c in f.get("c", []) if c in known]
                    if not pick:
                        return self.fail(400, "לא נבחרה הקלטה · No capture was chosen")
                    s = ks.get(f.get("sdr", [""])[0])
                    if s and len(pick) != 1:
                        return self.fail(400, "עם הקלטת SDR בוחרים הקלטת DM32 אחת · With an SDR recording choose exactly one DM32 capture")
                    off = f.get("offset", [""])[0].strip()
                    rs = [S.analyse(c, s, float(off) if off else None, "one" in f) for c in pick]
                    base = pick[0].name + ("" if len(pick) == 1 else f"-and-{len(pick) - 1}-more") + ("-with-sdr" if s else "")
                    k, name = 1, f"{base}.html"
                    while (reports / name).exists():
                        k += 1
                        name = f"{base}-{k}.html"
                    S.report(rs, reports / name)
                self.out(303, "", Location=f"/reports/{urllib.parse.quote(name)}")
            except Exception as e:                                                          # noqa: BLE001: a broken file must not end the laboratory
                traceback.print_exc()
                self.fail(500, f"{type(e).__name__}: {e}")

    class Server(ThreadingHTTPServer):
        allow_reuse_address = os.name != "nt"                                             # there it would let a second laboratory take the same port

    s = Server(("127.0.0.1", port), Handler)
    s.token = token
    return s


def serve(root, reports, port=8732, browser=True):
    try:
        s = make(root, reports, port)
    except OSError as e:
        raise SystemExit(f"Port {port} is already in use ({e.strerror}). Is the laboratory open already? Look at http://127.0.0.1:{port}/ or choose another: --port {port + 1}")
    url = f"http://127.0.0.1:{s.server_address[1]}/"
    print(f"LRD signal lab: {url}\nRecordings: {Path(root).resolve()}\nStop with Ctrl+C or by closing this window.", flush=True)
    if browser:
        import webbrowser
        threading.Timer(.5, webbrowser.open, (url,)).start()
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        pass

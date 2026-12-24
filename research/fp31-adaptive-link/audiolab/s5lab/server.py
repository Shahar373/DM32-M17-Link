# SPDX-License-Identifier: MIT
"""The lab's page, served to this computer only (127.0.0.1)."""
from __future__ import annotations

import json
import secrets
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import audio, build, codecs, pilot, store

STATIC = Path(__file__).parent / "static"
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8"}
CSP = "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src data:; media-src blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"


class Lab:
    def __init__(self):
        self.token, self.lock, self.compared = secrets.token_urlsafe(24), threading.Lock(), {}

    def state(self):
        return {"codecs": codecs.status(), "conditions": {k: v[2] for k, v in pilot.CONDITIONS.items()}, "sessions": pilot.sessions(), "folder": str(store.data()),
                "clips": [{"id": i, "seconds": round(pilot.seconds(i), 1), **{k: c[k] for k in ("name", "text", "origin", "known", "lang")}} for i, c in sorted(store.clips().items(), key=lambda x: (x[1]["origin"] == "builtin", x[1]["lang"] != "he"))]}

    def compare(self, q):
        """The open comparison for troubleshooting: everything named."""
        ids, kind, rate = [c for c in q["codecs"] if c in codecs.available()], q["kind"], float(q["rate"])
        got, gains = pilot.render(q["clip"], [(None, "none", 0.0), *[(c, kind, rate) for c in ids]], [int(q.get("seed", 1))])
        self.compared, out = {}, []
        for (c, *_), (pcm, facts) in got.items():
            t = secrets.token_hex(8)
            self.compared[t] = audio.wav_bytes(pcm)
            out.append({"id": t, "codec": c or "original", "name": codecs.CODECS[c]["name"] if c else "מקור", "gain_db": gains.get(c, 0.0), **facts})
        return sorted(out, key=lambda r: ["original", *codecs.CODECS].index(r["codec"]))

    def get(self, path, q):
        p = path.strip("/").split("/")
        if p == ["state"]:
            return self.state()
        if p[0] == "clip":
            return "audio/wav", audio.wav_bytes(store.load(p[1]))
        if p[0] == "compared":
            return "audio/wav", self.compared[p[1]]
        if p[0] == "pilot" and len(p) == 2:
            return pilot.public(p[1])
        if p[0] == "pilot":
            return "audio/wav", pilot.wav(p[1], p[2])
        if p[0] == "results":
            r = [x for s in q["ids"].split(",") for x in pilot.rows(s)]
            return {"table": pilot.table(r), "trials": r}
        if p[0] == "export" and p[2] in ("csv", "json"):
            return "application/octet-stream", pilot.export(p[1], p[2])
        raise KeyError(path)

    def post(self, path, q, body):
        if path == "clips":
            on = {k: q.get(k) == "1" for k in ("consent", "known", "cut")}
            return {"ids": store.add(body, q.get("name", ""), q.get("text", ""), q.get("origin", "import"), **on)}
        b = json.loads(body or b"{}")
        if path == "clips/update":
            return store.update(b["id"], b.get("text"), b.get("known"), b.get("name"))
        if path == "clips/delete":
            return store.delete(b["id"])
        if path in ("pilot/estimate", "pilot/new"):
            a = b["clips"], b["codecs"], b["conditions"], b["minutes"]
            return pilot.estimate(*a) if path.endswith("estimate") else {"id": pilot.new(*a, b.get("listener", ""), b.get("gear", ""))}
        if path == "pilot/answer":
            return pilot.answer(b["session"], b["trial"], b["answer"])
        if path == "pilot/finish":
            return pilot.finish(b["session"])
        if path == "compare":
            return self.compare(b)
        if path == "wipe" and b.get("sure") is True:
            return store.wipe()
        if path == "codecs":
            codecs.build_errors.update(dict.fromkeys(build.MANIFEST["groups"], ""), **build.ensure())
            return codecs.status()
        raise KeyError(path)


def handler(lab):
    class H(BaseHTTPRequestHandler):
        server_version, sys_version, protocol_version = "AudioLab", "", "HTTP/1.1"

        def log_message(self, *a):
            pass

        def send(self, code, ctype, data):
            self.send_response(code)
            for k, v in (("Content-Type", ctype), ("Content-Length", str(len(data))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                         ("Content-Security-Policy", CSP), ("Referrer-Policy", "no-referrer")):
                self.send_header(k, v)
            if code >= 400:
                self.send_header("Connection", "close")
                self.close_connection = True
            self.end_headers()
            self.wfile.write(data)

        def answer(self, post):
            u = urlsplit(self.path)
            port = self.server.server_address[1]
            if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):      # another site's name pointing here
                return self.send(403, "text/plain", b"host")
            if not u.path.startswith("/api/"):
                f = STATIC / ("index.html" if u.path == "/" else Path(u.path).name)
                if post or f.suffix not in TYPES or not f.is_file():
                    return self.send(404, "text/plain", b"not found")
                return self.send(200, TYPES[f.suffix], f.read_bytes().replace(b"@TOKEN@", lab.token.encode()) if f.suffix == ".html" else f.read_bytes())
            if not secrets.compare_digest(self.headers.get("X-Lab-Token", "").encode(), lab.token.encode()):
                return self.send(403, "text/plain", b"token")
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n > store.MAX_BYTES:
                    raise ValueError("הקובץ גדול מדי")
                body = self.rfile.read(n) if post else b""
                with lab.lock:
                    r = lab.post(u.path[5:], q, body) if post else lab.get(u.path[5:], q)
                ctype, data = r if isinstance(r, tuple) else ("application/json", json.dumps(r, ensure_ascii=False).encode())
                self.send(200, ctype, data)
            except (ValueError, PermissionError) as e:
                self.send(400, "application/json", json.dumps({"error": str(e)}, ensure_ascii=False).encode())
            except (KeyError, IndexError, FileNotFoundError):
                self.send(404, "application/json", json.dumps({"error": "לא נמצא"}).encode())
            except Exception:                       # noqa: BLE001
                traceback.print_exc()
                self.send(500, "application/json", json.dumps({"error": "שגיאה פנימית. הפרטים בחלון השחור"}).encode())

        def do_GET(self):
            self.answer(False)

        def do_POST(self):
            self.answer(True)
    return H


def serve(port=8757):
    lab = Lab()
    for p in (port, 0):
        try:
            return ThreadingHTTPServer(("127.0.0.1", p), handler(lab)), lab
        except OSError:
            if not p:
                raise

# SPDX-License-Identifier: MIT
"""Local-only web server for the audio lab UI (standard library only).

Listens on 127.0.0.1, refuses other Host names (DNS rebinding) and cross-site POSTs (Origin check), keeps sessions in
memory, writes files only on an explicit Export or "keep recording" request, and makes no outbound connection.
"""
from __future__ import annotations

import json
import mimetypes
import os
import secrets
import subprocess
import sys
import threading
import time
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

from . import CODEC_RATE, __version__
from . import corpus, pipeline
from . import processing as P
from .codecs import (BACKEND_LABELS, FRAME_SAMPLES, CodecUnavailable, available_backends, nominal_delay,
                     open_session, platform_summary)
from .wavio import Audio, WavError, read_wav, wav_bytes, write_wav

STATIC = Path(__file__).resolve().parent / "static"
MAX_BODY = 200 * 1024 * 1024
MAX_SESSIONS = 8
MAX_MONITORS = 2
MONITOR_IDLE_S = 30


class LabState:
    def __init__(self, results_dir: Path, recordings_dir: Path):
        self.results_dir = Path(results_dir)
        self.recordings_dir = Path(recordings_dir)
        self.sessions: dict[str, dict] = {}
        self.monitors: dict[str, dict] = {}
        self.lock = threading.Lock()
        self._backends = None
        self.selflisten = None                  # Phase 22B self-listen simulator (created on first use)

    def backends(self, refresh=False):
        if self._backends is None or refresh:
            self._backends = available_backends()
        return self._backends

    def add_session(self, audio: Audio, origin: str) -> str:
        sid = secrets.token_hex(8)
        with self.lock:
            while len(self.sessions) >= MAX_SESSIONS:
                oldest = min(self.sessions, key=lambda k: self.sessions[k]["t"])
                del self.sessions[oldest]
            self.sessions[sid] = {"audio": audio, "origin": origin, "analysis": None, "t": time.time(), "wav": {}}
        return sid

    def latest_sid(self) -> str | None:
        with self.lock:
            return max(self.sessions, key=lambda k: self.sessions[k]["t"]) if self.sessions else None

    def get(self, sid: str) -> dict:
        with self.lock:
            s = self.sessions.get(sid)
        if s is None:
            raise KeyError("Unknown or expired session; load the recording again")
        s["t"] = time.time()
        return s

    # ---- live monitor (loopback) ----
    def open_monitor(self, mode: int, backend: str) -> dict:
        self.expire_monitors()
        with self.lock:
            if len(self.monitors) >= MAX_MONITORS:
                raise RuntimeError("Too many live monitors open; stop the other one first")
        sess = open_session(mode, backend)
        mid = secrets.token_hex(8)
        m = {"sess": sess, "mode": mode, "backend": sess.backend, "buf": np.zeros(0, dtype=np.int16), "t": time.time(),
             "frames": 0, "proc_ns": [], "lock": threading.Lock()}
        with self.lock:
            self.monitors[mid] = m
        return {"mid": mid, "mode": mode, "backend": sess.backend, "label": sess.label, "rate": CODEC_RATE,
                "frame_samples": sess.spf, "codec_delay_ms": nominal_delay(sess.backend, mode) / 8,
                "frame_ms": sess.spf / 8}

    def monitor_chunk(self, mid: str, pcm: np.ndarray) -> tuple[np.ndarray, dict]:
        with self.lock:
            m = self.monitors.get(mid)
        if m is None:
            raise KeyError("Unknown or expired monitor")
        with m["lock"]:
            m["t"] = time.time()
            buf = np.concatenate([m["buf"], pcm.astype(np.int16)])
            spf = m["sess"].spf
            n = buf.size // spf
            out = []
            t0 = time.perf_counter_ns()
            for i in range(n):
                bits = m["sess"].encode(buf[i * spf:(i + 1) * spf])
                out.append(m["sess"].decode(bits))
            dt = time.perf_counter_ns() - t0
            m["buf"] = buf[n * spf:]
            m["frames"] += n
            y = np.concatenate(out) if out else np.zeros(0, dtype=np.int16)
            return y, {"frames": n, "proc_us": round(dt / 1e3, 1), "pending": int(m["buf"].size),
                       "total_frames": m["frames"]}

    def close_monitor(self, mid: str) -> bool:
        with self.lock:
            m = self.monitors.pop(mid, None)
        if m:
            m["sess"].close()
        return m is not None

    def expire_monitors(self):
        now = time.time()
        for mid in [k for k, v in list(self.monitors.items()) if now - v["t"] > MONITOR_IDLE_S]:
            self.close_monitor(mid)

    def close_all(self):
        for mid in list(self.monitors):
            self.close_monitor(mid)
        with self.lock:
            self.sessions.clear()


def _source_info(a: Audio) -> dict:
    return {"name": a.name, "rate": a.rate, "channels": a.channels, "format": a.source_format,
            "duration_s": round(a.duration, 3), "warnings": a.warnings}


class Handler(BaseHTTPRequestHandler):
    server_version = "M17LinkAudioLab/" + __version__
    state: LabState = None  # set by make_server
    quiet = True

    # ---------------------------------------------------------------- helpers
    def log_message(self, fmt, *args):  # noqa: N802
        if not self.quiet:
            sys.stderr.write("audiolab: " + fmt % args + "\n")

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        return host in ("127.0.0.1", "localhost", "::1")

    def _origin_ok(self) -> bool:
        o = self.headers.get("Origin")
        if o is None or o == "null":
            return o is None
        h = urllib.parse.urlparse(o).hostname or ""
        return h in ("127.0.0.1", "localhost", "::1")

    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data: blob:; "
                         "media-src 'self' blob:; connect-src 'self'; style-src 'self'; script-src 'self'")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _err(self, code, msg, kind="error"):
        self._json({"error": msg, "kind": kind}, code)

    def _body(self) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise ValueError(f"Upload too large (limit {MAX_BODY // (1024 * 1024)} MB)")
        return self.rfile.read(n) if n > 0 else b""

    def _jbody(self) -> dict:
        b = self._body()
        try:
            return json.loads(b or b"{}")
        except json.JSONDecodeError as e:
            raise ValueError(f"bad JSON: {e}") from e

    # ---------------------------------------------------------------- GET
    def do_GET(self):  # noqa: N802
        if not self._host_ok():
            return self._err(403, "Host not allowed (the lab only answers on localhost)")
        path = urllib.parse.urlparse(self.path).path
        try:
            if path in ("/", "/index.html"):
                return self._static("index.html")
            if path in ("/selflisten", "/selflisten.html"):
                return self._static("selflisten.html")
            if path.startswith("/static/"):
                return self._static(path[len("/static/"):])
            if path == "/api/selflisten/chains":
                from .rfdsp import CHAINS
                return self._json({"chains": [{"id": c.id, "title": c.title, "title_he": c.title_he,
                                               "production": c.production} for c in CHAINS]})
            if path == "/api/status":
                return self._json(self._status())
            if path == "/api/corpus":
                items = [{"id": i.id, "title": i.title, "title_he": i.title_he, "category": i.category}
                         for i in corpus.ITEMS.values()]
                return self._json({"items": items, "local": corpus.corpus_sources()})
            if path.startswith("/api/audio/"):
                parts = path.split("/")
                sid, track = parts[3], parts[4].removesuffix(".wav")
                s = self.state.get(sid)
                an = s["analysis"]
                if an is None or track not in an.tracks:
                    return self._err(404, "No such track; process the recording first")
                if track not in s["wav"]:
                    t = an.tracks[track]
                    s["wav"][track] = wav_bytes(t.samples, t.rate)
                return self._send(200, s["wav"][track], "audio/wav")
            return self._err(404, "not found")
        except KeyError as e:
            return self._err(404, str(e).strip("'\""))
        except Exception as e:  # noqa: BLE001
            return self._err(500, f"internal error: {e}")

    def _static(self, rel: str):
        p = (STATIC / rel).resolve()
        if STATIC.resolve() not in p.parents and p != STATIC.resolve() or not p.is_file():
            return self._err(404, "not found")
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        if p.suffix == ".js":
            ctype = "text/javascript"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        return self._send(200, p.read_bytes(), ctype)

    def _status(self) -> dict:
        from .audio_io import device_status
        return {"version": __version__, "evidence": "HOST", "offline": True, "codec_rate": CODEC_RATE,
                "backends": self.state.backends(), "default_backend": _default_backend(self.state.backends()),
                "stages": [{"id": k, "title": v.title, "title_he": v.title_he, "latency_ms": v.latency_samples / 8,
                            "causal": v.causal, "note": v.note} for k, v in P.STAGES.items()],
                "presets": P.PRESETS, "results_dir": str(self.state.results_dir),
                "desktop_audio": device_status(), "environment": platform_summary()}

    # ---------------------------------------------------------------- POST
    def do_POST(self):  # noqa: N802
        if not self._host_ok():
            return self._err(403, "Host not allowed")
        if not self._origin_ok():
            return self._err(403, "Cross-site request refused")
        path = urllib.parse.urlparse(self.path).path
        try:
            if path == "/api/source/corpus":
                req = self._jbody()
                iid = req.get("id", "")
                if iid.startswith("codec2:") or iid.startswith("local:"):
                    src = {s["id"]: s for s in corpus.corpus_sources()}.get(iid)
                    if not src:
                        return self._err(404, "local sample not found")
                    if src["kind"] == "raw_s16_8k":
                        raw = np.frombuffer(Path(src["path"]).read_bytes(), dtype="<i2").astype(np.float64) / 32768
                        a = Audio(samples=raw, rate=8000, name=iid.split(":", 1)[1] + ".raw",
                                  source_format="raw PCM 16-bit 8 kHz")
                    else:
                        a = read_wav(src["path"])
                else:
                    if iid not in corpus.ITEMS:
                        return self._err(404, f"unknown demo {iid!r}")
                    a = Audio(samples=corpus.generate(iid), rate=8000, name=f"{iid}.wav",
                              source_format="synthetic (generated, PCM 8 kHz)")
                sid = self.state.add_session(a, "corpus")
                return self._json({"sid": sid, "source": _source_info(a)})
            if path in ("/api/source/upload", "/api/source/recording"):
                name = urllib.parse.unquote(self.headers.get("X-File-Name") or "upload.wav")
                if path.endswith("recording"):
                    if self.headers.get("X-Consent") != "yes":
                        self._body()       # read and dropped: closing with unread data resets the connection on Windows
                        return self._err(403, "Recording upload without the consent flag", "consent")
                    name = time.strftime("recording-%Y%m%d-%H%M%S.wav")
                body = self._body()
                a = read_wav(body, name=Path(name).name)
                saved = None
                if path.endswith("recording") and self.headers.get("X-Save-Local") == "yes":
                    saved = str(write_wav(self.state.recordings_dir / name, a.samples, a.rate))
                sid = self.state.add_session(a, "recording" if path.endswith("recording") else "upload")
                return self._json({"sid": sid, "source": _source_info(a), "saved": saved})
            if path == "/api/analyze":
                req = self._jbody()
                s = self.state.get(req.get("sid", ""))
                modes = [int(m) for m in req.get("modes", [3200, 1600]) if int(m) in (3200, 1600)]
                if not modes:
                    return self._err(400, "choose at least one codec mode")
                backend = req.get("backend") or _default_backend(self.state.backends())
                an = pipeline.analyze(s["audio"], modes=modes, backend=backend, stages=req.get("stages") or [])
                s["analysis"], s["wav"] = an, {}
                return self._json(an.report)
            if path == "/api/export":
                req = self._jbody()
                s = self.state.get(req.get("sid", ""))
                if s["analysis"] is None:
                    return self._err(400, "Process the recording before exporting")
                out = pipeline.export(s["analysis"], self.state.results_dir)
                return self._json({"path": str(out), "files": sorted(p.name for p in out.iterdir())})
            if path == "/api/open-results":
                req = self._jbody()
                target = Path(req.get("path") or self.state.results_dir)
                root = self.state.results_dir.resolve()
                if not (target.resolve() == root or root in target.resolve().parents):
                    return self._err(400, "Only the results folder can be opened")
                target.mkdir(parents=True, exist_ok=True)
                _open_folder(target)
                return self._json({"opened": str(target)})
            if path.startswith("/api/selflisten/"):
                return self._selflisten(path.rsplit("/", 1)[1], self._jbody())
            if path == "/api/monitor/open":
                req = self._jbody()
                mode = int(req.get("mode", 3200))
                backend = req.get("backend") or _default_backend(self.state.backends())
                return self._json(self.state.open_monitor(mode, backend))
            if path.startswith("/api/monitor/") and path.endswith("/chunk"):
                mid = path.split("/")[3]
                body = self._body()
                if len(body) % 2 or len(body) > CODEC_RATE * 2 * 2:
                    return self._err(400, "chunk must be int16 samples, at most 2 s")
                y, meta = self.state.monitor_chunk(mid, np.frombuffer(body, dtype="<i2"))
                return self._send(200, y.astype("<i2").tobytes(), "application/octet-stream",
                                  {"X-Frames": str(meta["frames"]), "X-Proc-Us": str(meta["proc_us"]),
                                   "X-Pending": str(meta["pending"])})
            if path.startswith("/api/monitor/") and path.endswith("/close"):
                return self._json({"closed": self.state.close_monitor(path.split("/")[3])})
            return self._err(404, "not found")
        except WavError as e:
            return self._err(400, str(e), "wav")
        except CodecUnavailable as e:
            return self._err(503, str(e), "codec")
        except KeyError as e:
            return self._err(404, str(e).strip("'\""))
        except (ValueError, RuntimeError, PermissionError) as e:
            return self._err(400, str(e))
        except Exception as e:  # noqa: BLE001
            return self._err(500, f"internal error: {type(e).__name__}: {e}")

    # ---------------------------------------------------------------- Phase 22B self-listen simulator
    def _selflisten(self, what: str, req: dict):
        from . import selflisten as SL
        if self.state.selflisten is None:
            self.state.selflisten = SL.SelfListen()
        sl = self.state.selflisten
        lang = "he" if req.get("lang") == "he" else "en"
        try:
            with sl.lock:
                pcm = b""
                sl.sel = max(0, min(16, int(req.get("sel", 0) or 0)))
                if what == "configure":
                    src = req.get("source") or {"type": "synthetic"}
                    audio = None
                    if src.get("type") == "lab":
                        sid = src.get("sid") or self.state.latest_sid()
                        if not sid:
                            raise SL.SelfListenError("load or record a voice in the lab first")
                        audio = self.state.get(sid)["audio"]
                    if audio is not None and audio.rate != CODEC_RATE:
                        from .resample import resample
                        audio = Audio(samples=resample(audio.samples, audio.rate, CODEC_RATE), rate=CODEC_RATE,
                                      name=audio.name)
                    snap = sl.configure(engine=req.get("engine", "auto"), pool=req.get("pool", "radio"),
                                        codec_ok=bool(req.get("codec_ok", True)), source=src, lab_audio=audio)
                elif what == "action":
                    snap = sl.action(str(req.get("name", "")), kind=req.get("kind", "3200"),
                                     what=req.get("what", "3200"), max_ms=req.get("max_ms", 0))
                elif what == "view":
                    snap = sl.snapshot()
                elif what == "tick":
                    snap, pcm = sl.tick(int(req.get("blocks", 5)))
                elif what == "close":
                    sl.close()
                    return self._json({"closed": True})
                else:
                    return self._err(404, "not found")
                try:
                    snap["screen_png"] = SL.screen_data_url(sl.screen_png(lang))
                except Exception as e:  # noqa: BLE001 - fonts not fetched: the page shows the status as text
                    snap["screen_png"], snap["screen_error"] = None, str(e)
        except SL.SelfListenError as e:
            return self._err(400, str(e))
        snap["pcm_b64"] = __import__("base64").b64encode(pcm).decode("ascii")
        return self._json(snap)


def _default_backend(backends: dict) -> str:
    for b in ("reference", "system", "radio-fx", "ref-pinned"):
        if backends.get(b, {}).get("available"):
            return b
    return "reference"


def _open_folder(p: Path):  # pragma: no cover - opens a window
    if os.environ.get("AUDIOLAB_NO_GUI"):
        return
    if sys.platform.startswith("win"):
        os.startfile(str(p))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(p)])
    else:
        subprocess.Popen(["xdg-open", str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def make_server(port: int = 8765, results_dir: Path | None = None, recordings_dir: Path | None = None,
                quiet: bool = True) -> ThreadingHTTPServer:
    lab = Path(__file__).resolve().parents[1]
    state = LabState(results_dir or pipeline.DEFAULT_RESULTS, recordings_dir or lab / "recordings")
    handler = type("LabHandler", (Handler,), {"state": state, "quiet": quiet})
    srv = ThreadingHTTPServer(("127.0.0.1", port), handler)
    srv.daemon_threads = True
    srv.lab_state = state
    return srv


__all__ = ["make_server", "LabState", "BACKEND_LABELS", "FRAME_SAMPLES"]

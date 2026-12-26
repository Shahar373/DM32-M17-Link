# SPDX-License-Identifier: MIT
# S7's own reproduction of S8-20. It prints, it does not judge. Copy to gateway/tests/unit/test_s7_probe.py on 08b38923 and run
#   cd gateway && PYTHONPATH=vgw:../host/sdk/python python -m pytest -q -s tests/unit/test_s7_probe.py
# Loopback and a made-up token only; no real Telegram.
import asyncio, socket, threading, time, urllib.request, json
import pytest
from test_telegram_service import gw, CHAT  # noqa: F401
from m17link_vgw.telegram import transport as T

FAKE = "123456:" + "x" * 35

def free():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

class Srv:
    """mode ok: answers; hang: reads the request and says nothing; cut: reads it and closes; bad: 200 with a body that is no JSON; short: body cut in the middle"""
    def __init__(self, port, mode):
        self.got = 0; self.mode = mode
        self.s = socket.socket(); self.s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); self.s.bind(("127.0.0.1", port)); self.s.listen(8)
        self.keep = []; threading.Thread(target=self.run, daemon=True).start()
    def run(self):
        while True:
            try: c, _ = self.s.accept()
            except OSError: return
            c.recv(65536); self.got += 1
            b = json.dumps({"ok": True, "result": {"message_id": self.got}}).encode()
            if self.mode == "ok": c.sendall(b"HTTP/1.0 200 OK\r\nContent-Length: %d\r\n\r\n" % len(b) + b); c.close()
            elif self.mode == "bad": c.sendall(b"HTTP/1.0 200 OK\r\nContent-Length: 3\r\n\r\n<ht"); c.close()
            elif self.mode == "short": c.sendall(b"HTTP/1.0 200 OK\r\nContent-Length: 500\r\n\r\n{\"ok\""); c.close()
            elif self.mode == "cut": c.close()
            else: self.keep.append(c)

@pytest.fixture
def live(gw, monkeypatch, tmp_path):
    for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"): monkeypatch.delenv(k, raising=False)
    urllib.request.install_opener(urllib.request.build_opener(urllib.request.ProxyHandler({})))
    monkeypatch.setattr(T, "read_token", lambda p: FAKE)
    api = T.BotApiTransport("none"); real = api._call_sync
    api._call_sync = lambda m, p, t, f=None: real(m, p, 1.0, f)
    gw.telegram.api = api
    yield gw, api
    urllib.request.install_opener(None)

def st(g): return [r["state"] for r in g.db.all("SELECT state FROM tg_outbox ORDER BY created_at")]

@pytest.mark.parametrize("why", ["refused", "dns"])
async def test_never_left(live, why):
    g, api = live; p = free()
    api.BASE = f"http://127.0.0.1:{p}" if why == "refused" else "http://nowhere.invalid"
    for i in range(3): g.telegram.enqueue(CHAT, "text", f"m{i}")
    for _ in range(4): await g.telegram.flush()
    before = st(g); s = Srv(p, "ok"); api.BASE = f"http://127.0.0.1:{p}"
    g.db.execute("UPDATE tg_outbox SET next_attempt_at=NULL")
    for _ in range(4): await g.telegram.flush()
    print("\nS7", why, "before", before, "after the way is back", st(g), "server got", s.got)

@pytest.mark.parametrize("mode", ["hang", "cut", "bad", "short"])
async def test_may_have_left(live, mode):
    g, api = live; p = free(); s = Srv(p, mode); api.BASE = f"http://127.0.0.1:{p}"
    g.telegram.enqueue(CHAT, "text", "m")
    exc = None
    try:
        for _ in range(3): await g.telegram.flush()
    except Exception as e: exc = type(e).__name__
    print("\nS7", mode, st(g), "server got", s.got, "exception out of flush:", exc)

@pytest.mark.parametrize("minutes", [1, 3, 10, 60])
async def test_long_gap_if_only_maybe_sent_were_false(live, minutes, monkeypatch):
    """Not a fix: what the existing back-off does with a gap of this length when the error says 'not sent'."""
    from m17link_vgw.telegram import service as V
    g, api = live; p = free(); api.BASE = f"http://127.0.0.1:{p}"; real = api._call_sync
    def patched(m, prm, t, f=None):
        try: return real(m, prm, t, f)
        except T.TelegramError as e: e.maybe_sent = False; raise
    api._call_sync = patched
    clock = [time.time()]; t0 = clock[0]; monkeypatch.setattr(V.time, "time", lambda: clock[0])
    g.telegram.enqueue(CHAT, "text", "m"); s = None
    while clock[0] < t0 + minutes * 60 + 1200:
        if s is None and clock[0] >= t0 + minutes * 60: s = Srv(p, "ok")
        await g.telegram.flush(); clock[0] += 1.0
    print("\nS7 gap", minutes, "min:", g.db.all("SELECT state, attempts FROM tg_outbox"), "server got", s.got)

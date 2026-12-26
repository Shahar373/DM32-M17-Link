# SPDX-License-Identifier: MIT
"""HOST. The live Bot API transport against 127.0.0.1 with a made-up token (never the real Bot API): what the outbox
does when a send surely did not leave, and when it may have (S8-20, S7-5)."""
from __future__ import annotations

import json
import socket
import threading
import time
import urllib.request

import pytest
from test_telegram_service import CHAT, gw  # noqa: F401

from m17link_vgw.telegram import service as V
from m17link_vgw.telegram import transport as T

FAKE = "123456:" + "x" * 35


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    """Reads each request and then: "ok" answers; "hang" says nothing; "cut" closes; the rest damage the answer."""

    def __init__(self, port: int, mode: str = "ok"):
        self.mode, self.texts, self.open = mode, [], []
        self.s = socket.socket()
        self.s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.s.bind(("127.0.0.1", port))
        self.s.listen(32)
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            try:
                c, _ = self.s.accept()
            except OSError:
                return
            raw = b""
            while b"\r\n\r\n" not in raw:
                raw += c.recv(65536)
            head, body = raw.split(b"\r\n\r\n", 1)
            want = int(next(x.split(b":")[1] for x in head.lower().split(b"\r\n") if x.startswith(b"content-length")))
            while len(body) < want:
                body += c.recv(65536)
            self.texts.append(json.loads(body)["text"])
            ok = json.dumps({"ok": True, "result": {"message_id": len(self.texts)}}).encode()
            answers = {"ok": (len(ok), ok), "bad": (3, b"<ht"), "short": (500, b'{"ok"'), "no_result": (11, b'{"ok":true}'),
                       "no_object": (2, b"[]")}
            if self.mode == "hang":
                self.open.append(c)
                continue
            if self.mode in answers:
                n, b = answers[self.mode]
                c.sendall(b"HTTP/1.0 200 OK\r\nContent-Length: %d\r\n\r\n" % n + b)
            c.close()

    def close(self):
        self.s.close()


@pytest.fixture
def live(gw, monkeypatch):  # noqa: F811
    for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(T, "read_token", lambda p: FAKE)
    api = T.BotApiTransport("none")
    real = api._call_sync
    api._call_sync = lambda m, p, t, f=None: real(m, p, 0.5, f)
    gw.telegram.api = api
    return gw, api


def rows(g):
    return g.db.all("SELECT state, attempts, error FROM tg_outbox ORDER BY created_at")


@pytest.mark.parametrize("why", ["refused", "name_not_found", "connect_time_out", "tls"])
async def test_what_never_left_waits_and_goes_when_the_way_is_back(live, why, monkeypatch):
    g, api = live
    port = free_port()
    server = None
    with monkeypatch.context() as m:
        api.BASE = f"http://127.0.0.1:{port}"
        if why == "name_not_found":
            api.BASE = "http://nowhere.invalid"
        elif why == "connect_time_out":
            def slow(*a, **k):
                raise TimeoutError("timed out")
            m.setattr(socket, "create_connection", slow)
        elif why == "tls":                      # the handshake fails: a plain server where TLS is expected
            server = Server(port, "cut")
            api.BASE = f"https://127.0.0.1:{port}"
            server.close()
        for i in range(3):
            g.telegram.enqueue(CHAT, "text", f"m{i}")
        for _ in range(3):
            await g.telegram.flush()
        assert [r["state"] for r in rows(g)] == ["QUEUED"] * 3
        assert [r["attempts"] for r in rows(g)] == [1, 0, 0]          # one try for the whole queue, the oldest first
        assert rows(g)[0]["error"].startswith("not sent, waiting for the connection")
        assert g.telegram.state == "offline"
    port = free_port()
    server = Server(port)
    api.BASE = f"http://127.0.0.1:{port}"
    g.db.execute("UPDATE tg_outbox SET next_attempt_at=NULL")
    await g.telegram.flush()
    assert server.texts == ["m0", "m1", "m2"] and [r["state"] for r in rows(g)] == ["SENT"] * 3


@pytest.mark.parametrize("minutes", [3, 60, 330])
async def test_a_long_gap_is_waited_out(live, minutes, monkeypatch):
    g, api = live
    port = free_port()
    api.BASE = f"http://127.0.0.1:{port}"
    clock = [time.time()]
    monkeypatch.setattr(V.time, "time", lambda: clock[0])
    g.telegram.enqueue(CHAT, "text", "help")
    t0, server = clock[0], None
    while clock[0] < t0 + minutes * 60 + 90:
        if server is None and clock[0] >= t0 + minutes * 60:
            server = Server(port)
        await g.telegram.flush()
        clock[0] += 5.0
    assert server.texts == ["help"] and rows(g)[0]["state"] == "SENT"


async def test_it_does_not_wait_beyond_its_own_expiry(live):
    g, api = live
    port = free_port()
    api.BASE = f"http://127.0.0.1:{port}"
    g.telegram.enqueue(CHAT, "text", "a position", ttl_s=0.05)
    await g.telegram.flush()
    time.sleep(0.1)
    server = Server(port)
    g.db.execute("UPDATE tg_outbox SET next_attempt_at=NULL")
    await g.telegram.flush()
    assert server.texts == [] and rows(g)[0]["state"] == "EXPIRED"


@pytest.mark.parametrize("mode", ["hang", "cut"])
async def test_what_may_have_left_is_uncertain_and_not_repeated(live, mode):
    g, api = live
    port = free_port()
    server = Server(port, mode)
    api.BASE = f"http://127.0.0.1:{port}"
    g.telegram.enqueue(CHAT, "text", "once")
    for _ in range(3):
        await g.telegram.flush()
    assert rows(g)[0]["state"] == "UNCERTAIN" and server.texts == ["once"]


@pytest.mark.parametrize("mode", ["bad", "short", "no_result", "no_object"])
async def test_a_damaged_answer_is_uncertain_and_not_repeated(live, mode):
    g, api = live
    port = free_port()
    server = Server(port, mode)
    api.BASE = f"http://127.0.0.1:{port}"
    g.telegram.enqueue(CHAT, "text", "once")
    for _ in range(3):
        await g.telegram.flush()                                      # nothing is raised out of it
    assert rows(g)[0]["state"] == "UNCERTAIN" and server.texts == ["once"]
    assert rows(g)[0]["error"].startswith("damaged answer")


async def test_no_error_leaves_a_row_sending(gw):  # noqa: F811
    async def broken(*a, **k):
        raise RuntimeError("anything")
    gw.api.send_message = broken
    gw.telegram.enqueue(CHAT, "text", "x")
    await gw.telegram.flush()
    assert rows(gw)[0]["state"] == "UNCERTAIN" and "RuntimeError" in rows(gw)[0]["error"]


async def test_waiting_takes_nothing_from_the_tries_for_an_answered_error(live, monkeypatch):
    g, api = live
    api.BASE = f"http://127.0.0.1:{free_port()}"
    g.telegram.enqueue(CHAT, "text", "x")
    await g.telegram.flush()

    def busy(*a, **k):
        raise T.TelegramError("Bad Gateway", 502)
    api._call_sync = busy
    seen = []
    while rows(g)[0]["state"] == "QUEUED":
        g.db.execute("UPDATE tg_outbox SET next_attempt_at=NULL")
        await g.telegram.flush()
        seen.append(rows(g)[0]["attempts"])
    assert seen == [1, 2, 3, 4, 5] and rows(g)[0]["state"] == "FAILED"        # send_attempts answers, as before


async def test_slow_down_holds_the_whole_queue(gw):  # noqa: F811
    gw.api.fail_next(1, kind="429", retry_after=30)
    for i in range(3):
        gw.telegram.enqueue(CHAT, "text", f"m{i}")
    for _ in range(3):
        await gw.telegram.flush()
    assert gw.api.calls == 1 and [r["attempts"] for r in rows(gw)] == [1, 0, 0]
    gw.db.execute("UPDATE tg_outbox SET next_attempt_at=NULL")
    await gw.telegram.flush()
    assert [s["text"] for s in gw.api.sent] == ["m0", "m1", "m2"]

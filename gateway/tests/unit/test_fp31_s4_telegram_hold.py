# SPDX-License-Identifier: MIT
"""HOST. What a waiting message may hold back (S8-53), and the live transport past a real TLS handshake on 127.0.0.1
with a throw-away certificate and a made-up token (S8-56)."""
from __future__ import annotations

import shutil
import ssl
import subprocess
import threading
import time

import pytest
from test_fp31_s4_telegram_live import CHAT, Server, free_port, gw, live, rows  # noqa: F401

from m17link_vgw.telegram import service as V
from m17link_vgw.telegram import transport as T


async def test_a_clock_set_back_does_not_stop_the_queue(gw, monkeypatch):  # noqa: F811
    now = [time.time()]
    monkeypatch.setattr(V.time, "time", lambda: now[0])
    real = gw.api.send_message

    async def down(*a, **k):
        raise T.TelegramError("network error (gaierror)", network=True, maybe_sent=False)

    gw.api.send_message = down
    gw.telegram.enqueue(CHAT, "text", "old")
    await gw.telegram.flush()
    gw.api.send_message = real
    now[0] -= 7200
    gw.telegram.enqueue(CHAT, "text", "new")
    for _ in range(3):
        await gw.telegram.flush()
        now[0] += 30
    assert [r["state"] for r in rows(gw)] == ["SENT", "SENT"]


async def test_asked_to_slow_down_in_one_chat_holds_that_chat_only(gw):  # noqa: F811
    gw.api.fail_next(1, kind="429", retry_after=3600)
    for chat, text in ((CHAT, "a1"), (CHAT, "a2"), (CHAT + 1, "other")):
        gw.telegram.enqueue(chat, "text", text)
    for _ in range(3):
        await gw.telegram.flush()
    got = {r["body"]: r["state"] for r in gw.db.all("SELECT body, state FROM tg_outbox")}
    assert got == {"a1": "QUEUED", "a2": "QUEUED", "other": "SENT"}


class TlsServer(Server):
    """:class:`Server` behind TLS."""

    def __init__(self, port: int, mode: str, pem):
        self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.ctx.load_cert_chain(*pem)
        self.handshakes = threading.Semaphore(0)
        super().__init__(port, mode)

    def _run(self):                                  # runs on the server's thread, before its first accept
        inner = self.s

        class Wrapped:
            def accept(_):
                while True:
                    c, a = inner.accept()
                    try:
                        t = self.ctx.wrap_socket(c, server_side=True)
                    except OSError:
                        continue
                    self.handshakes.release()
                    return t, a

            close = inner.close

        self.s = Wrapped()
        super()._run()


@pytest.fixture(scope="module")
def pem(tmp_path_factory):
    if not shutil.which("openssl"):
        pytest.skip("openssl makes the throw-away certificate")
    d = tmp_path_factory.mktemp("tls")
    crt, key = str(d / "c.pem"), str(d / "k.pem")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=127.0.0.1",
                    "-addext", "subjectAltName=IP:127.0.0.1", "-keyout", key, "-out", crt], check=True,
                   capture_output=True)
    return crt, key


@pytest.mark.parametrize("trusted", [True, False])
async def test_over_tls_a_lost_answer_is_uncertain_and_a_failed_handshake_waits(live, pem, trusted, monkeypatch):  # noqa: F811
    g, api = live
    if trusted:
        monkeypatch.setenv("SSL_CERT_FILE", pem[0])
    else:
        monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    port = free_port()
    server = TlsServer(port, "cut", pem)
    api.BASE = f"https://127.0.0.1:{port}"
    g.telegram.enqueue(CHAT, "text", "once")
    for _ in range(3):
        await g.telegram.flush()
        g.db.execute("UPDATE tg_outbox SET next_attempt_at=NULL")
    server.close()
    if trusted:
        assert server.texts == ["once"] and [r["state"] for r in rows(g)] == ["UNCERTAIN"]
    else:
        assert server.texts == [] and [r["state"] for r in rows(g)] == ["QUEUED"]


async def test_many_waiting_in_the_slowed_chat_do_not_hide_the_others(gw):  # noqa: F811
    gw.api.fail_next(1, kind="429", retry_after=3600)
    for i in range(30):
        gw.telegram.enqueue(CHAT, "text", f"a{i}")
    gw.telegram.enqueue(CHAT + 1, "text", "other")
    for _ in range(3):
        await gw.telegram.flush()
    got = {r["body"]: r["state"] for r in gw.db.all("SELECT body, state FROM tg_outbox")}
    assert got.pop("other") == "SENT" and set(got.values()) == {"QUEUED"}

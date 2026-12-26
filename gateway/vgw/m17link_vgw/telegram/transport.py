# SPDX-License-Identifier: MIT
"""Telegram transports: the Bot API (long polling, for deployment behind cellular NAT) and an in-memory mock.

Both implement the same async methods. The mock is what development, CI and the simulator use; it enforces the
parts of Telegram's behaviour the gateway depends on (message ids, live-location expiry, "message is not modified",
rate limiting with ``retry_after``) and can inject network failures, including the ambiguous kind where the request
may have reached Telegram (``maybe_sent``).

The live transport reads the bot token from a file (``telegram.token_file``) that must not be readable by group or
others. The token never appears in a log line, an exception message, an API answer or a diagnostic export: request
URLs are built inside :meth:`BotApiTransport._call` and errors are re-raised without them.
"""
from __future__ import annotations

import asyncio
import http.client
import itertools
import json
import os
import stat
import time
import urllib.error
import urllib.request
import uuid


class TelegramError(Exception):
    def __init__(self, description: str, code: int = 0, retry_after: float | None = None, maybe_sent: bool = False,
                 network: bool = False):
        super().__init__(description)
        self.description, self.code, self.retry_after = description, code, retry_after
        self.maybe_sent, self.network = maybe_sent, network


def read_token(path: str) -> str:
    st = os.stat(path)
    if os.name == "posix" and st.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise PermissionError(f"{path} must be readable only by its owner (chmod 600)")
    with open(path, encoding="utf-8") as f:
        tok = f.read().strip()
    if ":" not in tok or len(tok) < 20:
        raise ValueError(f"{path} does not hold a bot token")
    return tok


def header_name(name: str) -> str:
    """A file name that cannot end the header it stands in. It came over the air, so it is not trusted."""
    s = "".join("_" if c in '"\\/' or ord(c) < 32 or ord(c) == 127 else c for c in name).strip(". ")
    return s[:120] or "file"


class Transport:
    simulated = True

    async def get_me(self) -> dict: ...
    async def get_updates(self, offset: int, timeout: int) -> list[dict]: ...
    async def send_message(self, chat_id: int, text: str, reply_to: int | None = None) -> dict: ...
    async def send_voice(self, chat_id: int, ogg: bytes, duration: int | None = None, caption: str = "") -> dict: ...
    async def send_document(self, chat_id: int, name: str, data: bytes, mime: str = "application/octet-stream", caption: str = "") -> dict: ...
    async def send_location(self, chat_id: int, lat: float, lon: float, live_period: int | None = None,
                            accuracy: float | None = None, heading: int | None = None) -> dict: ...
    async def edit_live_location(self, chat_id: int, message_id: int, lat: float, lon: float,
                                 accuracy: float | None = None, heading: int | None = None) -> dict: ...
    async def stop_live_location(self, chat_id: int, message_id: int) -> dict: ...
    async def download_file(self, file_id: str, max_bytes: int) -> bytes: ...
    async def close(self) -> None: ...


# ---- mock -----------------------------------------------------------------------------------------------------------
class MockTransport(Transport):
    simulated = True

    def __init__(self, bot_username: str = "m17link_gateway_bot"):
        self.bot_username = bot_username
        self._updates: list[dict] = []
        self._uid = itertools.count(1)
        self._mid = itertools.count(1000)
        self.no_voice: set[int] = set()            # chats whose owner does not accept voice messages
        self.sent: list[dict] = []                 # every successful outgoing call, in order
        self.files: dict[str, bytes] = {}
        self.live: dict[tuple[int, int], dict] = {}
        self.online = True
        self._fail: list[TelegramError] = []
        self.calls = 0

    # test / simulator controls
    def fail_next(self, n: int = 1, *, kind: str = "network", retry_after: float = 1.0) -> None:
        for _ in range(n):
            if kind == "network":
                self._fail.append(TelegramError("connection reset", network=True))
            elif kind == "maybe_sent":
                self._fail.append(TelegramError("read timeout after sending", network=True, maybe_sent=True))
            elif kind == "429":
                self._fail.append(TelegramError("Too Many Requests: retry later", 429, retry_after=retry_after))
            else:
                self._fail.append(TelegramError("Bad Request: simulated", 400))

    def _check(self) -> None:
        self.calls += 1
        if not self.online:
            raise TelegramError("network unreachable", network=True)
        if self._fail:
            raise self._fail.pop(0)

    def user_says(self, user_id: int, text: str, *, chat_id: int | None = None, name: str = "Tester",
                  reply_to: int | None = None) -> int:
        uid = next(self._uid)
        msg = {"message_id": next(self._mid), "date": int(time.time()), "text": text,
               "from": {"id": user_id, "first_name": name, "is_bot": False},
               "chat": {"id": chat_id or user_id, "type": "private"}}
        if reply_to:
            msg["reply_to_message"] = {"message_id": reply_to}
        self._updates.append({"update_id": uid, "message": msg})
        return uid

    def user_voice(self, user_id: int, ogg: bytes, duration: int, *, chat_id: int | None = None,
                   name: str = "Tester") -> int:
        fid = uuid.uuid4().hex
        self.files[fid] = ogg
        uid = next(self._uid)
        self._updates.append({"update_id": uid, "message": {
            "message_id": next(self._mid), "date": int(time.time()),
            "from": {"id": user_id, "first_name": name, "is_bot": False}, "chat": {"id": chat_id or user_id,
                                                                                  "type": "private"},
            "voice": {"file_id": fid, "duration": duration, "mime_type": "audio/ogg", "file_size": len(ogg)}}})
        return uid

    def user_file(self, user_id: int, name: str, data: bytes, *, chat_id: int | None = None) -> int:
        fid, uid = uuid.uuid4().hex, next(self._uid)
        self.files[fid] = data
        self._updates.append({"update_id": uid, "message": {
            "message_id": next(self._mid), "date": int(time.time()), "from": {"id": user_id, "first_name": "Tester", "is_bot": False},
            "chat": {"id": chat_id or user_id, "type": "private"}, "document": {"file_id": fid, "file_name": name, "file_size": len(data)}}})
        return uid

    def replay(self, update: dict) -> None:
        self._updates.append(update)

    def to(self, chat_id: int, method: str | None = None) -> list[dict]:
        return [s for s in self.sent if s["chat_id"] == chat_id and (method is None or s["method"] == method)]

    # API
    async def get_me(self) -> dict:
        self._check()
        return {"id": 1, "is_bot": True, "username": self.bot_username}

    async def get_updates(self, offset: int, timeout: int) -> list[dict]:
        self._check()
        ups = [u for u in self._updates if u["update_id"] >= offset]
        if not ups and timeout:
            await asyncio.sleep(min(timeout, 0.05))
        return ups

    def _ok(self, method: str, chat_id: int, **kw) -> dict:
        mid = next(self._mid)
        rec = {"method": method, "chat_id": chat_id, "message_id": mid, "at": time.time(), **kw}
        self.sent.append(rec)
        return {"message_id": mid, "chat": {"id": chat_id}}

    async def send_message(self, chat_id, text, reply_to=None):
        self._check()
        if len(text) > 4096:
            raise TelegramError("Bad Request: message is too long", 400)
        return self._ok("sendMessage", chat_id, text=text, reply_to=reply_to)

    async def send_voice(self, chat_id, ogg, duration=None, caption=""):
        self._check()
        if chat_id in self.no_voice:
            raise TelegramError("Bad Request: VOICE_MESSAGES_FORBIDDEN", 400)
        if not ogg.startswith(b"OggS"):
            raise TelegramError("Bad Request: wrong file type", 400)
        return self._ok("sendVoice", chat_id, bytes=len(ogg), duration=duration, caption=caption)

    async def send_document(self, chat_id, name, data, mime="application/octet-stream", caption=""):
        self._check()
        if not data:
            raise TelegramError("Bad Request: file must be non-empty", 400)
        return self._ok("sendDocument", chat_id, name=name, bytes=len(data), mime=mime, caption=caption)

    async def send_location(self, chat_id, lat, lon, live_period=None, accuracy=None, heading=None):
        self._check()
        r = self._ok("sendLocation", chat_id, lat=lat, lon=lon, live_period=live_period)
        if live_period:
            self.live[(chat_id, r["message_id"])] = {"lat": lat, "lon": lon, "until": time.time() + live_period,
                                                     "stopped": False, "edits": 0}
        return r

    async def edit_live_location(self, chat_id, message_id, lat, lon, accuracy=None, heading=None):
        self._check()
        lv = self.live.get((chat_id, message_id))
        if lv is None or lv["stopped"] or time.time() > lv["until"]:
            raise TelegramError("Bad Request: message can't be edited", 400)
        if (lv["lat"], lv["lon"]) == (lat, lon):
            raise TelegramError("Bad Request: message is not modified", 400)
        lv.update(lat=lat, lon=lon)
        lv["edits"] += 1
        self.sent.append({"method": "editMessageLiveLocation", "chat_id": chat_id, "message_id": message_id,
                          "lat": lat, "lon": lon, "at": time.time()})
        return {"message_id": message_id}

    async def stop_live_location(self, chat_id, message_id):
        self._check()
        lv = self.live.get((chat_id, message_id))
        if lv is None or lv["stopped"] or time.time() > lv["until"]:
            raise TelegramError("Bad Request: message can't be edited", 400)
        lv["stopped"] = True
        self.sent.append({"method": "stopMessageLiveLocation", "chat_id": chat_id, "message_id": message_id,
                          "at": time.time()})
        return {"message_id": message_id}

    async def download_file(self, file_id, max_bytes):
        self._check()
        b = self.files.get(file_id)
        if b is None:
            raise TelegramError("Bad Request: invalid file_id", 400)
        if len(b) > max_bytes:
            raise TelegramError("file too large", 400)
        return b

    async def close(self):
        return None


# ---- live -----------------------------------------------------------------------------------------------------------
def _open(req: urllib.request.Request, timeout: float, connected: list):
    """urlopen that notes in ``connected`` that a connection was made. Until then (name lookup, TCP, TLS, a proxy's
    CONNECT) not one byte of the request can have left; after it, it may have."""
    def noting(base):
        class Connection(base):
            def connect(self):
                super().connect()
                connected.append(True)
        return Connection

    class Http(urllib.request.HTTPHandler):
        def http_open(self, r):
            return self.do_open(noting(http.client.HTTPConnection), r)

    class Https(urllib.request.HTTPSHandler):
        def https_open(self, r):
            return self.do_open(noting(http.client.HTTPSConnection), r, context=self._context)

    return urllib.request.build_opener(Http, Https).open(req, timeout=timeout)


class BotApiTransport(Transport):  # tested against a local server only: no real token, never the real Bot API
    simulated = False
    BASE = "https://api.telegram.org"

    def __init__(self, token_file: str):
        self._token = read_token(token_file)

    def _call_sync(self, method: str, params: dict | None, timeout: float, files: dict | None = None) -> dict:
        url = f"{self.BASE}/bot{self._token}/{method}"
        if files:
            boundary = uuid.uuid4().hex
            body = b""
            for k, v in (params or {}).items():
                body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n").encode()
            for k, (fname, data, ctype) in files.items():
                body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"; filename=\"{fname}\"\r\n"
                         f"Content-Type: {ctype}\r\n\r\n").encode() + data + b"\r\n"
            body += f"--{boundary}--\r\n".encode()
            req = urllib.request.Request(url, data=body, headers={
                "Content-Type": f"multipart/form-data; boundary={boundary}"})
        else:
            req = urllib.request.Request(url, data=json.dumps(params or {}).encode(),
                                         headers={"Content-Type": "application/json"})
        connected: list = []
        try:
            with _open(req, timeout, connected) as r:
                d = json.loads(r.read().decode("utf-8"))
            if not isinstance(d, dict) or (d.get("ok") and "result" not in d):
                raise ValueError("not a Bot API answer")
        except urllib.error.HTTPError as e:
            try:
                d = json.loads(e.read().decode("utf-8"))
            except Exception:  # noqa: BLE001
                raise TelegramError(f"HTTP {e.code}", e.code) from None
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            # the token is in the URL: never chain the original exception
            reason = type(getattr(e, "reason", e)).__name__
            raise TelegramError(f"network error ({reason})", network=True, maybe_sent=bool(connected) and method != "getUpdates")\
                from None
        except (http.client.HTTPException, ValueError) as e:       # an answer cut short, or not one at all
            raise TelegramError(f"damaged answer ({type(e).__name__})",
                                maybe_sent=bool(connected) and method != "getUpdates") from None
        if not d.get("ok"):
            ra = (d.get("parameters") or {}).get("retry_after")
            raise TelegramError(str(d.get("description", "error"))[:200], int(d.get("error_code", 0)), retry_after=ra)
        return d["result"]

    async def _call(self, method, params=None, timeout=30.0, files=None):
        return await asyncio.to_thread(self._call_sync, method, params, timeout, files)

    async def get_me(self):
        return await self._call("getMe")

    async def get_updates(self, offset, timeout):
        return await self._call("getUpdates", {"offset": offset, "timeout": timeout,
                                               "allowed_updates": ["message"]}, timeout + 10)

    async def send_message(self, chat_id, text, reply_to=None):
        p = {"chat_id": chat_id, "text": text}
        if reply_to:
            p["reply_parameters"] = {"message_id": reply_to, "allow_sending_without_reply": True}
        return await self._call("sendMessage", p)

    async def send_voice(self, chat_id, ogg, duration=None, caption=""):
        p = {"chat_id": chat_id, "caption": caption}
        if duration:
            p["duration"] = int(duration)
        return await self._call("sendVoice", p, 60.0, files={"voice": ("voice.ogg", ogg, "audio/ogg")})

    async def send_document(self, chat_id, name, data, mime="application/octet-stream", caption=""):
        return await self._call("sendDocument", {"chat_id": chat_id, "caption": caption, "disable_content_type_detection": True}, 60.0,
                                files={"document": (header_name(name), data, mime)})

    async def send_location(self, chat_id, lat, lon, live_period=None, accuracy=None, heading=None):
        p = {"chat_id": chat_id, "latitude": lat, "longitude": lon}
        if live_period:
            p["live_period"] = live_period
        if accuracy:
            p["horizontal_accuracy"] = min(1500.0, accuracy)
        if heading:
            p["heading"] = max(1, min(360, int(heading)))
        return await self._call("sendLocation", p)

    async def edit_live_location(self, chat_id, message_id, lat, lon, accuracy=None, heading=None):
        p = {"chat_id": chat_id, "message_id": message_id, "latitude": lat, "longitude": lon}
        if accuracy:
            p["horizontal_accuracy"] = min(1500.0, accuracy)
        if heading:
            p["heading"] = max(1, min(360, int(heading)))
        return await self._call("editMessageLiveLocation", p)

    async def stop_live_location(self, chat_id, message_id):
        return await self._call("stopMessageLiveLocation", {"chat_id": chat_id, "message_id": message_id})

    async def download_file(self, file_id, max_bytes):
        f = await self._call("getFile", {"file_id": file_id})
        if int(f.get("file_size") or 0) > max_bytes:
            raise TelegramError("file too large", 400)
        path = f["file_path"]

        def _get():
            url = f"{self.BASE}/file/bot{self._token}/{path}"
            try:
                with urllib.request.urlopen(url, timeout=60) as r:
                    data = r.read(max_bytes + 1)
            except (urllib.error.URLError, OSError) as e:
                raise TelegramError(f"download failed ({type(e).__name__})", network=True) from None
            if len(data) > max_bytes:
                raise TelegramError("file too large", 400)
            return data

        return await asyncio.to_thread(_get)

    async def close(self):
        return None

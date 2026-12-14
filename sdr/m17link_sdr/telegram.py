# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Telegram Bot API, send side only, standard library (urllib), as the gateway's BotApi (gateway/m17link_gateway/
telegram.py) plus what a notifier needs: 429 retry_after, error kinds, and an honest outcome for timeouts.

Nothing received from Telegram can reach the radio: this module only calls getMe, sendMessage and (in the setup
wizard, to show the operator their own chat id) getUpdates. The token is only ever in the request URL; no error,
exception or log line here contains it (errors are rebuilt from the HTTP status and Telegram's description).
"""
from __future__ import annotations

import json
import socket
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.telegram.org"
MAX_TEXT = 4000


class TelegramError(OSError):
    """kind: network | timeout | rate_limited | unauthorized | bad_chat | forbidden | bad_request | server."""

    def __init__(self, kind: str, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.kind, self.retry_after = kind, retry_after

    @property
    def outcome_unknown(self) -> bool:
        """True when the request may have reached Telegram (it may have sent the message)."""
        return self.kind in ("timeout", "server")


class BotApi:
    simulated = False

    def __init__(self, token: str, timeout: float = 20.0, base: str = API):
        if not token or any(ch.isspace() for ch in token) or ":" not in token:
            raise ValueError("this does not look like a Telegram bot token (digits:letters)")
        self._base = f"{base}/bot{token}/"
        self.timeout = timeout
        self._open = urllib.request.build_opener().open

    def _call(self, method: str, params: dict, timeout: float | None = None) -> object:
        data = urllib.parse.urlencode({k: (json.dumps(v) if isinstance(v, (list, dict)) else v)
                                       for k, v in params.items()}).encode()
        req = urllib.request.Request(self._base + method, data=data)
        try:
            with self._open(req, timeout=timeout or self.timeout) as r:
                body = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            desc, retry = f"HTTP {e.code}", None
            try:
                j = json.loads(e.read().decode("utf-8"))
                desc = f"HTTP {e.code}: {j.get('description', '')}"[:300]
                retry = (j.get("parameters") or {}).get("retry_after")
            except (ValueError, OSError):
                pass
            kind = {401: "unauthorized", 404: "unauthorized", 403: "forbidden", 429: "rate_limited"}.get(e.code)
            if kind is None:
                kind = "server" if e.code >= 500 else ("bad_chat" if "chat" in desc.lower() else "bad_request")
            raise TelegramError(kind, f"Telegram {method}: {desc}", float(retry) if retry else None) from None
        except (TimeoutError, socket.timeout):
            raise TelegramError("timeout", f"Telegram {method}: no answer within the time limit (the message may "
                                "or may not have been sent)") from None
        except urllib.error.URLError as e:
            r = e.reason
            if isinstance(r, (TimeoutError, socket.timeout)):
                raise TelegramError("timeout", f"Telegram {method}: timed out") from None
            raise TelegramError("network", f"Telegram {method}: network error ({type(r).__name__})") from None
        except (OSError, ValueError) as e:
            raise TelegramError("network", f"Telegram {method}: {type(e).__name__}") from None
        if not body.get("ok"):
            raise TelegramError("bad_request", f"Telegram {method}: {str(body.get('description', 'not ok'))[:300]}")
        return body.get("result")

    def get_me(self) -> dict:
        return self._call("getMe", {})

    def get_chat(self, chat_id: int) -> dict:
        return self._call("getChat", {"chat_id": chat_id})

    def send_message(self, chat_id: int, text: str) -> dict:
        return self._call("sendMessage", {"chat_id": chat_id, "text": text[:MAX_TEXT],
                                          "disable_web_page_preview": "true"})

    def get_updates(self, offset: int | None = None, timeout: int = 0) -> list:
        p = {"timeout": timeout, "allowed_updates": ["message"]}
        if offset is not None:
            p["offset"] = offset
        return self._call("getUpdates", p, timeout=timeout + 10)


class MockBotApi:
    """Offline stand-in for tests and the offline self-test: records sends; can be told to fail."""
    simulated = True

    def __init__(self, chat_ids=(12345,)):
        self.chat_ids = set(chat_ids)
        self.sent: list[dict] = []
        self.fail: list[TelegramError] = []      # raised in order by the next send_message calls
        self.calls = 0

    def get_me(self) -> dict:
        return {"id": 1, "is_bot": True, "username": "m17link_mock_bot", "first_name": "MOCK"}

    def get_chat(self, chat_id: int) -> dict:
        if chat_id not in self.chat_ids:
            raise TelegramError("bad_chat", "Telegram getChat: HTTP 400: Bad Request: chat not found")
        return {"id": chat_id, "type": "private"}

    def send_message(self, chat_id: int, text: str) -> dict:
        self.calls += 1
        if self.fail:
            e = self.fail.pop(0)
            if e.outcome_unknown and e.kind == "timeout":
                self.sent.append({"chat_id": chat_id, "text": text, "lost_reply": True})
            raise e
        if chat_id not in self.chat_ids:
            raise TelegramError("bad_chat", "Telegram sendMessage: HTTP 400: Bad Request: chat not found")
        self.sent.append({"chat_id": chat_id, "text": text})
        return {"message_id": len(self.sent)}

    def get_updates(self, offset=None, timeout=0) -> list:
        return []

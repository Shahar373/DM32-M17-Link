# SPDX-License-Identifier: MIT
"""Authentication, roles, rate limits and redaction.

* Two roles: ``viewer`` (read everything except secrets) and ``admin`` (also send, arm TX, change settings).
  Locations are visible to viewers only when the configuration lets them (they are personal data).
* Access tokens are random 32-byte URL-safe strings created by ``m17link-vgw token create``; the gateway stores only
  their SHA-256 (``tokens.json``, mode 600). A token is presented once at ``POST /api/v1/auth/login`` and exchanged
  for an HttpOnly, SameSite=Strict session cookie; API clients may send ``Authorization: Bearer <token>``.
* Control operations need the admin role and, for cookie sessions, the ``X-CSRF-Token`` header matching the session's
  CSRF value (double submit), so another site cannot drive the transmitter through the browser.
* Login attempts and API calls are rate limited per client address.
* :func:`redact` removes token-like strings, Telegram bot tokens and secret-named keys from anything exported.
"""
from __future__ import annotations

import collections
import hashlib
import hmac
import json
import os
import re
import secrets
import time

ROLES = ("viewer", "admin")


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class TokenStore:
    def __init__(self, path: str):
        self.path = path

    def _load(self) -> list[dict]:
        try:
            with open(self.path, encoding="utf-8") as f:
                return json.load(f).get("tokens", [])
        except FileNotFoundError:
            return []

    def _save(self, toks: list[dict]) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"tokens": toks}, f, indent=1)
        os.replace(tmp, self.path)

    def create(self, name: str, role: str) -> str:
        if role not in ROLES:
            raise ValueError("role must be viewer or admin")
        tok = secrets.token_urlsafe(32)
        toks = [t for t in self._load() if t["name"] != name]
        toks.append({"name": name, "role": role, "sha256": _h(tok), "created": time.time()})
        self._save(toks)
        return tok

    def revoke(self, name: str) -> bool:
        toks = self._load()
        keep = [t for t in toks if t["name"] != name]
        self._save(keep)
        return len(keep) != len(toks)

    def list(self) -> list[dict]:
        return [{"name": t["name"], "role": t["role"], "created": t.get("created")} for t in self._load()]

    def check(self, token: str) -> dict | None:
        if not token or len(token) > 200:
            return None
        h = _h(token)
        for t in self._load():
            if hmac.compare_digest(t["sha256"], h):
                return {"name": t["name"], "role": t["role"]}
        return None


class Sessions:
    def __init__(self, ttl_s: int):
        self.ttl_s = ttl_s
        self._s: dict[str, dict] = {}

    def create(self, user: dict) -> tuple[str, dict]:
        sid = secrets.token_urlsafe(32)
        s = {"name": user["name"], "role": user["role"], "csrf": secrets.token_urlsafe(24), "expires": time.time()
             + self.ttl_s}
        self._s[sid] = s
        if len(self._s) > 1000:                         # bounded
            for k in sorted(self._s, key=lambda k: self._s[k]["expires"])[:100]:
                self._s.pop(k, None)
        return sid, s

    def get(self, sid: str | None) -> dict | None:
        if not sid:
            return None
        s = self._s.get(sid)
        if not s or s["expires"] < time.time():
            self._s.pop(sid, None)
            return None
        return s

    def drop(self, sid: str | None) -> None:
        if sid:
            self._s.pop(sid, None)


class RateLimit:
    def __init__(self, per_min: int):
        self.per_min = per_min
        self._h: dict[str, collections.deque] = {}

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        q = self._h.setdefault(key, collections.deque())
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= self.per_min:
            return False
        q.append(now)
        if len(self._h) > 5000:
            self._h.clear()
        return True


_SECRET_KEYS = re.compile(r"(token|secret|password|passwd|api[_-]?key|authorization|cookie|csrf)", re.I)
_BOT_TOKEN = re.compile(r"\b\d{6,12}:[A-Za-z0-9_-]{30,}\b")
_BEARER = re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=-]{8,}", re.I)
_URL_TOKEN = re.compile(r"(/bot)[^/\s]{10,}")


_COORD_KEYS = re.compile(r"^(lat|lon|lng|latitude|longitude|alt|alt_m|altitude_m|route|course_deg|center|centre|home|map_center|distance_m|bearing_deg)$", re.I)
_COORD_TEXT = re.compile(r"-?\b\d{1,3}\.\d{4,}\b")


def redact_location(obj):
    """Copy of ``obj`` without coordinates: fields that hold them, and numbers with four or more decimals inside texts."""
    if isinstance(obj, dict):
        return {k: ("[location removed]" if _COORD_KEYS.match(str(k)) and v is not None else redact_location(v)) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [redact_location(v) for v in obj]
    return _COORD_TEXT.sub("[number removed]", obj) if isinstance(obj, str) else obj


def redact(obj):
    """Copy of ``obj`` with secrets replaced by "[redacted]" (keys named like secrets, bot tokens, bearer tokens)."""
    if isinstance(obj, dict):
        return {k: ("[redacted]" if _SECRET_KEYS.search(str(k)) and not isinstance(v, (bool, type(None)))
                    else redact(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact(v) for v in obj]
    if isinstance(obj, str):
        s = _BOT_TOKEN.sub("[redacted]", obj)
        s = _BEARER.sub(r"\1[redacted]", s)
        return _URL_TOKEN.sub(r"\1[redacted]", s)
    return obj

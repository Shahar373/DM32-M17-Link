# SPDX-License-Identifier: MIT
"""Dashboard access tokens (docs/home-station/SECURITY.md).

A token is shown once, when it is made: m17hs_<prefix>_<secret>. The database keeps the prefix and a salted
PBKDF2-SHA256 hash (the gateway's scheme, auth.py there), never the token. Unlike the gateway's tokens these expire
(auth.token_ttl_hours, at most auth.max_token_ttl_hours) and record who made and who revoked them.

Roles: viewer (reads everything except diagnostics bundles and the token list) and admin (also tokens, backups,
diagnostics, station directory edits, component restarts). Neither role has any radio privilege: the home station
has no endpoint that sends, authorizes or arms anything. There are no default accounts or passwords: the first admin
token is made on the command line by someone with shell access to the station.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import os
import secrets
import threading

from .db import Database, new_id, utc_after, utcnow

ROLES = ("admin", "viewer")
RANK = {"viewer": 0, "admin": 1}
ITER = 120_000
CACHE_S = 30


class AuthError(Exception):
    pass


def _hash(token: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", token.encode(), salt, ITER)


def _parse(at: str) -> dt.datetime:
    return dt.datetime.fromisoformat(at.replace("Z", "+00:00"))


class Tokens:
    def __init__(self, db: Database, ttl_hours: float, max_ttl_hours: float):
        self.db, self.ttl, self.max_ttl = db, ttl_hours, max_ttl_hours
        self._cache: dict[bytes, tuple[float, dict]] = {}
        self._lock = threading.Lock()

    def create(self, name: str, role: str, *, created_by: str, ttl_hours: float | None = None) -> tuple[str, dict]:
        if role not in ROLES:
            raise AuthError(f"role must be one of {', '.join(ROLES)}")
        name = name.strip()
        if not name or len(name) > 64 or any(ch in name for ch in "\r\n\t"):
            raise AuthError("name: 1..64 printable characters")
        ttl = self.ttl if ttl_hours is None else float(ttl_hours)
        if not 0.01 <= ttl <= self.max_ttl:
            raise AuthError(f"lifetime: 0.01 .. {self.max_ttl:g} hours")
        prefix = secrets.token_hex(4)
        token = f"m17hs_{prefix}_{secrets.token_urlsafe(24)}"
        salt = os.urandom(16)
        row = {"id": new_id(), "name": name, "role": role, "prefix": prefix, "salt": salt, "hash": _hash(token, salt),
               "created_at": utcnow(), "expires_at": utc_after(ttl * 3600), "created_by": created_by}
        self.db.insert("tokens", row)
        self.db.audit(created_by, "token.create", prefix, {"name": name, "role": role, "ttl_hours": ttl})
        return token, {k: row[k] for k in ("name", "role", "prefix", "created_at", "expires_at")}

    def revoke(self, prefix: str, actor: str) -> int:
        n = self.db.execute("UPDATE tokens SET revoked_at = ? WHERE prefix = ? AND revoked_at IS NULL",
                            (utcnow(), prefix))
        self.db.audit(actor, "token.revoke", prefix, {"revoked": n})
        with self._lock:
            self._cache.clear()
        return n

    def list(self) -> list[dict]:
        rows = self.db.query("SELECT name, role, prefix, created_at, expires_at, last_used, revoked_at, created_by "
                             "FROM tokens ORDER BY created_at DESC")
        now = utcnow()
        for r in rows:
            r["state"] = "revoked" if r["revoked_at"] else "expired" if r["expires_at"] < now else "active"
        return rows

    def check(self, token: str | None) -> dict:
        if not token or not token.startswith("m17hs_") or token.count("_") < 2 or len(token) > 200:
            raise AuthError("missing or malformed token")
        k = hashlib.sha256(token.encode()).digest()
        import time
        now = time.monotonic()
        with self._lock:
            hit = self._cache.get(k)
        if hit and now - hit[0] < CACHE_S and hit[1]["expires_at"] > utcnow():
            return hit[1]
        prefix = token.split("_")[1]
        for r in self.db.query("SELECT id, name, role, salt, hash, expires_at, revoked_at FROM tokens WHERE prefix = ?",
                               (prefix,)):
            if hmac.compare_digest(_hash(token, r["salt"]), r["hash"]):
                if r["revoked_at"]:
                    raise AuthError("token revoked")
                if r["expires_at"] <= utcnow():
                    raise AuthError("token expired")
                user = {"name": r["name"], "role": r["role"], "prefix": prefix, "expires_at": r["expires_at"]}
                try:
                    self.db.execute("UPDATE tokens SET last_used = ? WHERE id = ?", (utcnow(), r["id"]))
                except Exception:  # noqa: BLE001 - writes paused (low disk): reading still works
                    pass
                with self._lock:
                    if len(self._cache) > 256:
                        self._cache.clear()
                    self._cache[k] = (now, user)
                return user
        raise AuthError("unknown token")


def allowed(role: str, need: str) -> bool:
    return RANK.get(role, -1) >= RANK[need]


def seconds_left(user: dict) -> float:
    return (_parse(user["expires_at"]) - dt.datetime.now(dt.timezone.utc)).total_seconds()

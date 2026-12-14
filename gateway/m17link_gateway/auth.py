# SPDX-License-Identifier: MIT
"""API users and tokens (docs/phase10/SECURITY.md).

A token is shown once, when it is made: m17gw_<prefix>_<secret>. The database keeps the prefix (to find the row) and
a salted PBKDF2-SHA256 hash of the whole token, never the token. Roles: admin (everything, including authorizing
transmissions and restore), operator (send, cancel, retry, authorize), viewer (read only).
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets

from . import db as D

ROLES = ("admin", "operator", "viewer")
ITER = 120_000
RANK = {"viewer": 0, "operator": 1, "admin": 2}


class AuthError(Exception):
    pass


def _hash(token: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", token.encode(), salt, ITER)


def create_user(db: D.Database, name: str, role: str) -> str:
    if role not in ROLES:
        raise AuthError(f"role must be one of {', '.join(ROLES)}")
    row = db.one("SELECT id, role FROM users WHERE name = ?", (name,))
    if row:
        if row["role"] != role:
            db.execute("UPDATE users SET role = ? WHERE id = ?", (role, row["id"]))
        return row["id"]
    uid = D.new_id()
    db.insert("users", {"id": uid, "name": name, "role": role, "created_at": D.utcnow()})
    db.audit("cli", "user.create", name, {"role": role})
    return uid


def create_token(db: D.Database, name: str, role: str) -> str:
    uid = create_user(db, name, role)
    prefix = secrets.token_hex(4)
    token = f"m17gw_{prefix}_{secrets.token_urlsafe(24)}"
    salt = os.urandom(16)
    db.insert("api_tokens", {"id": D.new_id(), "user_id": uid, "salt": salt, "hash": _hash(token, salt),
                             "prefix": prefix, "created_at": D.utcnow()})
    db.audit("cli", "token.create", name, {"prefix": prefix, "role": role})
    return token


def revoke(db: D.Database, prefix: str) -> int:
    n = db.execute("UPDATE api_tokens SET revoked = 1 WHERE prefix = ?", (prefix,))
    db.audit("cli", "token.revoke", prefix, {})
    return n


def list_tokens(db: D.Database) -> list[dict]:
    return db.query("SELECT t.prefix, u.name, u.role, t.created_at, t.last_used, t.revoked FROM api_tokens t JOIN "
                    "users u ON u.id = t.user_id ORDER BY t.created_at")


class TokenCache:
    """PBKDF2 is slow on purpose: a verified token is remembered (by its SHA-256) for a minute."""

    def __init__(self, db: D.Database):
        self.db = db
        self._ok: dict[bytes, tuple[float, dict]] = {}

    def check(self, token: str | None, now: float) -> dict:
        if not token or not token.startswith("m17gw_") or token.count("_") < 2:
            raise AuthError("missing or malformed token")
        k = hashlib.sha256(token.encode()).digest()
        hit = self._ok.get(k)
        if hit and now - hit[0] < 60:
            return hit[1]
        prefix = token.split("_")[1]
        for r in self.db.query("SELECT t.id, t.salt, t.hash, t.revoked, u.name, u.role, u.disabled FROM api_tokens t "
                               "JOIN users u ON u.id = t.user_id WHERE t.prefix = ?", (prefix,)):
            if hmac.compare_digest(_hash(token, r["salt"]), r["hash"]):
                if r["revoked"] or r["disabled"]:
                    raise AuthError("token revoked")
                user = {"name": r["name"], "role": r["role"]}
                self.db.execute("UPDATE api_tokens SET last_used = ? WHERE id = ?", (D.utcnow(), r["id"]))
                if len(self._ok) > 256:
                    self._ok.clear()
                self._ok[k] = (now, user)
                return user
        raise AuthError("unknown token")

    def forget(self) -> None:
        self._ok.clear()


def allowed(role: str, need: str) -> bool:
    return RANK.get(role, -1) >= RANK[need]

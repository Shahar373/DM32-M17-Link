# SPDX-License-Identifier: MIT
"""API users and tokens (docs/phase10/SECURITY.md).

A token is shown once, when it is made: m17gw_<prefix>_<secret>. The database keeps the prefix (to find the row) and
a salted PBKDF2-SHA256 hash of the whole token, never the token. Roles: admin (everything, including authorizing
transmissions and restore), operator (send, cancel, retry, authorize), viewer (read only).

Phase 16 IR-2: a token may carry expires_at (UTC ISO-8601). An expired token is refused like a revoked one.
Phase 16.2 K12: tokens made before schema v3 had no expiry. Schema v5 gives each of them a grace deadline
(db.LEGACY_TOKEN_GRACE_DAYS after the upgrade) and marks it legacy_grace; the gateway warns at start while any is
active, `token list` says "legacy", and the refusal after the deadline says how to make a replacement. Revocation and expiry are checked on every request, also when the PBKDF2 result is cached:
the cache saves the hash, never the decision.
"""
from __future__ import annotations

import datetime as dt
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


def _iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def create_token(db: D.Database, name: str, role: str, ttl_days: float | None = None,
                 max_ttl_days: float | None = None) -> str:
    """ttl_days None or 0: no expiry. max_ttl_days caps ttl_days (and then forbids "no expiry")."""
    if ttl_days is not None and ttl_days < 0:
        raise AuthError("ttl must not be negative")
    if max_ttl_days is not None and (not ttl_days or ttl_days > max_ttl_days):
        raise AuthError(f"ttl must be between 1 and {max_ttl_days:g} days")
    uid = create_user(db, name, role)
    prefix = secrets.token_hex(4)
    token = f"m17gw_{prefix}_{secrets.token_urlsafe(24)}"
    salt = os.urandom(16)
    expires = _iso(dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=ttl_days)) if ttl_days else None
    db.insert("api_tokens", {"id": D.new_id(), "user_id": uid, "salt": salt, "hash": _hash(token, salt),
                             "prefix": prefix, "created_at": D.utcnow(), "expires_at": expires})
    db.audit("cli", "token.create", name, {"prefix": prefix, "role": role, "expires_at": expires})
    return token


def expired(expires_at: str | None, now: dt.datetime | None = None) -> bool:
    if not expires_at:
        return False
    now = now or dt.datetime.now(dt.timezone.utc)
    return dt.datetime.fromisoformat(expires_at.replace("Z", "+00:00")) <= now


LEGACY_EXPIRED = ("token expired: it was made before tokens had an expiry and its grace period after the upgrade has "
                  "ended. Make a new one on the gateway: m17link_gateway token create NAME ROLE")


def legacy_tokens(db: D.Database) -> list[dict]:
    """Active tokens that only expire because of the K12 upgrade grace (the operator should replace them)."""
    return [t for t in db.query("SELECT t.prefix, u.name, u.role, t.expires_at FROM api_tokens t JOIN users u ON "
                                "u.id = t.user_id WHERE t.legacy_grace = 1 AND t.revoked = 0 ORDER BY t.expires_at")
            if not expired(t["expires_at"])]


def legacy_notice(db: D.Database) -> str | None:
    """One line for the log and the system events while legacy tokens are active, or None."""
    rows = legacy_tokens(db)
    if not rows:
        return None
    first = rows[0]["expires_at"]
    names = ", ".join(f"{r['prefix']} ({r['name']})" for r in rows[:5]) + (" ..." if len(rows) > 5 else "")
    return (f"{len(rows)} API token(s) made before tokens had an expiry now expire (first: {first}): {names}. "
            "Replace each: m17link_gateway token create NAME ROLE, then token revoke PREFIX.")


def revoke(db: D.Database, prefix: str) -> int:
    n = db.execute("UPDATE api_tokens SET revoked = 1 WHERE prefix = ?", (prefix,))
    db.audit("cli", "token.revoke", prefix, {})
    return n


def list_tokens(db: D.Database) -> list[dict]:
    return db.query("SELECT t.prefix, u.name, u.role, t.created_at, t.last_used, t.revoked, t.expires_at, "
                    "t.legacy_grace FROM "
                    "api_tokens t JOIN users u ON u.id = t.user_id ORDER BY t.created_at")


class TokenCache:
    """PBKDF2 is slow on purpose: a verified hash match is remembered (by the token's SHA-256) for a minute. The
    revocation, user and expiry state is read again on every check (one indexed row), so `token revoke` from another
    process, or an expiry, takes effect on the next request."""

    def __init__(self, db: D.Database):
        self.db = db
        self._ok: dict[bytes, tuple[float, str]] = {}

    _STATE = ("SELECT t.id, t.revoked, t.expires_at, t.legacy_grace, u.name, u.role, u.disabled FROM api_tokens t "
              "JOIN users u ON u.id = t.user_id WHERE t.id = ?")

    def _decide(self, r) -> dict:
        if r["revoked"] or r["disabled"]:
            raise AuthError("token revoked")
        if expired(r["expires_at"]):
            if r["legacy_grace"]:
                raise AuthError(LEGACY_EXPIRED)
            raise AuthError("token expired")
        return {"name": r["name"], "role": r["role"]}

    def check(self, token: str | None, now: float) -> dict:
        if not token or not token.startswith("m17gw_") or token.count("_") < 2:
            raise AuthError("missing or malformed token")
        k = hashlib.sha256(token.encode()).digest()
        hit = self._ok.get(k)
        if hit and now - hit[0] < 60:
            r = self.db.one(self._STATE, (hit[1],))
            if r is None:
                self._ok.pop(k, None)
                raise AuthError("unknown token")
            return self._decide(r)
        prefix = token.split("_")[1]
        for r in self.db.query("SELECT t.id, t.salt, t.hash FROM api_tokens t WHERE t.prefix = ?", (prefix,)):
            if hmac.compare_digest(_hash(token, r["salt"]), r["hash"]):
                user = self._decide(self.db.one(self._STATE, (r["id"],)))
                self.db.execute("UPDATE api_tokens SET last_used = ? WHERE id = ?", (D.utcnow(), r["id"]))
                if len(self._ok) > 256:
                    self._ok.clear()
                self._ok[k] = (now, r["id"])
                return user
        raise AuthError("unknown token")

    def forget(self) -> None:
        self._ok.clear()


def allowed(role: str, need: str) -> bool:
    return RANK.get(role, -1) >= RANK[need]

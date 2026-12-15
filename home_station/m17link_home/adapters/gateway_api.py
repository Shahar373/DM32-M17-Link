# SPDX-License-Identifier: MIT
"""Profile B: the existing M17Link Gateway, through its REST API (docs/phase10/API.md), read only.

The home station holds a VIEWER token of the gateway and nothing more: on the first poll it reads its own role from
/api/v1/status and refuses to continue with an operator or admin token, so the supervisor can never authorize,
cancel or send anything, even by mistake. The gateway keeps owning the DM32's serial port, its own Telegram bot and
every TX safeguard (manual authorization, the radio's Host TX arming, no authorization surviving a restart).

What is read: received radio messages (direction=in), the Telegram copies the gateway's router made of them
(dst_channel=telegram, parent_id = the radio message) for the forwarding state, contacts (battery) and status.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request

from .. import redact
from .base import (FWD_FAILED, FWD_FORWARDED, FWD_NOT_CONFIGURED, FWD_PENDING, FWD_RETRYING, FWD_UNCERTAIN,
                   RX_NOT_RESPONDING, Adapter)

# the gateway's Telegram copy of a radio message -> forwarding state
TG_STATE = {"CREATED": FWD_PENDING, "QUEUED": FWD_PENDING, "SUBMITTED": FWD_PENDING, "TRANSMITTING": FWD_PENDING,
            "SENT": FWD_FORWARDED, "FAILED": FWD_FAILED, "EXPIRED": FWD_FAILED, "CANCELLED": FWD_FAILED,
            "UNCERTAIN": FWD_UNCERTAIN}     # Phase 16 IR-1: the gateway's own explicit state


PAGE = 500


def _plus_1ms(at: str) -> str:
    import datetime as dt
    try:
        t = dt.datetime.strptime(at, "%Y-%m-%dT%H:%M:%S.%fZ") + dt.timedelta(milliseconds=1)
    except ValueError:
        return at
    return t.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"

MAX_PAGES = 200          # 100 000 messages in one catch-up


class GatewayRefused(RuntimeError):
    pass


class GatewayApiAdapter(Adapter):
    name = "gateway-api"
    kind = "gateway"

    def __init__(self, url: str, token: str, *, timeout: float = 5.0, cursor: str | None = None, opener=None):
        self.url = url.rstrip("/")
        self._token = token
        self.timeout = timeout
        self.cursor = cursor               # created_at of the newest radio message already stored
        self._open = opener or urllib.request.build_opener(urllib.request.ProxyHandler({})).open
        self.role_checked = False
        self.refused = ""
        self.last_status: dict = {}
        self.last_error = ""
        self.last_ok: float | None = None
        self._tg: dict = {}
        self.gap = False

    def _get(self, path: str, **params) -> dict:
        q = ("?" + urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})) if params else ""
        req = urllib.request.Request(self.url + path + q, headers={"Authorization": f"Bearer {self._token}",
                                                                   "Accept": "application/json"})
        try:
            with self._open(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise OSError(f"gateway {path}: HTTP {e.code}") from None
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            raise OSError(f"gateway {path}: {type(e).__name__}") from None

    def _check_role(self, st: dict) -> None:
        role = ((st.get("gateway") or {}).get("user") or {}).get("role")
        if role != "viewer":
            self.refused = (f"the gateway token has the {role!r} role: the home station only accepts a viewer token "
                            "(it must not be able to send, cancel or authorize). Create one with: m17link-gateway "
                            "token create home-station viewer")
            raise GatewayRefused(self.refused)
        self.role_checked = True

    def poll(self) -> tuple[list[dict], dict]:
        if self.refused:
            return [], {}
        try:
            st = self._get("/api/v1/status")
            if not self.role_checked:
                self._check_role(st)
            self.last_status = st
            records: list[dict] = []
            sim = bool((st.get("gateway") or {}).get("simulated"))
            tg_on = bool((st.get("telegram") or {}).get("enabled"))
            self.gap = False
            items = self._new_radio_messages()
            newest = self.cursor
            for m in sorted(items, key=lambda x: x["created_at"]):
                if self.cursor and m["created_at"] < self.cursor:
                    continue            # equal times are read again: (source, ext_id) keeps them unique
                label = "SIMULATED" if m.get("simulated") or sim else "LIVE"
                records.append({"type": "message", "source": "gateway", "ext_id": m["id"], "session": "",
                                "receiver": f"DM32 via gateway ({m.get('via') or 'radio'})", "src": m["src_ref"],
                                "dst": m.get("dst_ref", ""), "can": None, "text": m.get("text", ""),
                                "format": m.get("via") or m.get("kind", "text"), "label": label,
                                "validation": "accepted by the DM32 (radio CRC) and the gateway",
                                "received_at": m["created_at"], "rssi_dbm": m.get("rssi_dbm"),
                                "fwd_state": FWD_NOT_CONFIGURED if not tg_on else FWD_PENDING})
                newest = m["created_at"] if not newest or m["created_at"] > newest else newest
            tg = self._get("/api/v1/messages", channel="telegram", limit=500)
            for m in tg.get("items", []):
                if not m.get("parent_id") or m.get("dst_channel") != "telegram":
                    continue
                state = TG_STATE.get(m["state"], FWD_PENDING)
                detail = m.get("detail", "")
                if m["state"] == "QUEUED" and "restarted during the send" in detail:
                    state = FWD_UNCERTAIN   # the gateway re-queued an in-flight send (INTEGRATION_REQUESTS.md IR-3)
                elif m["state"] == "QUEUED" and (m.get("attempts") or 0) > 0:
                    state = FWD_RETRYING
                records.append({"type": "forwarding", "source": "gateway", "ext_id": m["parent_id"], "state": state,
                                "detail": redact.text(f"gateway: {m['state']} {detail}".strip())[:300],
                                "at": m.get("updated_at")})
            for c in self._get("/api/v1/contacts").get("items", []):
                if c.get("battery_mv") or c.get("battery_pct") is not None:
                    records.append({"type": "station", "callsign": c["callsign"], "battery_mv": c.get("battery_mv"),
                                    "battery_pct": c.get("battery_pct"), "at": c.get("last_heard")})
                ev = c.get("location_v1")         # Phase 16D (gateway schema 4): one record per received report
                if ev and ev.get("received_time_utc"):
                    records.append({"type": "location", "source": "gateway",
                                    "ext_id": f"{c['callsign']}@{ev['received_time_utc']}", "callsign": c["callsign"],
                                    "latitude": ev.get("latitude"), "longitude": ev.get("longitude"),
                                    "fix_valid": bool(ev.get("fix_valid")), "position_source": None,
                                    "fix_time": ev.get("fix_time_utc"), "received_at": ev["received_time_utc"],
                                    "protocol": ev.get("protocol", ""),
                                    "label": "SIMULATED" if ev.get("simulation") else "LIVE", "event": ev})
            if self.gap:
                records.append({"type": "event", "level": "warning", "component": "gateway", "kind": "backlog",
                                "text": f"more than {MAX_PAGES * PAGE} new gateway messages since the last read: "
                                        "older ones are in the gateway's own message list, not here"})
            self._tg = st.get("telegram") or {}
            self.last_ok, self.last_error = time.time(), ""
            return records, {"cursor": newest}
        except GatewayRefused:
            raise
        except OSError as e:
            self.last_error = redact.text(str(e))
            raise

    def _new_radio_messages(self) -> list[dict]:
        """Every inbound radio message since the cursor: the gateway lists newest first, so page back (`before`)
        until the cursor is reached. A burst larger than one page between two polls is caught up, not skipped. On
        the very first connection (no cursor) only the newest page is imported."""
        out: dict[str, dict] = {}
        seen: set[str] = set()
        before = cursor = None
        for _ in range(MAX_PAGES):
            page = (self._get("/api/v1/messages", direction="in", limit=PAGE, cursor=cursor) if cursor else
                    self._get("/api/v1/messages", direction="in", limit=PAGE, before=before))
            items = page.get("items", [])
            fresh = [m for m in items if m["id"] not in seen]
            seen.update(m["id"] for m in items)
            out.update((m["id"], m) for m in items if m.get("kind") in ("text", "status", "sms"))
            if not self.cursor or not page.get("next") or not items or items[-1]["created_at"] < self.cursor:
                return list(out.values())
            if page.get("next_cursor"):  # Phase 16 IR-4: (created_at, id) cursor, nothing skipped or repeated
                cursor = page["next_cursor"]
                continue
            # an older gateway pages with created_at < before: messages sharing the boundary millisecond would be skipped,
            # so ask from 1 ms later and drop what was already seen (INTEGRATION_REQUESTS.md IR-5); if that page
            # brought nothing new (more than a page within one millisecond), step past the boundary
            nxt = page["next"]
            before = _plus_1ms(nxt) if fresh and before != _plus_1ms(nxt) else nxt
        self.gap = True             # reported as a warning event: never a silent gap
        return list(out.values())

    def commit(self, cursor: dict) -> None:
        if cursor.get("cursor"):
            self.cursor = cursor["cursor"]

    def status(self) -> dict:
        if self.refused:
            return {"status": "REFUSED", "adapter": self.name, "detail": self.refused}
        if self.last_ok is None or time.time() - self.last_ok > 30:
            return {"status": RX_NOT_RESPONDING, "adapter": self.name,
                    "detail": self.last_error or "the gateway has not answered yet"}
        st = self.last_status
        radio = st.get("radio") or {}
        health = st.get("health") or {}
        conn = radio.get("connection") or "unknown"
        return {"status": "CONNECTED" if conn == "connected" else conn.upper(), "adapter": self.name,
                "detail": "; ".join(health.get("problems") or []), "simulated": bool(st.get("gateway", {}).get(
                    "simulated")),
                "gateway": {"name": st.get("gateway", {}).get("name"), "version": st.get("gateway", {}).get("version"),
                            "health": health.get("status"), "uptime_s": health.get("uptime_s")},
                "radio": {k: radio.get(k) for k in ("connection", "armed", "tx_inhibit", "stale", "firmware",
                                                    "authorization_mode", "waiting_authorization")},
                "queue": st.get("queue")}

    def telegram(self) -> dict:
        tg = self._tg or {}
        stats = tg.get("stats") or {}
        return {"configured": bool(tg.get("enabled")), "state": "TELEGRAM_ERROR" if tg.get("problem") else (
                "TELEGRAM_READY" if tg.get("enabled") else "TELEGRAM_DISABLED"), "mode": tg.get("mode", "unknown"),
                "queue_depth": None, "last_error": redact.text(tg.get("problem", "")), "counters": stats,
                "recent_errors": [], "rate_limited": stats.get("rate_limited", 0), "last_ok": None}

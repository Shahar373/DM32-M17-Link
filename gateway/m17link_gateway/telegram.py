# SPDX-License-Identifier: MIT
"""Telegram channel (docs/phase10/TELEGRAM.md).

Two transports behind one service:
* MockTelegramApi: fully offline. Tests and the demo play users with `user_says()`; what the bot sends is kept in
  `sent`. It never opens a socket.
* BotApi: the real Bot API (long polling over HTTPS, urllib). Built only when [telegram] enabled = true and
  mode = "bot"; the token comes from a 0600 file and is never logged, stored in the database or shown by the API.

Access: numeric Telegram user ids only (usernames can change hands). admins > operators (allowed_users) > readonly.
Anyone else gets one short refusal per hour and is audited. Each user has a rate limit; repeated update_ids are
ignored (Telegram redelivers after a timeout, and the mock can replay one on purpose).

Commands: /start /help /status /radio /devices /contacts /lastheard /inbox /outbox /queue /history /link /health
/cancel <id>, plus /send <CALLSIGN> <text> and a reply to a relayed radio message (it goes back to that station).
Admins also have /approve <id>: the gateway authorization of a transmission. The radio's operator must still
confirm Host TX on the radio itself; nothing here can arm the radio.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque

from . import db as D
from .config import TelegramCfg, read_secret_file
from .core import FINAL, GatewayCore, GatewayError

MAX_TG_TEXT = 4000


class TelegramNetworkError(OSError):
    """A Bot API call that did not return a result. ``maybe_sent`` (IR-1, Phase 16): the request may have reached
    Telegram before the connection failed (a timeout or a dropped connection after sending), so a sendMessage may
    have been accepted. False when Telegram answered with an error or the connection was never made."""

    def __init__(self, *args, maybe_sent: bool = False):
        super().__init__(*args)
        self.maybe_sent = maybe_sent


# ---- transports -------------------------------------------------------------------------------------------------
class MockTelegramApi:
    """OFFLINE stand-in for the Bot API. Nothing leaves the process."""

    simulated = True

    def __init__(self):
        self._updates: deque = deque()
        self._next_update = 1000
        self._next_msg = 1
        self.sent: list[dict] = []
        self.outage = False            # simulate an Internet outage: sends and polls fail
        self.lose_replies = 0          # IR-1 tests: accept the next N sends, then lose the reply (maybe_sent)
        self.lock = threading.Lock()

    def user_says(self, user_id: int, text: str, username: str = "", first_name: str = "", reply_to: int | None = None,
                  chat_id: int | None = None) -> dict:
        with self.lock:
            self._next_update += 1
            msg = {"message_id": 10_000 + self._next_update, "date": int(time.time()), "text": text,
                   "from": {"id": user_id, "is_bot": False, "username": username, "first_name": first_name or username},
                   "chat": {"id": chat_id or user_id, "type": "private"}}
            if reply_to is not None:
                msg["reply_to_message"] = {"message_id": reply_to}
            upd = {"update_id": self._next_update, "message": msg}
            self._updates.append(upd)
            return upd

    def replay(self, upd: dict) -> None:
        """Telegram delivering the same update again."""
        with self.lock:
            self._updates.append(json.loads(json.dumps(upd)))

    def get_updates(self, offset: int, timeout: int = 0) -> list[dict]:
        with self.lock:
            if self.outage:
                raise TelegramNetworkError("simulated Internet outage")
            out = list(self._updates)
            self._updates.clear()
            return out

    def send_message(self, chat_id: int, text: str, reply_to: int | None = None) -> dict:
        with self.lock:
            if self.outage:
                raise TelegramNetworkError("simulated Internet outage")
            self._next_msg += 1
            m = {"message_id": self._next_msg, "chat_id": chat_id, "text": text, "reply_to": reply_to,
                 "at": time.time()}
            self.sent.append(m)
            if self.lose_replies > 0:
                self.lose_replies -= 1
                raise TelegramNetworkError("simulated: the connection dropped after Telegram accepted the message",
                                           maybe_sent=True)
            return {"message_id": m["message_id"]}

    def to(self, chat_id: int) -> list[str]:
        with self.lock:
            return [m["text"] for m in self.sent if m["chat_id"] == chat_id]

    def close(self) -> None:
        pass


class BotApi:  # pragma: no cover - needs a real token and the network; never used by the tests
    """The Telegram Bot API over HTTPS. The token stays in this object; errors never include it."""

    simulated = False

    def __init__(self, token: str, poll_timeout: int = 25):
        self._base = f"https://api.telegram.org/bot{token}/"
        self.poll_timeout = poll_timeout
        self._opener = urllib.request.build_opener()

    def _call(self, method: str, params: dict, timeout: float) -> dict:
        data = urllib.parse.urlencode(params).encode()
        try:
            with self._opener.open(self._base + method, data=data, timeout=timeout) as r:
                body = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise TelegramNetworkError(f"Telegram {method}: HTTP {e.code}") from None
        except urllib.error.URLError as e:
            # the connection was never made (DNS, refused): nothing reached Telegram, unless it timed out on the way
            sent = isinstance(e.reason, (TimeoutError, ConnectionResetError))
            raise TelegramNetworkError(f"Telegram {method}: {type(e.reason).__name__}", maybe_sent=sent) from None
        except (OSError, ValueError) as e:
            # a timeout, a reset or an unreadable answer after the request went out: it may have been accepted
            raise TelegramNetworkError(f"Telegram {method}: {type(e).__name__}", maybe_sent=True) from None
        if not body.get("ok"):
            raise TelegramNetworkError(f"Telegram {method}: {body.get('description', 'error')}")
        return body["result"]

    def get_updates(self, offset: int, timeout: int = 25) -> list[dict]:
        return self._call("getUpdates", {"offset": offset, "timeout": timeout,
                                         "allowed_updates": json.dumps(["message"])}, timeout + 10)

    def send_message(self, chat_id: int, text: str, reply_to: int | None = None) -> dict:
        p = {"chat_id": chat_id, "text": text[:MAX_TG_TEXT], "disable_web_page_preview": "true"}
        if reply_to:
            p["reply_to_message_id"] = reply_to
        return self._call("sendMessage", p, 20)

    def close(self) -> None:
        pass


# ---- the service ------------------------------------------------------------------------------------------------
class RateLimiter:
    def __init__(self, per_min: int):
        self.per_min = per_min
        self.hits: dict[int, deque] = {}

    def allow(self, key: int, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        q = self.hits.setdefault(key, deque())
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= self.per_min:
            return False
        q.append(now)
        return True


HELP = {
    "en": ("M17Link Gateway commands:\n"
           "/status – gateway and radio\n/radio – radio details\n/devices – stations heard\n/contacts – contacts\n"
           "/lastheard – recently heard\n/inbox – messages received\n/outbox – your messages\n/queue – waiting\n"
           "/history <CALLSIGN> – conversation\n/link <CALLSIGN> – link quality\n/health – gateway health\n"
           "/send <CALLSIGN> <text> – a message to a station\n/cancel <id> – cancel your message\n"
           "Reply to a relayed radio message to answer that station."),
    "he": ("פקודות שער M17Link:\n"
           "/status – מצב השער והמכשיר\n/radio – פרטי המכשיר\n/devices – תחנות שנשמעו\n/contacts – אנשי קשר\n"
           "/lastheard – נשמעו לאחרונה\n/inbox – הודעות שהתקבלו\n/outbox – ההודעות שלך\n/queue – ממתינות\n"
           "/history <אות קריאה> – שיחה\n/link <אות קריאה> – איכות קישור\n/health – תקינות השער\n"
           "/send <אות קריאה> <טקסט> – הודעה לתחנה\n/cancel <מזהה> – ביטול הודעה שלך\n"
           "השב להודעת רדיו שהועברה כדי לענות לאותה תחנה."),
}


def _he(s: str) -> bool:
    return any("֐" <= ch <= "׿" for ch in s)


class TelegramService:
    def __init__(self, core: GatewayCore, cfg: TelegramCfg, api=None):
        self.core, self.cfg = core, cfg
        if api is None:
            if cfg.mode == "bot":  # pragma: no cover - real network
                api = BotApi(read_secret_file(cfg.token_file), cfg.poll_timeout_s)
            else:
                api = MockTelegramApi()
        self.api = api
        self.simulated = getattr(api, "simulated", True)
        self.limiter = RateLimiter(cfg.rate_limit_per_min)
        self.offset = int(core.db.get_setting("telegram.offset", 0))
        self.seen: deque = deque(maxlen=2000)
        self._seen_set: set[int] = set()
        self._refused_at: dict[int, float] = {}
        self.stats = {"updates": 0, "duplicates": 0, "refused": 0, "rate_limited": 0, "sent": 0, "send_errors": 0,
                      "uncertain": 0, "commands": 0}
        self.last_error = ""
        self.outage_since: float | None = None
        self._next_poll = 0.0
        self._next_send = 0.0
        self._poller: threading.Thread | None = None
        self._inbox: deque = deque()
        self._stop = threading.Event()
        if not self.simulated:  # pragma: no cover
            self._poller = threading.Thread(target=self._poll_loop, name="telegram-poll", daemon=True)
            self._poller.start()

    # ---- roles ----------------------------------------------------------------------------------------------
    def role(self, uid: int) -> str | None:
        if uid in self.cfg.admins:
            return "admin"
        if uid in self.cfg.allowed_users:
            return "operator"
        if uid in self.cfg.readonly:
            return "viewer"
        return None

    def health(self) -> dict:
        problem = ""
        if self.outage_since is not None:
            problem = f"Telegram unreachable for {int(time.time() - self.outage_since)} s ({self.last_error})"
        return {"mode": "mock" if self.simulated else "bot", "enabled": True, "problem": problem,
                "stats": dict(self.stats), "offset": self.offset}

    # ---- pump -----------------------------------------------------------------------------------------------
    def process(self) -> None:
        now = time.monotonic()
        if self.simulated and now >= self._next_poll:
            self._next_poll = now + 0.05
            try:
                for u in self.api.get_updates(self.offset + 1, 0):
                    self._inbox.append(u)
                self._ok()
            except TelegramNetworkError as e:
                self._down(str(e))
        while self._inbox:
            self.handle_update(self._inbox.popleft())
        if now >= self._next_send:
            self._deliver_queued()

    def _poll_loop(self) -> None:  # pragma: no cover - real network
        backoff = 1.0
        while not self._stop.is_set():
            try:
                ups = self.api.get_updates(self.offset + 1, self.cfg.poll_timeout_s)
                self._inbox.extend(ups)
                self._ok()
                backoff = 1.0
            except TelegramNetworkError as e:
                self._down(str(e))
                self._stop.wait(backoff)
                backoff = min(60.0, backoff * 2)

    def _ok(self) -> None:
        if self.outage_since is not None:
            self.core.db.insert("connection_events", {"at": D.utcnow(), "channel": "telegram", "state": "up",
                                                      "detail": f"back after {int(time.time() - self.outage_since)} s"})
            self.outage_since = None

    def _down(self, why: str) -> None:
        self.last_error = why
        if self.outage_since is None:
            self.outage_since = time.time()
            self.core.db.insert("connection_events", {"at": D.utcnow(), "channel": "telegram", "state": "down",
                                                      "detail": why})

    def close(self) -> None:
        self._stop.set()
        self.api.close()

    # ---- incoming -------------------------------------------------------------------------------------------
    def handle_update(self, upd: dict) -> None:
        uid_ = int(upd.get("update_id", 0))
        if uid_ in self._seen_set or (uid_ and uid_ <= self.offset and self.offset):
            self.stats["duplicates"] += 1
            return
        self.seen.append(uid_)
        self._seen_set = set(self.seen)
        if uid_ > self.offset:
            self.offset = uid_
            self.core.db.set_setting("telegram.offset", uid_)
        self.stats["updates"] += 1
        msg = upd.get("message") or {}
        frm = msg.get("from") or {}
        uid = frm.get("id")
        chat = (msg.get("chat") or {}).get("id", uid)
        text = (msg.get("text") or "").strip()
        if not isinstance(uid, int) or not text:
            return
        role = self.role(uid)
        self._account(uid, frm, role, chat)
        if role is None:
            self.stats["refused"] += 1
            self.core.db.audit(f"telegram:{uid}", "telegram.refused", str(uid), {"text_len": len(text)})
            last = self._refused_at.get(uid, 0)
            if time.time() - last > 3600:
                self._refused_at[uid] = time.time()
                self._reply(chat, "This gateway is private. Your user id is not on its list.")
            return
        if not self.limiter.allow(uid):
            self.stats["rate_limited"] += 1
            self.core.db.audit(f"telegram:{uid}", "telegram.rate_limited", str(uid), {})
            return
        lang = "he" if _he(text) or frm.get("language_code") == "he" else "en"
        name = frm.get("username") or frm.get("first_name") or str(uid)
        try:
            reply_to = (msg.get("reply_to_message") or {}).get("message_id")
            if reply_to is not None and not text.startswith("/"):
                self._reply_to_radio(uid, name, role, chat, reply_to, text, upd)
            elif text.startswith("/"):
                self.stats["commands"] += 1
                self._command(uid, name, role, chat, text, lang, upd)
            else:
                self._reply(chat, "Use /send <CALLSIGN> <text>, or reply to a relayed radio message. /help lists "
                                  "the commands." if lang == "en" else
                            "השתמש ב-‎/send <אות קריאה> <טקסט>, או השב להודעת רדיו שהועברה. ‎/help מציג את הפקודות.")
        except GatewayError as e:
            self._reply(chat, f"Not accepted: {e}")

    def _account(self, uid: int, frm: dict, role: str | None, chat: int) -> None:
        now = D.utcnow()
        self.core.db.execute(
            "INSERT INTO telegram_accounts (user_id, username, display_name, role, first_seen, last_seen, chat_id) "
            "VALUES (?,?,?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET username = excluded.username, display_name = "
            "excluded.display_name, role = excluded.role, last_seen = excluded.last_seen, chat_id = excluded.chat_id",
            (uid, frm.get("username") or "", frm.get("first_name") or "", role or "none", now, now, chat))

    def _send_to_radio(self, uid: int, name: str, chat: int, call: str, text: str, upd: dict) -> None:
        msg, created = self.core.submit_message("telegram", name, "radio", call, text, actor=f"telegram:{uid}",
                                                idempotency_key=f"tg-update:{upd.get('update_id')}")
        self.core.db.execute("UPDATE messages SET payload_ref = ? WHERE id = ? AND payload_ref IS NULL",
                             (f"tg-origin:{chat}:{uid}", msg["id"]))
        if created:
            self._reply(chat, f"Queued for {msg['dst_ref']} (id {msg['id'][:8]}). It is sent after the gateway "
                              "operator authorizes it and the radio's operator confirms Host TX on the radio.")

    def _reply_to_radio(self, uid, name, role, chat, reply_to, text, upd) -> None:
        if role == "viewer":
            raise GatewayError("read-only users cannot send")
        ref = self.core.db.one("SELECT parent_id FROM messages WHERE dst_channel = 'telegram' AND payload_ref = ?",
                               (f"tg:{chat}:{reply_to}",))
        parent = self.core.get_message(ref["parent_id"]) if ref and ref["parent_id"] else None
        if parent is None or parent["src_channel"] != "radio":
            raise GatewayError("that message is not a relayed radio message: use /send <CALLSIGN> <text>")
        self._send_to_radio(uid, name, chat, parent["src_ref"], text, upd)

    def _command(self, uid, name, role, chat, text, lang, upd) -> None:
        parts = text.split(maxsplit=2)
        cmd = parts[0].split("@")[0].lower()
        arg = parts[1] if len(parts) > 1 else ""
        core = self.core
        sim = " [SIMULATION]" if core.simulated else ""
        if cmd in ("/start", "/help"):
            return self._reply(chat, HELP[lang] + sim)
        if cmd == "/status":
            r = core.radio.snapshot()
            q = core.queue_depth()
            return self._reply(chat, f"Gateway: {core.health()['status']}{sim}\nRadio: {r['connection']}, "
                                     f"armed: {'yes' if r['armed'] else 'no'}, TX inhibit: {_yn(r['tx_inhibit'])}\n"
                                     f"Queue: {q['total']} waiting")
        if cmd == "/radio":
            r = core.radio.snapshot()
            i = r["info"]
            return self._reply(chat, f"Radio {r['callsign']} ({r['transport']}){sim}\nState: {r['connection']}\n"
                                     f"Firmware: {i['firmware'] or '-'} / {i['profile'] or '-'}\n"
                                     f"Status extension: v{r['status_ext'] or 1}\nCAN: {_v(r['channel_can'])}\n"
                                     f"Armed: {'yes' if r['armed'] else 'no'}, TX inhibit: {_yn(r['tx_inhibit'])}\n"
                                     f"Last result: {r['last_result'] or '-'}")
        if cmd in ("/devices", "/contacts", "/lastheard"):
            rows = core.contacts()[:15]
            if not rows:
                return self._reply(chat, "No station heard yet.")
            lines = [f"{c['callsign']}: heard {c['last_heard'] or 'never'}, rx {c['rx_messages']}"
                     + (f", {c['name']}" if c["name"] else "") for c in rows]
            return self._reply(chat, "\n".join(lines) + sim)
        if cmd == "/inbox":
            rows = core.list_messages(direction="in", limit=10)
            return self._reply(chat, "\n".join(f"{m['created_at'][11:19]} {m['src_ref']}: {m['text']}" for m in rows)
                               or "No messages.")
        if cmd == "/outbox":
            rows = [m for m in core.list_messages(channel="telegram", limit=50) if m["src_channel"] == "telegram"
                    and m["src_ref"] == name][:10]
            return self._reply(chat, "\n".join(f"{m['id'][:8]} → {m['dst_ref']}: {m['state']}" for m in rows)
                               or "You have no messages.")
        if cmd == "/queue":
            rows = core.queue()[:15]
            return self._reply(chat, "\n".join(f"{m['id'][:8]} → {m['dst_channel']}:{m['dst_ref']} {m['state']}"
                                               for m in rows) or "The queue is empty.")
        if cmd == "/history":
            if not arg:
                return self._reply(chat, "/history <CALLSIGN>")
            rows = core.list_messages(peer=arg, limit=10)
            return self._reply(chat, "\n".join(f"{m['created_at'][11:19]} {'←' if m['direction'] == 'in' else '→'} "
                                               f"{m['text']} [{m['state']}]" for m in reversed(rows)) or "Nothing.")
        if cmd == "/link":
            if not arg:
                return self._reply(chat, "/link <CALLSIGN>")
            from .linkq import station_quality
            q = station_quality(core, arg.upper())
            return self._reply(chat, q["summary"])
        if cmd == "/health":
            h = core.health()
            return self._reply(chat, f"{h['status']}{sim}; uptime {int(h['uptime_s'])} s"
                               + ("".join(f"\n- {p}" for p in h["problems"])))
        if cmd == "/send":
            if role == "viewer":
                raise GatewayError("read-only users cannot send")
            if len(parts) < 3:
                return self._reply(chat, "/send <CALLSIGN> <text>")
            return self._send_to_radio(uid, name, chat, parts[1], parts[2], upd)
        if cmd == "/cancel":
            mid = self._resolve(arg)
            m = core.get_message(mid) if mid else None
            if m is None:
                return self._reply(chat, "No such message.")
            if role != "admin" and not (m["src_channel"] == "telegram" and m["src_ref"] == name):
                raise GatewayError("you can cancel only your own messages")
            core.cancel(mid, f"telegram:{uid}")
            return self._reply(chat, f"Cancelled {mid[:8]}.")
        if cmd == "/approve":
            if role != "admin":
                raise GatewayError("only admins authorize transmissions")
            if arg.strip().lower() == "all":
                # Phase 11 gateway decision 1 (docs/phase11/GATEWAY_DECISIONS.md): each transmission is authorized on
                # its own, never in bulk
                return self._reply(chat, "/approve takes one message id: each transmission is authorized on its own.")
            mid = self._resolve(arg)
            if not mid:
                return self._reply(chat, "No such message.")
            core.authorize(mid, f"telegram:{uid}")
            return self._reply(chat, f"Authorized {mid[:8]}. The radio's operator must still confirm Host TX on the "
                                     "radio.")
        self._reply(chat, "Unknown command. /help lists the commands.")

    def _resolve(self, prefix: str) -> str | None:
        if len(prefix) < 6:
            return None
        rows = self.core.db.query("SELECT id FROM messages WHERE id LIKE ? LIMIT 2", (prefix.lower() + "%",))
        return rows[0]["id"] if len(rows) == 1 else None

    def _reply(self, chat: int, text: str) -> None:
        """Command answers go out directly (not queued: they are not worth keeping through an outage)."""
        try:
            self.api.send_message(chat, text[:MAX_TG_TEXT])
            self.stats["sent"] += 1
            self._ok()
        except TelegramNetworkError as e:
            self.stats["send_errors"] += 1
            self._down(str(e))

    # ---- outgoing (store and forward) -----------------------------------------------------------------------
    def route_from_radio(self, msg: dict) -> list[int]:
        users = list(dict.fromkeys(self.cfg.notify_users or self.cfg.admins))
        for r in self.core.db.query("SELECT ref FROM callsign_mappings WHERE callsign = ? AND channel = 'telegram'",
                                    (msg["src_ref"],)):
            try:
                u = int(r["ref"])
            except ValueError:
                continue
            if self.role(u) is not None and u not in users:
                users.append(u)
        return [u for u in users if self.role(u) is not None]

    def _deliver_queued(self) -> None:
        core = self.core
        rows = core.db.query("SELECT m.* FROM message_queue q JOIN messages m ON m.id = q.message_id WHERE "
                             "q.channel = 'telegram' AND m.state = 'QUEUED' AND (q.not_before IS NULL OR q.not_before "
                             "<= ?) ORDER BY q.priority DESC, q.enqueued_at LIMIT 10", (D.utcnow(),))
        for m in rows:
            try:
                chat = int(m["dst_ref"])
            except ValueError:
                core._set_state(m["id"], "FAILED", "not a Telegram user id")
                continue
            if self.role(chat) is None:
                core._set_state(m["id"], "FAILED", "the user is no longer allowed")
                continue
            core._set_state(m["id"], "SUBMITTED", "sending to Telegram", stamp="submitted_at")
            tag = "[SIMULATION] " if m["simulated"] else ""
            if m["src_channel"] == "radio":
                body = f"{tag}📻 {m['src_ref']}: {m['text']}\n(reply to this message to answer {m['src_ref']})"
            else:
                body = f"{tag}{m['text']}"
            try:
                res = self.api.send_message(chat, body[:MAX_TG_TEXT])
            except TelegramNetworkError as e:
                self.stats["send_errors"] += 1
                self._down(str(e))
                if e.maybe_sent:
                    # IR-1: it may have arrived. Never re-sent automatically: an operator decides
                    self.stats["uncertain"] = self.stats.get("uncertain", 0) + 1
                    core._set_state(m["id"], "UNCERTAIN", f"the connection failed after the request was sent ({e}): "
                                    "it may or may not have reached Telegram. Not sent again automatically",
                                    event="message.uncertain")
                    self._next_send = time.monotonic() + 1.0
                    return
                n = (m["attempts"] or 0) + 1
                wait = min(300, 2 ** min(n, 8))
                core._set_state(m["id"], "QUEUED", f"Telegram unreachable ({e}); next try in {wait} s")
                with core.db.tx() as c:
                    c.execute("UPDATE messages SET attempts = ? WHERE id = ?", (n, m["id"]))
                    c.execute("UPDATE message_queue SET not_before = ? WHERE message_id = ?",
                              (D.utc_after(wait), m["id"]))
                self._next_send = time.monotonic() + 1.0
                return
            self.stats["sent"] += 1
            self._ok()
            core.db.execute("UPDATE messages SET payload_ref = ?, attempts = attempts + 1 WHERE id = ?",
                            (f"tg:{chat}:{res['message_id']}", m["id"]))
            core._set_state(m["id"], "SENT", f"accepted by Telegram (message {res['message_id']}); Telegram gives no "
                            "delivery receipt", stamp="sent_at")

    def on_outcome(self, msg: dict) -> None:
        """Tell the Telegram user who wrote a radio message what became of it."""
        if msg["src_channel"] != "telegram" or msg["dst_channel"] != "radio":
            return
        ref = msg.get("payload_ref") or ""
        if not ref.startswith("tg-origin:"):
            return
        _, chat, uid = ref.split(":")
        if msg["state"] not in FINAL:
            return
        words = {"DELIVERED": "delivered (the station's radio sent a receipt)",
                 "SENT": "sent by the radio" + ("; no receipt yet" if msg["receipt"] else ""),
                 "FAILED": f"not sent: {msg['detail']}", "EXPIRED": "expired before it could be sent",
                 "CANCELLED": "cancelled"}
        self.core.submit_message("system", "gateway", "telegram", chat,
                                 f"Your message {msg['id'][:8]} to {msg['dst_ref']}: {words.get(msg['state'], msg['state'])}",
                                 actor="gateway", parent_id=msg["id"], correlation_id=msg["correlation_id"], hops=1,
                                 receipt=False, idempotency_key=f"outcome:{msg['id']}:{msg['state']}")


def _yn(v) -> str:
    return "unknown" if v is None else "yes" if v else "no"


def _v(v) -> str:
    return "not reported" if v is None else str(v)

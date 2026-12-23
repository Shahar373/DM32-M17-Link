# SPDX-License-Identifier: MIT
"""Telegram service: long polling, authorization, routing, commands and a persistent outbox.

Inbound (Telegram -> radio)
* Only users in ``telegram.allowed_users`` (or ``admin_users``) reach the radio; anyone else gets one refusal and is
  counted. Each user is rate limited (``rate_limit_per_min``).
* Text goes to the station named by the chat's route, by ``/send CALL text``, or by replying to a forwarded radio
  message. Voice notes are downloaded and converted (the voice service). The update id is the idempotency key, so a
  replayed update (after a restart before the offset was saved) is not queued twice.

Outbound (radio -> Telegram)
* Messages and voice received on the radio, for stations allowed to Telegram, go to every route chat that accepts
  that station. Only radio-origin traffic is forwarded: what came from Telegram is never sent back to Telegram (no
  loops).
* The outbox is persistent (``tg_outbox``): QUEUED -> SENDING -> SENT; network errors retry with back-off up to
  ``send_attempts``; an error after which Telegram may have received the request (``maybe_sent``) makes the entry
  UNCERTAIN, and it is never re-sent automatically (an operator can). Telegram gives no delivery receipt, so SENT is
  the last state.
* Entries left SENDING by a crash become UNCERTAIN at start.

Commands: /status /stations /location [CALL] /map /battery /help /send CALL text, and for admins /arm /disarm.
"""
from __future__ import annotations

import asyncio
import collections
import json
import time

from ..aio import stop_task, wait_event
from ..config import Config, TelegramRoute
from ..core.stopwords import stop_words
from ..events import EventBus
from ..storage import Database, new_id
from .transport import TelegramError, Transport

QUEUED, SENDING, SENT, FAILED, UNCERTAIN, EXPIRED = "QUEUED", "SENDING", "SENT", "FAILED", "UNCERTAIN", "EXPIRED"
OUTBOX_TTL_S = 6 * 3600


def _he(s: str) -> bool:
    return any("\u0590" <= c <= "\u05ff" for c in s)


class RateLimiter:
    def __init__(self, per_min: int):
        self.per_min = per_min
        self.hits: dict[int, collections.deque] = {}

    def allow(self, key: int, now: float | None = None) -> bool:
        now = now or time.monotonic()
        q = self.hits.setdefault(key, collections.deque())
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= self.per_min:
            return False
        q.append(now)
        return True


class TelegramService:
    def __init__(self, cfg: Config, db: Database, bus: EventBus, transport: Transport, *, gateway):
        self.cfg, self.tcfg, self.db, self.bus, self.api = cfg, cfg.telegram, db, bus, transport
        self.gw = gateway                               # the Gateway container (messages, voice, stations, ...)
        self.state = "stopped"                          # stopped | connecting | online | degraded | offline
        self.state_since = time.time()
        self.last_error = ""
        self.last_ok = 0.0
        self.offset = int(db.kv_get("telegram.offset", 0) or 0)
        self.rate = RateLimiter(self.tcfg.rate_limit_per_min)
        self.counters = collections.Counter()
        self._summaries: dict[tuple[int, str], float] = {}
        self._autonomy_pending: dict[int, tuple[float, str, float]] = {}   # chat -> (hours, code, asked at)
        self._tasks: list[asyncio.Task] = []
        self._wake = asyncio.Event()
        self._refused_once: set[int] = set()
        self.bot = None

    # ---- life cycle -------------------------------------------------------------------------------------------
    def recover(self) -> int:
        return self.db.execute("UPDATE tg_outbox SET state=?, error='the gateway stopped during the send' "
                               "WHERE state=?", (UNCERTAIN, SENDING)).rowcount

    def start(self) -> None:
        self._set("connecting")
        self._tasks = [asyncio.create_task(self._poll(), name="tg-poll"),
                       asyncio.create_task(self._outbox(), name="tg-outbox")]

    async def stop(self) -> None:
        for t in self._tasks:
            await stop_task(t)
        self._tasks = []
        await self.api.close()
        self._set("stopped")

    def _set(self, state: str, err: str = "") -> None:
        if state != self.state:
            self.state, self.state_since = state, time.time()
            self.bus.publish("telegram.state", self.health())
        if err:
            self.last_error = err[:200]

    def health(self) -> dict:
        return {"state": self.state, "since": self.state_since, "mode": self.tcfg.mode, "enabled": self.tcfg.enabled,
                "simulated": bool(getattr(self.api, "simulated", True)), "last_ok": self.last_ok,
                "last_error": self.last_error, "bot": self.bot, "offset": self.offset,
                "outbox": self.outbox_counts(), "counters": dict(self.counters)}

    # ---- polling ----------------------------------------------------------------------------------------------
    def _internet_up(self) -> bool:
        net = getattr(self.gw, "network", None)
        return True if net is None else net.internet_ok is not False

    async def _poll(self) -> None:
        backoff = 1.0
        while True:
            try:
                if not self._internet_up():
                    self._set("offline", "no Internet")
                    await asyncio.sleep(2.0)
                    continue
                if self.bot is None:
                    self.bot = (await self.api.get_me()).get("username")
                ups = await self.api.get_updates(self.offset, self.tcfg.poll_timeout_s if not self.api.simulated
                                                 else 0)
                self.last_ok = time.time()
                self._set("online")
                backoff = 1.0
                for u in ups:
                    await self.handle_update(u)
                    self.offset = max(self.offset, int(u["update_id"]) + 1)
                    self.db.kv_set("telegram.offset", self.offset)
                if self.api.simulated:
                    await asyncio.sleep(0.25)
            except asyncio.CancelledError:
                raise
            except TelegramError as e:
                self.counters["poll_errors"] += 1
                self._set("degraded" if not e.network else "offline", e.description)
                await asyncio.sleep(e.retry_after or backoff)
                backoff = min(60.0, backoff * 2)
            except Exception as e:  # noqa: BLE001
                self.counters["poll_errors"] += 1
                self._set("degraded", repr(e))
                await asyncio.sleep(backoff)
                backoff = min(60.0, backoff * 2)

    # ---- authorization and routing ------------------------------------------------------------------------------
    def role(self, uid: int) -> str | None:
        if uid in self.tcfg.admin_users:
            return "admin"
        if uid in self.tcfg.allowed_users:
            return "user"
        return None

    def route_for(self, chat_id: int) -> TelegramRoute | None:
        for r in self.tcfg.routes:
            if r.chat_id == chat_id:
                return r
        return None

    def default_station(self, chat_id: int) -> str | None:
        """Destination without choosing one: the chat's own route station, else the configured single field handheld."""
        r = self.route_for(chat_id)
        return (r.station if r and r.station else None) or self.cfg.field.station or None

    def _other_station(self, station: str) -> bool:
        """With a field handheld configured, any other callsign is "another station": never treated as the handheld."""
        f = self.cfg.field
        return bool(f.station) and station.upper() != f.station and not f.forward_others

    def _rx_blocked(self, row: dict) -> str:
        """RSP1B: the standalone receiver's forwarding rules (m17link_sdr bridge), "" = may be forwarded."""
        ev = row.get("evidence") or {}
        if isinstance(ev, str):
            ev = json.loads(ev or "{}")
        # the RSP1B hears every station on the channel, so its own rules hold for what only it heard beside a DM32, too
        if not self.cfg.rx_only and ev.get("path") != "rsp1b":
            return ""
        s = self.cfg.radio.rsp1b
        if row.get("simulated") and not self.api.simulated:
            return "not_from_the_air"
        if row["station_id"].upper() not in s.allowed_sources:
            return "source_not_allowed"
        if s.allowed_destinations and str(ev.get("dst") or "").upper() not in s.allowed_destinations:
            return "destination_not_allowed"
        if s.allowed_can and ev.get("can") not in s.allowed_can:
            return "can_not_allowed"
        return ""

    def _filtered(self, row: dict) -> bool:
        why = self._rx_blocked(row)
        if why:
            self.counters[f"filtered_{why}"] = self.counters.get(f"filtered_{why}", 0) + 1
        return bool(why)

    def location_allowed(self, station: str) -> bool:
        """A list restricts every backend. An empty one allows nobody on rsp1b; elsewhere [field] and the routes decide."""
        allowed = [s.strip().upper() for s in self.cfg.location.telegram_sources]
        return station.upper() in allowed if allowed or self.cfg.rx_only else True

    def _may_write(self, chat: int, station: str) -> bool:
        """[[telegram.routes]] send_stations: which stations a chat may write to. An unlisted @ALL is refused as well."""
        r = self.route_for(chat)
        ok = r is None or not r.send_stations or station.strip().upper() in [s.strip().upper() for s in r.send_stations]
        if not ok:
            self.counters["send_not_permitted"] += 1
            self.enqueue(chat, "text", f"This chat may not write to {station[:12]}. / אין לצ'אט הזה הרשאה לכתוב לתחנה הזו.")
        return ok

    def chats_for_station(self, station: str, what: str) -> list[int]:
        if what == "location" and not self.location_allowed(station):
            return []
        if self._other_station(station):
            self.counters["other_station_not_forwarded"] += 1
            return []
        out = []
        for r in self.tcfg.routes:
            if what == "file" and not r.forward_files or what == "telemetry" and not r.forward_telemetry:
                continue
            if what == "text" and not r.forward_text or what == "voice" and not r.forward_voice \
                    or what == "location" and not r.forward_location:
                continue
            if r.stations and station.upper() not in [s.upper() for s in r.stations]:
                continue
            if what == "location" and self.cfg.rx_only and r.chat_id <= 0:
                continue                      # rsp1b: positions go to private chats only (a group id is negative)
            out.append(r.chat_id)
        return out

    # ---- inbound ----------------------------------------------------------------------------------------------
    COMMAND_S, CONTENT_S = 60.0, 300.0

    @staticmethod
    def _age(msg: dict) -> float:
        """Seconds since the user sent it. Telegram keeps updates for a day, so after an outage old ones arrive as if new. A date in the future
        means that this computer's clock is not set yet: then the age is unknown, and unknown counts as old."""
        try:
            age = time.time() - float(msg["date"])
        except (KeyError, TypeError, ValueError):
            return float("inf")
        return float("inf") if age < -60 else max(0.0, age)

    def _too_old(self, msg: dict, chat: int, limit: float) -> bool:
        if self._age(msg) <= limit:
            return False
        self.counters["too_old"] += 1
        self.enqueue(chat, "text", "Not done: this waited while the gateway was away. Send it again if it still holds. / "
                                   "לא בוצע: ההודעה חיכתה בזמן שהשער לא היה זמין. אם היא עדיין רלוונטית, שלחו שוב.", reply_to=msg.get("message_id"))
        return True

    async def handle_update(self, u: dict) -> None:
        self.counters["updates"] += 1
        msg = u.get("message") or {}
        frm = msg.get("from") or {}
        uid, chat = int(frm.get("id", 0)), int((msg.get("chat") or {}).get("id", 0))
        name = (frm.get("username") or frm.get("first_name") or str(uid))[:40]
        role = self.role(uid)
        if role is None:
            self.counters["unauthorized"] += 1
            self.bus.publish("log", {"level": "warning", "kind": "telegram",
                                     "message": f"update from an unauthorized Telegram user ({uid})"})
            if uid not in self._refused_once and chat:
                self._refused_once.add(uid)
                self.enqueue(chat, "text", "Not authorized. / אין הרשאה.")
            return
        if not self.rate.allow(uid):
            self.counters["rate_limited"] += 1
            self.enqueue(chat, "text", "Too many messages, wait a minute. / יותר מדי הודעות, המתינו דקה.")
            return
        text = (msg.get("text") or "").strip()
        key = f"tg:{u['update_id']}"
        if "voice" in msg or "audio" in msg:
            await self._voice(msg, uid, name, chat, key)
            return
        if "document" in msg or "photo" in msg or "video" in msg:
            await self._file(msg, name, chat, key)
            return
        if text.startswith("/"):
            await self._command(text, uid, name, role, chat, msg, key)
            return
        if not text:
            return
        station = None
        rt = (msg.get("reply_to_message") or {}).get("message_id")
        if rt:
            station = self._station_for_reply(chat, rt)
        if station is None:
            station = self.default_station(chat)
        if not station:
            self.enqueue(chat, "text", "No default station for this chat. Use /send CALL text.\n"
                                       "אין תחנת ברירת מחדל לצ'אט הזה. השתמשו ב-/send CALL טקסט.")
            return
        self._to_radio(station, text, name, chat, msg, key)

    def _to_radio(self, station: str, text: str, name: str, chat: int, msg: dict, key: str) -> None:
        from ..core.messages import MessageError
        if not self._may_write(chat, station) or self._too_old(msg, chat, self.CONTENT_S):
            return
        try:
            m = self.gw.messages.create(station, text, origin="telegram", author=f"tg:{name}", idempotency_key=key, asked_at=msg.get("date"),
                                        tg_chat_id=chat, tg_message_id=msg.get("message_id"))
        except MessageError as e:
            self.enqueue(chat, "text", f"Not queued: {e.detail}")
            return
        self.counters["to_radio"] += 1
        self.enqueue(chat, "text", f"Queued for {m['station_id']} ({m['state']}). / בתור ל-{m['station_id']}.",
                     reply_to=msg.get("message_id"))

    async def _voice(self, msg, uid, name, chat, key) -> None:
        from ..core.messages import MessageError
        v = msg.get("voice") or msg.get("audio")
        r = self.route_for(chat)
        station = self.default_station(chat)
        if not station:
            self.enqueue(chat, "text", "No default station for voice in this chat.")
            return
        if r and not r.forward_voice:
            self.enqueue(chat, "text", "Voice is disabled for this chat.")
            return
        if not self._may_write(chat, station):
            return
        if (v.get("duration") or 0) > self.cfg.voice.max_seconds:
            self.enqueue(chat, "text", f"Voice longer than {self.cfg.voice.max_seconds:g} s is not sent. / "
                                       f"הקלטה ארוכה מ-{self.cfg.voice.max_seconds:g} שניות לא נשלחת.")
            return
        if self.db.kv_get(f"tgvoice:{key}") or self._too_old(msg, chat, self.CONTENT_S):
            return
        try:
            data = await self.api.download_file(v["file_id"], self.cfg.voice.max_upload_bytes)
            vm = self.gw.voice.create(station, data, origin="telegram", author=f"tg:{name}", tg_chat_id=chat,
                                      tg_message_id=msg.get("message_id"))
        except (TelegramError, MessageError) as e:
            self.enqueue(chat, "text", f"Voice not queued: {getattr(e, 'detail', None) or e}")
            return
        self.db.kv_set(f"tgvoice:{key}", vm["id"])
        self.counters["voice_to_radio"] += 1
        self.enqueue(chat, "text", f"Voice queued for {station} ({vm['duration_s']} s).", reply_to=msg.get("message_id"))

    async def _file(self, msg, name, chat, key) -> None:
        """A file from Telegram goes out as one HD DATA object, when the route and the radio allow it. Otherwise the sender is told why."""
        from ..core.messages import MessageError
        hd, r, d = self.gw.hddata, self.route_for(chat), msg.get("document")
        say = lambda t: self.enqueue(chat, "text", t, reply_to=msg.get("message_id"))  # noqa: E731
        if not (self.cfg.hddata.enabled and self.cfg.hddata.telegram and r and r.forward_files):
            say("Files are not sent to the radio from this chat. / קבצים אינם נשלחים לרדיו מהצ'אט הזה.")
            return
        if d is None:
            say("Send it as a file (document). / שלחו כקובץ (מסמך).")
            return
        station = self.default_station(chat)
        if not station:
            say("No default station for this chat. / אין תחנת ברירת מחדל לצ'אט הזה.")
            return
        if not self._may_write(chat, station) or self.db.kv_get(f"tgfile:{key}") or self._too_old(msg, chat, self.CONTENT_S):
            return
        limit = self.cfg.hddata.max_file_bytes
        if int(d.get("file_size") or 0) > limit:
            say(f"The file is larger than {limit} bytes. / הקובץ גדול מ-{limit} בתים.")
            return
        try:
            data = await self.api.download_file(d["file_id"], limit)
            t = await asyncio.to_thread(hd.send, "file", None, station, name=str(d.get("file_name") or "file")[:100], content=data)
        except (TelegramError, MessageError) as e:
            say(f"File not queued: {getattr(e, 'detail', None) or e}")
            return
        self.db.kv_set(f"tgfile:{key}", t["id"])
        self.db.kv_set(f"hdtg:{t['id']}", [chat, msg.get("message_id"), station])
        self.counters["file_to_radio"] += 1
        say(f"File queued for {station} ({t['bytes']} bytes, HD DATA). / הקובץ בתור ל-{station}.")

    def _station_for_reply(self, chat: int, tg_mid: int) -> str | None:
        r = self.db.one("SELECT ref FROM tg_outbox WHERE chat_id=? AND tg_message_id=?", (chat, tg_mid))
        if not r or not r["ref"]:
            return None
        m = self.gw.messages.get(r["ref"]) or self.gw.voice.get(r["ref"])
        return m["station_id"] if m else None

    async def _command(self, text, uid, name, role, chat, msg, key) -> None:
        cmd, _, arg = text.partition(" ")
        cmd = cmd.split("@")[0].lower()
        arg = arg.strip()
        he = _he(arg) or (msg.get("from") or {}).get("language_code") == "he"
        self.counters[f"cmd{cmd}"] += 1
        g = self.gw
        if cmd in ("/start", "/help"):
            self.enqueue(chat, "text", HELP_HE if he else HELP_EN)
        elif cmd == "/status":
            s = g.status()
            lines = [f"{self.cfg.gateway.name} ({self.cfg.gateway.callsign})",
                     f"Radio: {s['radio']['backend']} {s['radio']['state']}"
                     + (" [SIMULATED]" if s["radio"]["simulated"] else ""),
                     f"TX: {'armed' if s['radio']['tx']['armed'] else 'not armed'}"
                     + (" INHIBITED" if s['radio']['tx']['inhibited'] else ""),
                     f"Internet: {s['internet']}", f"Queue: {s['queue']['messages']} text, {s['queue']['voice']} voice",
                     f"Stations active: {s['stations_active']}"]
            if s["alerts"]:
                lines.append("Alerts: " + "; ".join(a["text"] for a in s["alerts"][:5]))
            self.enqueue(chat, "text", "\n".join(lines))
        elif cmd == "/stations":
            rows = g.location.all_current(hd=False)
            if not rows:
                self.enqueue(chat, "text", "No stations heard yet.")
                return
            out = []
            for r in rows[:20]:
                p = r["position"]
                age = f"{int(time.time() - r['last_seen'])} s ago" if r["last_seen"] else "never"
                shared = self._shares_location(r["station_id"], chat)
                pos = "not shared" if not shared else f"{r['status']}" + (f", {p['distance_m'] / 1000:.1f} km" if p and p.get("distance_m") else "")
                out.append(f"{r['callsign']}: heard {age}; position {pos}")
            self.enqueue(chat, "text", "\n".join(out))
        elif cmd == "/location":
            await self._cmd_location(chat, arg)
        elif cmd == "/map":
            url = self.cfg.server.host
            self.enqueue(chat, "text", f"Map: open the gateway web application (http://{url}:{self.cfg.server.port}/map)"
                                       " over Tailscale.")
        elif cmd == "/battery":
            rows = [s for s in g.stations.list() if s.get("battery_pct") is not None]
            self.enqueue(chat, "text", "\n".join(f"{s['callsign']}: {s['battery_pct']:.0f}%" for s in rows)
                         or "No battery reports.")
        elif cmd == "/send":
            call, _, body = arg.partition(" ")
            if not call or not body.strip():
                self.enqueue(chat, "text", "Usage: /send CALL text")
                return
            self._to_radio(call, body, name, chat, msg, key)
        elif cmd in ("/arm", "/disarm") and role == "admin":
            if cmd == "/arm" and self._too_old(msg, chat, self.COMMAND_S):
                return
            if cmd == "/arm":
                d = g.arm_tx(f"tg:{name}")
                self.enqueue(chat, "text", "TX armed." if d.allowed else f"Not armed: {d.detail}")
            else:
                g.disarm_tx(f"tg:{name}")
                self.enqueue(chat, "text", "\n".join(["TX disarmed.", *filter(None, stop_words(await g.stop_report()))]))
        elif cmd == "/inhibit":
            # stopping is always allowed to any allowed user (G16); clearing the inhibit is admin only
            g.autonomy.emergency_stop(f"tg:{name}", source="telegram")
            self.enqueue(chat, "text", "\n".join(["TX INHIBITED. The Gateway transmits nothing until an administrator clears it "
                                                  "(/uninhibit). / השידור נחסם.", *filter(None, stop_words(await g.stop_report()))]))
        elif cmd == "/uninhibit" and role == "admin":
            if self._too_old(msg, chat, self.COMMAND_S):
                return
            g.set_inhibit(False, f"tg:{name}")
            self.enqueue(chat, "text", "TX inhibit cleared. TX is still disarmed. / חסימת השידור הוסרה.")
        elif cmd == "/autonomy":
            if arg.split(" ")[0].lower() not in ("start", "confirm") or not self._too_old(msg, chat, self.COMMAND_S):
                self._cmd_autonomy(arg, name, role, chat)
                if arg.split(" ")[0].lower() == "stop" and any(w := stop_words(await g.stop_report())):
                    self.enqueue(chat, "text", "\n".join(w))
        else:
            self.enqueue(chat, "text", "Unknown command. /help")

    def _cmd_autonomy(self, arg: str, name: str, role: str, chat: int) -> None:
        """/autonomy status | stop (any allowed user) | start HOURS, then confirm CODE CALLSIGN (admins). Two steps:
        the terms are shown first and the session starts only with their code and the gateway's callsign typed."""
        from ..core.autonomy import AutonomyError
        am = self.gw.autonomy
        sub, _, rest = arg.partition(" ")
        sub = sub.lower() or "status"
        if sub == "status":
            st = am.status()
            if st["active"]:
                x = st["session"]
                txt = (f"Autonomous session ACTIVE{' [SIMULATION]' if st['simulated'] else ''}: "
                       f"{x['remaining_s'] / 3600:.1f} h left, {x['tx']} TX, {x['airtime_s']:.0f} s on air, by "
                       f"{x['by']}. Stop: /autonomy stop or /inhibit")
            else:
                txt = "No autonomous session. " + ("Available to administrators." if st["available"]
                                                   else f"Not available: {st['unavailable_detail']}")
            self.enqueue(chat, "text", txt)
        elif sub == "stop":
            r = am.stop("stopped", by=f"tg:{name}")
            self.enqueue(chat, "text", "Autonomous session stopped; TX disarmed." if r else
                         "No autonomous session was running. TX disarmed.")
        elif sub == "start" and role == "admin":
            try:
                hours = float(rest.strip())
            except ValueError:
                self.enqueue(chat, "text", "Usage: /autonomy start HOURS")
                return
            av = am.available()
            if not av.allowed:
                self.enqueue(chat, "text", f"Not available: {av.detail}")
                return
            t = am.terms()
            code = t["digest"][:6]
            self._autonomy_pending[chat] = (hours, code, time.monotonic())
            self.enqueue(chat, "text",
                         f"Autonomous session terms{' [SIMULATION]' if t['simulated'] else ''}:\n"
                         f"callsign {t['callsign']}, {t['frequency_hz'] / 1e6:.4f} MHz, backend {t['backend']}\n"
                         f"duration {hours:g} h (max {t['max_session_h']:g} h)\n"
                         f"budgets {t['max_tx_per_hour']} TX / {t['max_airtime_s_per_hour']:g} s per hour, "
                         f"{t['max_airtime_s_per_session']:g} s per session, voice {t['max_voice_per_hour']}/h "
                         f"{'(admins only)' if t['voice_admin_only'] else ''}\n"
                         f"ends on: radio down {t['radio_down_s']:g} s, {t['max_consecutive_tx_failures']} failures, "
                         f"stuck TX, inhibit, restart, {t['max_temp_c']:g} °C\n"
                         f"To start, within 2 minutes: /autonomy confirm {code} {t['callsign']}")
        elif sub == "confirm" and role == "admin":
            parts = rest.split()
            p = self._autonomy_pending.pop(chat, None)
            if not p or len(parts) != 2 or time.monotonic() - p[2] > 120 or parts[0] != p[1]:
                self.enqueue(chat, "text", "No matching request (or it is older than 2 minutes). /autonomy start HOURS")
                return
            t = am.terms()
            if not t["digest"].startswith(parts[0]):
                self.enqueue(chat, "text", "The terms changed since they were shown. /autonomy start HOURS")
                return
            try:
                st = am.start(hours=p[0], by=f"tg:{name}", terms_digest=t["digest"], confirm=parts[1],
                              source="telegram")
            except AutonomyError as e:
                self.enqueue(chat, "text", f"Not started: {e.message}")
                return
            self.enqueue(chat, "text", f"Autonomous session started for {st['session']['hours']:g} h. "
                                       "Stop: /autonomy stop or /inhibit")
        else:
            self.enqueue(chat, "text", "Usage: /autonomy status | stop" + (" | start HOURS" if role == "admin"
                                                                         else ""))

    def _shares_location(self, sid: str, chat: int) -> bool:
        """May this chat be told anything about where the station is? One answer for every command."""
        st = self.gw.stations.get(sid)
        return bool(self.cfg.location.sharing_enabled and not (st and not st["allow_location"]) and self.location_allowed(sid)
                    and not (self.cfg.rx_only and chat <= 0))

    async def _cmd_location(self, chat, arg) -> None:
        loc = self.gw.location
        rows = [r for r in loc.all_current(hd=False) if not arg or r["callsign"] == arg.upper()]
        if not rows:
            self.enqueue(chat, "text", "No such station.")
            return
        r = rows[0]
        if not self._shares_location(r["station_id"], chat):
            self.enqueue(chat, "text", "Location sharing is disabled. / שיתוף מיקום כבוי.")
            return
        p = r["position"]
        if not p:
            self.enqueue(chat, "text", f"{r['callsign']}: no position. / אין מיקום.")
            return
        # a position answer is only worth sending while it is still about now: it expires with the fix's freshness
        # window, and a newer answer for the same chat and station replaces one still waiting (Internet down)
        ttl = float(self.cfg.location.lost_after_s)
        self.db.execute("UPDATE tg_outbox SET state=?, updated_at=?, error='superseded by a newer position' "
                        "WHERE chat_id=? AND kind='location' AND ref=? AND state=?",
                        (EXPIRED, time.time(), chat, r["station_id"], QUEUED))
        self.enqueue(chat, "text", f"{r['callsign']}: {p['status'].upper()}, " + ("fix age unknown" if p["age_s"] is None else
                                                                                 f"fix {'at least ' if p['age_at_least'] else ''}{int(p['age_s'])} s old")
                                   + (" (fix time not sent by the radio; age from reception)" if not p["fix_known"]
                                      else ""), ttl_s=ttl)
        self.enqueue(chat, "location", json.dumps({"lat": p["lat"], "lon": p["lon"]}), ref=r["station_id"],
                     ttl_s=ttl)

    # ---- outbound (radio -> Telegram) ---------------------------------------------------------------------------
    def forward_message(self, m: dict) -> None:
        if m["origin"] != "radio":
            return                                     # loop prevention
        if self._filtered(m):
            return
        st = self.gw.stations.get(m["station_id"])
        if st and not st["allow_telegram"]:
            return
        name = st["display_name"] if st and st["display_name"] else m["station_id"]
        sim = " [SIM]" if m["simulated"] else ""
        for chat in self.chats_for_station(m["station_id"], "text"):
            self.enqueue(chat, "text", f"📻 {name} ({m['station_id']}){sim}:\n{m['text']}", ref=m["id"])

    def forward_voice(self, v: dict) -> None:
        if v["origin"] != "radio" or (self.cfg.rx_only and not self.cfg.radio.rsp1b.voice_telegram) or self._filtered(v):
            return
        st = self.gw.stations.get(v["station_id"])
        if st and not st["allow_telegram"]:
            return
        for chat in self.chats_for_station(v["station_id"], "voice"):
            self.enqueue(chat, "voice", v["id"], ref=v["id"])

    # ---- HD DATA and telemetry (each off until configured) ------------------------------------------------------------
    def _soon(self, fn, *a) -> None:
        """From the HD DATA session's thread into the event loop."""
        loop = self.gw.loop
        if loop is not None and not loop.is_closed():
            loop.call_soon_threadsafe(fn, *a)

    def forward_hd(self, r: dict, content) -> None:
        self._soon(self._forward_hd, r)

    def _forward_hd(self, r: dict) -> None:
        """A received HD DATA text, file or voice message. Positions and telemetry are never given to this function."""
        row = {"station_id": r["from"], "simulated": r["simulated"], "evidence": {"path": "rsp1b"} if self.cfg.rx_only else {}}
        st = self.gw.stations.get(r["from"])
        if self._filtered(row) or (st and not st["allow_telegram"]):
            return
        what = {"text": "text", "file": "file", "voice": "voice"}[r["kind"]]
        head = f"📦 HD DATA {(st or {}).get('display_name') or r['from']} ({r['from']}){' [SIM]' if r['simulated'] else ''}"
        for chat in self.chats_for_station(r["from"], what):
            if what == "text":
                self.enqueue(chat, "text", f"{head}:\n{r['value']['text']}")
            else:
                self.enqueue(chat, "hd_file", json.dumps({"id": r["id"], "caption": head}))

    def hd_outcome(self, t: dict) -> None:
        """What became of a file that somebody sent from Telegram."""
        words = {"DELIVERED": "the station confirmed the whole file / התחנה אישרה את הקובץ כולו", "REJECTED": "refused by the station / נדחה",
                 "UNKNOWN": "outcome unknown; not sent again / מצב המסירה לא ידוע", "INTERRUPTED": "interrupted; not sent again / נקטע",
                 "CANCELLED": "cancelled / בוטל"}
        w = words.get(t.get("state"))
        k = f"hdtg:{t.get('id')}"
        to = self.db.kv_get(k) if w else None
        if to:
            self.db.kv_set(k, None)
            self._soon(lambda: self.enqueue(to[0], "text", f"{to[2]}: {w}", reply_to=to[1]))

    def forward_telemetry(self, src: str, f: dict, simulated: bool, path: str) -> None:
        """A short summary of a station's own report. No coordinates, ever."""
        st = self.gw.stations.get(src)
        if (st and not st["allow_telegram"]) or self._rx_blocked({"station_id": src, "simulated": simulated,
                                                                  "evidence": {"path": "rsp1b"} if path == "sdr" else {}}):
            return
        parts = [f"battery {f['battery_pct']}%" if f.get("battery_pct") is not None else "",
                 f"{f['battery_mv'] / 1000:.2f} V" if f.get("battery_mv") else "", "charging" if f.get("charging") else "",
                 f"GPS {f['gps']}" if f.get("gps") else "", f"up {f['uptime_s'] // 3600} h" if f.get("uptime_s") else ""]
        text = ", ".join(p for p in parts if p)
        for chat in self.chats_for_station(src, "telemetry") if text else ():
            now, every = time.monotonic(), (self.route_for(chat) or TelegramRoute()).telemetry_interval_s
            if now - self._summaries.get((chat, src), -1e9) >= every:
                self._summaries[chat, src] = now
                self.enqueue(chat, "text", f"🔋 {(st or {}).get('display_name') or src} ({src}){' [SIM]' if simulated else ''}: {text}", ttl_s=every)

    def notify(self, text: str) -> None:
        if not self.tcfg.status_notifications:
            return
        for r in self.tcfg.routes:
            self.enqueue(r.chat_id, "text", f"ℹ️ {text}")

    def notify_admins(self, text: str) -> None:
        """Autonomous-session notices (G16): the admins' private chats and the routed chats, each once."""
        chats = list(dict.fromkeys([*self.tcfg.admin_users, *(r.chat_id for r in self.tcfg.routes)]))
        for chat in chats:
            self.enqueue(chat, "text", f"🛰 {text}")

    def report_outcome(self, m: dict) -> None:
        """Tell the Telegram sender what happened to their message (no delivery claim without evidence)."""
        if m["origin"] != "telegram" or not m.get("tg_chat_id"):
            return
        words = {"TRANSMITTED": "transmitted on the radio (no delivery receipt) / שודר ברדיו (ללא אישור קבלה)",
                 "ACKNOWLEDGED": "acknowledged by the station / אושר על ידי התחנה",
                 "FAILED": "failed / נכשל", "EXPIRED": "expired / פג תוקף",
                 "DELIVERY_UNKNOWN": "delivery unknown, it may have gone out; not re-sent / מצב מסירה לא ידוע"}
        w = words.get(m["state"])
        if m["state"] == "TRANSMITTED" and (m.get("evidence") or {}).get("transmitted") == "handed_over":
            w = "handed to the radio, which does not report whether it was transmitted / נמסרה לרדיו, שאינו מדווח אם שודרה"
        if w:
            self.enqueue(m["tg_chat_id"], "text", f"{m['station_id']}: {w}", reply_to=m.get("tg_message_id"))

    def enqueue(self, chat_id: int, kind: str, body: str, *, ref: str | None = None,
                reply_to: int | None = None, ttl_s: float | None = None) -> str | None:
        n = self.db.scalar("SELECT COUNT(*) FROM tg_outbox WHERE state IN (?,?)", (QUEUED, SENDING))
        if n >= self.tcfg.max_outbox:
            self.counters["outbox_full"] += 1
            return None
        oid = new_id()
        now = time.time()
        b = body if kind != "text" or reply_to is None else json.dumps({"text": body, "reply_to": reply_to})
        self.db.insert("tg_outbox", {"id": oid, "chat_id": chat_id, "kind": kind if reply_to is None or kind != "text"
                                     else "reply", "body": b, "ref": ref, "state": QUEUED, "created_at": now,
                                     "updated_at": now, "expires_at": now + (ttl_s or OUTBOX_TTL_S)})
        self._wake.set()
        return oid

    async def _outbox(self) -> None:
        while True:
            await wait_event(self._wake, 1.0)
            self._wake.clear()
            try:
                await self.flush()
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                self.bus.publish("log", {"level": "error", "kind": "telegram", "message": repr(e)})

    async def flush(self, limit: int = 20) -> int:
        now = time.time()
        self.db.execute("UPDATE tg_outbox SET state=?, updated_at=? WHERE state=? AND expires_at < ?",
                        (EXPIRED, now, QUEUED, now))
        if not self._internet_up():
            return 0
        rows = self.db.all("SELECT * FROM tg_outbox WHERE state=? AND (next_attempt_at IS NULL OR next_attempt_at<=?)"
                           " ORDER BY created_at LIMIT ?", (QUEUED, now, limit))
        sent = 0
        for r in rows:
            ok = await self._send_one(r)
            sent += ok
            if not ok:
                break                    # keep order per outage; try again later
        return sent

    async def _send_one(self, r: dict) -> bool:
        self.db.update("tg_outbox", "id", r["id"], {"state": SENDING, "attempts": r["attempts"] + 1,
                                                    "updated_at": time.time()})
        try:
            if r["kind"] in ("voice", "voice_file"):
                v = self.gw.voice.get(r["body"])
                media = await asyncio.to_thread(self.gw.voice.media, r["body"]) if v else None
                if media is None:
                    self.db.update("tg_outbox", "id", r["id"], {"state": FAILED, "error": "no playable audio on this computer (ffmpeg or the codec is missing)"})
                    return True
                data, mime, ext = media
                st = self.gw.stations.get(v["station_id"])
                cap = f"🎙 {(st or {}).get('display_name') or v['station_id']} ({v['station_id']})" + (" [SIM]" if v["simulated"] else "")
                if r["kind"] == "voice" and ext == "ogg":
                    res = await self.api.send_voice(r["chat_id"], data, int(round(v["duration_s"] or 0)), cap)
                else:
                    res = await self.api.send_document(r["chat_id"], f"voice-{v['station_id']}.{ext}", data, mime, cap)
            elif r["kind"] == "hd_file":
                from ..core.messages import MessageError
                d = json.loads(r["body"])
                try:
                    data, mime, name = await asyncio.to_thread(self.gw.hddata.content, d["id"])
                except MessageError as e:
                    self.db.update("tg_outbox", "id", r["id"], {"state": FAILED, "error": e.detail[:200]})
                    return True
                res = await self.api.send_document(r["chat_id"], name, data, mime, d["caption"])
            elif r["kind"] == "text":
                res = await self.api.send_message(r["chat_id"], r["body"])
            elif r["kind"] == "reply":
                d = json.loads(r["body"])
                res = await self.api.send_message(r["chat_id"], d["text"], reply_to=d.get("reply_to"))
            elif r["kind"] == "location":
                d = json.loads(r["body"])
                res = await self.api.send_location(r["chat_id"], d["lat"], d["lon"])
            else:
                raise TelegramError(f"unknown outbox kind {r['kind']}", 400)
        except TelegramError as e:
            self.counters["send_errors"] += 1
            if e.maybe_sent:
                self.db.update("tg_outbox", "id", r["id"], {"state": UNCERTAIN, "error": e.description,
                                                            "updated_at": time.time()})
                self._set("degraded", e.description)
                return False
            if e.network or e.code == 429 or e.code >= 500:
                attempts = r["attempts"] + 1
                if attempts >= self.tcfg.send_attempts:
                    self.db.update("tg_outbox", "id", r["id"], {"state": FAILED, "error": e.description})
                    return True
                back = e.retry_after or min(300.0, 2.0 * 2 ** attempts)
                self.db.update("tg_outbox", "id", r["id"], {"state": QUEUED, "error": e.description,
                                                            "next_attempt_at": time.time() + back})
                self._set("offline" if e.network else "degraded", e.description)
                return False
            if r["kind"] == "voice" and "VOICE_MESSAGES_FORBIDDEN" in e.description:
                # the recipient's privacy settings refuse voice messages: nothing arrived, so the same recording goes as an ordinary file, once
                self.counters["voice_as_file"] += 1
                self.db.update("tg_outbox", "id", r["id"], {"state": QUEUED, "kind": "voice_file", "next_attempt_at": None, "attempts": 0,
                                                            "error": "voice messages are refused in this chat; sent as a file instead"})
                self._wake.set()
                return True
            self.db.update("tg_outbox", "id", r["id"], {"state": FAILED, "error": e.description})
            return True
        self.db.update("tg_outbox", "id", r["id"], {"state": SENT, "tg_message_id": res.get("message_id"),
                                                    "updated_at": time.time(), "error": r["error"] if r["kind"] == "voice_file" else ""})
        self.counters["sent"] += 1
        self.last_ok = time.time()
        self._set("online")
        return True

    def outbox_counts(self) -> dict:
        return {r["state"]: r["n"] for r in self.db.all("SELECT state, COUNT(*) n FROM tg_outbox GROUP BY state")}

    def outbox(self, state: str | None = None, limit: int = 100) -> list[dict]:
        sql, args = "SELECT id, chat_id, kind, ref, state, attempts, created_at, updated_at, error, tg_message_id " \
                    "FROM tg_outbox", []
        if state:
            sql += " WHERE state=?"
            args.append(state)
        sql += " ORDER BY created_at DESC LIMIT ?"
        args.append(limit)
        return self.db.all(sql, tuple(args))

    def requeue(self, oid: str) -> bool:
        return bool(self.db.execute("UPDATE tg_outbox SET state=?, next_attempt_at=NULL, attempts=0 WHERE id=? "
                                    "AND state IN (?,?)", (QUEUED, oid, UNCERTAIN, FAILED)).rowcount)

    def dismiss(self, oid: str) -> bool:
        return bool(self.db.execute("UPDATE tg_outbox SET state=? WHERE id=? AND state IN (?,?,?)",
                                    (EXPIRED, oid, UNCERTAIN, FAILED, QUEUED)).rowcount)


HELP_EN = """M17Link Gateway
/status - gateway, radio, Internet, queue
/stations - stations heard and their positions
/location [CALL] - a station's position (when sharing is on)
/map - link to the web map
/battery - battery reports
/send CALL text - send text to a radio station
/inhibit - STOP all transmission now (any user; an admin clears it with /uninhibit)
/autonomy status|stop - the autonomous session (admins: start HOURS)
Plain text goes to this chat's default station; reply to a forwarded radio message to answer that station.
A voice note goes to the default station as a voice message (30 s at most)."""

HELP_HE = """שער M17Link
‏/status - מצב השער, הרדיו, האינטרנט והתור
‏/stations - תחנות שנשמעו ומיקומן
‏/location [אות קריאה] - מיקום תחנה (כששיתוף מיקום פעיל)
‏/map - קישור למפה
‏/battery - דיווחי סוללה
‏/send אות-קריאה טקסט - שליחת טקסט לתחנה
‏/inhibit - עצירת כל שידור מיד (כל משתמש; מנהל מבטל עם ‎/uninhibit)
‏/autonomy status|stop - מצב/עצירת סשן אוטונומי (מנהלים: start שעות)
טקסט רגיל נשלח לתחנת ברירת המחדל של הצ'אט; השיבו להודעה שהגיעה מהרדיו כדי לענות לאותה תחנה.
הודעה קולית נשלחת לתחנת ברירת המחדל (עד 30 שניות)."""

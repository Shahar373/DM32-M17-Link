# SPDX-License-Identifier: MIT
"""Telegram native live location: one live message per (station, authorized chat), edited as the station moves.

* Off unless ``location.sharing_enabled`` and the station's ``allow_location`` and the route's ``forward_location``.
* ``sendLocation(live_period)`` starts a live message; ``editMessageLiveLocation`` moves it, at most once every
  ``min_edit_interval_s`` and only for a *current* fix (out-of-order and old fixes never move it);
  ``stopMessageLiveLocation`` ends it when the station's position becomes *lost* (``lost_after_s``) or sharing is
  turned off. Stale positions leave the message where it is (Telegram shows the time of the last update itself).
* The Telegram message id is stored in ``live_locations``, so a restarted gateway keeps editing the same message
  instead of posting a new one; when Telegram refuses an edit ("message can't be edited": live period over, stopped
  by the user) the entry is marked expired and the next current fix starts a new one.
* "message is not modified" (same coordinates) is not an error.
* Network failures leave the desired state in place; the next reconcile retries. There is no per-fix queue, so an
  outage never produces a burst of stale edits afterwards.
"""
from __future__ import annotations

import asyncio
import time

from ..aio import stop_task, wait_event
from .transport import TelegramError


class LiveLocationManager:
    def __init__(self, cfg, db, bus, telegram, location, stations):
        self.cfg, self.lcfg, self.db, self.bus = cfg, cfg.location, db, bus
        self.tg, self.loc, self.stations = telegram, location, stations
        self._task: asyncio.Task | None = None
        self._wake = asyncio.Event()
        self._sent: dict[tuple[str, int], tuple] = {}      # what each chat was last told, in memory
        self.counters = {"started": 0, "edits": 0, "stopped": 0, "expired": 0, "errors": 0, "not_modified": 0}

    @property
    def enabled(self) -> bool:
        return self.lcfg.sharing_enabled and self.cfg.telegram.enabled

    def set_enabled(self, on: bool) -> None:
        self.lcfg.sharing_enabled = on
        self._wake.set()

    def on_position(self, sid: str, pos: dict) -> None:
        self._wake.set()

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="tg-live-location")

    async def stop(self) -> None:
        t, self._task = self._task, None
        await stop_task(t)

    async def _run(self) -> None:
        while True:
            await wait_event(self._wake, 5.0)
            self._wake.clear()
            try:
                await self.reconcile()
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                self.counters["errors"] += 1
                self.bus.publish("log", {"level": "error", "kind": "live_location", "message": repr(e)})

    def _entry(self, sid: str, chat: int) -> dict | None:
        return self.db.one("SELECT * FROM live_locations WHERE station_id=? AND chat_id=?", (sid, chat))

    def _save(self, sid: str, chat: int, **f) -> None:
        if "last_lat" in f:
            self._sent[sid, chat] = (f["last_lat"], f["last_lon"])          # for "did it move", also when not stored
            st = self.stations.get(sid)
            if not (self.lcfg.store_history is True and (not st or st["allow_location"])):
                f["last_lat"] = f["last_lon"] = None
        if self._entry(sid, chat) is None:
            self.db.insert("live_locations", {"station_id": sid, "chat_id": chat, **f})
        else:
            sets = ",".join(f"{k}=?" for k in f)
            self.db.execute(f"UPDATE live_locations SET {sets} WHERE station_id=? AND chat_id=?",
                            (*f.values(), sid, chat))

    async def reconcile(self) -> None:
        api = self.tg.api
        if not self.tg._internet_up():
            return
        now = time.time()
        if not self.enabled:
            for e in self.db.all("SELECT * FROM live_locations WHERE state='live'"):
                await self._stop(e, "sharing disabled")
            return
        for st in self.stations.list():
            sid = st["id"]
            pos = self.loc.current(sid, hd=False)               # an HD DATA position is never forwarded
            chats = self.tg.chats_for_station(sid, "location") if st["allow_location"] else []
            for e in self.db.all("SELECT * FROM live_locations WHERE station_id=? AND state='live'", (sid,)):
                if e["chat_id"] not in chats:
                    await self._stop(e, "not shared with this chat")
            for chat in chats:
                e = self._entry(sid, chat)
                live = e and e["state"] == "live" and e["message_id"] and (e["expires_at"] or 0) > now
                if e and e["state"] == "live" and (e["expires_at"] or 0) <= now:
                    self._save(sid, chat, state="expired")
                    self.counters["expired"] += 1
                    live = False
                if pos is None or pos["status"] == "lost":
                    if live:
                        await self._stop(e, "position lost")
                    continue
                if self.cfg.rx_only and pos.get("simulated") and not api.simulated:
                    continue                       # a replayed / synthetic position never goes to a real bot
                if pos["status"] != "valid":
                    continue                       # stale: leave the message where it is
                lat, lon = round(pos["lat"], 6), round(pos["lon"], 6)
                heading = int(pos["course_deg"]) if pos.get("course_deg") and (pos.get("speed_mps") or 0) > 1 else None
                if not self._may_send(sid, chat):
                    continue                       # taken back while this pass waited for Telegram; the next pass stops it
                try:
                    if not live:
                        r = await api.send_location(chat, lat, lon, live_period=self.lcfg.live_period_s,
                                                    accuracy=pos.get("accuracy_m"), heading=heading)
                        self._save(sid, chat, message_id=r["message_id"], started_at=now,
                                   expires_at=now + self.lcfg.live_period_s, last_edit_at=now, last_lat=lat,
                                   last_lon=lon, last_fix_rx=pos["time"], state="live", error="")
                        self.counters["started"] += 1
                        self.bus.publish("log", {"level": "info", "kind": "live_location",
                                                 "message": f"live location started for {sid} in chat {chat}"})
                    elif now - (e["last_edit_at"] or 0) >= self.lcfg.min_edit_interval_s and \
                            self._sent.get((sid, chat), (e["last_lat"], e["last_lon"])) != (lat, lon) and pos["time"] > (e["last_fix_rx"] or 0):
                        await api.edit_live_location(chat, e["message_id"], lat, lon, accuracy=pos.get("accuracy_m"),
                                                     heading=heading)
                        self._save(sid, chat, last_edit_at=now, last_lat=lat, last_lon=lon, last_fix_rx=pos["time"],
                                   error="")
                        self.counters["edits"] += 1
                except TelegramError as err:
                    if "not modified" in err.description:
                        self.counters["not_modified"] += 1
                        self._save(sid, chat, last_edit_at=now)
                    elif err.code == 400 and "can't be edited" in err.description:
                        self._save(sid, chat, state="expired", error=err.description)
                        self.counters["expired"] += 1
                    else:
                        self.counters["errors"] += 1
                        self._save(sid, chat, error=err.description[:200])
                        if err.network:
                            return

    def _may_send(self, sid: str, chat: int) -> bool:
        """Asked before every position that leaves, not once a pass: a slow line makes a pass long (S8-64)."""
        st = self.stations.get(sid)
        return bool(self.enabled and st and st["allow_location"] and chat in self.tg.chats_for_station(sid, "location"))

    async def _stop(self, e: dict, why: str) -> None:
        try:
            await self.tg.api.stop_live_location(e["chat_id"], e["message_id"])
        except TelegramError as err:
            if err.network or err.maybe_sent or err.code == 429 or err.code >= 500:
                return                                 # not stopped, or not known: try again at the next reconcile
        self._save(e["station_id"], e["chat_id"], state="stopped", error=why)
        self.counters["stopped"] += 1

    def entries(self) -> list[dict]:
        rows = self.db.all("SELECT * FROM live_locations ORDER BY station_id, chat_id")
        for r in rows:                                        # rule 8: not shown for a station that says no
            if not self.loc.shows_stored(r["station_id"]):
                r["last_lat"] = r["last_lon"] = None
        return rows

    def health(self) -> dict:
        return {"enabled": self.enabled, "counters": dict(self.counters),
                "live": int(self.db.scalar("SELECT COUNT(*) FROM live_locations WHERE state='live'"))}

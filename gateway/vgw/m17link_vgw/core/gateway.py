# SPDX-License-Identifier: MIT
"""The Gateway: builds every service from the configuration, wires them together and runs them.

    radio backend --RxFrame--> dispatch --> messages / voice / location --> event bus --> WebSocket, Telegram
    messages / voice --TxFrame--> RadioScheduler --TX gate--> backend.transmit

Start-up order matters for recovery: the database opens (corruption is detected and the file moved aside), then the
services' ``recover()`` runs *before* anything can transmit: in-flight items become DELIVERY_UNKNOWN / UNCERTAIN,
queued items are held. TX starts disarmed (arming is never persisted); the TX inhibit is persisted.
"""
from __future__ import annotations

import asyncio
import os
import json
import time

from m17link import location_policy
from m17link.location_policy import STORE, LocationPolicy

from .. import __version__
from ..aio import stop_task
from ..config import Config
from ..events import EventBus
from ..location import LocationService
from ..radio.base import RadioBackend, RxFrame
from ..radio.scheduler import RadioScheduler
from ..radio.txgate import TxGate
from ..services.system import NetworkMonitor, SystemMonitor
from ..storage import Database
from ..telegram import he as tg_he
from .messages import MessageError, MessageService
from .stations import StationService
from .stopwords import stop_words
from .dataonly import DataOnlyService
from .hddata import HdDataService
from .voice import VoiceService


def make_backend(cfg: Config) -> RadioBackend:
    b = cfg.radio.backend
    if b == "simulator":
        from ..radio.simulator import SimulatorBackend
        return SimulatorBackend(cfg)
    if b == "pluto":
        from ..radio.pluto import PlutoBackend
        return PlutoBackend(cfg)
    if b == "split_sdr":
        from ..radio.split_sdr import SplitSdrBackend
        return SplitSdrBackend(cfg)
    if b == "rsp1b":
        from ..radio.rsp1b import Rsp1bRxBackend
        return Rsp1bRxBackend(cfg)
    if b == "dm32":
        from ..radio.dm32 import Dm32SerialBackend
        return Dm32SerialBackend(cfg)
    raise ValueError(f"unknown radio backend {b!r}")


class Gateway:
    CLAIM_RETRY_S = 15.0                 # retry interval while another program holds the radio (K17)

    def __init__(self, cfg: Config, *, backend: RadioBackend | None = None, telegram_transport=None, monitor_backend=None):
        self.cfg = cfg
        self.version = __version__
        self.started = time.time()
        os.makedirs(cfg.gateway.data_dir, mode=0o750, exist_ok=True)
        self.db = Database(os.path.join(cfg.gateway.data_dir, "gateway.sqlite3"))
        self.bus = EventBus()
        self._load_location_switches()      # before anything that asks gw.location_policy
        self.backend = backend or make_backend(cfg)
        self.loop: asyncio.AbstractEventLoop | None = None
        self.sdr_released = False
        from .live import LiveAudio
        self.live_audio = LiveAudio(self.bus)
        self.backend.live_rx = self.live_audio.feed(self.backend.kind)
        self.backend.live_wanted = lambda: bool(self.live_audio.listeners)
        self.diversity = self.monitor = None
        if cfg.radio.rsp1b_monitor:
            from .diversity import Diversity, Monitor
            self.diversity = Diversity(cfg, self._handle, late_primary=self._late_primary, monitor_ok=lambda: self.monitor.ok)
            self.monitor = Monitor(cfg, self.diversity.on, monitor_backend)
            self.monitor.backend.live_rx = self.live_audio.feed("rsp1b")
            self.monitor.backend.on_state(lambda s, d: self.bus.publish("radio.state", {"state": s, "detail": d, "backend": "rsp1b", "secondary": True}))
        if self.backend.physical != cfg.physical and backend is None:
            raise RuntimeError("backend / configuration mismatch")
        if hasattr(self.backend, "wire_start"):
            self.backend.wire_start = int(self.db.kv_get("dm32.next_wire", 1))
        from ..radio.devlocks import Claim
        self.claim = Claim(cfg)
        self._claim_reported = False
        self._claim_task = None
        self.gate = TxGate(self.backend.physical, cfg.radio.tx_enabled, cfg.radio.arm_timeout_s,
                           cfg.radio.max_tx_per_hour, inhibited=bool(self.db.kv_get("tx.inhibited", False)),
                           max_airtime_s_per_hour=cfg.radio.max_airtime_s_per_hour,
                           enforce_arming=cfg.simulation.enforce_arming and not self.backend.physical)
        if hasattr(self.backend, "go_on"):
            self.backend.go_on = lambda: (False, "TX inhibit was switched on") if self.gate.inhibited else \
                (self.gate.armed or self.gate.autonomous, "TX was disarmed")
        self.gate.on_close = self.backend.request_stop       # closing the gate is not enough: the radio itself has to be told (GW-13)
        self.backend.on_stop = self._radio_stop
        self.backend.on_permission_ended = self._permission_ended
        self._stop_told = 0                                  # the request whose missing confirmation Telegram was told of
        self.scheduler = RadioScheduler(self.backend, self.gate, self.bus, max_tx_seconds=cfg.radio.max_tx_seconds,
                                        max_voice_seconds=cfg.radio.max_voice_tx_seconds,
                                        min_gap_s=cfg.radio.min_tx_gap_s,
                                        channel_clear_timeout_s=cfg.radio.channel_clear_timeout_s)
        self.scheduler.tx_hooks.append(self._record_tx)
        from .ptt import PttService
        self.ptt = PttService(self)
        self.stations = StationService(self.db, self.bus)
        self.messages = MessageService(cfg, self.db, self.bus, self.stations, self.scheduler)
        from .reliable import Reliable
        if hasattr(self.backend, "on_taken_back"):
            self.backend.on_taken_back = self.messages.taken_back
        self.reliable = Reliable(cfg, self.db, self.bus, self.scheduler, self.backend)
        self.messages.reliable = self.reliable
        self.voice = VoiceService(cfg, self.db, self.bus, self.stations, self.scheduler)
        if getattr(self.backend, "hdvoice", None):
            self.voice.hd_live = lambda: self.backend.hd_live_problem("tx")
            self.voice.hd_live_now = self.backend.hdvoice.state_problem
        self.dataonly = DataOnlyService(cfg, self.bus)
        self.hddata = HdDataService(cfg, self.bus, self.gate, self)     # prototype, off by default
        self.location = LocationService(cfg, self.db, self.bus, self.stations)
        from ..rc23 import Rc23Receiver
        self.rc23 = Rc23Receiver(self)       # RC2.3 C3: v1 / D1 / DT1 from the SDR and DM32 receive paths
        self.sysmon = SystemMonitor(cfg.gateway.data_dir)
        world = getattr(self.backend, "world", None)
        self.network = NetworkMonitor(self.db, self.bus, simulated_world=world)
        # RC2.3 C4: own position (read-only, provenance explicit) and GWS1 status
        from ..gwpos import GatewayPositionService, SimulatedGnss
        from ..gwstatus import GatewayStatusProvider
        self.gwpos = GatewayPositionService(cfg, SimulatedGnss() if not self.backend.physical else None)
        self.gwstatus = GatewayStatusProvider(self, self.gwpos)
        # RC2.3 C4B: return telemetry to the field handheld through the scheduler (off by default)
        from ..returntel import ReturnTelemetry
        self.return_telemetry = ReturnTelemetry(self)
        self.telegram = None
        self.live = None
        if cfg.telegram.enabled:
            from ..telegram.live import LiveLocationManager
            from ..telegram.service import TelegramService
            tr = telegram_transport
            if tr is None:
                if cfg.telegram.mode == "live":
                    from ..telegram.transport import BotApiTransport
                    tr = BotApiTransport(cfg.telegram.token_file)
                else:
                    from ..telegram.transport import MockTransport
                    tr = MockTransport()
            self.telegram = TelegramService(cfg, self.db, self.bus, tr, gateway=self)
            self.live = LiveLocationManager(cfg, self.db, self.bus, self.telegram, self.location, self.stations)
            self.messages.inbound_hooks.append(self.telegram.forward_message)
            self.messages.outcome_hooks.append(self.telegram.report_outcome)
            self.voice.inbound_hooks.append(self.telegram.forward_voice)
            self.location.hooks.append(self.live.on_position)
            if cfg.hddata.telegram:
                self.hddata.inbound_hooks.append(self.telegram.forward_hd)
        from .autonomy import AutonomyManager
        self.autonomy = AutonomyManager(self)
        self.backend.on_rx(self._dispatch)
        self.backend.on_state(self._radio_state)
        from .radio_lease import RadioLease
        self.lease = RadioLease(self)    # C3: the cable can be lent to the updater or the CPS
        self.recovery: dict = {}
        self._radio_down_since: float | None = None
        self.own_rx = 0                  # frames that carried our own callsign (our transmitter heard by our receiver)
        self._tasks: list[asyncio.Task] = []
        self.last_metrics: dict = {}
        self._last_status: dict | None = None
        self.running = False

    # ---- life cycle -------------------------------------------------------------------------------------------
    async def start(self) -> None:
        if self.running:
            raise RuntimeError("the gateway is already running")
        self.db.reopen()                 # a no-op unless this object was started and stopped before
        self.loop = asyncio.get_running_loop()
        self.bus.bind_loop(self.loop)
        # transmissions of the last hour (also from before a restart) count against the hourly budgets
        now = time.time()
        rows = self.db.all("SELECT at, airtime_s FROM tx_log WHERE at > ?", (now - 3600,))
        self.gate.load_history([(now - r["at"], r["airtime_s"]) for r in rows])
        self.recovery = {"messages": self.messages.recover(), "voice": self.voice.recover(),
                         "autonomy_sessions_ended": self.autonomy.recover(),
                         "telegram_uncertain": self.telegram.recover() if self.telegram else 0,
                         "database_recovered_from": self.db.recovered_from,
                         "previous_clean_stop": bool(self.db.kv_get("clean_stop", True))}
        self.db.kv_set("clean_stop", False)
        self.db.kv_set("last_start", time.time())
        self.log("info", "gateway", f"started ({self.cfg.radio.backend})", self.recovery)
        if self.db.recovered_from:
            self.log("error", "database", f"database was corrupt and moved aside to {self.db.recovered_from}")
        self.scheduler.start()
        self._claim_task = None
        if self.lease.active:
            self.backend.set_state("stopped", "the cable is released; resume it to use the radio again")
            self.log("warning", "lease", f"started while the cable is released ({self.lease.state}): the radio is not opened")
        elif not await self._start_radio():
            self._claim_task = asyncio.create_task(self._claim_loop(), name="radio-claim")
        self.lease.start()
        if self.monitor:
            self.monitor.start()
        self.messages.start()
        self.voice.start()
        await asyncio.to_thread(self.hddata.start)
        self.network.start()
        if self.telegram:
            self.telegram.start()
            self.live.start()
        self._tasks = [asyncio.create_task(self._metrics_loop(), name="metrics"),
                       asyncio.create_task(self._status_loop(), name="status"),
                       asyncio.create_task(self._maintenance_loop(), name="maintenance")]
        self.autonomy.start_loop()
        if self.cfg.telemetry.return_tx.enabled:
            self.return_telemetry.start()
        self.running = True

    async def stop(self) -> None:
        if self.db.closed:
            return                       # stopped already
        self.running = False
        self.gate.disarm("gateway_stopping")     # first of all, while everything still works
        # in the same step, nothing awaited between: or the watcher finds the gate closed and records that somebody disarmed
        self.autonomy.stop("gateway_stopping", detail="the gateway service stopped", disarm=False)
        if self.monitor:
            await self.monitor.stop()
            await self.diversity.stop()
        await self.lease.stop()
        await self.autonomy.stop_loop()
        await self.return_telemetry.stop()
        for t in self._tasks:
            await stop_task(t)
        if self.telegram:
            await self.live.stop()
            await self.telegram.stop()
        await self.messages.stop()
        await self.voice.stop()
        await self.dataonly.stop()
        await asyncio.to_thread(self.hddata.stop)
        await self.reliable.stop()
        await self.network.stop()
        await self.scheduler.stop()
        if self._claim_task:
            self._claim_task.cancel()
        try:
            if not self.lease.active or self.lease.stuck:            # a lent cable is closed already
                await self.backend.stop()
        except Exception:  # noqa: BLE001
            pass
        self.claim.release()
        r = self.backend.stop_status()
        if r and r["state"] != "confirmed":
            self.log("error", "tx", f"the gateway stopped. {stop_words(r)[0]}", r)
        self.db.kv_set("clean_stop", True)
        self.log("info", "gateway", "stopped")
        self.db.close()

    async def _start_radio(self) -> bool:
        """Take the device locks (K17), then start the backend. False while another program holds the radio: the
        radio shows ``unavailable`` with the holder's name and the gateway keeps running and retrying."""
        why = self.claim.take()
        if why:
            self.backend.set_state("unavailable", f"device in use: {why}")
            if not self._claim_reported:
                self._claim_reported = True
                self.log("error", "radio", f"radio not opened, the device is in use by another program: {why}")
            return False
        if self._claim_reported:
            self._claim_reported = False
            self.log("info", "radio", "the device is free again; opening the radio")
        try:
            await self.backend.start()
        except Exception as e:  # noqa: BLE001 - a missing radio never stops the gateway
            self.backend.set_state("unavailable", str(e))
            self.log("error", "radio", f"radio backend did not start: {e}")
        return True

    async def _claim_loop(self) -> None:
        while not await self._start_radio():
            await asyncio.sleep(self.CLAIM_RETRY_S)

    @property
    def claim_waiting(self) -> bool:
        """Another program holds the radio and the gateway is waiting for it (K17)."""
        return self._claim_task is not None and not self._claim_task.done()

    async def start_radio_for_lease(self) -> bool:
        """Open the radio again after a lease. False: another program still holds it."""
        if not await self._start_radio():
            return False
        self._claim_task = None
        return True

    async def reconnect_radio(self) -> None:
        """An operator's reconnect. Never while the cable is lent out: it would open the port under another program."""
        if self.lease.active:
            raise MessageError("radio_leased", "the radio cable is released; resume it first", 409)
        await self.backend.reconnect()

    def hold_queued(self) -> int:
        """Nothing that was queued before a hand-over of the radio is sent without an operator releasing it (C3)."""
        n = self.messages.hold_for_handover()
        n += self.db.execute("UPDATE voice SET held=1 WHERE state='QUEUED' AND direction='out' AND held=0").rowcount
        if n:
            self.log("warning", "lease", f"{n} queued item(s) held for an operator")
        return n

    def _record_tx(self, frame, res, airtime_s: float) -> None:
        a = getattr(self.backend, "adapter", None)
        if a is not None and hasattr(self.backend, "wire_start"):
            self.db.kv_set("dm32.next_wire", a.next_wire)   # a restart must not reuse ids the peer's duplicate filter knows
        self.db.insert("tx_log", {"at": res.ended_at or time.time(), "airtime_s": round(airtime_s, 3),
                                  "kind": frame.kind, "ref": frame.ref, "ok": int(res.ok),
                                  "simulated": int(res.simulated)})

    # ---- the RSP1B, lent to another program -----------------------------------------------------------------------
    def _sdr_mode(self) -> str:
        return "monitor" if self.monitor else "primary" if self.cfg.rx_only else ""

    async def release_sdr(self, by: str) -> dict:
        """Close the RSP1B and give up its lock, so that another program can use it. The gateway goes on without it."""
        mode = self._sdr_mode()
        if mode == "monitor":
            await self.monitor.release()
        elif mode == "primary" and not self.sdr_released:
            self.sdr_released = True
            if self._claim_task:
                self._claim_task.cancel()
            await self.backend.stop()
            self.claim.release()
            self.backend.set_state("stopped", "released for another program")
        self.log("info", "radio", f"RSP1B released by {by}")
        return {"mode": mode, "released": True}

    async def reclaim_sdr(self, by: str) -> dict:
        mode = self._sdr_mode()
        if mode == "monitor":
            self.monitor.reclaim()
        elif mode == "primary" and self.sdr_released:
            self.sdr_released = False
            if not await self._start_radio():
                self._claim_task = asyncio.create_task(self._claim_loop(), name="radio-claim")
        self.log("info", "radio", f"RSP1B taken back by {by}")
        return {"mode": mode, "released": False}

    # ---- radio --------------------------------------------------------------------------------------------------
    async def _dispatch(self, f: RxFrame) -> None:
        if self.diversity is not None:
            await self.diversity.on(f, "dm32")
        else:
            await self._handle(f)

    def _late_primary(self, f: RxFrame) -> None:
        """The DM32's copy of a text that the SDR delivered first: known already, but its receipt is still owed."""
        self.messages._answer(f, duplicate=False)

    async def _handle(self, f: RxFrame) -> None:
        if self.backend.physical and not self.cfg.rx_only and f.src.upper() == self.cfg.gateway.callsign.upper():
            # the gateway's own transmission decoded by its own receiver (blanking missed a tail): never an input
            self.own_rx += 1
            self.backend.counters["rx_own"] = self.backend.counters.get("rx_own", 0) + 1
            return
        self.bus.publish("radio.rx", {"kind": f.kind, "src": f.src, "dst": f.dst, "signal": f.signal.to_dict(),
                                      "simulated": f.simulated, "at": f.rx_time})
        try:
            if f.kind == "text" and f.text is not None:
                self.messages.inbound(f)
            elif f.kind == "voice":
                await asyncio.to_thread(self.voice.inbound, f)     # Codec 2 + ffmpeg off the event loop
            elif f.kind == "location":
                if ((self.backend.kind in ("pluto", "split_sdr", "rsp1b") or f.path == "rsp1b")
                        and (f.location or {}).get("protocol") == "m17-vd-location-v1"):
                    # RC2.3 C4: the v1 source rule shared with the DM32 path and the rc23 receiver
                    from ..rc23 import v1_source_verdict
                    if v1_source_verdict(self.cfg, f.src, "sdr") != "accept":
                        self.rc23.rejected["not_field_station"] += 1
                        return
                self.location.ingest(f)
            elif f.kind == "rc23":
                self.rc23.ingest(f)          # validated there; never acknowledged
            elif f.kind == "ack":
                # the backend names the message it acknowledges (DM32: the SDK's receipt for that wire id)
                ref = f.payload.decode("ascii", "replace") if f.payload else None
                if ref:
                    self.messages.acknowledged(f.src, ref)
                elif f.ack_for is not None:
                    # a VD ack for a wire id the gateway chose (core/reliable.py); wrong sender or id is ignored
                    self.messages.acknowledged_wire(f.src, f.ack_for, f.ack_result or 0, f.dst)
            else:
                self.backend.counters["rx_invalid"] += 1
        except Exception as e:  # noqa: BLE001
            self.log("error", "dispatch", f"{f.kind} from {f.src}: {e!r}")

    def _radio_state(self, state: str, detail: str) -> None:
        self.bus.publish("radio.state", {"state": state, "detail": detail, "backend": self.backend.kind})
        down = state in ("reconnecting", "unavailable", "error")
        if down:
            self.log("warning", "radio", f"radio {state}: {detail}")
            # Telegram hears about the outage once, not about every reconnect attempt (one per back-off step)
            if self.telegram and self._radio_down_since is None:
                self.telegram.notify(f"הרדיו {tg_he.radio_state(state)}")
            if self._radio_down_since is None:
                self._radio_down_since = time.time()
        elif state == "connected":
            if self._radio_down_since is not None:
                mins = (time.time() - self._radio_down_since) / 60
                self.log("info", "radio", f"radio connected again after {mins:.1f} min")
                if self.telegram:
                    self.telegram.notify(f"הרדיו חזר להתחבר אחרי {mins:.0f} דקות")
                self._radio_down_since = None
            self.messages.kick()

    # ---- the four location switches (contract C13, docs/fp31/LOCATION_POLICY.md) ---------------------------------
    LOCATION_SINCE_KV, LOCATION_NOTICE_KV = "location.policy_since", "location.notice"
    LOCATION_KEPT_KV = "location.kept_ids"              # per table, the last row stored before the switches
    _KEPT = ("local_display", "store_history", "export_coordinates")      # sharing returns to the configuration's value

    @property
    def location_policy(self) -> LocationPolicy:
        loc = self.cfg.location
        return LocationPolicy(loc.local_display is True, loc.store_history is True, loc.sharing_enabled is True,
                              loc.export_coordinates is True)

    def _load_location_switches(self) -> None:
        folder, loc = self.cfg.gateway.data_dir, self.cfg.location
        path = os.path.join(folder, location_policy.FILE)
        if os.path.lexists(path):                                        # somebody decided here
            p = location_policy.load(folder)
            for k in self._KEPT:
                setattr(loc, k, getattr(p, k))
            try:
                with open(path, encoding="utf-8") as f:
                    readable = isinstance(json.load(f), dict)
            except (OSError, ValueError, RecursionError):     # nesting too deep to read is damage too
                readable = False
            if not readable:                                             # damaged: all four are off
                loc.sharing_enabled = False
        try:
            since = self.db.kv_get(self.LOCATION_SINCE_KV)
        except ValueError:
            since = None
        if not isinstance(since, (int, float)):
            # what is here now is never removed by age. Known by its row, not by its time: a computer without a clock chip
            # may start days behind (S8-67), and one point from a clock far ahead must not stop all later removal (S8-76)
            self.db.kv_set(self.LOCATION_KEPT_KV, {t: self.db.scalar(f"SELECT MAX(id) FROM {t}") or 0
                                                   for t in ("positions", "rc23_reports")})
            self.db.kv_set(self.LOCATION_SINCE_KV, time.time())
            if self.db.scalar("SELECT (SELECT COUNT(*) FROM positions) + (SELECT COUNT(*) FROM stations)"):
                self.db.kv_set(self.LOCATION_NOTICE_KV, True)            # used before the switches: say it once

    def set_location_switch(self, name: str, value: bool, by: str) -> LocationPolicy:
        """One switch, set by a person. The other three stay as they are. Raises when it could not be kept."""
        new = self.location_policy.change(**{name: value})    # refuses anything but a switch and true or false
        if name == "external_sharing":
            if self.live:
                self.live.set_enabled(value)
            self.cfg.location.sharing_enabled = value
        else:
            location_policy.save(self.cfg.gateway.data_dir, new)            # first: not written, not changed
            setattr(self.cfg.location, name, value)
        what, until = f"location switch {name}", ""
        if name == "external_sharing":                  # run time only, on purpose
            what, until = "location sharing", " (until restart; the configuration file decides after a restart)"
        self.log("warning", "settings", f"{what} {'ON' if value else 'off'} by {by}{until}")
        return self.location_policy

    def location_state(self) -> dict:
        """The switches, what is kept from before and for how long, for the settings page and the pages that show history."""
        r = self.db.one("SELECT COUNT(*) AS n, MAX(rx_time) AS t FROM positions")
        return {**self.location_policy.to_dict(), "kept_points": r["n"], "kept_until": r["t"],
                "retention_days": self.cfg.retention.positions_days,
                "notice": bool(self.db.kv_get(self.LOCATION_NOTICE_KV, False))}

    def dismiss_location_notice(self) -> None:
        self.db.kv_set(self.LOCATION_NOTICE_KV, False)

    def may_store_position(self, sid: str | None = None) -> bool:
        """May a coordinate of this station (or of this gateway) be written to disk now?"""
        st = self.stations.get(sid) if sid else None
        return self.location_policy.allows(STORE, station_allows=not st or bool(st["allow_location"]))

    def arm_tx(self, by: str):
        d = self.gate.arm(by)
        self.bus.publish("radio.arm", {"action": "arm", "by": by, **d.to_dict(), "gate": self.gate.to_dict()})
        self.log("warning" if d.allowed else "info", "tx", f"TX arm by {by}: {'armed' if d.allowed else d.reason}")
        if d.allowed:
            self.messages.kick()
        return d

    def _radio_stop(self, r: dict) -> None:
        """What the radio said to a stop request, or that it said nothing."""
        self.bus.publish("radio.stop", r)
        ok, words = r["state"] == "confirmed", stop_words(r)
        if self.db.closed or r["reason"] == "connected" and ok:
            return                                           # every new connection of a disarmed gateway begins with one
        if r["state"] != "pending":
            self.log("info" if ok else "error", "tx", f"stop ({r['reason']}): {words[0]}", r)
        if ok and self._stop_told == r["id"] and self.telegram:
            self.telegram.notify(words[1])          # the good news after "not confirmed"
        if not ok:
            self._stop_told = r["id"]

    def _permission_ended(self, why: str) -> None:
        """The permission to send is over: the radio ended it (S8-01), or a transmission ended without a word on a
        radio that would not end it itself (S8-62). Disarmed, so nothing asks for the permission again; what waits is
        held, so a new arming does not send it by itself."""
        if self.db.closed:
            return
        self.log("warning", "tx", f"the permission to send has ended ({why}): arm again when it is wanted")
        self.hold_queued()
        # also what is being handed over this moment: the stop takes it back, and it must not come back ready to go
        for table in ("messages", "voice"):
            self.db.execute(f"UPDATE {table} SET held=1 WHERE state='TRANSMITTING' AND direction='out'")
        self.disarm_tx("the radio")

    async def stop_report(self, timeout: float = 2.0) -> dict | None:
        """The radio's word on the stop that was just asked for. ``state`` is "confirmed" only when the radio said so."""
        return await self.backend.stop_settled(timeout)

    def disarm_tx(self, by: str) -> None:
        self.gate.disarm()
        self.autonomy.stop("disarmed", by=by)
        self.bus.publish("radio.arm", {"action": "disarm", "by": by, "gate": self.gate.to_dict()})
        self.log("info", "tx", f"TX disarmed by {by}")

    def set_inhibit(self, on: bool, by: str) -> None:
        self.gate.set_inhibit(on)
        if on:
            self.autonomy.stop("inhibited", by=by)
        self.db.kv_set("tx.inhibited", on)
        self.bus.publish("radio.arm", {"action": "inhibit" if on else "uninhibit", "by": by,
                                       "gate": self.gate.to_dict()})
        self.log("warning", "tx", f"TX inhibit {'ON' if on else 'off'} by {by}")

    # ---- status -------------------------------------------------------------------------------------------------
    def alerts(self) -> list[dict]:
        a = []

        def add(level, code, text):
            a.append({"level": level, "code": code, "text": text})

        st = self.backend.state
        if self.lease.active:
            add("warning", "radio_leased", f"The radio cable is released for {self.lease.info.get('owner')} ({self.lease.state})")
        elif self.sdr_released:
            add("warning", "radio", "The RSP1B is released for another program; take it back on the Radio page")
        elif st not in ("connected", "rx", "tx"):
            add("error" if st in ("unavailable", "error") else "warning", "radio",
                f"Radio {st}" + (f": {self.backend.last_error}" if self.backend.last_error else ""))
        if self.monitor and not self.monitor.ok:
            add("warning", "monitor", "Second receiver (RSP1B) " + ("released for another program" if self.monitor.released else self.monitor.backend.state)
                + "; the DM32 is not affected")
        if self.gate.inhibited:
            add("warning", "tx_inhibited", "TX inhibited")
        rs = self.backend.stop_status()
        if rs and (rs["state"] in ("unconfirmed", "not_connected") or rs["state"] == "pending" and time.time() - rs["asked_at"] > 2
                   or rs["state"] == "confirmed" and (rs["packet_until"] or 0) > time.time()):
            add("error" if rs["state"] != "confirmed" else "warning", "radio_stop", stop_words(rs)[0])
        if self.scheduler.stuck:
            add("error", "tx_stuck", f"A transmission ({self.scheduler.stuck['kind']}) did not return; TX is "
                "disarmed and blocked until it does. Check the radio; restart the service if it stays.")
        if self.recovery and self.recovery.get("previous_clean_stop") is False:
            add("warning", "unclean_stop", "The previous run did not stop cleanly (power loss or crash): "
                "check held and delivery-unknown items")
        if self.network.internet_ok is False:
            add("warning", "internet", "No Internet connection")
        if self.telegram and self.telegram.state in ("offline", "degraded"):
            add("warning", "telegram", f"Telegram {self.telegram.state}")
        held = self.messages.held_count()
        if held:
            add("warning", "held", f"{held} message(s) held after restart")
        unk = sum(self.unknown_delivery().values())
        if unk:
            add("warning", "delivery_unknown", f"{unk} item(s) with unknown delivery")
        unc = int(self.db.scalar("SELECT COUNT(*) FROM tg_outbox WHERE state='UNCERTAIN'") or 0)
        if unc:
            add("warning", "telegram_uncertain", f"{unc} Telegram send(s) uncertain")
        m = self.last_metrics
        if (m.get("disk") or {}).get("free_mb") is not None and m["disk"]["free_mb"] < self.cfg.retention.min_free_disk_mb:
            add("error", "disk", f"Low disk space: {m['disk']['free_mb']} MB free")
        if m.get("temp_c") is not None and m["temp_c"] >= 75:
            add("warning", "temperature", f"CPU temperature {m['temp_c']} °C")
        if m.get("throttled") not in (None, "0x0"):
            add("warning", "power", f"Power / throttling flags {m['throttled']}")
        for s in self.stations.list():
            if s.get("battery_pct") is not None and s["battery_pct"] < 20 and s.get("last_seen") and \
                    time.time() - s["last_seen"] < 600:
                add("info", "battery", f"{s['callsign']} battery {s['battery_pct']:.0f}%")
        if self.db.recovered_from:
            add("error", "database", "Database was recovered from corruption")
        if self.scheduler.check().reason in ("budget", "airtime_budget"):
            add("warning", "tx_budget", "Hourly TX budget used up")
        if self.autonomy.session is not None:
            left = max(0.0, self.autonomy.session["mono_end"] - self.autonomy.mono())
            add("info", "autonomy", f"Autonomous session active, {left / 3600:.1f} h left"
                + (" (simulation)" if not self.backend.physical else ""))
        q = self.messages.queue_stats()
        if q["depth"] >= max(1, q["limit"] // 2) or (q["depth"] and q["oldest_wait_s"] >= q["ttl_s"] / 2):
            add("warning", "queue_congested", f"{q['depth']} message(s) queued, the oldest for "
                f"{int(q['oldest_wait_s'] // 60)} min (they expire after {q['ttl_s'] // 60} min)")
        return a

    def status(self) -> dict:
        b = self.backend
        return {"gateway": {"name": self.cfg.gateway.name, "callsign": self.cfg.gateway.callsign,
                            "version": self.version, "started": self.started, "host": self.sysmon.host},
                "radio": {"backend": b.kind, "state": b.state, "physical": b.physical,
                          "simulated": not b.physical, "rx_only": self.cfg.rx_only, "tx": self.gate.to_dict(),
                          "tx_check": self.scheduler.check().to_dict(), "stop": b.stop_status(),
                          "on_air": self.scheduler.tx_active.ref if self.scheduler.tx_active else None,
                          "lease": {"state": self.lease.state, "owner": self.lease.info.get("owner") if self.lease.active else "gateway",
                                    "generation": self.lease.generation}},
                "hddata": {"enabled": self.cfg.hddata.enabled, "receive_only": self.hddata.receive_only},
                "monitor": {"state": self.monitor.backend.state, "released": self.monitor.released} if self.monitor else None,
                "live_voice": b.capabilities().live_voice, "live_codecs": list(b.capabilities().live_codecs), "text_max": self.messages.text_max(),
                "internet": {True: "online", False: "offline", None: "unknown"}[self.network.internet_ok],
                "telegram": (self.telegram.state if self.telegram else "disabled"),
                "telegram_simulated": bool(self.telegram and self.telegram.api.simulated),
                "location_sharing": self.cfg.location.sharing_enabled,
                "location_policy": self.location_policy.to_dict(),
                "location_notice": bool(self.db.kv_get(self.LOCATION_NOTICE_KV, False)),
                "queue": {"messages": self.messages.queue_depth(), "voice": self.voice.queue_depth(),
                          "radio": self.scheduler.depth, "held": self.messages.held_count(),
                          "detail": self.messages.queue_stats()},
                "autonomy": self._autonomy_brief(),
                "stations_active": self.stations.active_count(self.cfg.location.lost_after_s),
                "alerts": self.alerts(), "at": time.time()}

    def readiness(self) -> dict:
        """Separate answers, so that "the web page works" is never read as "the radio works", nor data from the radio as
        a station heard."""
        b = self.backend
        link = b.state in ("connected", "rx", "tx")
        data = b.data_path()
        tx_enabled = bool(self.cfg.radio.tx_enabled and not self.cfg.rx_only)
        if not tx_enabled:
            tx = {"enabled": False, "ready": False, "why": "receive-only" if self.cfg.rx_only else "radio.tx_enabled is false"}
        else:
            d = self.scheduler.check()
            tx = {"enabled": True, "ready": bool(d.allowed), "why": "" if d.allowed else f"{d.reason}: {d.detail}"}
        now = time.time()
        # the receive-only backend has a test source too: samples from it are not a radio's
        sim = not b.physical or (self.cfg.rx_only and self.cfg.radio.rsp1b.rx_source == "synthetic")
        heard = self.db.one("SELECT id, last_seen FROM stations WHERE last_seen IS NOT NULL ORDER BY last_seen DESC LIMIT 1")
        return {"ready": bool(self.running and link and data["ok"]),       # ready to RECEIVE; TX is reported on its own
                "web": {"ok": bool(self.running), "uptime_s": round(time.time() - self.started)},
                "radio": {"backend": b.kind, "state": b.state, "link_ok": link, "simulated": sim,
                          "detail": b.identity_problem() if link else str(b.health().get("last_error") or "")},
                "receive": data,
                "heard": {"station": heard["id"], "at": heard["last_seen"],
                          "age_s": round(max(0.0, now - heard["last_seen"]), 1)} if heard else None,
                "tx": tx, "at": now}

    def unknown_delivery(self) -> dict:
        """Outgoing items that may or may not have been transmitted: from a restart, a lost link or a missing receipt."""
        return {k: int(self.db.scalar(f"SELECT COUNT(*) FROM {k} WHERE state='DELIVERY_UNKNOWN'") or 0)
                for k in ("messages", "voice")}

    def _autonomy_brief(self) -> dict:
        s = self.autonomy.session
        return {"enabled": self.cfg.autonomy.enabled, "active": s is not None,
                "remaining_min": None if s is None else int(max(0.0, s["mono_end"] - self.autonomy.mono()) // 60)}

    # ---- loops -------------------------------------------------------------------------------------------------
    async def _status_loop(self) -> None:
        while True:
            await asyncio.sleep(2.0)
            s = self.status()
            cmp = {k: v for k, v in s.items() if k != "at"}
            # the queue's age ticks every second: publish it with the next real change, or once a minute
            cmp["queue"] = {**s["queue"], "detail": {**s["queue"]["detail"],
                                                     "oldest_wait_s": int(s["queue"]["detail"]["oldest_wait_s"] // 60)}}
            cmp["radio"] = {k: v for k, v in s["radio"]["tx"].items() if k != "arm_remaining_s"} | \
                {"state": s["radio"]["state"], "stop": s["radio"]["stop"], "on_air": s["radio"]["on_air"],
                 "lease": s["radio"]["lease"]}
            if cmp != self._last_status:
                self._last_status = cmp
                self.bus.publish("status", s)

    async def _metrics_loop(self) -> None:
        self.sysmon.sample()
        while True:
            await asyncio.sleep(10.0)
            m = await asyncio.to_thread(self.sysmon.sample)
            m["db_mb"] = round(self.db.size_mb(), 2)
            try:
                self.rc23.tick()                 # RC2.3 C3: stale-position alerts (local, mock-only)
            except Exception:  # noqa: BLE001
                pass
            m["queue_depth"] = self.messages.queue_depth() + self.voice.queue_depth()
            m["ws_subscribers"] = self.bus.subscribers
            self.last_metrics = m
            self.db.insert("metrics", {"at": m["at"], "cpu_pct": m["cpu_pct"], "mem_pct": m["mem_used_pct"],
                                       "temp_c": m["temp_c"], "disk_free_mb": (m["disk"] or {}).get("free_mb"),
                                       "rss_mb": m["rss_mb"], "db_mb": m["db_mb"],
                                       "queue_depth": m["queue_depth"]}, or_ignore=True)
            self.bus.publish("system.metrics", m)

    async def _maintenance_loop(self) -> None:
        while True:
            await asyncio.sleep(60.0)
            try:
                await asyncio.to_thread(self.retention)
            except Exception as e:  # noqa: BLE001
                self.log("error", "retention", repr(e))

    def retention(self, now: float | None = None) -> dict:
        r = self.cfg.retention
        now = now or time.time()
        day = 86400
        out = {}
        out["messages"] = self.db.execute("DELETE FROM messages WHERE created_at < ? AND state IN "
                                          "('RECEIVED','TRANSMITTED','ACKNOWLEDGED','FAILED','EXPIRED','CANCELLED')",
                                          (now - r.messages_days * day,)).rowcount
        self.db.execute("DELETE FROM message_log WHERE message_id NOT IN (SELECT id FROM messages)")
        # what was stored before the four switches is kept until a person deletes it (C13 rule 4)
        since = self.db.kv_get(self.LOCATION_SINCE_KV)
        since = now if since is None else since
        kept = self.db.kv_get(self.LOCATION_KEPT_KV) or {}
        first = kept.get("positions", 0)
        out["positions"] = self.db.execute("DELETE FROM positions WHERE rx_time < ? AND rx_time >= ? AND id > ?",
                                           (now - r.positions_days * day, since, first)).rowcount
        # RC2.3 C3: the raw v1 / D1 / DT1 reports follow the positions' retention (they are its source records)
        out["rc23_reports"] = self.db.execute("DELETE FROM rc23_reports WHERE rx_time < ? AND rx_time >= ? AND id > ?",
                                              (now - r.positions_days * day, since, kept.get("rc23_reports", 0))).rowcount
        out["events"] = self.db.execute("DELETE FROM events WHERE at < ?", (now - r.events_days * day,)).rowcount
        self.db.execute("DELETE FROM metrics WHERE at < ?", (now - 7 * day,))
        self.db.execute("DELETE FROM connectivity WHERE at < ?", (now - 7 * day,))
        self.db.execute("DELETE FROM tx_log WHERE at < ?", (now - 2 * day,))
        self.db.execute("DELETE FROM tg_outbox WHERE updated_at < ? AND state IN ('SENT','FAILED','UNCERTAIN','EXPIRED')",
                        (now - 7 * day,))
        self.db.execute("DELETE FROM kv WHERE key LIKE 'tgabout:%' AND substr(key, 9) NOT IN (SELECT id FROM tg_outbox)")
        self.db.execute("DELETE FROM kv WHERE key LIKE 'tgpos:%' AND substr(key, 7) NOT IN (SELECT id FROM tg_outbox)")
        old = self.db.all("SELECT id, ogg_path, c2_path FROM voice WHERE created_at < ? AND state NOT IN "
                          "('QUEUED','TRANSMITTING','CONVERTING')", (now - r.voice_days * day,))
        for v in old:
            for p in (v["ogg_path"], v["c2_path"]):
                if p and os.path.exists(p):
                    os.remove(p)
            self.db.execute("DELETE FROM voice WHERE id=?", (v["id"],))
        out["voice"] = len(old)
        # size cap: the oldest positions go first (the bulk of the data)
        trimmed = 0
        while self.db.used_mb() > r.max_db_mb and trimmed < 20:
            # never the last day's, and never all: a history that ends today is worth more than a file below its cap
            left = self.db.scalar("SELECT COUNT(*) FROM positions WHERE rx_time >= ? AND id > ?", (since, first)) or 0
            n = self.db.execute("DELETE FROM positions WHERE id IN (SELECT id FROM positions WHERE rx_time < ? AND rx_time >= ?"
                                " AND id > ? ORDER BY rx_time LIMIT ?)", (now - day, since, first, min(5000, max(0, left - 1000)))).rowcount
            self.db.checkpoint()
            trimmed += 1
            if not n:
                break
        out["size_trims"] = trimmed
        return out

    # ---- logging ------------------------------------------------------------------------------------------------
    def log(self, level: str, kind: str, message: str, data: dict | None = None) -> None:
        import json
        from ..security import redact, redact_location
        data = redact(data or {})
        if not self.location_policy.store_history:           # nothing on disk or in the journal holds a coordinate
            data, message = redact_location(data), redact_location(message)
        self.db.insert("events", {"at": time.time(), "level": level, "kind": kind, "message": redact(message)[:500],
                                  "data": json.dumps(data, default=str)[:4000]})
        if level in ("warning", "error"):
            self.bus.publish("log", {"level": level, "kind": kind, "message": message})
        import logging
        logging.getLogger("m17link_vgw").log({"info": 20, "warning": 30, "error": 40}.get(level, 20),
                                             "%s: %s", kind, redact(message))

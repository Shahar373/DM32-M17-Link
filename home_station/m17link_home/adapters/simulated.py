# SPDX-License-Identifier: MIT
"""A SIMULATED receiver for development and the offline demo. It never opens a device, a serial port or a socket.

It plays the receiver worker's part with the real SDR receiver components where they need no hardware:
* m17link_sdr.session.SessionLog writes the session log (the same events.jsonl the real worker writes);
* m17link_sdr.bridge.Bridge applies the real forwarding policy (allow-list; non-LIVE messages only to a mock) and
  sends to m17link_sdr.telegram.MockBotApi, which keeps everything in memory;
* the heartbeat file has the worker's format.
So the home station ingests it through the same SdrSessionAdapter as a real receiver. Every message is labelled
SIMULATED, every device name says SIMULATED, and the heartbeat says simulated = true.

Scenario controls (the demo and the tests use them): disconnect / reconnect the receiver, a Telegram outage (network
errors) or timeouts (uncertain outcome), a burst of messages (database growth), a clean restart, and a crash (the
session ends without SESSION_END, so its queued messages become `interrupted`).
"""
from __future__ import annotations

import itertools
import json
import os
import random
import threading
import time
import types
import uuid

STATIONS = [("SIM1ALFA", "Alfa"), ("SIM2BRVO", "Bravo"), ("SIM3CHRL", "Charlie"), ("SIM4DLTA", "Delta"),
            ("SIM5ECHO", "Echo")]
UNAUTHORIZED = "SIM9XRAY"               # heard but not on the allow-list: never forwarded
TEXTS = ["QSL, signal good here", "שלום, מה שלומך?", "Battery 78%, all fine", "בדיקה 1 2 3", "On my way home",
         "הגעתי הביתה בשלום", "Net check-in, nothing to report", "האות חזק וברור", "Weather: clear, 21C",
         "תודה על הקשר, 73", "Testing the M17 link", "האם אתה שומע אותי?"]


class SimMockApi:
    """MockBotApi with an outage switch, timeouts and a send delay (offline)."""

    def __new__(cls, chat_id: int, delay_s: float = 0.15):
        from m17link_sdr.telegram import MockBotApi, TelegramError

        class _Api(MockBotApi):
            def __init__(self):
                super().__init__(chat_ids=(chat_id,))
                self.outage = False
                self.timeouts = 0
                self.delay_s = delay_s

            def send_message(self, chat_id, text):
                time.sleep(self.delay_s)
                if self.outage:
                    self.calls += 1
                    raise TelegramError("network", "Telegram sendMessage: network error (SIMULATED outage)")
                if self.timeouts > 0:
                    self.timeouts -= 1
                    self.fail.append(TelegramError("timeout", "Telegram sendMessage: no answer within the time limit "
                                                              "(SIMULATED)"))
                out = super().send_message(chat_id, text)
                del self.sent[:-500]             # bounded: the demo runs for hours
                return out
        return _Api()


class SimulatedReceiver:
    def __init__(self, sessions_dir: str, status_file: str, *, seed: int = 1, msgs_per_min: float = 6.0,
                 telegram: bool = True, chat_id: int = 424242):
        from m17link_sdr import config as SC
        self.sessions_dir, self.status_file = sessions_dir, status_file
        self.rng = random.Random(seed)
        self.rate = msgs_per_min
        cfg = SC.Config()
        cfg.receiver.source = "synthetic"
        cfg.receiver.receiver_name = "Simulated RSP1A (SIMULATED)"
        cfg.receiver.channel_hz = 433_475_000.0
        cfg.filters.allowed_sources = [c for c, _ in STATIONS]
        cfg.telegram.enabled = telegram
        cfg.telegram.chat_id = chat_id
        cfg.telegram.queue_max = 200
        self.cfg = cfg
        self.api = SimMockApi(chat_id) if telegram else None
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.log = None
        self.gate = None                       # positions.Gate, from the station
        self.bridge = None
        self.connected = True
        self.state = "stopped"
        self.started = time.time()
        self.restarts = 0
        self.stages = {k: 0 for k in ("iq_blocks", "rf_detected", "m17_sync", "lsf_valid", "crc_valid", "crc_fail",
                                      "message_decoded", "duplicates", "discontinuities")}
        self.samples = 0
        self.last_message = None
        self._n = itertools.count(1)
        self._burst = 0

    # ---- lifecycle ----------------------------------------------------------------------------------------------
    def start(self) -> None:
        from m17link_sdr.bridge import Bridge
        from m17link_sdr.session import SessionLog
        with self.lock:
            if self.thread and self.thread.is_alive():
                return
            self.stop_event.clear()
            self.log = SessionLog(self.sessions_dir, "SIMULATED", self.cfg.public(),
                                  {"kind": "simulated", "device": "Simulated RSP1A (SIMULATED)"})
            if self.gate is not None:
                self.gate.wrap(self.log)
            self.bridge = Bridge(self.cfg, self.api, log=self.log, source_kind="simulated",
                                 device="Simulated RSP1A (SIMULATED)", backoff_max_s=8.0)
            self.log.event("DEVICE", device="Simulated RSP1A (SIMULATED)", serial="SIM-0001", source="simulated",
                           rate=250000.0, centre_hz=433_425_000.0)
            self.state = "receiving" if self.connected else "waiting_for_receiver"
            self.thread = threading.Thread(target=self._run, name="simulated-receiver", daemon=True)
            self.thread.start()

    def stop(self, *, clean: bool = True) -> None:
        """clean=False is a crash: no drain, no SESSION_END (like SIGKILL or a power cut)."""
        with self.lock:
            self.stop_event.set()
            t = self.thread
        if t:
            t.join(5)
        with self.lock:
            if self.bridge is not None:
                if clean:
                    self.bridge.drain(3.0)
                    left = self.bridge.stop()
                    self.log.close({"status": self.receiver_status(), "not_forwarded": [
                        {"id": m.id, "src": m.src, "text": m.text} for m in left]})
                else:
                    self.bridge._stop.set()          # the sender thread ends; nothing more is written
                    self.bridge._wake.set()
                    with self.log._lock:
                        self.log._ev.close()
                        self.log._msgs_f.close()
            self.bridge = None
            self.thread = None
            self.state = "stopped" if clean else "crashed"
            self._write_heartbeat(final=True)

    def restart(self, *, clean: bool = True) -> None:
        self.stop(clean=clean)
        self.restarts += 1
        time.sleep(0.2)
        self.start()

    # ---- scenario controls --------------------------------------------------------------------------------------
    def disconnect(self) -> None:
        with self.lock:
            if self.connected and self.log:
                self.connected = False
                self.state = "waiting_for_receiver"
                self.log.event("SOURCE_ERROR", status="NO_DEVICE", error="SIMULATED: USB receiver unplugged")
                self.log.event("DEVICE_LOST", device="Simulated RSP1A (SIMULATED)",
                               error="SIMULATED: USB receiver unplugged", retry_s=5.0)
                self.stages["discontinuities"] += 1

    def reconnect(self) -> None:
        with self.lock:
            if not self.connected and self.log:
                self.connected = True
                self.state = "receiving"
                self.log.event("DEVICE_RECONNECTED", device="Simulated RSP1A (SIMULATED)", serial="SIM-0001",
                               rate=250000.0, centre_hz=433_425_000.0, after_s=5.0)

    def telegram_outage(self, on: bool) -> None:
        if self.api is not None:
            self.api.outage = on

    def telegram_timeouts(self, n: int) -> None:
        if self.api is not None:
            self.api.timeouts += n

    def burst(self, n: int) -> None:
        with self.lock:
            self._burst += n

    # ---- the loop -----------------------------------------------------------------------------------------------
    def _run(self) -> None:
        next_msg = time.time() + 1.0
        next_beat = 0.0
        while not self.stop_event.is_set():
            now = time.time()
            with self.lock:
                if self.connected:
                    self.stages["iq_blocks"] += 4
                    self.samples += 250_000 // 4
                n = 0
                if self.connected and (self._burst or now >= next_msg):
                    n = min(self._burst, 50) if self._burst else 1
                    self._burst -= min(self._burst, 50)
                    next_msg = now + self.rng.expovariate(self.rate / 60.0) if self.rate > 0 else now + 3600
                for _ in range(n):
                    self._emit()
            if now >= next_beat:
                next_beat = now + 1.0
                self._write_heartbeat()
            self.stop_event.wait(0.25)

    def _emit(self) -> None:
        r = self.rng.random()
        if r < 0.07:
            call = UNAUTHORIZED
        else:
            call = self.rng.choice(STATIONS)[0]
        text = self.rng.choice(TEXTS)
        n = next(self._n)
        if self.rng.random() < 0.15:
            text = f"{text} #{n}"
        kind = self.rng.choice(["sms", "sms", "vd_packet", "vd_stream"])
        t = time.time()
        lvl = round(self.rng.uniform(-62, -28), 1)
        m = types.SimpleNamespace(
            id=uuid.uuid4().hex[:12], kind=kind, src=call, dst="@ALL" if kind == "sms" else "SIM0HOME", can=0,
            text=text, payload_hex="", label="SIMULATED", t_wall=t, block_wall=t - 0.02, sample=0, level_dbfs=lvl,
            above_floor_db=round(lvl + 95, 1), vd_id=n if kind != "sms" else None, vd_ack_requested=False,
            crc="valid", frequency_hz=433_475_000.0)
        for k in ("rf_detected", "m17_sync", "lsf_valid", "crc_valid", "message_decoded"):
            self.stages[k] += 1
        if self.rng.random() < 0.1:
            self.stages["crc_fail"] += 1
        self.last_message = m
        self.log.message(m)
        self.bridge.offer(m)
        if call != UNAUTHORIZED and self.rng.random() < 0.3:
            self._emit_location(call, n, t)

    def _emit_location(self, call: str, n: int, t: float) -> None:
        """A SYNTHETIC position report (Phase 16), written as the SDR receiver writes one: a LOCATION session event
        carrying an m17link.location.v1 event. Synthetic coordinates around a fixed demo point, never real ones."""
        from m17link import location as L
        i = [c for c, _ in STATIONS].index(call)
        lat = 31.20 + 0.05 * i + self.rng.uniform(-0.004, 0.004)
        lon = 34.60 + 0.04 * i + self.rng.uniform(-0.004, 0.004)
        loc = {"latitude": round(lat, 5), "longitude": round(lon, 5), "altitude_m": None, "fix_time": None,
               "position_source": None, "fix_dimension": None, "version": 1}
        ev = L.vd_location_event(loc, callsign=call, source="home-sim", received_time=t,
                                 receiver_id="Simulated RSP1A", frequency_hz=433_475_000, message_id=n,
                                 simulation=True)
        self.stages["location_decoded"] = self.stages.get("location_decoded", 0) + 1
        self.log.event("LOCATION", loc_id=f"sim-{n}", kind="vd_packet", src=call, protocol=ev["protocol"],
                       vd_id=n, label="SIMULATED", latitude=loc["latitude"], longitude=loc["longitude"],
                       fix_time=None, position_source=None, validity=None, location_v1=ev)

    # ---- status -------------------------------------------------------------------------------------------------
    def receiver_status(self) -> dict:
        m = self.last_message
        st = "PACKET_VALID" if (m and time.time() - m.t_wall < 60 and self.connected) else (
            "NO_M17_SYNC" if self.connected else "NO_DEVICE")
        return {"status": st, "error": "" if self.connected else "SIMULATED: USB receiver unplugged",
                "label": "SIMULATED", "source": "simulated", "device": "Simulated RSP1A (SIMULATED)",
                "serial": "SIM-0001", "caps": {}, "channel_hz": 433_475_000.0, "centre_hz": 433_425_000.0,
                "rate": 250000.0, "measured_rate": 250000.0 if self.connected else 0.0, "iq_samples": self.samples,
                "overflows": 0, "gaps": self.stages["discontinuities"], "duplicate_buffers": 0, "overload_reports": 0,
                "level_dbfs": m.level_dbfs if m else None, "above_floor_db": m.above_floor_db if m else None,
                "stages": dict(self.stages), "reject_reasons": {},
                "last_message": {"src": m.src, "dst": m.dst, "text": m.text, "t": m.t_wall, "kind": m.kind} if m else None,
                "telegram": self.bridge.status() if self.bridge else {"state": "TELEGRAM_DISABLED"},
                "uptime_s": round(time.time() - self.started, 1), "notes": ["SIMULATED receiver: no hardware"]}

    def _write_heartbeat(self, final: bool = False) -> None:
        from ..receiver_worker import telegram_public, write_json_atomic
        tgp = telegram_public(self.cfg, "mock")
        hb = {"written": time.time(), "worker": {
            "pid": os.getpid(), "version": "simulated", "state": self.state, "detail": "SIMULATED receiver",
            "started": self.started, "restarts": self.restarts, "lock": "simulated",
            "session": self.log.id if self.log else None, "source": "simulated", "telegram_config": tgp,
            "simulated": True}, "receiver": self.receiver_status()}
        try:
            write_json_atomic(self.status_file, hb)
        except OSError:
            pass

    def snapshot(self) -> dict:
        return {"connected": self.connected, "state": self.state, "telegram_outage": bool(self.api and self.api.outage),
                "telegram_sent": len(self.api.sent) if self.api else 0, "restarts": self.restarts}


def dump(obj) -> str:  # pragma: no cover - debugging aid
    return json.dumps(obj, default=str, ensure_ascii=False)

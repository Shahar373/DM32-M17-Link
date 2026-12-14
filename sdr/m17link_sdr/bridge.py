# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Receive-only Telegram bridge: decoded messages -> policy -> bounded queue -> Telegram notification.

Event names (brief A4), each written to the session log with the message id:
  MESSAGE_DECODED (decoder.py), MESSAGE_ACCEPTED / MESSAGE_FILTERED, TELEGRAM_QUEUED, TELEGRAM_API_ACCEPTED,
  TELEGRAM_RETRY, TELEGRAM_UNCERTAIN, TELEGRAM_FAILED.
TELEGRAM_API_ACCEPTED means Telegram's API answered ok; it does not mean anyone read the notification. Nothing here
sends anything over the air: the SDR receiver never acknowledges, never sends a receipt, never transmits.

Policy (all must hold): forwarding enabled; the message is LIVE (SYNTHETIC and REPLAY messages only ever go to the
offline mock, never to a real bot); its source is in [filters] allowed_sources; its destination and CAN pass the
optional filters. A full queue or a failing Telegram never drops an accepted message silently: it is kept, retried,
and anything still unsent at exit is listed in the session log and the summary.
"""
from __future__ import annotations

import collections
import datetime
import threading
import time

from .telegram import TelegramError

FORMAT_NAMES = {"sms": "M17 SMS packet", "vd_packet": "M17Link VD (packet)", "vd_stream": "M17Link VD (1600 stream)"}
CRC_NAMES = {"sms": "Valid (M17 packet CRC-16)", "vd_packet": "Valid (M17 packet CRC-16 and VD CRC-16)",
             "vd_stream": "Valid (VD CRC-16)"}
TELEGRAM_DISABLED, TELEGRAM_READY, TELEGRAM_ERROR, TELEGRAM_SENDING = (
    "TELEGRAM_DISABLED", "TELEGRAM_READY", "TELEGRAM_ERROR", "TELEGRAM_SENDING")


SOURCE_NAMES = {"sdrconnect": "SDRconnect", "soapy": "SoapySDR", "file": "file", "synthetic": "synthetic"}


FORMATS = ("detailed", "compact")


def format_compact(m) -> str:
    """COMPACT (Phase 12.4): who, to whom, when, where, then the text. The level stays marked uncalibrated; a
    message that is not from the air says so in its first line."""
    ts = datetime.datetime.fromtimestamp(m.t_wall).astimezone().strftime("%H:%M:%S")
    head = "📻" if m.label == "LIVE" else f"🧪 {m.label}"
    meta = [ts]
    if m.frequency_hz:
        meta.append(f"{m.frequency_hz / 1e6:.4f} MHz")
    if m.level_dbfs is not None:
        meta.append(f"{m.level_dbfs:.0f} dBFS uncal.")
    return f"{head} {m.src} → {m.dst}\n{' · '.join(meta)}\n{m.text}"


def format_notification(m, receiver_name: str, source_kind: str = "", device: str = "", fmt: str = "detailed") -> str:
    if fmt == "compact":
        return format_compact(m)
    ts = datetime.datetime.fromtimestamp(m.t_wall).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
    freq = f"{m.frequency_hz / 1e6:.6f} MHz" if m.frequency_hz else "not known"
    if m.level_dbfs is not None:
        sig = f"{m.level_dbfs:.1f} dBFS (uncalibrated SDR level"
        sig += f", {m.above_floor_db:.0f} dB above the band median)" if m.above_floor_db is not None else ")"
    else:
        sig = "not measured"
    # the receiver that actually delivered the IQ (as SDRconnect / SoapySDR name it), with the operator's label
    if device and receiver_name and receiver_name != device:
        rx = f"{receiver_name} ({device})"
    else:
        rx = device or receiver_name or "SDR receiver"
    rx += f" via {SOURCE_NAMES.get(source_kind, source_kind)}" if source_kind else ""
    head = "📻 M17LINK — New message" if m.label == "LIVE" else f"🧪 M17LINK — {m.label} message (not from the air)"
    lines = [head, "", f"From: {m.src}", f"To: {m.dst}", f"Receiver: {rx}", f"Time: {ts}", f"Frequency: {freq}",
             f"Signal: {sig}", f"CRC: {CRC_NAMES.get(m.kind, 'Valid')}", f"Format: {FORMAT_NAMES.get(m.kind, m.kind)}",
             f"CAN: {m.can}", "", m.text]
    return "\n".join(lines)


class Bridge:
    def __init__(self, cfg, api=None, *, log=None, source_kind: str = "", device: str = "", start: bool = True,
                 backoff_max_s: float = 60.0):
        self.cfg, self.api, self.log, self.source_kind = cfg, api, log, source_kind
        self.device = device              # updated by the runner when the receiver changes
        self.allow_src = {s.upper() for s in cfg.filters.allowed_sources}
        self.allow_dst = {s.upper() for s in cfg.filters.allowed_destinations}
        self.allow_can = set(cfg.filters.allowed_can)
        self.enabled = bool(cfg.telegram.enabled and api is not None and cfg.telegram.chat_id)
        self.chat_id = cfg.telegram.chat_id
        self.q: collections.deque = collections.deque()
        self.qmax = cfg.telegram.queue_max
        self.overflow: list = []          # accepted, but the queue was full: kept, sent when room frees up
        self.c = {"accepted": 0, "filtered": 0, "queued": 0, "api_accepted": 0, "retries": 0, "uncertain": 0,
                  "failed_attempts": 0, "queue_full": 0}
        self.filter_reasons: dict[str, int] = {}
        self.last_error = ""
        self.last_ok: float | None = None
        self.state = TELEGRAM_READY if self.enabled else TELEGRAM_DISABLED
        self.sent_log: list[dict] = []    # (bounded) what was forwarded, for the summary
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self.backoff_max = backoff_max_s
        self._t = None
        if self.enabled and start:
            self._t = threading.Thread(target=self._run, name="m17link-telegram", daemon=True)
            self._t.start()

    def _ev(self, name: str, m=None, **kw) -> None:
        if self.log:
            self.log.event(name, msg_id=getattr(m, "id", None), **kw)

    # ---- policy -----------------------------------------------------------------------------------------------
    def check(self, m) -> str | None:
        """None if the message may be forwarded, else why not."""
        if not self.cfg.telegram.enabled:
            return "forwarding is disabled"
        if m.label != "LIVE" and not getattr(self.api, "simulated", False):
            return f"{m.label} messages are never sent to a real Telegram chat"
        if not self.allow_src:
            return "no allowed source callsigns configured"
        if m.src.upper() not in self.allow_src:
            return f"source {m.src} is not in allowed_sources"
        if self.allow_dst and m.dst.upper() not in self.allow_dst:
            return f"destination {m.dst} is not in allowed_destinations"
        if self.allow_can and m.can not in self.allow_can:
            return f"CAN {m.can} is not in allowed_can"
        return None

    def offer(self, m) -> bool:
        why = self.check(m)
        if why is not None:
            self.c["filtered"] += 1
            self.filter_reasons[why] = self.filter_reasons.get(why, 0) + 1
            self._ev("MESSAGE_FILTERED", m, reason=why)
            return False
        self.c["accepted"] += 1
        self._ev("MESSAGE_ACCEPTED", m)
        if not self.enabled:
            return True
        with self._lock:
            if len(self.q) >= self.qmax:
                self.c["queue_full"] += 1
                self.overflow.append(m)       # kept, not dropped
                self._ev("TELEGRAM_FAILED", m, reason="queue full: kept and sent when room frees up")
            else:
                self.q.append({"m": m, "attempts": 0, "uncertain": False})
                self.c["queued"] += 1
                self._ev("TELEGRAM_QUEUED", m)
        self._wake.set()
        return True

    # ---- sending ----------------------------------------------------------------------------------------------
    def pending(self) -> int:
        with self._lock:
            return len(self.q) + len(self.overflow)

    def _run(self):
        delay = 0.0
        while not self._stop.is_set():
            if delay:
                self._wake.wait(delay)
                self._wake.clear()
                delay = 0.0
            with self._lock:
                item = self.q[0] if self.q else None
            if item is None:
                self._wake.wait(1.0)
                self._wake.clear()
                continue
            delay = self.send_one(item)

    def send_one(self, item) -> float:
        """One attempt for the head of the queue; returns how long to wait before the next attempt."""
        m = item["m"]
        text = format_notification(m, self.cfg.receiver.receiver_name, self.source_kind, self.device,
                                   getattr(self.cfg.telegram, "format", "detailed"))
        if item["uncertain"]:
            text = "⚠️ Possible repeat: the previous attempt's result is unknown.\n" + text
        item["attempts"] += 1
        self.state = TELEGRAM_SENDING
        try:
            r = self.api.send_message(self.chat_id, text)
        except TelegramError as e:
            self.c["failed_attempts"] += 1
            self.last_error = str(e)
            self.state = TELEGRAM_ERROR
            if e.kind == "timeout":
                item["uncertain"] = True
                self.c["uncertain"] += 1
                self._ev("TELEGRAM_UNCERTAIN", m, error=str(e), attempt=item["attempts"])
            else:
                self._ev("TELEGRAM_FAILED", m, error=str(e), kind=e.kind, attempt=item["attempts"])
            self.c["retries"] += 1
            if e.kind == "rate_limited" and e.retry_after:
                return min(float(e.retry_after) + 0.5, 3600.0)
            return min(self.backoff_max, 2.0 ** min(item["attempts"], 6))
        with self._lock:
            if self.q and self.q[0] is item:
                self.q.popleft()
            if self.overflow and len(self.q) < self.qmax:
                self.q.append({"m": self.overflow.pop(0), "attempts": 0, "uncertain": False})
                self.c["queued"] += 1
        self.c["api_accepted"] += 1
        self.last_ok = time.time()
        self.state = TELEGRAM_READY
        self.sent_log.append({"id": m.id, "text": m.text, "src": m.src, "t_decoded": m.t_wall,
                              "t_telegram": self.last_ok, "telegram_message_id": (r or {}).get("message_id")})
        del self.sent_log[:-1000]
        self._ev("TELEGRAM_API_ACCEPTED", m, attempt=item["attempts"], latency_s=round(self.last_ok - m.t_wall, 3))
        return 0.0

    def drain(self, timeout: float) -> bool:
        """Wait until everything accepted was handed to Telegram, up to timeout; True if nothing is left."""
        end = time.time() + timeout
        while time.time() < end:
            if self.pending() == 0:
                return True
            self._wake.set()
            time.sleep(0.05)
        return self.pending() == 0

    def stop(self) -> list:
        """Stop the sender; returns the messages never handed to Telegram (also logged)."""
        self._stop.set()
        self._wake.set()
        if self._t:
            self._t.join(timeout=5)
        with self._lock:
            left = [i["m"] for i in self.q] + list(self.overflow)
        for m in left:
            self._ev("TELEGRAM_FAILED", m, reason="not sent before the receiver stopped (kept in this log)",
                     text=m.text, src=m.src)
        return left

    def status(self) -> dict:
        return {"state": self.state, "enabled": self.enabled, "chat_configured": bool(self.chat_id),
                "pending": self.pending(), "last_error": self.last_error, "last_ok": self.last_ok, **self.c,
                "filter_reasons": dict(self.filter_reasons)}

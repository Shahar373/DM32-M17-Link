# SPDX-License-Identifier: MIT
"""The receiver worker: the existing SDR receiver (sdr/m17link_sdr) run as a long-lived service. Profile A.

It adds nothing to the signal path. It uses the receiver's public pieces unchanged: config.load/validate,
runner.make_source, runner.ReceiverRun (decoder, session log, Telegram bridge with its allow-list and LIVE-only
policy) and telegram.BotApi. What it adds is what a service needs:

* one owner per receiver: a device lock (locks.py) taken before the receiver is opened; a second worker, or a
  second configuration naming the same receiver, refuses to start (exit 75, systemd retries later);
* start without a receiver: NO_DEVICE is a state, not a crash; the worker retries with a growing delay (5 s .. 60 s)
  and keeps its heartbeat, so the dashboard shows "no receiver" instead of a restart loop;
* a heartbeat file (atomic JSON, every second) with the receiver's status and the worker's state, read by the home
  station; WATCHDOG=1 to systemd while the loop is alive;
* a graceful stop on SIGTERM: ReceiverRun.close() drains the Telegram queue for up to 5 s, then the session log is
  closed with SESSION_END listing anything not forwarded.

It never transmits: the SDR receiver package has no transmit path (see sdr/m17link_sdr/__init__.py).
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import threading
import time

from . import __version__
from . import config as HC
from .locks import DeviceBusy, DeviceLock, key_for
from .positions import Gate

EX_CONFIG, EX_TEMPFAIL = 78, 75
LOOP_STALL_S = 20.0          # the receive loop must come round this often, or systemd's watchdog is not fed
TRIM_EVERY_S = 60.0


def _malloc_trim():
    """glibc's malloc_trim, or None. The receive path allocates large short-lived numpy arrays. glibc keeps the
    freed memory, so RSS climbs to a plateau far above what is in use: measured 172 MB -> 68 MB after a trim,
    with Python's own heap flat (docs/home-station/PERFORMANCE.md). Returning it periodically keeps RSS honest."""
    try:
        import ctypes
        import ctypes.util
        name = ctypes.util.find_library("c")
        if not name:
            return None
        fn = ctypes.CDLL(name).malloc_trim
        fn.argtypes, fn.restype = [ctypes.c_size_t], ctypes.c_int
        return fn
    except (OSError, AttributeError):          # not glibc (musl, macOS): nothing to do
        return None


def write_json_atomic(path: str, obj: dict) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, default=str)
    os.replace(tmp, path)


def sd_notify(msg: str) -> None:
    try:
        from m17link_gateway.cli import sd_notify as _n      # the gateway's dependency-free implementation
    except ImportError:  # pragma: no cover
        return
    _n(msg)


def telegram_public(cfg, mode: str) -> dict:
    """What the dashboard may know about the receiver's Telegram setup: never the token or its path, nor the chat."""
    t = cfg.telegram
    out = {"enabled": bool(t.enabled), "mode": mode, "chat_configured": bool(t.chat_id),
           "token_file_set": bool(t.token_file), "queue_max": t.queue_max,
           "allowed_sources": len(cfg.filters.allowed_sources), "problems": []}
    if t.enabled and t.token_file and mode == "bot":
        try:
            from m17link_sdr.config import token_file_problems
            out["problems"] = token_file_problems(t.token_file)    # permissions only; the token is not read here
        except Exception as e:  # noqa: BLE001
            out["problems"] = [type(e).__name__]
    if t.enabled and not cfg.filters.allowed_sources:
        out["problems"].append("no allowed source callsigns: nothing will be forwarded")
    return out


class Worker:
    def __init__(self, home: HC.Config, sdr_cfg, api, *, mode: str, backoff_min: float = 5.0,
                 backoff_max: float = 60.0, status_interval: float = 1.0):
        self.home, self.cfg, self.api, self.mode = home, sdr_cfg, api, mode
        self.stop_event = threading.Event()
        self.state, self.detail = "starting", ""
        self.restarts = 0
        self.started = time.time()
        self.run = None
        self.backoff_min, self.backoff_max = backoff_min, backoff_max
        self.status_interval = status_interval
        self.alive_until = time.monotonic() + LOOP_STALL_S   # moved forward by the receive loop as it progresses
        self._trim = _malloc_trim()
        self._next_trim = time.monotonic() + TRIM_EVERY_S
        r = sdr_cfg.receiver
        self.lock = DeviceLock(home.run_dir(), key_for(r.source, host=r.host, port=r.port, args=r.soapy_args,
                                                       serial=r.device_serial, name=r.device_name),
                               "m17link-home-receiver")
        self.tg_public = telegram_public(sdr_cfg, mode)
        self.gate = Gate(home)                 # storing off: no coordinate in the session log

    # ---- heartbeat ----------------------------------------------------------------------------------------------
    def heartbeat(self) -> dict:
        rx = None
        if self.run is not None:
            try:
                rx = self.run.status()
            except Exception as e:  # noqa: BLE001 - a status read must never stop the worker
                rx = {"status": "UNKNOWN", "error": type(e).__name__}
        hb = {"written": time.time(), "worker": {
            "pid": os.getpid(), "version": __version__, "state": self.state, "detail": self.detail,
            "started": self.started, "restarts": self.restarts, "lock": self.lock.key,
            "session": getattr(getattr(self.run, "log", None), "id", None), "source": self.cfg.receiver.source,
            "telegram_config": self.tg_public, "simulated": self.cfg.receiver.source in ("synthetic", "file")},
            "receiver": rx, **self.gate.for_heartbeat()}
        return hb

    def _beat(self) -> None:
        while not self.stop_event.wait(self.status_interval):
            try:
                write_json_atomic(self.home.status_file(), self.heartbeat())
            except OSError:
                pass
            now = time.monotonic()
            if now < self.alive_until:             # a hung receive loop stops the feed; systemd then restarts us
                sd_notify("WATCHDOG=1")
            if self._trim is not None and now >= self._next_trim:
                self._next_trim = now + TRIM_EVERY_S
                self._trim(0)

    def _alive(self, for_s: float = 0.0) -> None:
        self.alive_until = time.monotonic() + LOOP_STALL_S + for_s

    # ---- the loop -----------------------------------------------------------------------------------------------
    def serve(self, *, seconds: float = 0, source_factory=None) -> int:
        from m17link_sdr import sources
        from m17link_sdr.runner import ReceiverRun, make_source
        try:
            self.lock.acquire()
        except DeviceBusy as e:
            self.state, self.detail = "stopped", str(e)
            write_json_atomic(self.home.status_file(), self.heartbeat())
            print(f"DEVICE_BUSY: {e}", flush=True)
            return EX_TEMPFAIL
        beat = threading.Thread(target=self._beat, name="heartbeat", daemon=True)
        beat.start()
        sd_notify("READY=1")
        end = time.time() + seconds if seconds else None
        delay = self.backoff_min
        try:
            while not self.stop_event.is_set() and (end is None or time.time() < end):
                src = source_factory() if source_factory else make_source(self.cfg)
                self.run = ReceiverRun(self.cfg, src, self.api, log_root=self.home.sessions_dir())
                self._alive(30.0)                  # opening a source (SDRconnect, Soapy) may take a while
                try:
                    self.run.open()
                except sources.SourceError as e:
                    self.state, self.detail = "waiting_for_receiver", f"{e.status}: {e}"
                    print(f"{e.status}: {e} (retry in {delay:.0f} s)", flush=True)
                    self._alive(delay)
                    self.stop_event.wait(delay)
                    delay = min(self.backoff_max, delay * 2)
                    continue
                self.gate.wrap(self.run.log)
                delay = self.backoff_min
                self.state, self.detail = "receiving", ""
                print(f"receiving: {src.kind} {src.device or ''} session {self.run.log.id}", flush=True)
                ok = True
                while not self.stop_event.is_set() and (end is None or time.time() < end):
                    self._alive()
                    ok = self.run.step(0.5)
                    if not ok:
                        break
                    self.state = "waiting_for_receiver" if self.run.state in (sources.NO_DEVICE,
                                                                              sources.DEVICE_BUSY) else "receiving"
                summary = self.run.close()
                if self._trim is not None:
                    self._trim(0)
                if summary.get("not_forwarded"):
                    print(f"{len(summary['not_forwarded'])} message(s) were not handed to Telegram (in the session "
                          "log)", flush=True)
                if ok or self.stop_event.is_set() or (end is not None and time.time() >= end):
                    break
                # the source ended or failed for good: a new session after a pause (bounded, never a tight loop)
                self.restarts += 1
                self.state, self.detail = "restarting", self.run.error or "the receiver stopped"
                self._alive(delay)
                self.stop_event.wait(delay)
                delay = min(self.backoff_max, delay * 2)
        finally:
            self.state = "stopped"
            self.detail = self.detail or "stopped"
            sd_notify("STOPPING=1")
            self.stop_event.set()
            try:
                write_json_atomic(self.home.status_file(), self.heartbeat())
            except OSError:
                pass
            self.lock.release()
        return 0


def build(home: HC.Config, *, mock_telegram: bool = False):
    from m17link_sdr import config as SC
    from m17link_sdr.telegram import BotApi, MockBotApi
    if not home.receiver.sdr_config:
        raise HC.ConfigError("[receiver] sdr_config: the SDR receiver's configuration file is required")
    cfg = SC.load(home.receiver.sdr_config)
    cfg.logs.dir = home.sessions_dir()
    errs = SC.validate(cfg, for_live=cfg.receiver.source in ("sdrconnect", "soapy", "pluto"))
    if errs:
        raise HC.ConfigError("SDR receiver configuration: " + "; ".join(errs))
    api, mode = None, "disabled"
    if cfg.telegram.enabled:
        if mock_telegram:
            api, mode = MockBotApi(chat_ids=(cfg.telegram.chat_id,)), "mock"
        else:
            try:
                api, mode = BotApi(SC.read_token(cfg.telegram.token_file)), "bot"
            except (SC.ConfigError, ValueError, OSError) as e:
                print(f"Telegram token problem ({type(e).__name__}): running WITHOUT forwarding", flush=True)
                cfg.telegram.enabled = False
                mode = "token_problem"
    return cfg, api, mode


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="m17link-home receiver", description="the SDR receiver as a service")
    ap.add_argument("--config", required=True, help="the home station configuration")
    ap.add_argument("--seconds", type=float, default=0)
    ap.add_argument("--mock-telegram", action="store_true", help="development: the offline MockBotApi")
    a = ap.parse_args(argv)
    try:
        home = HC.load(a.config)
        if home.station.profile != "receive-only" or home.receiver.adapter != "sdr-worker":
            raise HC.ConfigError("the receiver worker runs with profile = receive-only and adapter = sdr-worker")
        cfg, api, mode = build(home, mock_telegram=a.mock_telegram)
    except Exception as e:  # noqa: BLE001 - configuration problems: exit 78 so systemd does not loop on them
        from . import redact
        print(f"configuration error: {redact.text(str(e))}", file=sys.stderr, flush=True)
        return EX_CONFIG
    w = Worker(home, cfg, api, mode=mode)

    def stop(signum, frame):
        w.stop_event.set()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    return w.serve(seconds=a.seconds)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

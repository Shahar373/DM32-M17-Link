# SPDX-License-Identifier: MIT
"""Record a live session from what the gateway already publishes on its event bus. It only listens: nothing is asked
of the radio, so recording adds no traffic on the serial line. A full or failing store stops the recording (with a
reason); it never affects the gateway: the bus listener only puts the record in a bounded queue, a thread of its own
writes it, and a record that finds the queue full is dropped and counted.

The gateway's own radio is one end (``local``, default "B"); the field radio the other. Only values the events carry
are recorded; what an event does not carry is ``unavailable``, never guessed. ``radio.rx`` gives the link sample,
``voice.new`` a received call with its codec and the frames the receiver counted, ``position.new`` the field
position, ``message.state`` the delivery status of outgoing messages."""
from __future__ import annotations

import dataclasses
import logging
import queue
import threading
import time
from typing import Optional

from m17link.telemetry import measure as M

from .store import LabStore

SOURCE = "vgw-events"
MAX_CONSECUTIVE_ERRORS = 5
QUEUE_MAX = 2000
FLUSH_TIMEOUT_S = 5.0
CODEC_MODE = {"imbe_4400": "hd_live", "codec2_3200": "m17_3200", "codec2_1600": "m17_1600"}
log = logging.getLogger(__name__)


class Recorder:
    def __init__(self, store: LabStore, *, local: str = "B", callsigns: Optional[dict] = None,
                 category: str = "HOST", gateway_position=None, mode_requested: Optional[str] = None,
                 boot_id: str = "process", queue_max: int = QUEUE_MAX):
        if local not in ("A", "B"):
            raise ValueError("local is A or B")
        self.store = store
        self.local, self.remote = local, "A" if local == "B" else "B"
        self.callsigns = {k: v.upper() for k, v in (callsigns or {}).items()}
        self.category, self.gateway_position, self.boot_id = category, gateway_position, boot_id
        self.mode_requested = mode_requested
        self.experiment: Optional[str] = None
        self.counters = {"recorded": 0, "ignored": 0, "errors": 0, "dropped": 0}
        self._queue: queue.Queue = queue.Queue(maxsize=queue_max)
        self._writer: Optional[threading.Thread] = None
        self._sent: dict = {}
        self._failing = 0
        self.stopped_reason: Optional[str] = None

    @property
    def inbound_link(self) -> str:
        return M.A_TO_B if self.local == "B" else M.B_TO_A

    @property
    def outbound_link(self) -> str:
        return M.B_TO_A if self.local == "B" else M.A_TO_B

    def start(self, experiment_id: str) -> None:
        self.store.reopen(experiment_id)            # a restarted experiment is not "ended": retention must leave it
        self.flush()
        self.experiment = experiment_id
        self.stopped_reason, self._failing = None, 0
        self._sent.clear()
        if self._writer is None or not self._writer.is_alive():
            self._writer = threading.Thread(target=self._write, name="lab-recorder", daemon=True)
            self._writer.start()

    def stop(self) -> None:
        self.experiment = None
        self.flush()

    def flush(self, timeout: float = FLUSH_TIMEOUT_S) -> bool:
        """Wait until what is queued has been written. False if that took longer than ``timeout``."""
        end = time.monotonic() + timeout
        while self._queue.unfinished_tasks:
            if time.monotonic() > end or self._writer is None or not self._writer.is_alive():
                return False
            time.sleep(0.005)
        return True

    def close(self) -> None:
        self.stop()
        if self._writer is not None and self._writer.is_alive():
            try:
                self._queue.put(None, timeout=FLUSH_TIMEOUT_S)
                self._writer.join(FLUSH_TIMEOUT_S)
            except queue.Full:
                log.warning("lab recorder: the writer did not finish in time")

    def _peer(self, call: str) -> bool:
        want = self.callsigns.get(self.remote)
        return not want or (call or "").upper() == want

    def on_event(self, ev) -> None:
        """``EventBus.listen`` callback: never touches the database, and never raises into the publisher."""
        if self.experiment is None:
            return
        try:
            rec = self._convert(ev)
            if rec is None:
                self.counters["ignored"] += 1
                return
            self._queue.put_nowait(rec)
        except queue.Full:
            self.counters["dropped"] += 1
        except Exception as e:  # noqa: BLE001
            self._failed(f"{getattr(ev, 'type', '?')} event", e)

    def _write(self) -> None:
        while True:
            rec = self._queue.get()
            try:
                if rec is None:
                    return
                if self.stopped_reason:                     # stopped by a failure: what was queued is not written
                    self.counters["dropped"] += 1
                    continue
                out = self.store.add([rec])
                self.counters["recorded"] += out["added"]
                self._failing = 0
                if out["refused_full"]:
                    self.stopped_reason, self.experiment = "storage_full", None
                    log.warning("lab recorder stopped: storage is full")
            except Exception as e:  # noqa: BLE001
                self._failed("record", e)
            finally:
                self._queue.task_done()

    def _failed(self, what: str, e: Exception) -> None:
        self.counters["errors"] += 1
        self._failing += 1
        log.warning("lab recorder: %s refused: %s", what, e)
        if self._failing >= MAX_CONSECUTIVE_ERRORS:
            self.stopped_reason, self.experiment = "errors", None

    def _record(self, ev, type_, observer, link, utc, **kw) -> M.Record:
        kw.setdefault("mode_requested", self.mode_requested)
        rec = M.Record(event_id=f"vgw:{self.boot_id}:{ev.seq}", experiment_id=self.experiment, type=type_,
                        utc=float(utc), observer=observer, link=link, source=SOURCE, category=self.category, **kw)
        # what the gateway itself marked as simulated is never stored as measured on hardware
        marked = any((part or {}).get("simulated") for part in (ev.data, ev.data.get("message"), ev.data.get("position")))
        return dataclasses.replace(rec, category="SIMULATION") if marked and rec.category == "HARDWARE" else rec

    def _voice(self, ev) -> Optional[M.Record]:
        """A received call. Frame counts are the receiver's own, used only when the gateway accepted them."""
        d = ev.data
        if d.get("direction") != "in" or not self._peer(d.get("station_id", "")):
            return None
        stats = ((d.get("evidence") or {}).get("engine") or {}).get("stats") or {}
        rx = stats.get("rx") or {}
        span, ok = rx.get("frames_span"), rx.get("frames_ok")
        if stats.get("rx_valid") and isinstance(span, int) and isinstance(ok, int) and 0 < span and ok <= span:
            why = "lower bound: the end was not heard" if rx.get("tail_unknown", True) else None
            ms = [M.metric("frames_expected", span, source=SOURCE, kind=M.DERIVED, why=why),
                  M.metric("frames_received", ok, source=SOURCE),
                  M.metric("frame_loss", round(1 - ok / span, 4), source=SOURCE, kind=M.DERIVED, why=why)]
        else:
            ms = [M.unavailable("frame_loss", source=SOURCE, why="the receiver reported no usable frame counts")]
        codec = d.get("codec") if d.get("codec") in M.CODECS else None
        at = d.get("created_at") or ev.ts
        return self._record(ev, "voice", self.local, self.inbound_link, at, callsign=self.callsigns.get(self.local),
                            metrics=tuple(ms), position=self._own_position(at), codec=codec,
                            mode_effective=CODEC_MODE.get(codec))

    def _convert(self, ev) -> Optional[M.Record]:
        d = ev.data
        if ev.type == "voice.new":
            return self._voice(ev)
        if ev.type == "radio.rx":
            if not self._peer(d.get("src", "")):
                return None
            sig = d.get("signal") or {}
            at = d.get("at") or ev.ts
            src = "dm32"
            rssi, snr = sig.get("rssi_dbm"), sig.get("snr_db")
            basis = sig.get("rssi_basis") or "estimated"
            ms = [M.unavailable("rssi", source=src) if rssi is None else
                  M.metric("rssi", rssi, source=src, basis=basis,
                           kind=M.MEASURED if basis == "calibrated" else M.ESTIMATED),
                  M.unavailable("snr", source=src) if snr is None else M.metric("snr", snr, source=src,
                                                                                  kind=M.ESTIMATED),
                  M.unavailable("frame_loss", source=src, why="frame counts are not published by the gateway"),
                  M.unavailable("ber", source=src)]
            fec = sig.get("fec_corrected")
            if fec is not None:
                ms.append(M.metric("fec_corrected", fec, source=src, kind=M.DERIVED))
            return self._record(ev, "sample", self.local, self.inbound_link, at, callsign=self.callsigns.get(self.local),
                                metrics=tuple(ms), position=self._own_position(at))
        if ev.type == "position.new":
            if not self._peer(d.get("station_id", "")):
                return None
            p = d.get("position")
            if d.get("no_fix") or not p:
                at = d.get("rx_time") or ev.ts
                return self._record(ev, "position", self.remote, self.inbound_link, at, callsign=d.get("station_id"),
                                    position=M.Position(M.GPS_INVALID, source="report"))
            at = p.get("rx_time") or ev.ts
            return self._record(ev, "position", self.remote, self.inbound_link, at, callsign=d.get("station_id"),
                                position=M.position(p.get("lat"), p.get("lon"), at=at, fix_time=p.get("fix_time"),
                                                    accuracy_m=p.get("accuracy_m"), source=p.get("source")))
        if ev.type == "message.state" and d.get("message"):
            msg = d["message"]
            if msg.get("direction") != "out" or not self._peer(msg.get("station_id", "")):
                return None
            state, mid = d.get("state"), msg.get("id")
            latency = None
            if state == "TRANSMITTED":
                self._sent.setdefault(mid, ev.ts)          # first transmission
                while len(self._sent) > 1000:
                    self._sent.pop(next(iter(self._sent)))
            if state == "ACKNOWLEDGED" and mid in self._sent:
                latency = round(max(0.0, ev.ts - self._sent[mid]), 3)
            return self._record(ev, "message", self.local, self.outbound_link, ev.ts,
                                callsign=self.callsigns.get(self.local), position=self._own_position(ev.ts),
                                delivery=M.Delivery(mid, state, latency))
        return None

    def _own_position(self, at: float) -> Optional[M.Position]:
        p = self.gateway_position() if callable(self.gateway_position) else self.gateway_position
        if not p:
            return M.Position(M.GPS_MISSING, source="gateway")
        return M.position(p[0], p[1], at=at, source="configured")     # typed in: its age is unknown, not zero

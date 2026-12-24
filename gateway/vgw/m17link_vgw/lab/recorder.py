# SPDX-License-Identifier: MIT
"""Record a live session from what the gateway already publishes on its event bus. It only listens: nothing is asked
of the radio, so recording adds no traffic on the serial line.

The gateway's own radio is one end (``local``, default "B"); the field radio the other. Only values the events carry
are recorded; frame counts, sync losses and mode are NOT in these events today, so those metrics are ``unavailable``
(see docs/fp31/s6/requests/). ``radio.rx`` gives the link sample, ``position.new`` the field position,
``message.state`` the delivery status of outgoing messages."""
from __future__ import annotations

import logging
from typing import Optional

from m17link.telemetry import measure as M

from .store import LabStore

SOURCE = "vgw-events"
log = logging.getLogger(__name__)


class Recorder:
    def __init__(self, store: LabStore, *, local: str = "B", callsigns: Optional[dict] = None,
                 category: str = "HOST", gateway_position=None, mode_requested: Optional[str] = None,
                 boot_id: str = "process"):
        if local not in ("A", "B"):
            raise ValueError("local is A or B")
        self.store = store
        self.local, self.remote = local, "A" if local == "B" else "B"
        self.callsigns = {k: v.upper() for k, v in (callsigns or {}).items()}
        self.category, self.gateway_position, self.boot_id = category, gateway_position, boot_id
        self.mode_requested = mode_requested
        self.experiment: Optional[str] = None
        self.counters = {"recorded": 0, "ignored": 0, "errors": 0}
        self._sent: dict = {}

    @property
    def inbound_link(self) -> str:
        return M.A_TO_B if self.local == "B" else M.B_TO_A

    @property
    def outbound_link(self) -> str:
        return M.B_TO_A if self.local == "B" else M.A_TO_B

    def start(self, experiment_id: str) -> None:
        self.store.get(experiment_id)
        self.experiment = experiment_id
        self._sent.clear()

    def stop(self) -> None:
        self.experiment = None

    def _peer(self, call: str) -> bool:
        want = self.callsigns.get(self.remote)
        return not want or (call or "").upper() == want

    def on_event(self, ev) -> None:
        """``EventBus.listen`` callback: quick, and never raises into the publisher."""
        if self.experiment is None:
            return
        try:
            rec = self._convert(ev)
            if rec is None:
                self.counters["ignored"] += 1
                return
            self.counters["recorded"] += self.store.add([rec])["added"]
        except Exception as e:  # noqa: BLE001
            self.counters["errors"] += 1
            log.warning("lab recorder: %s event refused: %s", getattr(ev, "type", "?"), e)

    def _record(self, ev, type_, observer, link, utc, **kw) -> M.Record:
        return M.Record(event_id=f"vgw:{self.boot_id}:{ev.seq}", experiment_id=self.experiment, type=type_,
                        utc=float(utc), observer=observer, link=link, source=SOURCE, category=self.category,
                        mode_requested=self.mode_requested, **kw)

    def _convert(self, ev) -> Optional[M.Record]:
        d = ev.data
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

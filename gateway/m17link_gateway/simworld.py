# SPDX-License-Identifier: MIT
"""SIMULATION: the gateway's radio and remote stations on one simulated channel (m17link.peer_sim).

Every radio is a VirtualRadio, the SDK's model of the DM32's KISS TNC (firmware rules: operator arming, TX refusals,
the radio's own LSF, CAN, status v3). Every remote station is driven by the SDK's own Messenger, so the bytes the
gateway receives are the bytes a real M17Link station would send (VD texts, receipts as VD ACKs).

The only thing simulated beyond the SDK's model is people:
* each remote station's operator confirms Host TX on their radio and submits the receipts they owe;
* the gateway radio's operator confirms Host TX when `gateway_operator_auto` is on (the offline demo); otherwise the
  test or the dashboard's simulation panel calls `confirm_gateway_tx()`.

Nothing here is RF. Every record the gateway keeps from this world is flagged simulated=1 and labelled SIMULATION.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, field

from m17link.connection import ConnectionHub
from m17link.messenger import Messenger, State
from m17link.peer_sim import ChannelModel, Medium, PeerTransport, RadioConfig, VirtualRadio

LABEL = "SIMULATION (protocol model, no RF)"

LOG_MAX = 5000          # text messages kept per station and direction
FILES_MAX = 50          # received files kept per station (each up to 256 KiB)


@dataclass
class StationLog:
    """What a simulated station sent and received: the most recent entries only, so a demo can run for days."""
    received: deque[dict] = field(default_factory=lambda: deque(maxlen=LOG_MAX))
    sent: deque[dict] = field(default_factory=lambda: deque(maxlen=LOG_MAX))
    files: deque[dict] = field(default_factory=lambda: deque(maxlen=FILES_MAX))


class SimStation:
    """A remote M17Link station with an operator who confirms TX and answers receipts."""

    def __init__(self, world: "SimWorld", callsign: str, auto_receipts: bool = True):
        self.world = world
        self.callsign = callsign.upper()
        self.radio: VirtualRadio = world.medium.join(RadioConfig(self.callsign, ext_status=True, can=world.can))
        self.hub = ConnectionHub(client_kw={"reconnect_attempts": 2, "reconnect_backoff": 0.05})
        self.m = Messenger(self.callsign, history=None, send_receipts=auto_receipts, status_interval=0.1)
        self.m.connect(lambda: PeerTransport(self.radio), simulated=True,
                       client_factory=lambda: self.hub.acquire(self.callsign, "station-messages",
                                                               lambda: PeerTransport(self.radio)))
        self.log = StationLog()
        self._retries: dict[int, int] = {}
        self.m.on("message_in", self._on_in)
        self.enabled = True
        self.ep = None
        self._fclient = None
        self._fbearer = None

    # ---- files (the station's APL endpoint, opened on first use) ----------------------------------------------------
    def files(self):
        """The station's application-layer endpoint. Its simulated operator has confirmed Host TX, so it answers
        acknowledgements at once."""
        if self.ep is None:
            from m17link.apl import Endpoint
            from m17link.bearer import M17PacketBearer
            self._fclient = self.hub.acquire(self.callsign, "station-files", lambda: PeerTransport(self.radio))
            self._fbearer = M17PacketBearer(self._fclient, self.callsign, self.world.can).open()
            self.ep = Endpoint(self._fbearer, self.callsign, ack_mode="auto", ack_timeout=4.0, max_message=256 * 1024)
            self.ep.on_message(lambda m: self.log.files.append({"from": m.src, "name": m.name, "data": bytes(m.data),
                                                                 "at": time.time()}))
            self.radio.armed = True        # the simulated operator's confirmation (SIMULATION)
        return self.ep

    def send_file(self, dst: str, data: bytes, name: str):
        self.radio.armed = True
        return self.files().send(dst, data, kind=3, name=name)

    def _on_in(self, hm) -> None:
        self.log.received.append({"from": hm.peer, "text": hm.text, "via": hm.via, "at": time.time(),
                                  "receipt_requested": hm.receipt})

    def send(self, dst: str, text: str, receipt: bool = True) -> int:
        local = self.m.compose(dst, text, receipt=receipt)
        self.log.sent.append({"to": dst, "text": text, "local": local, "at": time.time()})
        return local

    def send_location(self, lat: float, lon: float, alt_m: int | None = None, dst: str = "@ALL") -> None:
        """SIMULATION: the field handheld sends one VD location packet (type 2, 11-byte body) as a RAW packet, the way the
        DM32 firmware forwards a location (F2). Nothing is estimated: what is given is what is sent."""
        from m17link import vdata as V
        from m17link.bearer import make_lsf
        from m17link.messenger import VD_RAW
        msg = V.Message.location(lat, lon, alt_m, id=self.m._wire())
        self.radio.armed = True
        lsf = make_lsf(dst, self.callsign, stream=False, data_type=1, can=self.world.can)
        self.m._client.send_full_packet(lsf, bytes([VD_RAW]) + msg.encode())

    def send_raw_vd(self, raw: bytes, dst: str) -> None:
        """SIMULATION (RC2.3 C3): the field handheld sends one VD packet given BYTE FOR BYTE (e.g. a C2 firmware golden
        D1 / DT1 packet) as a RAW M17 packet (type 0x00) with the given LSF destination. No re-encoding."""
        from m17link.bearer import make_lsf
        from m17link.messenger import VD_RAW
        self.radio.armed = True
        lsf = make_lsf(dst, self.callsign, stream=False, data_type=1, can=self.world.can)
        self.m._client.send_full_packet(lsf, bytes([VD_RAW]) + bytes(raw))

    def state_of(self, local: int) -> str:
        hm = self.m.find(local)
        return hm.state.value if hm is not None else "unknown"

    def tick(self) -> None:
        if not self.enabled:
            return
        self.m.process(budget=0.01)
        # the station's operator: submits what waits in the outbox (texts and receipts), one at a time
        if any(x.state in (State.SUBMITTED, State.SENDING) for x in self.m.messages):
            return
        nxt = next((x for x in self.m.messages if x.direction == "out" and x.state == State.QUEUED), None)
        if nxt is None:
            # a refusal (busy channel, a collision in the model): the operator tries again a few times
            failed = next((x for x in self.m.messages if x.direction == "out" and x.state == State.FAILED
                           and self._retries.get(x.local, 0) < 3), None)
            if failed is None:
                return
            self._retries[failed.local] = self._retries.get(failed.local, 0) + 1
            self.m.resend(failed.local)
            return
        if not self.radio.armed:
            try:
                self.m.request_arm()
            except Exception:  # noqa: BLE001
                return
            self.radio.operator_confirm()
        try:
            self.m.submit(nxt.local)
        except Exception:  # noqa: BLE001
            pass

    def close(self) -> None:
        for x in (self.ep, self._fbearer):
            if x is not None:
                try:
                    x.close()
                except Exception:  # noqa: BLE001
                    pass
        self.m.disconnect()
        self.hub.close_all()


class SimWorld:
    def __init__(self, gateway_callsign: str, stations: list[str], seed: int = 1, can: int = 0,
                 channel: ChannelModel | None = None, gateway_operator_auto: bool = False,
                 gateway_radio: dict | None = None):
        ch = channel or ChannelModel(seed=seed)
        self.can = can
        self.medium = Medium(ch)
        rc = dict(can=can, ext_status=True, status_ext_version=3, quick_replies=True,
                  firmware="m17link-peer-sim 1.0 (SIMULATION)", profile="simulation")
        rc.update(gateway_radio or {})
        self.gateway_radio: VirtualRadio = self.medium.join(RadioConfig(gateway_callsign.upper(), **rc))
        self.stations: dict[str, SimStation] = {}
        for cs in stations:
            self.add_station(cs)
        self.gateway_operator_auto = gateway_operator_auto
        self.lock = threading.RLock()
        self.confirmations = 0
        self.label = LABEL
        self._lq: dict | None = None

    # ---- the radio's debug-link view (SIMULATION) -------------------------------------------------------------------
    def sim_stream(self, src: str, frames: int, frames_bad: int = 0, lich_bad: int = 0, fn_missing: int = 0,
                   bits_corrected: int = 0, rssi_avg_dbm: int | None = -97, scaled: bool = False) -> None:
        """SIMULATION: the gateway radio heard a voice stream from src; its link-quality block is set as the firmware
        would report it (the same lq.* keys), so the dashboard can be exercised. Not a measurement."""
        bits = frames * 2 * 96
        self._lq = {"lq.src": src.upper(), "lq.active": "0", "lq.late": "0", "lq.scaled": "1" if scaled else "0",
                    "lq.frames": str(frames), "lq.frames_bad": str(frames_bad), "lq.lich_bad": str(lich_bad),
                    "lq.fn_missing": str(fn_missing), "lq.bits_corrected": str(bits_corrected),
                    "lq.corrected_ppm": str(int(bits_corrected * 1e6 / bits)) if bits else "-",
                    "lq.rssi_avg_dbm": "-" if rssi_avg_dbm is None else str(rssi_avg_dbm), "lq.unattributed": "0"}

    def view(self) -> dict:
        """SIMULATION: what GET /api/view?section=m17link would return (health.* from the SDK's sim_view)."""
        from m17link.health import sim_view
        v = sim_view(time.monotonic())
        v["health.firmware"] = "m17link-peer-sim 1.0 (SIMULATION)"
        if self._lq:
            v.update(self._lq)
        return v

    def add_station(self, callsign: str) -> SimStation:
        st = SimStation(self, callsign)
        self.stations[st.callsign] = st
        return st

    def station(self, callsign: str) -> SimStation:
        return self.stations[callsign.upper()]

    # ---- the gateway radio's operator (SIMULATION) -----------------------------------------------------------------
    def confirm_gateway_tx(self) -> bool:
        """The gateway radio's operator answers Yes on the radio's keypad (simulated)."""
        ok = self.gateway_radio.operator_confirm()
        self.confirmations += int(ok)
        return ok

    def decline_gateway_tx(self) -> None:
        self.gateway_radio.operator_decline()

    # ---- faults ----------------------------------------------------------------------------------------------------
    def unplug_gateway(self, down: bool = True) -> None:
        self.gateway_radio.unplug(down)

    def restart_gateway_radio(self) -> None:
        self.gateway_radio.restart()

    def set_inhibit(self, on: bool) -> None:
        self.gateway_radio.inhibit = on

    def tick(self) -> None:
        with self.lock:
            self.medium.advance()
            if len(self.medium.log) > 20000:      # the replay log: keep the recent part (a demo can run for days)
                del self.medium.log[:-10000]
            if self.gateway_operator_auto and self.gateway_radio.arm_pending:
                self.confirm_gateway_tx()
            for st in list(self.stations.values()):
                st.tick()

    def snapshot(self) -> dict:
        g = self.gateway_radio
        return {"label": LABEL, "gateway_radio": {"callsign": g.cfg.callsign, "armed": g.armed,
                                                    "arm_pending": g.arm_pending, "inhibit": g.inhibit,
                                                    "unplugged": g.unplugged, "counters": dict(g.c.__dict__)},
                "operator_auto": self.gateway_operator_auto, "confirmations": self.confirmations,
                "stations": {cs: {"armed": s.radio.armed, "received": len(s.log.received),
                                  "sent": len(s.log.sent), "enabled": s.enabled}
                             for cs, s in self.stations.items()}}

    def close(self) -> None:
        for st in self.stations.values():
            st.close()

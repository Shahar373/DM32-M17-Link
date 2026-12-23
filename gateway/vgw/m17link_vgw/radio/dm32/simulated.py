# SPDX-License-Identifier: MIT
"""A SIMULATED DM32 for the Gateway's ``sim --dm32`` mode: the real Dm32SerialBackend (line discipline, session tracker, TX gate
rules, exclusive-lock code paths excluded) over the Phase 10 virtual radio (``m17link_gateway.simworld``, firmware-faithful
KISS peer). Used to exercise the whole DM32 management interface without hardware. The backend says ``simulated`` everywhere
(capability bit 15, ``device_simulated``); it exists only when explicitly built here and is never created from a configuration
file, so a production Gateway cannot show it online."""
from __future__ import annotations

import asyncio

from . import Dm32SerialBackend


class Dm32SimBackend(Dm32SerialBackend):
    def __init__(self, cfg, *, callsign: str | None = None, stations=("4X1ABC", "4X5DEF"), operator_auto: bool = True,
                 report_channel: bool = True, seed: int = 7, firmware: dict | None = None,
                 hdraw: bool | None = None, hd_tx: bool | None = None, hd_live: bool | None = None,
                 packet_queue: dict | None = None):
        """``hdraw``: the virtual radio has the HD DATA raw-frame interface; None = when ``[hddata] source = "dm32"`` asks for it.
        ``hd_tx``: its firmware can also transmit HD bursts (SIMULATION of a firmware that does not exist yet); None = when ``[hddata] transmit``.

        ``hd_live``: its firmware hands HD LIVE calls over (capability bits 18 and 19); None = when ``[hdlive]`` is on.

        ``packet_queue``: kwargs of ``simfixture.queue``: packets wait inside the radio for a clear channel, as in the firmware.

        ``firmware``: kwargs of ``simfixture.install`` (SIMULATION of PR #45's bits and the role echo); None = the plain Phase 10 radio."""
        from m17link.peer_sim import PeerTransport
        from m17link_gateway.simworld import SimWorld
        self.world = SimWorld(callsign or cfg.gateway.callsign, list(stations), seed=seed, gateway_operator_auto=operator_auto,
                              gateway_radio={"report_channel": report_channel})
        if packet_queue is not None:
            from .simfixture import queue
            queue(self.world.gateway_radio, **packet_queue)
        if firmware is not None:
            from .simfixture import install
            install(self.world.gateway_radio, **firmware)
        from .simfixture import asks
        asks(self.world.gateway_radio)                       # last: it has to see every control request
        self.hd_radio = None
        if hdraw or (hdraw is None and cfg.hddata.enabled and cfg.hddata.source == "dm32"):
            self.hd_radio = _hdraw(self.world.gateway_radio, cfg if (cfg.hddata.transmit if hd_tx is None else hd_tx) else None)
        self.live_radio, self.live_mode = None, "hd_live"
        if hd_live or (hd_live is None and cfg.hdlive.enabled):
            self.live_radio = _hdlive(self.world.gateway_radio, stations[0], lambda: self.live_mode)
        super().__init__(cfg, transport_factory=lambda: PeerTransport(self.world.gateway_radio),
                         describe="simulation:peer_sim", device_simulated=True)
        self._tick_task: asyncio.Task | None = None

    async def start(self) -> None:
        async def ticker():
            while True:
                self.world.tick()
                if self.live_radio:
                    with self.world.gateway_radio.medium.lock:
                        self.live_radio.poll()
                if self.hd_radio:
                    with self.world.gateway_radio.medium.lock:
                        self.hd_radio.poll()
                await asyncio.sleep(0.02)
        self._tick_task = asyncio.get_running_loop().create_task(ticker())
        await super().start()

    async def stop(self) -> None:
        await super().stop()                                       # the simulated radio is still there to answer the stop
        if self._tick_task:
            self._tick_task.cancel()
        self.world.close()

    # ---- SIMULATION controls (the API exposes them only for this class; a real DM32 backend has none) --------------------
    def sim_action(self, action: str, value=None) -> dict:
        r = self.world.gateway_radio
        if action == "unplug":
            self.world.unplug_gateway(bool(value))                 # the CH340 cable pulled / plugged
        elif action == "radio_restart":
            self.world.restart_gateway_radio()                     # the radio rebooted: role and arming forgotten
            r.host_role = 0
            for x in (self.hd_radio, self.live_radio):
                if x:
                    x.restart()
        elif action == "role":
            r.device_role = int(value)                             # the operator's key press on the radio (0 handheld, 1 gateway, 2 PC)
        elif action == "device_mode":
            if value not in ("ok", "short", "incomplete", "badversion", "busy", "unknown_opcode", "silent"):
                raise ValueError(f"unknown device mode {value!r}")
            r.dev_mode = value
        elif action == "inhibit":
            self.world.set_inhibit(bool(value))
        elif action == "location":
            # the field handheld sends one VD location packet ("lat,lon[,alt_m]"); nothing is estimated or filled in
            parts = str(value or "").split(",")
            if len(parts) not in (2, 3):
                raise ValueError("location needs 'lat,lon' or 'lat,lon,alt_m'")
            field = (self.cfg.field.station or "").upper()
            st = self.world.station(field) if field else None
            if st is None:
                raise ValueError("no field handheld is configured")
            st.send_location(float(parts[0]), float(parts[1]), int(float(parts[2])) if len(parts) == 3 else None)
        elif action == "hd_silent":
            if self.hd_radio is None:
                raise ValueError("this simulated firmware has no raw-frame interface")
            self.hd_radio.silent = bool(value)                     # the interface stops answering
        elif action == "hd_mode":
            if value not in ("standard", "hd_live", "hd_data") or not (hasattr(self.hd_radio, "set_mode") or self.live_radio):
                raise ValueError("hd_mode is standard, hd_live or hd_data, on a radio with HD")
            self.live_mode = value
            if hasattr(self.hd_radio, "set_mode"):
                self.hd_radio.set_mode(value)                          # the operator chooses the mode on the radio's keys
        elif action == "ptt":
            # the operator presses PTT on the radio: a burst of ours ends, and the channel is taken for that many seconds
            if self.hd_radio is not None and hasattr(self.hd_radio, "ptt"):
                self.hd_radio.ptt()
            if self.live_radio is not None:
                self.live_radio.ptt()
            r.medium.occupy(float(value or 3.0))
        elif action == "hd_call":
            # the partner speaks for that many seconds: a tone, encoded here with IMBE. Without the codec there is no call
            if self.live_radio is None:
                raise ValueError("this simulated firmware does not hand over HD LIVE")
            import numpy as np
            from m17link_hd import voice
            t = np.arange(int(float(value or 3.0) * 25) * 320) / 8000
            pcm = (6000 * np.sin(2 * np.pi * 180 * t) * (.6 + .4 * np.sin(2 * np.pi * 3 * t))).astype(np.int16)
            try:
                frames = b"".join(voice.encode(pcm, "imbe_4400", synthetic=True).frames)
            except voice.CodecUnavailable as e:
                raise ValueError(f"the IMBE codec is not installed: {e}"[:200]) from None
            self.live_radio.hear(frames)
        elif action == "disarm":
            r.armed = False                                        # the operator takes Host TX back
        elif action == "poll_fast":
            self.DEVICE_POLL_S = max(0.2, float(value or 5.0))
        else:
            raise ValueError(f"unknown simulation action {action!r}")
        return {"ok": True, "action": action, "simulated": True}

    async def restart_host_link(self) -> None:
        """The Gateway host restarted: the adapter (and so the session and any declared role) is closed and opened again."""
        with self._lock:
            if self.adapter:
                self.wire_start = self.adapter.next_wire
                self.adapter.stop()
            self._reset_device()
            self.adapter = self._make_adapter()
            self.adapter.next_wire = self.wire_start
            self.adapter.start()

    def hd_receive(self, obj) -> None:
        """SIMULATION: the configured partner sends this HD DATA object to us; the frames come over the cable at their real pace."""
        from m17link import bearer
        c = self.cfg
        with self.world.gateway_radio.medium.lock:
            self.hd_radio.hear_object(bearer.encode_callsign(c.hddata.partner), bearer.encode_callsign(c.gateway.callsign), obj)


def _hdraw(radio, tx_cfg=None):
    """Port 3 of the virtual radio: the receive half of the laboratory firmware (no transmitter), or with ``tx_cfg`` both halves of the contract."""
    from m17link import kiss as K
    if tx_cfg is not None:
        from .hdsim import HdPeer
        hd = HdPeer(radio, radio.cfg.callsign, tx_cfg.hddata.partner, tx_cfg.hddata.link)
    else:
        from m17link_hd.sim import ListenRadio
        hd = ListenRadio(lambda b: radio.out.append((radio.medium.clock() + radio.cfg.serial_latency_s, b)), paced=True)
    base = radio._on_frame

    def on_frame(f, now):  # noqa: ANN001
        if f.port == 3 and f.cmd == K.CMD_DATA and radio.burst is None:
            hd.message(f.payload)
        else:
            base(f, now)
    radio._on_frame = on_frame
    return hd


def _hdlive(radio, partner: str, mode):
    """HD LIVE on port 3 of the virtual radio, beside HDRAW, with the capability bits that announce it."""
    from m17link import kiss as K
    from m17link_hd import liveif, rawif

    from .hdsim import LivePeer
    live, base, caps = LivePeer(radio, partner, mode), radio._on_frame, radio._caps

    def on_frame(f, now):  # noqa: ANN001
        m = rawif.unpack(f.payload) if f.port == 3 and f.cmd == K.CMD_DATA else None
        if m and m[0] >> 4 == 1:
            live.message(*m)
        else:
            base(f, now)
    radio._on_frame, radio._caps = on_frame, lambda: caps() | liveif.CAP_RX | liveif.CAP_TX
    return live

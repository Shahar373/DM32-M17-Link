# SPDX-License-Identifier: MIT
"""SimulatorBackend: a complete radio without hardware.

It drives :class:`~m17link_vgw.sim.SimWorld` (moving stations, messages, voice, positions, faults) and implements the
same backend contract as the hardware: capabilities, state, channel occupancy, transmissions with real airtime.
With ``simulation.use_modem = true`` every frame goes through the real M17 modem both ways (IQ synthesised by the C
core, decoded by the SDR decoder), so the simulator also exercises M17 framing; otherwise frames are passed as objects
(fast, for the demo).

It never opens a device and never imports a hardware driver. It is not "physical", and the TX gate made for it
refuses to be reused by a physical backend.
"""
from __future__ import annotations

import asyncio
import time

import numpy as np

from ...aio import stop_task
from ...config import Config
from ...sim import SimWorld
from ..base import Capabilities, ChannelState, Identity, RadioBackend, RxFrame, TxFrame, TxResult


class SimulatorBackend(RadioBackend):
    kind = "simulator"
    physical = False

    def __init__(self, cfg: Config, world: SimWorld | None = None):
        super().__init__()
        self.cfg = cfg
        gw = (cfg.gateway.latitude or 31.8969, cfg.gateway.longitude or 35.0095)
        self.world = world or SimWorld(cfg.simulation, gw)
        self._task: asyncio.Task | None = None
        self._busy_until = 0.0
        self.config_values = {"frequency_hz": cfg.radio.frequency_hz, "rx_gain_db": 30.0,
                              "tx_attenuation_db": -30.0, "freq_correction_hz": 0}
        self.tx_log: list[dict] = []
        self.auto_traffic = True
        # fault injection for the channel report (tests, endurance): "" = normal, or one of
        # "unknown" | "stale" | "inconsistent" | "busy" | "raise"
        self.channel_fault = ""
        self.fail_next_tx = 0          # SIMULATION: the next N transmissions fail (radio failure injection)
        self._live = self._echo = self._playing = None
        self._modem = None
        if cfg.simulation.use_modem:
            from ..modem import M17Demodulator, M17Modulator, receiver_fallback
            self._rate = 250000.0
            self._mod = M17Modulator(self._rate, 50000)
            self._rx_frames: list[RxFrame] = []
            self._dem = M17Demodulator(self._rate, 50000, self._rx_frames.append, label="SIM", simulated=True,
                                       receiver=cfg.radio.receiver, on_fallback=receiver_fallback,
                                       floor_estimator=cfg.radio.floor_estimator)
            self._modem = True

    def identity(self) -> Identity:
        return Identity("simulator", False, model="M17Link simulated radio", driver="sim",
                        detail={"stations": len(self.world.stations), "modem": bool(self._modem)})

    def capabilities(self) -> Capabilities:
        return Capabilities(rx_packet=True, tx_packet=True, rx_voice=True, tx_voice=True, tx_telemetry=True,
                            voice_modes=(3200, 1600), live_voice=True, live_voice_reason="", live_codecs=("codec2_3200", "codec2_1600"),
                            rx_location=True, channel_occupancy=True, signal_quality=True, frequency_control=True,
                            gain_control=True, tx_power_control=True, frequency_correction=True, tx_inhibit=False,
                            simulated=True, reliable_owner=self.cfg.simulation.reliable_owner,
                            reliable_reason="" if self.cfg.simulation.reliable_owner == "gateway"
                            else "simulated backend without an acknowledged exchange (simulation.reliable_owner = none)")

    async def start(self) -> None:
        self.set_state("connecting")
        await asyncio.sleep(0)
        if not self.world.connected:
            self.set_state("reconnecting", "simulated radio link down")
        else:
            self.set_state("connected")
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="sim-radio")

    async def stop(self) -> None:
        t, self._task = self._task, None
        await stop_task(t)
        for x in (self._echo, self._playing):
            await stop_task(x)
        self.set_state("stopped")

    async def _run(self) -> None:
        while True:
            await asyncio.sleep(0.25)
            if not self.world.connected:
                if self.state != "reconnecting":
                    self.set_state("reconnecting", "simulated radio link down")
                continue
            if self.state in ("reconnecting", "connecting"):
                self.counters["reconnects"] += 1
                self.set_state("connected")
            frames = self.world.step() if self.auto_traffic else self._due_only()
            for f in frames:
                await self.inject(f)

    def _due_only(self) -> list[RxFrame]:
        now = time.time()
        due = [f for t, f in self.world.pending if t <= now]
        self.world.pending = [(t, f) for t, f in self.world.pending if t > now]
        return due

    # ---- live voice (SIMULATION) ------------------------------------------------------------------------------------
    async def live_open(self, src: str, dst: str, codec: str) -> None:
        if not self.world.connected:
            from ..base import RadioError
            raise RadioError("simulated radio link down")
        self._live = {"src": src, "dst": dst, "mode": int(codec[-4:]), "frames": []}
        self.set_state("tx")

    async def live_frame(self, unit: bytes) -> None:
        self._live["frames"].append(unit)

    async def live_close(self, why: str) -> None:
        """End of the call. The station that was called says the same back, so both directions can be heard and seen."""
        c, self._live = self._live, None
        self.set_state("connected")
        self.world.hear(c["src"], c["dst"], "voice", None)
        self.tx_log.append({"at": time.time(), "kind": "voice", "dst": c["dst"], "ref": "ptt", "airtime_s": .04 * len(c["frames"]), "text": None})
        who = c["dst"] if c["dst"] in self.world.stations else next(iter(self.world.stations), None)
        if who and len(c["frames"]) >= 3:
            f = RxFrame("voice", who, "@ALL", voice_frames=b"".join(c["frames"]), voice_mode=c["mode"], rx_time=time.time(), simulated=True,
                        raw_id=f"simptt:{time.time_ns()}")
            self._echo = asyncio.create_task(self._say(f, 1.0), name="sim-echo")

    async def _play(self, f: RxFrame) -> None:
        """The call as listeners hear it: in real time."""
        n = {3200: 16, 1600: 8, 4400: 22}[f.voice_mode]
        self.live_rx("start", src=f.src, dst=f.dst, codec=f.voice_codec if f.voice_mode == 4400 else f"codec2_{f.voice_mode}", simulated=True)
        t = time.monotonic()
        for i in range(0, len(f.voice_frames), n):
            self._busy_until = time.time() + .3
            self.live_rx("frame", data=f.voice_frames[i:i + n])
            t += .04
            await asyncio.sleep(max(0.0, t - time.monotonic()))
        self.live_rx("end", why="eos")

    async def _say(self, f: RxFrame, delay: float) -> None:
        await asyncio.sleep(delay)
        await self._play(f)
        await self.deliver(f)

    async def inject(self, f: RxFrame) -> None:
        """Deliver one simulated reception (through the modem when configured)."""
        if f.kind == "voice" and f.voice_codec and f.voice_frames and self.live_wanted() and self.state != "tx" \
                and not (self._playing and not self._playing.done()):
            self._playing = asyncio.create_task(self._play(f), name="sim-live")
        if self.state == "tx":
            return                                         # half duplex: our receiver is blanked while we transmit
        self._busy_until = time.time() + 0.2
        if self._modem and f.kind in ("text", "voice") and f.voice_mode != 4400 and (f.text or f.voice_frames):
            z = (self._mod.text_iq(f.src, f.dst, f.text, 0.3) if f.kind == "text"
                 else self._mod.voice_iq(f.src, f.dst, f.voice_frames, f.voice_mode or 3200, 0.3))
            pad = np.zeros(40000, np.complex64)
            self._dem.feed(np.concatenate([pad, z, pad, pad]))
            self._dem.flush()
            got, self._rx_frames[:] = list(self._rx_frames), []
            for g in got:
                g.signal = f.signal
                g.battery_pct = f.battery_pct
                g.raw_id = f.raw_id
                await self.deliver(g)
            if not got:
                self.counters["rx_invalid"] += 1
            return
        await self.deliver(f)

    def channel_state(self) -> ChannelState:
        f = self.channel_fault
        if f == "raise":
            raise RuntimeError("simulated channel report failure")
        if f == "unknown":
            return ChannelState(None, "simulator", detail="simulated: no channel measurement")
        if not self.world.connected or self.state not in ("connected", "rx", "tx"):
            return ChannelState(None, "simulator", detail=f"simulated receiver not running ({self.state})")
        if f == "stale":
            return ChannelState(False, "simulator", age_s=30.0, state="IDLE", detail="simulated: stale measurement")
        if f == "inconsistent":
            return ChannelState(False, "simulator", age_s=0.0, state="IDLE", rx_active=True,
                                detail="simulated: call in progress on a free channel")
        busy = f == "busy" or time.time() < self._busy_until
        return ChannelState(busy, "simulator", age_s=0.0, state="M17_DETECTED" if busy else "IDLE")

    async def transmit(self, frame: TxFrame) -> TxResult:
        if not self.world.connected:
            return TxResult(False, time.time(), time.time(), 0.0, "simulated radio link down", simulated=True)
        if self.fail_next_tx > 0:
            self.fail_next_tx -= 1
            return TxResult(False, time.time(), time.time(), 0.0, "simulated radio failure (injected)", simulated=True)
        frame.mark("encode_start")
        frame.mark("encode_done")                  # SIMULATION: no real encoding step unless the modem path runs
        prev = self.state
        self.set_state("tx")
        frame.mark("rx_suspended")
        for m in ("tx_configured", "iq_submitted"):
            frame.mark(m)                          # SIMULATION: marks exist so the pipeline is testable; no hardware
        t0 = time.time()
        detail = ""
        try:
            if self._modem and frame.kind in ("text", "voice"):
                # prove the frame is valid M17 by decoding it back
                z = (self._mod.text_iq(frame.src, frame.dst, frame.text or "") if frame.kind == "text"
                     else self._mod.voice_iq(frame.src, frame.dst, frame.voice_frames, frame.voice_mode or 3200))
                self._rx_frames.clear()
                self._dem.feed(np.concatenate([np.zeros(40000, np.complex64), z * np.float32(0.3),
                                               np.zeros(80000, np.complex64)]))
                self._dem.flush()
                ok = any(g.kind == frame.kind for g in self._rx_frames)
                self._rx_frames.clear()
                detail = "modem loopback decoded" if ok else "modem loopback FAILED"
                if not ok:
                    return TxResult(False, t0, time.time(), 0.0, detail, simulated=True, evidence="simulated")
            await asyncio.sleep(min(frame.airtime_s, 30.0) / self.cfg.simulation.time_scale)
            self.world.hear(frame.src, frame.dst, frame.kind, frame.text, frame.ref, vd_id=frame.vd_id,
                            ackreq=frame.ackreq, payload=frame.payload)
            frame.mark("tx_done_est")
        finally:
            self.set_state(prev if prev not in ("tx",) else "connected")
            for m in ("tx_cleanup_done", "rx_configured", "first_rx_buffer", "receiver_ready"):
                frame.mark(m)
        t1 = time.time()
        self.tx_log.append({"at": t1, "kind": frame.kind, "dst": frame.dst, "ref": frame.ref,
                            "airtime_s": frame.airtime_s, "text": frame.text}
                           | ({"payload": frame.payload.hex()} if frame.kind == "telemetry" else {}))
        del self.tx_log[:-200]
        return TxResult(True, t0, t1, frame.airtime_s, detail or "simulated transmission", simulated=True,
                        evidence="simulated")

    async def configure(self, **values) -> dict:
        allowed = {"frequency_hz", "rx_gain_db", "tx_attenuation_db", "freq_correction_hz"}
        bad = set(values) - allowed
        if bad:
            from ..base import RadioError
            raise RadioError(f"simulator does not support {', '.join(sorted(bad))}")
        self.config_values.update(values)
        return dict(self.config_values)

    def health(self) -> dict:
        h = super().health()
        h["world"] = self.world.snapshot()
        if self._modem:
            h["modem"] = self._dem.counters()
        return h

    # fault injection ------------------------------------------------------------------------------------------
    def set_link(self, up: bool) -> None:
        self.world.connected = up

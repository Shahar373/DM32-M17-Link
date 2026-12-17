# SPDX-License-Identifier: MIT
"""Dm32SerialBackend: a second DM32 running M17Link firmware as the gateway's radio, over its serial link (the CH340
programming cable, UART0 115200 8N1, KISS + the M17Link control extension).
Status: IMPLEMENTED for text over the Phase 10 adapter; SIMULATION_VERIFIED against the Phase 10 virtual radios
(``m17link.peer_sim``); HARDWARE_UNVERIFIED (the host TNC has never run against a real radio, HW-D1).

It reuses the Phase 10 gateway's :class:`m17link_gateway.radio.RadioAdapter` unchanged: exclusive serial ownership
with the shared M17Link device lock, capability discovery at every connection, stale-status detection, reconnection,
the persisted VD wire id, and the rule that the gateway never arms the radio. The radio transmits only after its
own operator answers "Host TX?" on the keypad; ``device_tx_ready`` reports that, and the gateway asks the radio to
show the question (``request_arm``) at most every 30 s while traffic waits.

What the current firmware does not give the host (gateway/docs/integration/DM32_GATEWAY_CONTRACT.md), and so this
backend reports as unavailable rather than pretending: channel busy, RSSI/SNR per frame, frequency/channel control,
voice streams through this adapter, location reports.
"""
from __future__ import annotations

import asyncio
import os
import threading
import time

from ...aio import wait_within
from ...config import Config
from ..base import Capabilities, Identity, RadioBackend, RadioError, RxFrame, SignalReport, TxFrame, TxResult

ARM_REQUEST_EVERY_S = 30.0


class Dm32SerialBackend(RadioBackend):
    kind = "dm32"
    physical = True

    def __init__(self, cfg: Config, transport_factory=None, describe: str = "", device_simulated: bool = False):
        """``device_simulated``: the transport leads to a virtual radio (tests, m17link.peer_sim). The adapter then
        accepts a device that says it is a simulation; the TX gate still applies the physical-radio rules."""
        super().__init__()
        self.device_simulated = device_simulated
        self.cfg = cfg
        self._factory = transport_factory
        self._describe = describe
        self.adapter = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._pump: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.RLock()
        self._pending: dict[int, asyncio.Future] = {}
        self._refs: dict[int, str] = {}
        self._last_arm_req = 0.0
        self.config_values = {"port": cfg.radio.dm32.port, "baudrate": cfg.radio.dm32.baudrate}

    # ---- wiring ---------------------------------------------------------------------------------------------
    def _make_adapter(self):
        try:
            from m17link_gateway.radio import ExclusiveSerialTransport, RadioAdapter
        except ImportError as e:
            raise RadioError(f"the Phase 10 gateway package is not available: {e}") from None
        d = self.cfg.radio.dm32
        factory = self._factory
        desc = self._describe or f"serial:{d.port}"
        if factory is None:
            lock_dir = d.lock_dir or os.environ.get("M17LINK_RUN_DIR") or os.path.join(self.cfg.gateway.data_dir, "run")
            os.makedirs(lock_dir, exist_ok=True)
            factory = lambda: ExclusiveSerialTransport(d.port, d.baudrate, lock_dir=lock_dir,  # noqa: E731
                                                       owner="m17link-vgw")
        a = RadioAdapter(self.cfg.gateway.callsign, factory, simulated=self.device_simulated, describe=desc,
                         reconnect_backoff=self.cfg.radio.reconnect_backoff_s)
        a.on("message_in", self._on_in)
        a.on("message_state", self._on_state)
        a.on("connection", self._on_conn)
        return a

    def identity(self) -> Identity:
        i = self.adapter.info if self.adapter else None
        return Identity("dm32", True, model="Baofeng DM32-UV (M17Link firmware)",
                        firmware=(i.firmware + " / " + i.profile) if i and i.firmware else "",
                        driver="KISS + M17Link control extension (m17link SDK)",
                        detail=(i.to_dict() if i else {}) | {"port": self.cfg.radio.dm32.port})

    def capabilities(self) -> Capabilities:
        caps = self.adapter.info.capabilities if self.adapter else 0
        from m17link import kiss as K
        return Capabilities(rx_packet=bool(caps & K.CAP_RX_PACKET), tx_packet=bool(caps & K.CAP_TX_PACKET),
                            rx_voice=False, tx_voice=False, voice_modes=(), rx_location=False,
                            channel_occupancy=False, signal_quality=False, frequency_control=False,
                            gain_control=False, tx_power_control=False, frequency_correction=False,
                            tx_inhibit=bool(caps & K.CAP_STATUS_EXT), device_arming=True)

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self.set_state("connecting")
        with self._lock:
            self.adapter = self._make_adapter()
            self.adapter.start()
        self._stop.clear()
        self._pump = threading.Thread(target=self._run, name="dm32-pump", daemon=True)
        self._pump.start()

    async def stop(self) -> None:
        self._stop.set()
        if self._pump:
            await asyncio.to_thread(self._pump.join, 3)
        self._pump = None
        with self._lock:
            if self.adapter:
                self.adapter.stop()
        for f in self._pending.values():
            if not f.done():
                f.set_result(("failed", "backend stopped"))
        self._pending.clear()
        self.set_state("stopped")

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                with self._lock:
                    self.adapter.process()
            except Exception as e:  # noqa: BLE001
                self._call(self.set_state, "error", f"{type(e).__name__}: {e}")
            self._stop.wait(0.02)

    def _call(self, fn, *a) -> None:
        if self._loop and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(fn, *a)

    # ---- adapter events (pump thread) ----------------------------------------------------------------------------
    def _on_conn(self, conn: str, detail: str = "") -> None:
        m = {"connected": "connected", "connecting": "connecting", "reconnecting": "reconnecting",
             "disconnected": "reconnecting", "unsupported": "unavailable"}
        self._call(self.set_state, m.get(conn, "error"), detail or (self.adapter.info.problem if self.adapter else ""))

    def _on_in(self, hm) -> None:
        if hm.kind not in ("text", "sms"):
            return
        f = RxFrame("text", hm.peer, self.cfg.gateway.callsign, text=hm.text, vd_id=hm.wire_id or None,
                    signal=SignalReport(), rx_time=hm.created or time.time(), raw_id=f"dm32:{hm.local}",
                    simulated=self.device_simulated)
        if self._loop and not self._loop.is_closed():
            asyncio.run_coroutine_threadsafe(self.deliver(f), self._loop)

    def _on_state(self, hm) -> None:
        st = str(getattr(hm.state, "value", hm.state))
        fut = self._pending.get(hm.local)
        if st in ("sent", "failed", "cancelled") and fut is not None:
            self._pending.pop(hm.local, None)
            self._call(_resolve, fut, (st, hm.error))
        if st == "delivered":
            ref = self._refs.pop(hm.local, None)
            if ref:
                f = RxFrame("ack", hm.peer, payload=ref.encode(), ack_for=hm.wire_id, raw_id=f"ack:{hm.local}")
                if self._loop and not self._loop.is_closed():
                    asyncio.run_coroutine_threadsafe(self.deliver(f), self._loop)

    # ---- gate inputs ----------------------------------------------------------------------------------------------
    def device_tx_ready(self) -> tuple[bool, str]:
        a = self.adapter
        if a is None or not a.connected:
            return False, "the DM32 is not connected"
        if a.armed:
            return True, ""
        now = time.monotonic()
        if now - self._last_arm_req > ARM_REQUEST_EVERY_S:
            self._last_arm_req = now
            with self._lock:
                try:
                    a.request_arm()                 # only shows "Host TX?" on the radio; never arms it
                except Exception:  # noqa: BLE001
                    pass
        return False, "waiting for the radio operator to allow Host TX on the DM32 keypad"

    def device_inhibited(self) -> bool | None:
        return self.adapter.tx_inhibit if self.adapter else None

    # ---- TX -------------------------------------------------------------------------------------------------------
    async def transmit(self, frame: TxFrame) -> TxResult:
        if not self.cfg.radio.tx_enabled:
            return TxResult(False, time.time(), time.time(), 0.0, "radio.tx_enabled is false")
        if frame.kind != "text":
            return TxResult(False, time.time(), time.time(), 0.0, "this backend sends text only (voice: firmware "
                                                                  "contract item, not implemented)")
        t0 = time.time()
        fut = self._loop.create_future()
        try:
            with self._lock:
                local = self.adapter.compose_and_submit(frame.dst, frame.text or "", receipt=frame.dst != "@ALL")
        except Exception as e:  # noqa: BLE001
            return TxResult(False, t0, time.time(), 0.0, f"refused by the SDK: {e}")
        self._pending[local] = fut
        if frame.ref:
            self._refs[local] = frame.ref
        prev = self.state
        self.set_state("tx")
        try:
            st, err = await wait_within(fut, frame.airtime_s + 20.0)
        except asyncio.TimeoutError:
            self._pending.pop(local, None)
            st, err = "failed", "no result from the radio in time (state unknown)"
        finally:
            self.set_state(prev if prev != "tx" else "connected")
        ok = st == "sent"
        return TxResult(ok, t0, time.time(), frame.airtime_s if ok else 0.0, err or st,
                        simulated=self.device_simulated, evidence="radio_reported" if ok else "")

    def health(self) -> dict:
        h = super().health()
        if self.adapter:
            h["radio"] = self.adapter.snapshot()
        return h


def _resolve(fut: asyncio.Future, val) -> None:
    if not fut.done():
        fut.set_result(val)

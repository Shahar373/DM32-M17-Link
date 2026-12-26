# SPDX-License-Identifier: MIT
"""Test doubles and helpers for the vehicle gateway tests (imported by the test modules; not a test file).

* :class:`FakeRadio`: a RadioBackend that records every transmission (start/end times, frames) and lets a test
  control the result, channel occupancy, device readiness and device inhibit. ``physical`` is chosen per instance.
* :func:`fake_adi_module`: a stand-in for pyadi-iio (``adi``) whose ``Pluto`` records TX buffers and attenuation
  changes and serves RX buffers a test prepared (IQ made by the gateway's own modem).
* :class:`FakeRxSource`: an ``m17link_sdr.sources``-like IQ source for the split-SDR backend.
* :func:`wait_for` / :func:`wait_until`: polling helpers with a deadline (async / sync).
"""
from __future__ import annotations

import asyncio
import threading
import time
import types
from dataclasses import dataclass

import numpy as np

from m17link_vgw.radio.base import Capabilities, ChannelState, Identity, RadioBackend, RxFrame, TxFrame, TxResult


async def wait_for(cond, timeout: float = 5.0, step: float = 0.02, what: str = "condition"):
    """Poll ``cond()`` until it returns a truthy value (returned) or fail after ``timeout`` seconds."""
    end = time.monotonic() + timeout
    while True:
        v = cond()
        if v:
            return v
        if time.monotonic() > end:
            raise AssertionError(f"timed out after {timeout} s waiting for {what}")
        await asyncio.sleep(step)


def wait_until(cond, timeout: float = 5.0, step: float = 0.02, what: str = "condition"):
    end = time.monotonic() + timeout
    while True:
        v = cond()
        if v:
            return v
        if time.monotonic() > end:
            raise AssertionError(f"timed out after {timeout} s waiting for {what}")
        time.sleep(step)


def wait_sent(client, mid: str, timeout: float = 5.0, what: str = "sent", gw=None) -> dict:
    """For a message to a station that answers: TRANSMITTED turns into ACKNOWLEDGED a moment later, so a late observer
    must accept either (S4-21). Stricter for it: the radio was given this message exactly once."""
    last = {}

    def done():
        last.update(client.get(f"/api/v1/messages/{mid}").json())
        return last["state"] in ("TRANSMITTED", "ACKNOWLEDGED")

    try:
        wait_until(done, timeout=timeout, what=what)
    except AssertionError as e:
        raise AssertionError(f"{e}; last state {last.get('state')!r}, error {last.get('error')!r}") from None
    log = (gw or client.gw).backend.tx_log
    assert [t["ref"] for t in log].count(mid) == 1, log
    return last


class FakeRadio(RadioBackend):
    """Records transmissions. ``result_ok`` / ``raise_on_tx`` choose the outcome; ``tx_time`` the key-up length."""

    kind = "fake"

    def __init__(self, physical: bool = False, tx_time: float = 0.0):
        super().__init__()
        self.physical = physical
        self.tx_time = tx_time
        self.transmissions: list[dict] = []
        self.result_ok = True
        self.raise_on_tx: Exception | None = None
        self.busy: bool | None = False
        self.busy_fn = None
        self.channel_age = 0.0
        self.channel_report = None
        self.ready: tuple[bool, str] = (True, "")
        self.ready_fn = None
        self.inhibit: bool | None = None
        self.active = 0
        self.max_active = 0
        # a test double stands for a working radio unless a test says otherwise (the scheduler waits while the
        # radio is not connected, reconnecting or unavailable)
        self.state = "connected"

    def identity(self) -> Identity:
        return Identity("fake", self.physical, model="test double")

    def capabilities(self) -> Capabilities:
        return Capabilities(rx_packet=True, tx_packet=True, rx_voice=True, tx_voice=True, voice_modes=(3200, 1600),
                            channel_occupancy=True)

    async def start(self) -> None:
        self.set_state("connected")

    async def stop(self) -> None:
        self.set_state("stopped")

    def channel_state(self) -> ChannelState:
        """``busy`` True / False / None (unknown), measured ``channel_age`` seconds ago; ``channel_report`` (a
        ChannelState, or a callable returning one) replaces the whole report when a test needs an odd one."""
        r = self.channel_report
        if r is not None:
            return r() if callable(r) else r
        b = self.busy_fn() if self.busy_fn else self.busy
        return ChannelState(b, "fake", age_s=None if b is None else self.channel_age,
                            state="" if b is None else ("BUSY" if b else "IDLE"))

    def device_tx_ready(self):
        return self.ready_fn() if self.ready_fn else self.ready

    def device_inhibited(self):
        return self.inhibit

    async def transmit(self, frame: TxFrame) -> TxResult:
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        t0 = time.monotonic()
        try:
            if self.tx_time:
                await asyncio.sleep(self.tx_time)
            if self.raise_on_tx is not None:
                raise self.raise_on_tx
        finally:
            self.active -= 1
            self.transmissions.append({"ref": frame.ref, "kind": frame.kind, "dst": frame.dst, "text": frame.text,
                                       "start": t0, "end": time.monotonic(), "frame": frame})
        return TxResult(self.result_ok, time.time(), time.time(), frame.airtime_s,
                        "fake ok" if self.result_ok else "fake radio failure",
                        simulated=not self.physical, evidence=("iq_sent" if self.result_ok else ""))

    @property
    def refs(self) -> list[str]:
        return [t["ref"] for t in self.transmissions]


# ---- fake pyadi-iio -----------------------------------------------------------------------------------------------
class FakePluto:
    """Mimics the attributes the gateway's PlutoDevice uses. ``rx_chunks`` is consumed by ``rx()``."""

    instances: list["FakePluto"] = []

    def __init__(self, uri: str = ""):
        self.uri = uri
        self.tx_buffers: list[tuple[np.ndarray, float]] = []     # (samples, attenuation while transmitting)
        self.atten_history: list[float] = []
        self._atten = 0.0
        self.rx_chunks: list[np.ndarray] = []
        self.rx_buffer_size = 1000
        self.sample_rate = 0
        self.lock = threading.Lock()
        self.rx_calls = 0
        FakePluto.instances.append(self)

    @property
    def tx_hardwaregain_chan0(self) -> float:
        return self._atten

    @tx_hardwaregain_chan0.setter
    def tx_hardwaregain_chan0(self, v: float) -> None:
        self._atten = float(v)
        self.atten_history.append(float(v))

    def tx(self, iq) -> None:
        self.tx_buffers.append((np.asarray(iq).copy(), self._atten))

    def tx_destroy_buffer(self) -> None:
        pass

    def rx_destroy_buffer(self) -> None:
        pass

    def rx(self) -> np.ndarray:
        self.rx_calls += 1
        time.sleep(0.002)
        with self.lock:
            if self.rx_chunks:
                return self.rx_chunks.pop(0)
        return np.zeros(int(self.rx_buffer_size), np.complex64)

    def feed(self, z: np.ndarray) -> None:
        """Queue ``z`` (already in ADC units) as RX buffers of ``rx_buffer_size`` samples."""
        n = int(self.rx_buffer_size)
        with self.lock:
            for i in range(0, len(z), n):
                self.rx_chunks.append(np.asarray(z[i:i + n], dtype=np.complex64))


def fake_adi_module() -> types.ModuleType:
    FakePluto.instances = []
    m = types.ModuleType("adi")
    m.Pluto = FakePluto
    return m


# ---- fake split-SDR RX source -----------------------------------------------------------------------------------------
@dataclass
class FakeBlock:
    z: np.ndarray
    wall: float
    gap: bool = False


class FakeRxSource:
    kind = "fake"

    def __init__(self, z: np.ndarray, block: int = 12500):
        self._z = np.asarray(z, dtype=np.complex64)
        self._i = 0
        self.block = block
        self.opened = False
        self.closed = False

    def open(self) -> None:
        self.opened = True

    def read(self, timeout: float = 1.0):
        time.sleep(0.002)
        if self._i >= len(self._z):
            return FakeBlock(np.zeros(self.block, np.complex64), time.time())
        b = self._z[self._i:self._i + self.block]
        self._i += self.block
        return FakeBlock(b, time.time())

    def close(self) -> None:
        self.closed = True


def text_rx_frame(src: str, text: str, *, dst: str = "GW1TST", rx_time: float | None = None,
                  vd_id: int | None = None, simulated: bool = True) -> RxFrame:
    return RxFrame("text", src, dst, text=text, rx_time=rx_time if rx_time is not None else time.time(),
                   vd_id=vd_id, simulated=simulated, raw_id=f"t:{src}:{text}:{rx_time}")


def location_rx_frame(src: str, lat: float, lon: float, *, age: float = 0.0, fix_valid: bool = True,
                      fix_time: float | None = None, **extra) -> RxFrame:
    now = time.time()
    loc = {"lat": lat, "lon": lon, "fix_valid": fix_valid, "fix_time": fix_time if fix_time is not None else now - age,
           "protocol": "test"} | extra
    return RxFrame("location", src, location=loc, rx_time=now, simulated=True, raw_id=f"p:{src}:{lat}:{lon}:{age}")

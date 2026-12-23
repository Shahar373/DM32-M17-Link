# SPDX-License-Identifier: MIT
"""SIMULATION: port 3 of the virtual DM32 as a radio with a transmitter would behave (``rawif.SimRadio``, the package's own model of the contract),
an HD air, and one complete partner station on it. Interface like ``m17link_hd.sim.ListenRadio``, which stays the model of receive-only firmware."""
from __future__ import annotations

import time

from m17link import bearer
from m17link_hd import objects, rawif, sim
from m17link_hd.store import Store


class _Wire:
    """The radio's end of the cable."""
    simulated = True

    def __init__(self, write):
        self.write, self.on_read = write, None


class _Air(sim.World):
    """The HD air shares the channel with the M17 one."""

    def __init__(self, medium, own, link, seed):
        super().__init__(link, seed)
        self.medium, self.own = medium, own

    def busy(self, radio):
        return super().busy(radio) or any(r is not self.own and r.on_air() for r in self.medium.radios) or self.own.on_air()

    def transmit(self, radio, frames):
        air = super().transmit(radio, frames)
        self.medium.occupy(air)
        return air


class HdPeer:
    def __init__(self, radio, me: str, partner: str, link="strong", *, tx_built_in=True, replies=True, seed=1):
        self.vr, self.partner = radio, partner
        self.write = lambda b: radio.out.append((radio.medium.clock() + radio.cfg.serial_latency_s, b))
        self.world = _Air(radio.medium, radio, link, seed)
        self.replies, self.silent, self.link = replies, False, link
        self.me = bearer.encode_callsign(me)
        self.remote = self.world.station(bearer.encode_callsign(partner), Store(":memory:", time.time), on_event=self._partner)
        self.wire = _Wire(self._say)
        self.radio = rawif.SimRadio(self.world, self.wire, armed=False, tx_built_in=tx_built_in, max_frames=64)       # as m17link-fp3-full
        self.world.radios.append(self.radio)
        self.t0, self.v0 = time.monotonic(), self.world.now
        self.mode = "hd_data"
        self.lapse, self.stats = 0.0, {"messages": 0, "tx_refused": 0}

    def _say(self, b):
        if not self.silent:
            self.write(b)

    def _partner(self, kind, info):
        """The simulated partner answers a text with a text."""
        if kind == "received" and self.replies and info["kind"] == "text":
            t = next(objects.unpack(r["data"]) for r in self.remote.inbox() if r["id"] == info["id"]).value()["text"]
            self.remote.send(info["peer"], objects.text(f"[simulated reply] {t[:200]}", int(time.time())))

    # ---- what the virtual radio calls (its lock is held) ----
    def message(self, payload: bytes):
        if self.silent:
            return
        self._sync()
        self.stats["messages"] += 1
        m = rawif.unpack(payload)
        if m and m[0] in (rawif.HELLO, rawif.RX_ENABLE):
            self.lapse = time.monotonic() + 30.0
        n = self.radio.stats["refused"]
        if m is None:
            self.radio.stats["bad_messages"] += 1
        else:
            self.radio._message(*m)
        self.stats["tx_refused"] += self.radio.stats["refused"] - n

    def _sync(self):
        armed = bool(self.vr.armed and not self.vr.inhibit)
        if self.radio.armed and not armed:
            self.radio.disarm()
        self.radio.armed = armed

    def poll(self):
        self._sync()
        if time.monotonic() > self.lapse:
            self.radio.rx_on = False
        self.world.run(self.v0 + time.monotonic() - self.t0)

    def restart(self):
        """The radio rebooted: its burst buffer is gone."""
        self.world.stop(self.radio)
        self.radio.load, self.radio.keyed, self.radio.rx_on = None, False, False

    def set_mode(self, mode: str):
        self.mode, self.radio.running = mode, mode == "hd_data"

    def ptt(self):
        """The operator presses PTT: a burst of ours ends."""
        r = self.radio
        if r.load:
            burst, r.load, r.keyed = r.load["id"], None, False
            self.world.stop(r)
            r._state(burst, rawif.ABORTED, rawif.R_OPERATOR)

    def set_link(self, name: str):
        self.remote.rx.accept = (lambda key, data: False) if name == "refusing" else self.remote._accept
        self.world.default = sim.Trace(-99.0) if name == "off" else sim.Trace(*sim.LINKS["strong" if name == "refusing" else name], seed=1)
        self.link = name

    def hear_object(self, _src, _dst, obj, **_):
        """The partner sends us an object, with its own ARQ."""
        self.world.at(0, lambda: self.remote.send(self.me, obj))

# SPDX-License-Identifier: MIT
"""SIMULATION: port 3 of the virtual DM32 as a radio with a transmitter would behave (``rawif.SimRadio``, the package's own model of the contract),
an HD air, and one complete partner station on it. Interface like ``m17link_hd.sim.ListenRadio``, which stays the model of receive-only firmware."""
from __future__ import annotations

import struct
import time

from m17link import bearer
from m17link_hd import liveif, objects, rawif, sim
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


class LivePeer:
    """The radio's end of HD LIVE over the cable (docs/fp3/HD_VOICE_SERIAL.md), and one partner that says back what it hears. A model of the
    contract for this gateway's tests: the firmware session tests the same host code against the firmware's own C code."""
    RING, FIRST, FILL_S, CLEAR_S, LATE, LONGEST = 32, 4, 2.0, .9, 10, 750

    def __init__(self, radio, partner: str, mode, clock=time.monotonic):
        self.vr, self.partner, self.mode, self.clock = radio, partner, mode, clock
        self.write = lambda b: radio.out.append((radio.medium.clock() + radio.cfg.serial_latency_s, b))
        self.rx_until, self.call, self.last, self.playing, self.rid = 0.0, None, None, None, 0
        self.echo, self.silent, self.drop_units, self.on_air_calls = True, False, set(), []
        self.stats = {"begins": 0, "refused": 0, "writes_while_handing_over": 0}
        self.own = bearer.encode_callsign(radio.cfg.callsign)

    def _say(self, op, body):
        if not self.silent:
            self.write(rawif.pack(op, body))

    def _ms(self):
        return int(self.clock() * 1000) & 0xFFFFFFFF

    def _state(self, call, state, why=0, units=0, filled=0):
        self._say(liveif.TX_STATE, struct.pack(">HBBHBI", call, state, why, units, filled, self._ms()))

    def message(self, op, b):
        now = self.clock()
        self.stats["writes_while_handing_over"] += bool(self.playing and self.playing["n"])
        if op == liveif.HELLO:
            self.rx_until = max(self.rx_until, now + 30) if self.rx_until else 0.0
            f = 1 | 2 | 4 * bool(self.vr.armed) | 8 * (self.mode() == "hd_live") | 16 * bool(self.vr.inhibit)
            self._say(liveif.INFO, bytes([1, f, 1, 22, 8, self.FIRST, self.RING, 30]))
        elif op == liveif.RX_ENABLE:
            self.rx_until = now + 30 if b[0] else 0.0
        elif op == liveif.BEGIN:
            self._begin(b, now)
        elif self.call and int.from_bytes(b[:2], "big") == self.call["id"]:
            c = self.call
            if op == liveif.DATA:
                at = int.from_bytes(b[2:4], "big")
                for i in range(4, len(b), liveif.UNIT):
                    if at >= len(c["units"]) and at - c["got"] < self.RING:
                        while len(c["units"]) < at:
                            c["units"].append(None)
                        c["units"].append(b[i:i + liveif.UNIT])
                    at += 1
            elif op == liveif.ABORT:
                self._over(rawif.ABORTED, 0)
            elif op == liveif.END:
                c["total"] = int.from_bytes(b[2:4], "big")
                if not c["total"]:
                    self._over(rawif.ABORTED, 0)
            if self.call:
                self._say(liveif.TX_LEVEL, struct.pack(">HHB", c["id"], len(c["units"]), max(0, len(c["units"]) - c["got"])))

    def _begin(self, b, now):
        call, dst, src, codec = struct.unpack(">H6s6sB", b[:15])
        self.stats["begins"] += 1
        if self.last and self.last[0] == call:
            self._state(*self.last)
            return
        src = int.from_bytes(src, "big")
        asked = getattr(self.vr, "status_asked", lambda: True)()
        why = (rawif.R_NOT_ASKED if not asked else rawif.R_BUSY if self.call else liveif.R_CODEC if codec != liveif.IMBE else rawif.R_MODE if self.mode() != "hd_live" else rawif.R_NOT_ARMED
               if not self.vr.armed else rawif.R_CHECK if self.vr.inhibit else liveif.R_SOURCE if src not in (0, self.own) else 0)
        if why:
            self.stats["refused"] += 1
            self._state(call, rawif.REFUSED, why)
            return
        self.call = {"id": call, "dst": bearer.decode_callsign(int.from_bytes(dst, "big")), "units": [], "got": 0, "total": None, "at": now, "asked": None, "air": None,
                     "filled": 0, "late": 0, "heard": []}
        self._state(call, rawif.ACCEPTED)
        self._say(liveif.TX_LEVEL, struct.pack(">HHB", call, 0, 0))

    def _over(self, state, why):
        c, self.call = self.call, None
        self.last = (c["id"], state, why, c["got"], c["filled"])
        self._state(*self.last)
        self.vr.medium.busy_until = min(self.vr.medium.busy_until, self.vr.medium.clock())
        if c["air"] is not None:
            self.on_air_calls.append({"dst": c["dst"], "units": c["heard"], "state": rawif.TX_NAMES[state]})
            if self.echo and len(c["heard"]) > 2:
                self.hear(b"".join(c["heard"]), delay=1.0)

    def poll(self):
        now, c = self.clock(), self.call
        if c:
            if self.vr.inhibit or not self.vr.armed:
                self._over(rawif.ABORTED if c["air"] is not None else rawif.REFUSED, rawif.R_CHECK if self.vr.inhibit else rawif.R_NOT_ARMED)
            elif c["air"] is None:
                if len(c["units"]) >= self.FIRST or c["total"] is not None and len(c["units"]) >= c["total"]:
                    c["asked"] = c["asked"] or now
                    if not self.vr.medium.busy():
                        c["air"] = now
                        self._state(c["id"], rawif.ON_AIR)
                    elif now - c["asked"] > self.CLEAR_S:
                        self._over(rawif.REFUSED, rawif.R_CHANNEL)
                elif now - c["at"] > self.FILL_S:
                    self._over(rawif.EXPIRED, 0)
            else:
                self._on_air(c, now)
        self._play(now)

    def _on_air(self, c, now):
        self.vr.medium.occupy(.1)
        while self.call and now - c["air"] >= .04 * (c["got"] + 1):
            if c["total"] is not None and c["got"] >= c["total"]:
                self._over(rawif.DONE, 0)
            elif c["got"] >= self.LONGEST:
                self._over(rawif.ABORTED, rawif.R_TIMEOUT)
            else:
                u = c["units"][c["got"]] if c["got"] < len(c["units"]) else None
                if c["got"] >= len(c["units"]):
                    c["units"].append(None)
                c["late"] = 0 if u else c["late"] + 1
                c["filled"] += not u
                c["got"] += 1
                c["heard"].append(u or bytes(22))
                if c["late"] >= self.LATE:
                    self._over(rawif.ABORTED, liveif.R_LATE)

    # ---- a call that the radio hears ----
    def hear(self, frames: bytes, src=None, dst="@ALL", delay=0.0, first=0, end=True):
        self.playing = {"units": [frames[i:i + 22] for i in range(0, len(frames), 22)], "src": src or self.partner, "dst": dst, "at": self.clock() + delay, "n": 0,
                        "first": first, "end": end}

    def _play(self, now):
        p = self.playing
        if not p or now < p["at"]:
            return
        if self.mode() == "standard":
            self.playing = None
            return
        on = now < self.rx_until or p["n"]
        self.vr.medium.occupy(.15)
        if not p["n"] and on:
            self.rid = self.rid + 1 & 0xFFFF
            self._say(liveif.RX_START, struct.pack(">H6s6sBBI", self.rid, *(bearer.encode_callsign(x).to_bytes(6, "big") for x in (p["src"], p["dst"])), 1,
                                                 int(p["first"] > 0), self._ms()))
        while p["n"] < len(p["units"]) and now - p["at"] >= .04 * (p["n"] // 2 * 2 + 2):
            u = p["units"][p["n"]]
            if on and p["n"] not in self.drop_units:
                self._say(liveif.RX_DATA, struct.pack(">HHBB", self.rid, p["first"] + p["n"], int(u is None), 0) + (u or bytes(22)))
            p["n"] += 1
        if p["n"] >= len(p["units"]):
            self.playing = None
            if on and p["end"]:
                self._say(liveif.RX_END, struct.pack(">HHBI", self.rid, p["first"] + p["n"], 0, self._ms()))

    def ptt(self):
        """The operator holds PTT: the line is grounded and nothing of ours arrives any more, so the audio runs out."""
        if self.call:
            self.call["id"] = -1

    def restart(self):
        self.call = self.last = self.playing = None
        self.rx_until = 0.0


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
        elif m[0] == rawif.TX_BEGIN and self.radio.tx_built_in and not getattr(self.vr, "status_asked", lambda: True)():
            self.radio._state(int.from_bytes(m[1][:2], "big"), rawif.REFUSED, rawif.R_NOT_ASKED)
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

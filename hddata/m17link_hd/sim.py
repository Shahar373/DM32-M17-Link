# SPDX-License-Identifier: MIT
"""Simulated air for HD DATA stations: a virtual clock, half-duplex radios and frame losses taken from the research measurements. SIMULATION.

Losses come from research/m17link-hd-voice-data/results/data_fer.json: frame error rates of the DM32 receiver model over C/N0, measured on IQ
samples. For every frame the C/N0 at its moment gives its chance; a lost frame reaches the host as noise and goes through the real decoder.
Both directions of a path, HD and M17 frames, see the same trace (research limits: no real radio, no adjacent-channel signals)."""
from __future__ import annotations

import bisect
import functools
import heapq
import itertools
import json
import math
import random
import struct
import time
from pathlib import Path

import numpy as np

from m17link import kiss
from m17link.telemetry import devtel

from . import arq, objects, rawif, voice
from . import wire as W
from .station import Station
from .store import Store

FER = Path(__file__).resolve().parents[2] / "research/m17link-hd-voice-data/results/data_fer.json"
FRAME_NAMES = {1: "mcs1", 2: "mcs2", 3: "mcs3"}
AUDIBLE = 42.0                                                             # dB-Hz: below this a radio does not notice a signal


@functools.cache
def _curve(frame):
    r = sorted((x["cn0"], x["fer"]) for x in json.loads(FER.read_text())["rows"] if x["frame"] == frame and x["doppler"] == 0)
    return [x for x, _ in r], [y for _, y in r]


def frame_loss(frame: str, cn0: float) -> float:
    """frame: header_x2, mcs1..3, m17_packet or m17_lsf. Linear between the measured points, certain loss below them."""
    x, y = _curve(frame)
    if cn0 < x[0]:
        return 1.0
    i = bisect.bisect_right(x, cn0)
    return y[-1] if i == len(x) else y[i - 1] + (y[i] - y[i - 1]) * (cn0 - x[i - 1]) / (x[i] - x[i - 1])


class Trace:
    """C/N0 between two stations over time: a mean, Rayleigh fading (12 waves) when doppler_hz > 0, and times when nothing gets through."""

    def __init__(self, cn0=56.0, doppler_hz=0.0, seed=1, outages=()):
        self.mean, self.doppler, self.outages = cn0, doppler_hz, list(outages)
        r = random.Random(seed)
        self.waves = [(math.cos(2 * math.pi * (k + r.random()) / 12), 2 * math.pi * r.random()) for k in range(12)]

    def cn0(self, t):
        if any(a <= t < b for a, b in self.outages):
            return -99.0
        if not self.doppler:
            return self.mean
        re = im = 0.0
        for c, p in self.waves:
            a = 2 * math.pi * self.doppler * c * t + p
            re, im = re + math.cos(a), im + math.sin(a)
        return self.mean + 10 * math.log10((re * re + im * im) / len(self.waves) + 1e-9)


LINKS = {"strong": (56.0, 0.0), "medium": (48.5, 0.0), "weak": (46.5, 0.0), "fading": (56.0, 4.0)}


class Pipe:
    """Two ends of a simulated USB link with a byte rate."""

    class End:
        simulated = True

        def __init__(self, world, rate):
            self.world, self.rate, self.free, self.other, self.on_read, self.fault = world, rate, 0.0, None, None, None

        def write(self, b):
            if self.fault:
                b = self.fault(b)
            self.free = max(self.free, self.world.now) + len(b) / self.rate
            self.world.at(self.free - self.world.now, lambda: self.other.on_read(b))

    def __init__(self, world, rate=100_000.0):
        self.host, self.radio = self.End(world, rate), self.End(world, rate)
        self.host.other, self.radio.other = self.radio, self.host


class World:
    def __init__(self, link="strong", seed=1):
        self.now, self.q, self.n = 0.0, [], itertools.count()
        self.rng = random.Random(seed)
        self.np_rng = np.random.default_rng(seed)
        self.radios, self.paths, self.sending = [], {}, {}                 # sending: radio -> (start, end, token)
        self.default = link if isinstance(link, Trace) else Trace(*LINKS[link], seed=seed)

    # ---- clock ----------------------------------------------------------------------------------------------------------
    def at(self, delay, call):
        heapq.heappush(self.q, (self.now + max(0.0, delay), next(self.n), call))

    def run(self, until=math.inf):
        """Handle events up to `until`; returns the time of the next one or None."""
        while self.q and self.q[0][0] <= until:
            self.now, _, call = heapq.heappop(self.q)
            call()
        if until < math.inf:
            self.now = max(self.now, until)
        return self.q[0][0] if self.q else None

    # ---- the air --------------------------------------------------------------------------------------------------------
    def path(self, a, b) -> Trace:
        return self.paths.get(frozenset((id(a), id(b))), self.default)

    def busy(self, radio):
        return any(r is not radio and self.path(r, radio).cn0(self.now) > AUDIBLE for r in self.sending)

    def stop(self, radio):
        self.sending.pop(radio, None)

    def transmit(self, radio, frames):
        air = W.air_s(len(frames))
        token = (self.now, self.now + air, object())
        self.sending[radio] = token
        self.at(air, lambda: self.sending.get(radio) is token and self.sending.pop(radio))
        for r in self.radios:
            if r is not radio:
                self._reach(radio, r, token, frames)
        return air

    def _reach(self, a, b, token, frames):
        path, state = self.path(a, b), {"id": None, "n": 0}
        kind = next((k for k, v in W.MCS.items() if frames[-1].kind == W.S_DATA and self._mcs(frames) == k), 1)

        def frame(i):
            f, t = frames[i], self.now
            if self.sending.get(a) is not token or b in self.sending:
                return
            cn0 = path.cn0(t)
            if cn0 <= AUDIBLE:
                return
            if state["id"] is None:
                state["id"] = b.rx_start()
            if f.kind == W.S_HEADER:                                       # the pair was measured together: one draw, both frames
                if "head" not in state:
                    state["head"] = self.rng.random() < frame_loss("header_x2", cn0)
                lost = state["head"]
            else:
                lost = self.rng.random() < frame_loss(FRAME_NAMES[kind], cn0)
            lost |= any(r is not a and r is not b and self.path(r, b).cn0(t) > AUDIBLE for r in self.sending)     # two at once
            state["n"] = i + 1
            b.rx_frame(state["id"], i, f.kind, self.np_rng.normal(0, 3, 368) if lost else 5 * W.hard_llr(f.coded), 0 if lost else 200)

        def end():
            if state["id"] is not None:
                b.rx_end(state["id"], state["n"])
        for i in range(len(frames)):
            self.at(.04 * (i + 2), functools.partial(frame, i))
        self.at(token[1] - self.now, end)

    @staticmethod
    def _mcs(frames):
        """The air knows the rate from the header, as a receiver does."""
        h = W._parse_header(W.decode(W.hard_llr(frames[0].coded), W.HEADER_BITS)[0])
        return h["codec"] if h else 1

    # ---- stations -------------------------------------------------------------------------------------------------------
    def station(self, me, store=None, armed=True, tx_built_in=True, pipe_rate=100_000.0, **kw) -> Station:
        pipe = Pipe(self, pipe_rate)
        radio = rawif.SimRadio(self, pipe.radio, armed, tx_built_in)
        self.radios.append(radio)
        kw.setdefault("seed", self.rng.randrange(1 << 30))
        s = Station(me, pipe.host, store or Store(wall=lambda: self.now), lambda: self.now, self.at, **kw)
        s.sim_radio, s.pipe = radio, pipe
        self.run(self.now + .01)                                           # the greeting
        return s

    def remove(self, station):
        """The program or the radio of this station stops, in the middle of whatever it does."""
        station.stopped = True
        self.stop(station.sim_radio)
        self.radios.remove(station.sim_radio)
        station.pipe.host.on_read = station.pipe.radio.on_read = lambda b: None

    def settle(self, *stations, limit=3600.0):
        """Run until every station is idle -> seconds it took."""
        t = self.now
        while self.q and not all(s.idle for s in stations):
            self.run(self.q[0][0])
            if self.now - t > limit:
                raise TimeoutError("stations do not come to rest")
        return self.now - t


HANDHELD = arq.Limits(max_object=1024, max_partials=1, partial_ttl_s=120.0, remember=16)     # what hddata/c/m17l_hdmin.h has room for


# ---- a radio that only receives ------------------------------------------------------------------------------------------
class ListenRadio:
    """SIMULATION of the laboratory firmware's receiving half on KISS port 3. It has no transmitter and says so.

    write(bytes) goes to the computer. What it "hears" is made here (hear, hear_object), either at once or, with paced=True, in real time as
    poll() is called. fault(bytes) -> bytes, if set, spoils single messages on the line."""
    LAPSE_S = 30.0

    def __init__(self, write, clock=time.monotonic, paced=False, simulated=False):
        self.write, self.clock, self.paced = write, clock, paced
        self.flags = rawif.CAP_SIMULATED if simulated else 0
        self.decoder, self.fault, self.silent = kiss.Decoder(), None, False
        self.session = 0
        self.stats = {"messages": 0, "tx_refused": 0, "frames_not_sent": 0}
        self.restart()

    def restart(self):
        self.t0, self.rid, self.asked, self.on, self.due = self.clock(), 0, -math.inf, False, []

    def feed(self, data: bytes):
        for f in self.decoder.feed(data):
            if f.port == rawif.PORT and f.cmd == kiss.CMD_DATA:
                self.message(f.payload)

    def message(self, payload: bytes):
        m = rawif.unpack(payload)
        if m is None or self.silent:
            return
        op, b = m
        self.stats["messages"] += 1
        if op == rawif.HELLO:
            self.asked = self.clock()
            self._say(rawif.HELLO_REPLY, bytes([rawif.VERSION, self.flags, rawif.MAX_FRAMES, 4]))
        elif op == rawif.RX_ENABLE and len(b) == 1:
            self.asked, self.on = self.clock(), b[0] == 1
        elif op in (rawif.TX_BEGIN, rawif.TX_COMMIT) and len(b) >= 2:
            self.stats["tx_refused"] += 1
            self._say(rawif.TX_STATE, b[:2] + struct.pack(">BBI", rawif.REFUSED, rawif.R_TX_OFF, self._ms()))

    def _ms(self, ahead=0.0):
        return int((self.clock() - self.t0 + ahead) * 1000) & 0xFFFFFFFF

    def _say(self, op, body):
        b = rawif.pack(op, body)
        if self.fault:
            b = self.fault(b)
        if b:
            self.write(b)

    def poll(self):
        now = self.clock()
        while self.due and self.due[0][0] <= now:
            _, op, body = self.due.pop(0)
            if self.on and now - self.asked <= self.LAPSE_S:
                self._say(op, body)
            else:
                self.stats["frames_not_sent"] += 1

    def hear(self, frames, lost=(), at=0.0) -> float:
        """One burst on the air, `at` seconds from now; frames in `lost` arrive as noise -> seconds on air."""
        self.rid = self.rid + 1 & 0xFFFF
        t = self.clock()
        rng = np.random.default_rng(self.rid)
        for i, f in enumerate(frames):
            soft = rng.normal(0, 3, W.CODED_BITS) if i in lost else 5 * W.hard_llr(f.coded)
            when = at + W.FRAME_S * (i + 1)
            self.due.append((t + when if self.paced else t, rawif.RX_FRAME, struct.pack(">HBBIB", self.rid, i, f.kind, self._ms(when), 200) + rawif.soft_pack(soft)))
        air = W.air_s(len(frames))
        self.due.append((t + at + air if self.paced else t, rawif.RX_END, struct.pack(">HBI", self.rid, len(frames), self._ms(at + air))))
        self.poll()
        return air

    def hear_object(self, src: int, dst: int, obj, mcs=3, lost=(), policy=arq.Policy()) -> str:
        """A whole transfer by a real sender machine that never gets an answer -> how it ended THERE."""
        self.session = self.session + 1 & 0xFFFF
        s, at = arq.Sender(src, dst, obj.pack(), self.session, mcs, policy), max(0.0, self.due[-1][0] - self.clock() + 1) if self.due else 0.0
        while (m := s.next(at)) is not None:
            at += self.hear(W.encode(m), lost if isinstance(m, W.Data) else (), at) + Station.ANSWER_S + s.wait_s()
        return s.state


class ListenLink:
    """The computer's end of a direct line to a ListenRadio: a transport for rxsession.RxSession."""
    simulated = True

    def __init__(self, clock=time.monotonic, paced=False):
        self.on_read, self.broken = lambda b: None, False
        self.radio = ListenRadio(lambda b: self.on_read(b), clock, paced)

    def write(self, b):
        if self.broken:
            raise OSError("simulated cable unplugged")
        self.radio.feed(b)


EXAMPLES = ("text", "position", "telemetry", "file", "voice_imbe", "voice_opus")


def example(kind: str, now: float = 0.0):
    """An object for demonstrations: invented content, marked as an example wherever the kind has room for it."""
    now = int(now)
    if kind == "text":
        return objects.text("שלום! הודעת HD לדוגמה (סימולציה) 73, 14:30. HD example message (simulation).", now)
    if kind == "position":
        return objects.position(32.0853, 34.7818, alt_m=21, fix_time=now or None, source="gps", fix_dimension=3, created=now)
    if kind == "telemetry":
        return objects.telemetry(devtel.DT1(role="handheld", battery_mv=7820, battery_pct=76, gps="fix_3d", satellites=9, uptime_s=5400), now)
    if kind == "file":
        return objects.file("example-simulation.txt", ("HD DATA example file (simulation).\nקובץ לדוגמה (סימולציה).\n" * 12).encode(), now)
    if kind in ("voice_imbe", "voice_opus"):
        return objects.voice_message(voice.encode(fake_speech(2.4), "imbe_4400" if kind == "voice_imbe" else "opus_8000", synthetic=True), now)
    raise ValueError(f"unknown example {kind!r}: {', '.join(EXAMPLES)}")


def fake_speech(seconds: float) -> np.ndarray:
    """Something a speech codec accepts: a gliding buzz through two moving formants, in syllables. SYNTHETIC."""
    t = np.arange(int(seconds * voice.RATE)) / voice.RATE
    f0 = 120 + 20 * np.sin(2 * np.pi * .7 * t)
    phase, x = 2 * np.pi * np.cumsum(f0) / voice.RATE, np.zeros(t.size)
    f1, f2 = 500 + 200 * np.sin(2 * np.pi * 1.1 * t), 1500 + 400 * np.sin(2 * np.pi * .8 * t)
    for k in range(1, 25):
        f = k * f0
        x += np.sin(k * phase) * (np.exp(-((f - f1) / 180) ** 2) + .5 * np.exp(-((f - f2) / 250) ** 2) + .02)
    x *= np.clip(np.sin(2 * np.pi * 1.6 * t) + .5, 0, 1)
    return (9000 * x / np.abs(x).max()).astype(np.int16)

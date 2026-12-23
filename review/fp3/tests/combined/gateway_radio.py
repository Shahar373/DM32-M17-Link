# SPDX-License-Identifier: MIT
"""SIMULATION. The production Gateway (vehicle gateway, DM32 backend, SDK) on the serial line of the production radio firmware (tests/fp3/two.py: the
real radio core, host port, messenger and HD code on a fake board). A second radio hears the first. No port, no radio, no network, no Telegram.

    python gateway_radio.py <tree with gateway/ and tests/fp3> <temporary directory> <scenario>      -> last line: RESULT <json>

The line is real time: 60 ms of the radios' time each 60 ms."""
import asyncio
import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

TREE, TMP, NAME = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
for p in ("tests/fp3", "research/m17link-hd-voice-data", "sdr", "hddata", "host/sdk/python", "gateway", "gateway/tests/fixtures", "gateway/vgw"):
    sys.path.insert(0, str(TREE / p))
os.environ["M17LINK_RUN_DIR"] = os.path.join(TMP, "locks")
import m17link_vgw  # noqa: E402,F401
import numpy as np  # noqa: E402
import two  # noqa: E402
from vgw_fakes import wait_for  # noqa: E402

from m17link import kiss  # noqa: E402
from m17link_hd import rawif  # noqa: E402
from m17link_vgw.config import load  # noqa: E402
from m17link_vgw.core.gateway import Gateway  # noqa: E402
from m17link_vgw.radio.dm32 import Dm32SerialBackend  # noqa: E402

_connect = socket.socket.connect


def _local_only(self, addr):
    if isinstance(addr, tuple) and addr[0] not in ("127.0.0.1", "::1", "localhost"):
        raise OSError("the review tests never use the network")
    return _connect(self, addr)


socket.socket.connect = _local_only
A, B = "4X1AAA", "4X1BBB"


class World:
    """Radio a has the cable. Everything that touches a radio holds the lock."""

    def __init__(self, mode=two.STANDARD, receipts=1):
        self.lock, self.stop, self.carrier, self.plugged = threading.RLock(), False, False, True
        self.a, self.b = two.Radio(A), two.Radio(B)
        self.air = two.Air(self.a, self.b)
        for r in (self.a, self.b):                       # the messenger exists from the first second on
            r.receipts(receipts, 1)
            r.mode(mode)
        self.air.run(2)
        self.tx = {"a": 0, "b": 0}
        self.ops, self.dec, self.on_packet = [], kiss.Decoder(), None
        self.on_burst = None
        step = two.Radio.step
        two.Radio.step = lambda r, rx, soft, c: step(r, rx, soft, c or self.carrier)
        self.auto_accept, self.life = False, 0
        self.th = threading.Thread(target=self._run, daemon=True)
        self.th.start()

    def _run(self):
        due = time.monotonic()
        while not self.stop:
            with self.lock:
                self.air.run(two.STEP)
            due = max(due + two.STEP, time.monotonic() - 1)
            time.sleep(max(0, due - time.monotonic()))

    def write(self, b):
        for f in self.dec.feed(b):
            self.ops.append((f.port, f.cmd, bytes(f.payload)))
            if f.port in (0, 1) and f.cmd == 0 and self.on_packet:
                self.on_packet()
            m = rawif.unpack(f.payload) if f.port == rawif.PORT and f.cmd == 0 else None
            if m and self.on_burst and m[0] == rawif.TX_COMMIT:
                self.on_burst()
            if self.auto_accept and f.cmd == kiss.CMD_SETHARDWARE and f.payload[5:6] == bytes([kiss.OP_TX_ARM_REQUEST]):
                threading.Timer(.4, self.accept).start()
        with self.lock:
            self.a.write(b)

    def accept(self):
        """The operator says yes on the radio's own keys."""
        with self.lock:
            self.a.key(0)
            self.a.host_accept(1)

    def do(self, f):
        with self.lock:
            return f()

    def sent(self, r=None):
        """Transmissions of radio a so far."""
        return self.do(lambda: (r or self.a).get("tx_calls"))


class Line:
    """The transport that the SDK opens in place of a serial port."""

    def __init__(self, w):
        self.w, self.is_open, self.life = w, False, w.life

    def open(self):
        if not self.w.plugged:
            from m17link.client import TransportError
            raise TransportError("unplugged")
        self.is_open = True

    def close(self):
        self.is_open = False

    def describe(self):
        return "simulated line to the firmware"

    def write(self, b):
        if not self.w.plugged:
            raise OSError("unplugged")
        if self.life == self.w.life:
            self.w.write(b)

    def read(self, timeout):
        end = time.monotonic() + timeout
        while True:
            if not self.w.plugged:
                raise OSError("unplugged")
            with self.w.lock:
                b = self.w.a.read() if self.life == self.w.life else b""
            if b or time.monotonic() >= end:
                return b
            time.sleep(.005)


def cfg(sub="gw", **k):
    base = {"gateway": {"data_dir": os.path.join(TMP, sub), "callsign": A}, "radio": {"backend": "dm32", "tx_enabled": True, "min_tx_gap_s": 0.1},
            "telegram": {"enabled": False}, "security": {"auth_required": False}, "field": {"station": B}}
    for s, v in k.items():
        base[s] = {**base.get(s, {}), **v}
    return load(None, base)


class Gw:
    def __init__(self, w, **k):
        self.w = w
        self.c = cfg(**k)
        self.be = Dm32SerialBackend(self.c, transport_factory=lambda: Line(w), describe="simulated line")
        self.g = Gateway(self.c, backend=self.be)

    async def __aenter__(self):
        await self.g.start()
        await wait_for(lambda: self.be.state == "connected", timeout=20, what="connected")
        await wait_for(lambda: self.be.channel_state().busy is not None, timeout=20, what="the first status")
        return self

    async def __aexit__(self, *a):
        await self.g.stop()

    async def arm(self):
        self.w.auto_accept = True
        self.w.accept()                                  # the question may be on the display already
        d = self.g.arm_tx("review")
        self.be.device_tx_ready()
        await wait_for(lambda: self.be.device_tx_ready()[0], timeout=20, what="the radio's permission")
        return d

    def text(self, t):
        return self.g.messages.create(B, t, origin="web")["id"]

    def state(self, i):
        return self.g.messages.get(i)["state"]


FINAL = ("TRANSMITTED", "ACKNOWLEDGED", "FAILED", "DELIVERY_UNKNOWN", "CANCELLED", "EXPIRED")
HD = {"enabled": True, "source": "dm32", "partner": B, "transmit": True}


async def negotiation():
    """What the Gateway makes of this firmware."""
    w = World(two.DATA)
    async with Gw(w, hddata=HD) as x:
        await wait_for(lambda: (x.g.hddata.session.snapshot().get("radio") or {}).get("state") == "listening", timeout=20, what="HELLO")
        before = x.g.hddata.tx_state()
        await x.arm()
        await asyncio.sleep(1.5)
        i = x.be.adapter.info.to_dict()
        from m17link_vgw.core.protocols import table
        return dict(info=i, hd=x.g.hddata.session.snapshot()["radio"], hd_info=x.g.hddata.session.radio.info, tx_before=before, tx_armed=x.g.hddata.tx_state(),
                    protocols=table(x.g), problem=x.be.identity_problem(), status={k: v for k, v in x.be.adapter.state.status.items() if not isinstance(v, bytes)},
                    refused_writes=x.be.hdraw.counters["refused_writes"], armed=x.be.device_tx_ready()[0])


async def texts():
    """A text each way, in each of the radio's modes."""
    out = {}
    w = World()
    async with Gw(w) as x:
        i = x.text("before anybody allowed it")
        await asyncio.sleep(3)
        out["unarmed"] = [x.state(i), w.sent()]
        await x.arm()
        await wait_for(lambda: x.state(i) in FINAL, timeout=30, what="sent")
        for m, name in ((two.STANDARD, "standard"), (two.LIVE, "hd_live"), (two.DATA, "hd_data")):
            w.do(lambda: (w.a.mode(m), w.b.mode(m)))
            await asyncio.sleep(1)
            j = x.text(f"to the field {name}")
            await wait_for(lambda: x.state(j) in FINAL, timeout=30, what=name)
            await asyncio.sleep(2)
            w.do(lambda: w.b.send(two.PACKET, A, f"from the field {name}"))
            await wait_for(lambda: any(f"from the field {name}" == m["text"] for m in x.g.messages.list(direction="in")), timeout=20, what="inbound")
            await asyncio.sleep(3)
            got = [m["text"] for m in w.do(lambda: w.b.box(0))]
            out[name] = dict(state=x.state(j), at_the_field=got.count(f"to the field {name}"),
                             from_the_field=[m["text"] for m in x.g.messages.list(direction="in")].count(f"from the field {name}"),
                             field_says=w.do(lambda: w.b.box(1))[0]["state"])
    return out


async def late_packet():
    """The Gateway hands a text to the radio; at that moment another station starts. The operator stops everything at the Gateway. The channel clears."""
    out = {}
    for how in ("nothing", "disarm", "stopped"):
        w = World()
        x = Gw(w, gateway={"data_dir": os.path.join(TMP, how)})
        await x.__aenter__()
        try:
            await x.arm()
            await asyncio.sleep(1)
            n = w.sent()
            w.on_packet = lambda w=w: setattr(w, "carrier", True)
            i = x.text("do not send this")
            await wait_for(lambda: w.carrier, timeout=20, what="the packet on the cable")
            await asyncio.sleep(.4)
            w.on_packet = None
            before, seen = w.sent() - n, len(w.ops)
            if how == "disarm":
                x.g.disarm_tx("review")
                x.g.set_inhibit(True, "review")
            elif how == "stopped":
                await asyncio.wait_for(x.g.stop(), 20)
            await asyncio.sleep(.6)
            w.carrier = False
            await asyncio.sleep(4)
            told = {p[5] for port, cmd, p in w.ops[seen:] if cmd == kiss.CMD_SETHARDWARE and p[:4] == b"M17L"}
            out[how] = dict(before=before, sent=w.sent() - n, told_the_radio=bool(told & {kiss.OP_TX_DISARM, kiss.OP_ABORT}), state=x.state(i) if how != "stopped" else None)
        finally:
            if how != "stopped":
                await x.g.stop()
            w.stop = True
            w.th.join(2)
    return out


async def busy_for_long():
    """The channel gets busy as the text arrives at the radio, and stays so for a while. How often is the text on the air in the end?"""
    out = {}
    for hold in (3, 12, 35):
        w = World()
        async with Gw(w, gateway={"data_dir": os.path.join(TMP, f"busy{hold}")}, messaging={"retry_backoff_s": 1.0}) as x:
            await x.arm()
            await asyncio.sleep(1)
            n = w.sent()
            w.on_packet = lambda w=w: setattr(w, "carrier", True)
            i = x.text("once please")
            await wait_for(lambda: w.carrier, timeout=20, what="the packet on the cable")
            w.on_packet = None
            await asyncio.sleep(hold)
            at_the_end = x.state(i), x.g.messages.get(i)["error"]
            w.carrier = False
            await asyncio.sleep(15)
            out[str(hold)] = dict(sent=w.sent() - n, shown=[m["text"] for m in w.do(lambda: w.b.box(0))].count("once please"), while_busy=at_the_end,
                                  state=x.state(i))
        w.stop = True
        w.th.join(2)
    return out


async def gateway_repeats():
    """Texts with a receipt that the Gateway owns. The field radio answers the first; then it goes silent, and TX is taken back and given again."""
    w = World()
    async with Gw(w, messaging={"reliable": {"enabled": True, "ack_timeout_s": 3.0, "allow_physical": True, "ack_capable_stations": [B]}}) as x:
        await x.arm()
        out = {"owner": x.g.reliable.owner(), "why": x.g.reliable.owner_reason()}
        w.do(lambda: w.b.receipts(0, 1))
        for how in ("nothing", "disarm", "cancel"):
            n = w.sent()
            i = x.text(f"repeat {how}")
            await wait_for(lambda: x.state(i) in FINAL, timeout=20, what="first")
            if how == "disarm":
                x.g.disarm_tx("review")
                await asyncio.sleep(8)
                out["while_disarmed"] = w.sent() - n
                await x.arm()
            elif how == "cancel":
                try:
                    x.g.messages.cancel(i, "review")
                except Exception as e:  # noqa: BLE001
                    out["cancel_says"] = str(e)
            await asyncio.sleep(24)
            out[how] = dict(sent=w.sent() - n, state=x.state(i), shown=[m["text"] for m in w.do(lambda: w.b.box(0))].count(f"repeat {how}"))
        return out


async def radio_inhibit():
    """TX inhibit on the radio itself while a text waits."""
    w = World()
    async with Gw(w) as x:
        await x.arm()
        w.do(lambda: w.a.inhibit(1))
        await wait_for(lambda: x.be.device_inhibited() is True, timeout=40, what="the Gateway notices")
        n = w.sent()
        i = x.text("inhibited")
        await asyncio.sleep(6)
        return dict(sent=w.sent() - n, state=x.state(i), attempts=x.g.messages.get(i)["attempts"])


async def hd_to_the_gateway():
    """The field radio sends an HD DATA text to the station whose radio has the Gateway: not armed, then armed (for M17 texts)."""
    out = {}
    for armed in (False, True):
        w = World(two.DATA)
        async with Gw(w, gateway={"data_dir": os.path.join(TMP, f"hd{armed}")}, hddata=HD) as x:
            await wait_for(lambda: (x.g.hddata.session.snapshot().get("radio") or {}).get("state") == "listening", timeout=20, what="HELLO")
            if armed:
                await x.arm()
                await asyncio.sleep(1)
            w.do(lambda: w.b.send(two.HD, A, "hello by HD"))
            await wait_for(lambda: w.do(w.b.link)["state"] not in ("none", "waiting", "on_air"), timeout=60, what="the field radio's answer")
            await asyncio.sleep(1)
            out["armed" if armed else "unarmed"] = dict(
                field_says=w.do(w.b.link)["state"], at_the_gateway=len(x.g.hddata.session.received()), field_bursts=w.do(w.b.link)["bursts"],
                field_queries=w.do(w.b.link)["queries"], on_the_radio=sum(m["text"] == "hello by HD" for m in w.do(lambda: w.a.box(0))), answers=w.sent())
        w.stop = True
        w.th.join(2)
    return out


async def hd_cable_cut():
    """The cable goes while an HD DATA text comes in, and comes back."""
    w = World(two.DATA)
    async with Gw(w, hddata=HD) as x:
        await wait_for(lambda: (x.g.hddata.session.snapshot().get("radio") or {}).get("state") == "listening", timeout=20, what="HELLO")
        w.do(lambda: w.b.send(two.HD, A, "first " * 12))
        await asyncio.sleep(.3)
        w.plugged = False
        await wait_for(lambda: x.be.state != "connected", timeout=15, what="loss noticed")
        await asyncio.sleep(2)
        w.plugged = True
        await wait_for(lambda: x.be.state == "connected", timeout=40, what="reconnected")
        await wait_for(lambda: (x.g.hddata.session.snapshot().get("radio") or {}).get("state") == "listening", timeout=30, what="HELLO again")
        n = w.sent()
        w.do(lambda: w.b.send(two.HD, A, "second"))
        await wait_for(lambda: any(r["kind"] == "text" and r["value"]["text"] == "second" for r in x.g.hddata.session.received()), timeout=60, what="the second")
        return dict(thread=x.g.hddata.session._thread.is_alive(), received=[r["value"]["text"] for r in x.g.hddata.session.received()], sent_after=w.sent() - n)


async def hd_live():
    """An HD LIVE call on the channel while the Gateway has a text to send. Then a standard M17 call, which the Gateway records."""
    w = World(two.LIVE)
    async with Gw(w, radio={"dm32": {"voice_rx": True}}) as x:
        await x.arm()
        t = np.arange(8000) / 8000
        w.do(lambda: setattr(w.b, "mic", (6000 * np.sin(2 * np.pi * 300 * t[:480])).astype(np.int16)))
        n = w.sent()
        w.do(lambda: w.b.ptt(1))
        await asyncio.sleep(2.5)
        i = x.text("during the call")
        await asyncio.sleep(5)
        during, busy, heard = w.sent() - n, x.be.channel_state().busy, float(np.abs(np.concatenate(w.do(lambda: list(w.a.spk[-20:])))).mean())
        w.do(lambda: w.b.ptt(0))
        voices = len(x.g.voice.list())
        await wait_for(lambda: x.state(i) in FINAL, timeout=30, what="sent after the call")
        await asyncio.sleep(2)
        w.do(lambda: (w.b.mode(two.STANDARD), w.a.mode(two.STANDARD)))
        await asyncio.sleep(1)
        w.do(lambda: w.b.ptt(1))
        await asyncio.sleep(3)
        w.do(lambda: w.b.ptt(0))
        await asyncio.sleep(6)
        return dict(during=during, busy=busy, heard=heard, state=x.state(i), voices_after_hd=voices,
                    voices_after_m17=len(x.g.voice.list()), calls=[(v["codec"] if "codec" in v else "", v.get("duration_s"), v.get("state")) for v in x.g.voice.list()], violations=x.be.adapter.state.status.get("protocol_violations"))


async def second_program():
    """The Gateway is armed and stops. Another program opens the port at once and sends a packet: after a GET_INFO, or without a word (a plain KISS program)."""
    from m17link import bearer
    out = {}
    for hello in (True, False):
        w = World()
        x = Gw(w, gateway={"data_dir": os.path.join(TMP, f"second{hello}")})
        await x.__aenter__()
        await x.arm()
        await asyncio.sleep(1)
        await x.g.stop()
        w.auto_accept = False
        await asyncio.sleep(1)
        n = w.sent()
        other = Line(w)
        other.open()
        if hello:
            other.write(kiss.Control(kiss.OP_GET_INFO, 1, b"").frame())
            await asyncio.sleep(.5)
        other.write(kiss.encode(kiss.PORT_FULL, kiss.CMD_DATA, kiss.full_packet(bearer.make_lsf(B, A, False), b"\x05not allowed\0")))
        await asyncio.sleep(5)
        out["get_info" if hello else "silent"] = w.sent() - n
        w.stop = True
        w.th.join(2)
    return out


REAL = {**HD, "real_transmit": True}


async def hd_ready(x):
    await wait_for(lambda: (x.g.hddata.session.snapshot().get("radio") or {}).get("state") == "listening", timeout=20, what="HELLO")


def hd_state(x, i):
    return next(t["state"] for t in x.g.hddata.session.transfers() if t["id"] == i)


HD_END = ("DELIVERED", "UNKNOWN", "INTERRUPTED", "REJECTED", "CANCELLED")


async def hd_both_ways():
    """[hddata] real_transmit = true: HD DATA through the radio, in both directions, before and after the operator allowed it; a silent partner; M17 beside it."""
    w = World(two.DATA)
    async with Gw(w, hddata=REAL) as x:
        await hd_ready(x)
        out = {"tx_before": x.g.hddata.tx_state()}
        try:
            i = x.g.hddata.send("text", text="hd one")["id"]
        except Exception as e:  # noqa: BLE001
            out["refused_unarmed"], i = str(e), None
        await asyncio.sleep(4)
        out["sent_unarmed"] = w.sent()
        await x.arm()
        i = i or x.g.hddata.send("text", text="hd one")["id"]
        await wait_for(lambda: hd_state(x, i) in HD_END, timeout=40, what="hd one")
        out["first"] = dict(state=hd_state(x, i), sent=w.sent(), shown=[m["text"] for m in w.do(lambda: w.b.box(0))].count("hd one"))
        w.do(lambda: w.b.send(two.HD, A, "hd back"))
        await wait_for(lambda: w.do(w.b.link)["state"] not in ("none", "waiting", "on_air"), timeout=60, what="the field radio's answer")
        await asyncio.sleep(1)
        out["back"] = dict(field_says=w.do(w.b.link)["state"], at_the_gateway=len(x.g.hddata.session.received()))
        j, i = x.text("m17 beside it"), x.g.hddata.send("text", text="hd two")["id"]
        await wait_for(lambda: hd_state(x, i) in HD_END and x.state(j) in FINAL, timeout=60, what="both")
        out["beside"] = dict(hd=hd_state(x, i), m17=x.state(j), shown=sorted(m["text"] for m in w.do(lambda: w.b.box(0))))
        w.do(lambda: w.b.mode(two.STANDARD))
        n, i = w.sent(), x.g.hddata.send("text", text="nobody")["id"]
        await wait_for(lambda: hd_state(x, i) in HD_END, timeout=90, what="nobody")
        await asyncio.sleep(10)
        out["nobody"] = dict(state=hd_state(x, i), sent=w.sent() - n)
        return out | {"thread": x.g.hddata.session._thread.is_alive(), "errors": x.g.hddata.session.errors, "violations": x.be.adapter.state.status.get("protocol_violations")}


async def hd_late_burst():
    """The radio has a whole HD DATA burst; at that moment another station starts. Everything is stopped at the Gateway. The channel clears."""
    out = {}
    for how in ("nothing", "cancel", "disarm", "stopped"):
        w = World(two.DATA)
        x = Gw(w, gateway={"data_dir": os.path.join(TMP, how)}, hddata=REAL)
        await x.__aenter__()
        try:
            await hd_ready(x)
            await x.arm()
            await asyncio.sleep(1)
            n = w.sent()
            w.on_burst = lambda w=w: setattr(w, "carrier", True)
            i = x.g.hddata.send("text", text="do not send this")["id"]
            await wait_for(lambda: w.carrier, timeout=20, what="the burst on the cable")
            w.on_burst = None
            await asyncio.sleep(.4)
            before = w.sent() - n
            if how == "cancel":
                x.g.hddata.action(i, "cancel")
            elif how == "disarm":
                x.g.disarm_tx("review")
                x.g.set_inhibit(True, "review")
            elif how == "stopped":
                await asyncio.wait_for(x.g.stop(), 20)
            await asyncio.sleep(.8)
            w.carrier = False
            await asyncio.sleep(8)
            out[how] = dict(before=before, sent=w.sent() - n, shown=[m["text"] for m in w.do(lambda: w.b.box(0))].count("do not send this"),
                            state=hd_state(x, i) if how != "stopped" else None)
        finally:
            if how != "stopped":
                await x.g.stop()
            w.stop = True
            w.th.join(2)
    return out


async def hd_restart():
    """The Gateway ends while it waits for the receiver's answer, and starts again on the same data. Nothing goes out by itself; the operator resumes."""
    w = World(two.DATA)
    x = Gw(w, hddata=REAL)
    await x.__aenter__()
    await hd_ready(x)
    await x.arm()
    w.do(lambda: w.b.mode(two.STANDARD))
    n, i = w.sent(), x.g.hddata.send("text", text="over a restart")["id"]
    await wait_for(lambda: w.sent() > n, timeout=20, what="on air")
    await asyncio.sleep(1.5)
    await x.g.stop()
    w.do(lambda: w.b.mode(two.DATA))
    n = w.sent()
    async with Gw(w, hddata=REAL) as x:
        await hd_ready(x)
        out = {"after": hd_state(x, i)}
        await x.arm()
        await asyncio.sleep(12)
        out["sent_by_itself"] = w.sent() - n
        x.g.hddata.action(i, "resume")
        await wait_for(lambda: hd_state(x, i) in HD_END, timeout=60, what="resumed")
        out["resumed"] = hd_state(x, i)                  # the receiver changed its mode meanwhile, so it cannot prove that it never had it: unknown is right
        if out["resumed"] == "UNKNOWN":
            j = x.g.hddata.action(i, "send-again")["id"]
            await wait_for(lambda: hd_state(x, j) in HD_END, timeout=60, what="again")
            out["again"] = hd_state(x, j)
        return out | {"shown": [m["text"] for m in w.do(lambda: w.b.box(0))].count("over a restart")}


LIVE_CFG = {"enabled": True, "transmit": True, "real_transmit": True, "outbound": "imbe_4400"}


def tone(n, f=300):
    return (6000 * np.sin(2 * np.pi * f * np.arange(n) / 8000)).astype("<i2")


async def talk(x, seconds, at=None, do=None, vanish=False):
    """The page's push-to-talk, in real time: 40 ms of PCM each."""
    t0, k = time.monotonic(), 0
    pcm = tone(int(seconds * 8000)).tobytes()
    told = []

    async def receive():
        nonlocal k
        if at is not None and k * .04 >= at and not told.count("done"):
            told.append("done")
            r = do()
            if asyncio.iscoroutine(r):
                asyncio.get_running_loop().create_task(r)
        if k * 640 >= len(pcm):
            if vanish:
                raise ConnectionError
            return None
        await asyncio.sleep(max(0, t0 + k * .04 - time.monotonic()))
        k += 1
        return pcm[(k - 1) * 640:k * 640]

    async def state(**s):
        told.append(s.get("state"))
    try:
        r = await asyncio.wait_for(x.g.ptt.run(B, "imbe_4400", "review", receive, state), 40)
    except Exception as e:  # noqa: BLE001
        r = {"type": "refused", "reason": getattr(e, "code", type(e).__name__), "detail": str(e)[:200]}
    return r | {"told": told}


def symbols(w):
    """All that radio a had on the air so far."""
    return w.do(lambda: sum(map(len, w.a.bursts)))


async def live_ready(x):
    await wait_for(lambda: not x.be.hd_live_problem("rx"), timeout=20, what="V_INFO")


async def live_both_ways():
    """HD LIVE as IMBE frames through the cable: in, out by push-to-talk, a recorded message; not without the operator, nor in another mode, nor without the option."""
    import io
    import wave
    out = {}
    w = World(two.LIVE)
    async with Gw(w, hdlive=LIVE_CFG, hddata=REAL) as x:
        await live_ready(x)
        out["unarmed"] = await talk(x, 1) | {"sent": w.sent()}
        w.do(lambda: setattr(w.b, "mic", tone(480)))
        w.do(lambda: w.b.ptt(1))
        await asyncio.sleep(3)
        w.do(lambda: w.b.ptt(0))
        await asyncio.sleep(2)
        out["in"] = [(v["codec"], v["duration_s"], v["state"]) for v in x.g.voice.list()]
        out["answers"] = w.sent()
        await x.arm()
        n = w.sent()
        w.do(lambda: w.b.spk.clear())
        out["ptt"] = await talk(x, 3)
        out["ptt"] |= {"sent": w.sent() - n, "heard": float(np.abs(np.concatenate(w.do(lambda: list(w.b.spk)) or [np.zeros(1)])).mean())}
        f = io.BytesIO()
        with wave.open(f, "wb") as o:
            o.setnchannels(1), o.setsampwidth(2), o.setframerate(8000)
            o.writeframes(tone(16000).tobytes())
        n = w.sent()
        i = x.g.voice.create(B, f.getvalue(), origin="web")["id"]
        await wait_for(lambda: x.g.voice.get(i)["state"] not in ("QUEUED", "CONVERTING", "TRANSMITTING"), timeout=30, what="the message")
        out["message"] = dict(state=x.g.voice.get(i)["state"], sent=w.sent() - n)
        t0 = time.monotonic()                            # how long after a call of ours the next one is taken
        while (r := await talk(x, .5))["type"] == "refused" and time.monotonic() - t0 < 10:
            out["refused_after_a_call"] = r["detail"]
            await asyncio.sleep(.2)
        out["next_call_after_s"] = round(time.monotonic() - t0, 1)
        await asyncio.sleep(3)
        n, t = w.sent(), None

        def text():
            nonlocal t
            t = x.text("during my own call")
        out["text_meanwhile"] = await talk(x, 2, 1, text)
        await wait_for(lambda: x.state(t) in FINAL, timeout=30, what="the text")
        await asyncio.sleep(8)
        out["text_meanwhile"] |= dict(evidence=x.g.messages.get(t).get("evidence"), radio=w.do(lambda: w.a.get("tx_calls")), text=x.state(t), sent=w.sent() - n, shown=[m["text"] for m in w.do(lambda: w.b.box(0))].count("during my own call"))
        w.do(lambda: w.a.mode(two.STANDARD))
        await asyncio.sleep(1)
        n = w.sent()
        out["other_mode"] = await talk(x, 1) | {"sent": w.sent() - n}
        out["violations"] = x.be.adapter.state.status.get("protocol_violations")
    w.stop = True
    w.th.join(2)
    w = World(two.LIVE)
    async with Gw(w, gateway={"data_dir": os.path.join(TMP, "locked")}, hdlive={**LIVE_CFG, "real_transmit": False, "outbound": "codec2"}) as x:
        await live_ready(x)
        await x.arm()
        out["no_option"] = await talk(x, 1) | {"sent": w.sent()}
    return out


async def live_stops():
    """What ends a call that runs, and how soon the transmitter is off."""
    out = {}
    for how in ("nothing", "disarm", "inhibit", "radio_inhibit", "vanish", "stopped", "cable"):
        w = World(two.LIVE)
        x = Gw(w, gateway={"data_dir": os.path.join(TMP, how)}, hdlive=LIVE_CFG)
        await x.__aenter__()
        try:
            await live_ready(x)
            await x.arm()
            await asyncio.sleep(.5)
            mark = []

            def do(how=how, w=w, x=x, mark=mark):
                mark.append(symbols(w))
                if how == "disarm":
                    x.g.disarm_tx("review")
                elif how == "inhibit":
                    x.g.set_inhibit(True, "review")
                elif how == "radio_inhibit":
                    w.do(lambda: w.a.inhibit(1))
                elif how == "cable":
                    w.plugged = False
                elif how == "stopped":
                    return x.g.stop()
            r = await talk(x, 2 if how == "vanish" else 6, 1.9 if how == "vanish" else 2, do, vanish=how == "vanish")
            await asyncio.sleep(2.5)
            total = symbols(w)
            n = w.sent()
            w.plugged = True
            await asyncio.sleep(3)
            out[how] = dict(why=r.get("why") or r.get("reason"), after_s=round((total - mark[0]) / 4800, 2) if mark else None, calls=n, later=w.sent() - n)
        finally:
            if how != "stopped":
                await x.g.stop()
            w.stop = True
            w.th.join(2)
    return out


def control_ops(w, seen=0):
    """Control requests that the Gateway wrote to the radio since then."""
    return [p[5] for port, cmd, p in w.ops[seen:] if cmd == kiss.CMD_SETHARDWARE and p[:4] == b"M17L"]


async def stop_details():
    """GW-13, more closely. Each stop alone; with nothing waiting; the way on afterwards; reception goes on."""
    out = {}
    for how in ("disarm", "inhibit"):
        w = World()
        async with Gw(w, gateway={"data_dir": os.path.join(TMP, how)}) as x:
            await x.arm()
            await asyncio.sleep(1)
            n = w.sent()
            w.on_packet = lambda w=w: setattr(w, "carrier", True)
            i = x.text("do not send this")
            await wait_for(lambda: w.carrier, timeout=20, what="the packet on the cable")
            await asyncio.sleep(.4)
            w.on_packet, before = None, w.sent() - n
            {"disarm": lambda: x.g.disarm_tx("review"), "inhibit": lambda: x.g.set_inhibit(True, "review")}[how]()
            await asyncio.sleep(.6)
            w.carrier = False
            await asyncio.sleep(8)
            r = out[how] = dict(before=before, sent=w.sent() - n, state=x.state(i))
            w.do(lambda: w.b.send(two.PACKET, A, "still heard?"))
            try:
                await wait_for(lambda: any(m["text"] == "still heard?" for m in x.g.messages.list(direction="in")), timeout=15, what="inbound")
                r["hears"] = True
            except Exception:  # noqa: BLE001
                r["hears"] = False
            if how == "inhibit":
                x.g.set_inhibit(False, "review")
            await x.arm()                                # the operator allows it again: later texts go, each once
            j, n = x.text("after it"), w.sent()
            await wait_for(lambda: x.state(j) in FINAL, timeout=40, what="after it")
            await asyncio.sleep(3)
            got = [m["text"] for m in w.do(lambda: w.b.box(0))]
            r |= dict(next=x.state(j), next_shown=got.count("after it"), old_shown=got.count("do not send this"), old_state=x.state(i))
        w.stop = True
        w.th.join(2)
    w = World()
    async with Gw(w, gateway={"data_dir": os.path.join(TMP, "idle")}) as x:
        await x.arm()
        await asyncio.sleep(1)
        seen = len(w.ops)
        x.g.disarm_tx("review")
        await asyncio.sleep(1.5)
        out["idle_told"] = bool({kiss.OP_TX_DISARM, kiss.OP_ABORT} & set(control_ops(w, seen)))
        w.auto_accept, n = False, w.sent()               # is the permission really gone at the radio: a plain KISS packet on the same line
        from m17link import bearer
        w.write(kiss.encode(kiss.PORT_FULL, kiss.CMD_DATA, kiss.full_packet(bearer.make_lsf(B, A, False), b"\x05not allowed\0")))
        await asyncio.sleep(4)
        out["idle_sent"] = w.sent() - n
    return out


async def stop_during_a_call():
    """GW-13 at its hardest: the text waits in the radio because a call comes in, while which the Gateway writes nothing to the line."""
    out = {}
    for mode, how in ((m, h) for m in ("hd_live", "m17") for h in ("nothing", "disarm", "radio_inhibit")):
        w = World(two.LIVE if mode == "hd_live" else two.STANDARD)
        async with Gw(w, gateway={"data_dir": os.path.join(TMP, mode + how)}, **({"hdlive": {"enabled": True}} if mode == "hd_live" else {})) as x:
            if mode == "hd_live":
                await live_ready(x)
            await x.arm()
            await asyncio.sleep(1)
            n = w.sent()
            w.do(lambda: setattr(w.b, "mic", tone(480)))

            def call(w=w):
                w.carrier = True
                w.b.ptt(1)
            w.on_packet = lambda w=w, call=call: w.do(call)
            i = x.text("do not send this")
            await wait_for(lambda: w.carrier, timeout=20, what="the packet on the cable")
            w.on_packet = None
            await asyncio.sleep(1.2)
            before, quiet = w.sent() - n, x.be.line_decision().detail if hasattr(x.be.line_decision(), "detail") else str(x.be.line_decision())
            if how == "disarm":
                x.g.disarm_tx("review")
            elif how == "radio_inhibit":
                w.do(lambda: w.a.inhibit(1))
            await asyncio.sleep(1)
            told = (x.be.stop_status() or {}) if hasattr(x.be, "stop_status") else {}
            w.do(lambda: w.b.ptt(0))
            w.carrier = False
            await asyncio.sleep(9)
            out.setdefault(mode, {})[how] = dict(before=before, sent=w.sent() - n, line=quiet, told=[told.get("state"), told.get("why")], state=x.state(i), calls=[(v["codec"], v["duration_s"]) for v in x.g.voice.list()])
        w.stop = True
        w.th.join(2)
    return out


async def crashed_gateway(pause=1):
    """FW-09: the armed Gateway dies without a word (power, kill -9). A second program opens the port so many seconds later and sends a packet."""
    from m17link import bearer
    out = {}
    for how in ("silent", "ping", "status", "follows", "get_info"):
        w = World()
        x = Gw(w, gateway={"data_dir": os.path.join(TMP, how)})
        await x.__aenter__()
        await x.arm()
        await asyncio.sleep(1)
        w.auto_accept = False
        last = [p[6] for port, cmd, p in w.ops if cmd == kiss.CMD_SETHARDWARE and p[:4] == b"M17L"][-1]
        real = w.write
        w.write = lambda b: None                         # nothing of the dead one reaches the radio any more
        await asyncio.sleep(pause)
        n = w.sent()
        op, seq = {"silent": (None, 0), "ping": (kiss.OP_PING, 1), "status": (kiss.OP_GET_STATUS, 1), "follows": (kiss.OP_GET_INFO, last + 3 & 255), "get_info": (kiss.OP_GET_INFO, last + 100 & 255)}[how]
        if op is not None:
            real(kiss.Control(op, seq, b"").frame())
            await asyncio.sleep(.5)
        real(kiss.encode(kiss.PORT_FULL, kiss.CMD_DATA, kiss.full_packet(bearer.make_lsf(B, A, False), b"\x05not allowed\0")))
        await asyncio.sleep(5)
        out[how] = w.sent() - n
        w.stop = True
        w.th.join(2)
    return out


async def crashed_gateway_later():
    """The same after 5 s: past the 4 s that host contract revision 4 allows a program that says nothing about itself."""
    return await crashed_gateway(5)


async def crashed_and_restarted():
    """The armed Gateway dies while its text waits in the radio; the service manager starts it again a second later on the same port."""
    w = World()
    x = Gw(w)
    await x.__aenter__()
    await x.arm()
    await asyncio.sleep(1)
    n = w.sent()
    w.on_packet = lambda: setattr(w, "carrier", True)
    x.text("do not send this")
    await wait_for(lambda: w.carrier, timeout=20, what="the packet on the cable")
    w.on_packet, w.life = None, w.life + 1               # the dead one neither writes nor reads any more
    before = w.sent() - n
    x.g.claim.release()                                  # the operating system does that for a dead process
    await asyncio.sleep(1)
    seen = len(w.ops)
    async with Gw(w, gateway={"data_dir": os.path.join(TMP, "again")}) as y:
        await wait_for(lambda: control_ops(w, seen), timeout=15, what="the first words")
        first = control_ops(w, seen)[:4]
        await asyncio.sleep(1)
        w.carrier = False
        await asyncio.sleep(9)
        return dict(before=before, sent=w.sent() - n, first=[int(o) for o in first], stop=y.be.stop_status() if hasattr(y.be, "stop_status") else None)


async def truth():
    """INT-03: what the Gateway says of a text against what was on the air: a clear channel; busy past the radio's patience; busy for a while; unplugged."""
    out = {}
    for how in ("clear", "short", "long", "cable"):
        w = World(receipts=0)                            # nobody answers: only the radio's own word counts
        async with Gw(w, gateway={"data_dir": os.path.join(TMP, how)}, messaging={"retry_backoff_s": 1.0}) as x:
            await x.arm()
            await asyncio.sleep(1)
            n, said = w.sent(), []
            if how != "clear":
                w.on_packet = lambda w=w: setattr(w, "carrier", True)
            i = x.text("say the truth")
            if how != "clear":
                await wait_for(lambda: w.carrier, timeout=20, what="the packet on the cable")
                w.on_packet = None
            if how == "cable":
                await asyncio.sleep(.3)
                w.plugged = False
            t0, hold = time.monotonic(), {"clear": 0, "short": 2, "long": 11, "cable": 11}[how]
            while time.monotonic() - t0 < hold + 14:
                if time.monotonic() - t0 >= hold and w.carrier:
                    w.carrier, w.plugged = False, True
                s = x.state(i)
                if s in ("TRANSMITTED", "ACKNOWLEDGED") and w.sent() == n:
                    said.append(s)                       # said before anything was on the air
                await asyncio.sleep(.1)
            out[how] = dict(state=x.state(i), error=x.g.messages.get(i)["error"], sent=w.sent() - n, shown=[m["text"] for m in w.do(lambda: w.b.box(0))].count("say the truth"), false_for_s=round(len(said) * .1, 1))
        w.stop = True
        w.th.join(2)
    return out


res = asyncio.run(globals()[NAME]())
print("RESULT " + json.dumps(res, default=str))
os._exit(0)

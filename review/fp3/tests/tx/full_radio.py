# SPDX-License-Identifier: MIT
"""SIMULATION. Whole radios of the image that transmits HD (m17link-fp3-full), in the project's own simulator (tests/fp3/two.py: the real radio core,
messenger, host link and HD code on a fake board), driven by questions of this review. Run in a process of its own:

    python full_radio.py <worktree> <scenario>      -> last line: RESULT <json>"""
import json
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(sys.argv[1])
for p in ("hddata", "host/sdk/python", "sdr", "research/m17link-hd-voice-data", "tests/fp3"):
    sys.path.insert(0, str(ROOT / p))
import numpy as np  # noqa: E402
import two  # noqa: E402
from m17link import bearer, kiss  # noqa: E402
from m17link_hd import rawif as I  # noqa: E402
from m17link_hd import wire as W  # noqa: E402

A, B = "4X1AAA", "4X1BBB"


class Host:
    """A computer on radio r's serial line. Its session and its permission are the radio's own (KISS GET_INFO, ARM, the operator's yes)."""

    def __init__(self, r, air):
        self.r, self.air, self.dec, self.states, self.hello, self.ctl, self.seq = r, air, kiss.Decoder(), [], None, [], 0
        self.alive, self.t = True, 0.0
        air.each = self.poll

    def poll(self):
        if not self.alive:
            return
        for f in self.dec.feed(self.r.read()):
            if f.port == I.PORT and (m := I.unpack(f.payload)):
                if m[0] == I.TX_STATE:
                    b, s, w, _ = struct.unpack(">HBBI", m[1])
                    self.states.append([b, I.TX_NAMES.get(s, s) if isinstance(I.TX_NAMES, dict) else I.TX_NAMES[s], w])
                elif m[0] == I.HELLO_REPLY:
                    self.hello = list(m[1])
            else:
                self.ctl.append((f.port, f.payload))
        if self.air.t - self.t > 5:
            self.op(kiss.OP_PING)

    def op(self, op, body=b""):
        self.t, self.seq = self.air.t, self.seq + 1 & 0xFF
        self.r.write(kiss.Control(op, self.seq, body).frame())

    def arm(self):
        self.op(kiss.OP_GET_INFO)
        self.air.run(.3)
        self.op(kiss.OP_TX_ARM_REQUEST)
        self.air.run(.3)
        self.r.key(0)
        self.r.host_accept(1)
        self.air.run(.3)
        self.raw(I.HELLO, bytes([1]))
        self.raw(I.RX_ENABLE, b"\1")
        self.air.run(.3)
        return bool(self.hello and self.hello[1] & I.CAP_ARMED)

    def raw(self, op, body=b""):
        self.r.write(I.pack(op, body))

    def burst(self, ident, frames, valid=8000):
        u = b"".join(bytes([f.kind]) + f.coded for f in frames)
        self.raw(I.TX_BEGIN, struct.pack(">HBIH", ident, len(frames), zlib.crc32(u), valid))
        for i in range(0, len(frames), 4):
            self.raw(I.TX_DATA, struct.pack(">HB", ident, i) + u[47 * i:47 * (i + 4)])
            self.air.run(.06)
        self.raw(I.TX_COMMIT, struct.pack(">H", ident))


def frames(n, x=1):
    return W.encode(W.Data(bearer.encode_callsign(A), bearer.encode_callsign(B), x, 3, 0, n, n * 34, 1, {i: bytes([x]) * 34 for i in range(n)}))


def pair(mode=two.DATA):
    a, b = two.Radio(A), two.Radio(B)
    air = two.Air(a, b)
    for r in (a, b):
        r.mode(mode)
    air.run(2)
    return a, b, air


def packets(h):
    """A standard M17 packet from the computer (KISS port 1), raw type 0: the simulator does not take SMS packets."""
    h.r.write(kiss.encode(kiss.PORT_FULL, kiss.CMD_DATA, kiss.full_packet(bearer.make_lsf(B, A, False), b"\x00late packet")))


class Carrier:
    """Somebody else's signal on the channel: the radios hear noise with a carrier."""

    def __init__(self, air):
        self.air, self.on, run = air, False, two.Radio.step

        def step(r, rx, soft, carrier):
            return run(r, rx, soft, carrier or self.on)
        two.Radio.step = step


def raw_burst():
    a, b, air = pair()
    h = Host(a, air)
    armed = h.arm()
    h.burst(1, frames(20))
    air.run(4)
    n1 = a.get("bursts")
    h.burst(1, frames(20))                       # the same request again
    air.run(4)
    n2 = a.get("bursts")
    h.burst(1, frames(20, 2))                    # another burst with the id that a restarted program starts with
    air.run(4)
    air.done()
    return dict(armed=armed, hello=h.hello, first=n1, repeated=n2 - n1, other=a.get("bursts") - n2, states=h.states)


def withdrawn():
    """A burst waits behind a carrier. Abort, disarm, or the computer is gone; then the channel clears."""
    out = {}
    for how in ("nothing", "abort", "disarm", "gone", "inhibit", "ptt"):
        a, b, air = pair()
        car = Carrier(air)
        h = Host(a, air)
        assert h.arm()
        car.on = True
        air.run(.6)
        h.burst(7, frames(10), 4000)
        air.run(.6)
        n = a.get("tx_calls")
        if how == "abort":
            h.raw(I.TX_ABORT, struct.pack(">H", 7))
        elif how == "disarm":
            h.op(kiss.OP_TX_DISARM)
        elif how == "gone":
            h.alive = False
        elif how == "inhibit":
            a.inhibit(1)
        elif how == "ptt":
            a.ptt(1)
            air.run(.12)
            a.ptt(0)
        air.run(.3 if how == "nothing" else 5 if how == "gone" else 1)
        car.on = False
        air.run(6)
        out[how] = dict(bursts=a.get("bursts"), keyed=a.get("tx_calls") - n, states=h.states)
    return out


def m17_packet_withdrawn():
    """FW-01 on this image: a standard M17 packet of the computer waits; Disarm; the channel clears."""
    out = {}
    for how in ("nothing", "disarm", "abort"):
        a, b, air = pair(two.STANDARD)
        car = Carrier(air)
        h = Host(a, air)
        assert h.arm()
        car.on = True
        air.run(.6)
        n = len(a.bursts)
        packets(h)
        air.run(.6)
        if how != "nothing":
            h.op(kiss.OP_TX_DISARM if how == "disarm" else kiss.OP_ABORT)
        air.run(.6)
        car.on = False
        air.run(6)
        out[how] = len(a.bursts) - n
    return out


def ptt_in_a_burst():
    a, b, air = pair()
    h = Host(a, air)
    assert h.arm()
    a.codec(two.IMBE)
    h.burst(3, frames(60))
    assert air.run(3, lambda: a.get("keyed"))
    air.run(.6)
    air.talk(a, (6000 * np.sin(np.arange(16000) * .2)).astype(np.int16), 3)
    air.done()
    return dict(states=h.states, calls=a.get("calls"), bursts=a.get("bursts"), transmissions=len(a.bursts), keyed=a.get("keyed"), rms=float(np.std(np.concatenate(b.spk[-60:]))))


def mode_changed_in_a_burst():
    """The operator leaves HD DATA while the computer's burst, whose frames are in HD DATA's memory, is on air."""
    a, b, air = pair()
    h = Host(a, air)
    assert h.arm()
    h.burst(3, frames(60))
    assert air.run(3, lambda: a.get("keyed"))
    air.run(.6)
    a.mode(two.STANDARD)
    air.run(5)
    air.done()
    return dict(states=h.states, keyed=a.get("keyed"), running=a.mode_running())


def the_computer_leaves():
    """A burst waits when the computer goes away. The radio sends messages of its own. Then a computer connects again and sends."""
    a, b, air = pair()
    car = Carrier(air)
    h = Host(a, air)
    assert h.arm()
    car.on = True
    h.burst(3, frames(20), 9000)
    h.alive = False
    air.run(35)
    car.on = False
    air.run(3)
    left = a.get("bursts")
    for i in range(3):
        a.send(two.PACKET, B, f"own {i}")
        air.run(12)
    own = len(a.bursts)
    a.read()
    g = Host(a, air)
    before = bool(g.hello)
    g.burst(8, frames(10))                       # not armed any more
    air.run(4)
    unarmed = a.get("bursts")
    armed = g.arm()
    g.burst(9, frames(10))
    air.run(5)
    return dict(sent_after_the_computer_left=left, own_messages=own, hello=before, sent_unarmed=unarmed, armed=armed, sent_after_arming=a.get("bursts"),
                last=g.states[-1])


def receipts():
    """B owes an answer to an HD DATA text, with receipts off, on, and on with TX inhibit."""
    out = {}
    for name, on, inhibit in (("off", 0, 0), ("on", 1, 0), ("on, TX inhibit", 1, 1)):
        a, b, air = pair()
        b.receipts(on, 1)
        if inhibit:
            b.inhibit(1)
        air.run(.6)
        n = len(b.bursts)
        a.send(two.HD, B, "hello")
        air.run(40)
        out[name] = dict(sent=len(b.bursts) - n, state=a.box(1)[0]["state"], inbox=len(b.box(0)), link=b.link())
    return out


SPEECH = (6000 * np.sin(np.arange(16000) * .2) * (np.sin(np.arange(16000) * .003) > -.5)).astype(np.int16)


def heard(r, seconds):
    return round(float(np.std(np.concatenate(r.spk[-int(seconds / two.STEP):]))))


def hd_voice_interrupted():
    """HD LIVE. B presses PTT while it plays A's call; then A calls again, then in standard M17. B has to hear both (HD-04 at 36e44c3 with a transmitter)."""
    out = {}
    for press in (0, 1):
        a, b, air = pair(two.LIVE)
        for r in (a, b):
            r.codec(two.IMBE)
        a.ptt(1)
        for i in range(0, 14400, two.PCM):
            a.mic = SPEECH[i:i + two.PCM]
            if press and i == 7200:
                b.ptt(1)
            air.run(two.STEP)
        a.ptt(0)
        a.mic = np.zeros(two.PCM, np.int16)
        air.run(.3)
        b.ptt(0)
        first = heard(b, 1.5)
        air.run(1.5)
        silent = heard(b, .5)
        air.talk(a, SPEECH, .1)
        hd = heard(b, 1.5)
        air.run(1.5)
        a.codec(two.C3200)
        air.talk(a, SPEECH, .1)
        m17 = heard(b, 1.5)
        air.done()
        out["pressed" if press else "listened"] = dict(first=first, silence=silent, next_hd_call=hd, next_m17_call=m17, b_calls=b.get("calls"), a_calls=a.get("calls"))
    return out


def fuzz(seed=1, steps=250):
    """Random keys, modes, messages, bursts, permissions, inhibits and carriers on two radios. Rules: no modulation without a transmitter, nothing starts
    while inhibited, no transmission without PTT is longer than a full burst, voice ends soon after release; afterwards everything works."""
    rng = np.random.default_rng(seed)
    a, b, air = pair()
    car, h, bad = Carrier(air), Host(a, air), []
    s = {r: dict(ptt=0, inh=0, on=0, since=0.0, rel=-9.0, voice=False) for r in (a, b)}
    n = dict(ops=0, starts=0)

    def watch(prev=[None]):
        h.poll()
        for r, x in s.items():
            k = r.get("keyed")
            if k and not x["on"]:
                n["starts"] += 1
                x["since"], x["voice"] = air.t, bool(x["ptt"])
                if x["inh"] and air.t - x["inh"] > .2:
                    bad.append(f"{air.t:.2f} keyed under inhibit")
            x["voice"] = x["voice"] or bool(k and x["ptt"])
            if k and not x["ptt"] and air.t - max(x["since"], x["rel"]) > (1.0 if x["voice"] and x["rel"] > x["since"] else 3.2):
                bad.append(f"{air.t:.2f} still on air, voice {x['voice']}")
                x["since"] = x["rel"] = air.t
            x["on"] = k
    air.each = watch
    ident = 1
    for _ in range(steps):
        n["ops"] += 1
        r = (a, b)[rng.integers(2)]
        x, y = s[r], B if r is a else A
        op = rng.integers(16)
        if op < 4:
            x["ptt"] ^= 1
            r.ptt(int(x["ptt"]))
            x["rel"] = air.t
            r.mic = SPEECH[:two.PCM] if x["ptt"] else np.zeros(two.PCM, np.int16)
        elif op == 4:
            r.mode(int(rng.integers(3)))
        elif op == 5:
            r.codec(int(rng.integers(3)))
        elif op < 8:
            r.send(two.HD, y, "hd")
        elif op == 8:
            r.send(two.PACKET, y, "m17")
        elif op == 9:
            r.key(0)                             # only the radio's own keys lift the inhibit
            r.inhibit(0 if x["inh"] else 1)
            x["inh"] = 0 if x["inh"] else air.t + 1e-6
        elif op == 10:
            car.on = not car.on
        elif op == 11:
            r.receipts(int(rng.integers(2)), 1)
        elif op == 12:
            h.op(int(rng.choice([kiss.OP_TX_DISARM, kiss.OP_ABORT, kiss.OP_TX_ARM_REQUEST])))
            a.key(0)
            a.host_accept(int(rng.integers(2)))
        elif op == 13:
            ident = ident % 60000 + 1
            h.burst(ident, frames(int(rng.integers(2, 62)), ident % 250), int(rng.integers(200, 9000)))
        elif op == 14:
            h.raw(I.TX_ABORT, struct.pack(">H", ident))
        else:
            r.cancel()
        air.run(float(rng.choice([.06, .12, .3, 1.2])))
    car.on = False
    for r, x in s.items():
        r.ptt(0)
        r.key(0)
        r.inhibit(0)
        x["ptt"] = x["inh"] = 0
        x["rel"] = air.t
        r.mic = np.zeros(two.PCM, np.int16)
        r.cancel()
        r.mode(two.DATA)
        r.codec(two.IMBE)
        r.receipts(1, 1)
    air.run(20)
    h.arm()
    k = a.get("bursts")
    h.burst(60001, frames(10))
    air.run(4)
    works = dict(burst=a.get("bursts") - k)
    a.send(two.HD, B, "at the end")
    air.run(30)
    works["text"] = a.box(1)[0]["state"]
    air.talk(b, SPEECH, .1)
    works["voice"] = heard(a, 1.5)
    finals = {}
    for i, st, _ in h.states:
        if st in ("done", "refused", "aborted", "expired"):
            finals[i] = finals.get(i, 0) + 1
    air.done()
    return dict(bad=bad[:9], works=works, **n, bursts_answered=len(finals), answered_twice=sum(v > 1 for v in finals.values()), seconds=round(air.t))


def lossy(seed=1):
    """Texts both ways with bursts lost at random: nothing twice, nothing false."""
    a, b, air = pair()
    for r in (a, b):
        r.receipts(1, 1)
    rng = np.random.default_rng(seed)
    drop = {}

    def lose(r, on, tx):
        k = (id(r), len(r.bursts))
        return (0, tx) if drop.setdefault(k, rng.random() < .3) else (on, tx)
    air.lose = lose
    sent = []
    for i in range(12):
        x, y = ((a, B), (b, A))[i % 2]
        ok = x.send(two.HD, y, f"text {i}")
        sent.append(bool(ok))
        air.run(45)
    air.done()
    res = {}
    for name, x, y in (("a", a, b), ("b", b, a)):
        inbox = [m["text"] for m in y.box(0)]
        res[name] = dict(states=[(m["text"], m["state"]) for m in x.box(1)], inbox=inbox, twice=len(inbox) - len(set(inbox)),
                         false=[m["text"] for m in x.box(1) if m["state"] == "delivered" and m["text"] not in inbox])
    return dict(sent=sent) | res


if __name__ == "__main__":
    print("RESULT " + json.dumps(globals()[sys.argv[2]](*map(int, sys.argv[3:]))))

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

    ask = True

    def question(self):
        """Contract revision 4: the radio takes a packet, a burst or a call only right after a status request with the next number (FW-09)."""
        if self.ask:
            self.op(kiss.OP_GET_STATUS)

    def raw(self, op, body=b""):
        if op in (I.TX_BEGIN, 0x12):
            self.question()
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
    h.question()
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


def not_asked():
    """FW-09: an armed computer sends a burst, a call and a packet, 2 s after its last request. First without, then with the question."""
    out = {}
    for ask in (False, True):
        for what in ("burst", "packet", "call"):
            a, b, air = pair(two.LIVE if what == "call" else two.DATA)
            h = Host(a, air)
            armed = h.arm()
            air.run(2)
            Host.ask, h.t = ask, air.t               # no PING in between either
            k = a.get("tx_calls")
            if what == "burst":
                h.burst(1, frames(20))
            elif what == "packet":
                packets(h)
            else:
                v = Live(h)
                h.raw(0x10, b"\1")
                v.call(1, 24)
            air.run(3)
            Host.ask = True
            out[f"{what}, {'asked' if ask else 'not asked'}"] = [armed, a.get("tx_calls") - k]
            air.done()
    return out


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


def ready_made_replies():
    """UI-01 on this image: the Hebrew catalog's replies in the catalog's own encoding (one byte a letter), through the call of ui_menus.c, to the other radio."""
    import re
    t = ROOT / "firmware/_work/pr/core/ui"
    texts = re.findall(r'msgctxt "MSG_BODY_CANNED_\w+"\nmsgid ".*"\nmsgstr "(.*)"', (t / "lang/he.po").read_text())
    one = [chr(c) for c in range(0x5D0, 0x5EB) if chr(c) not in "\u05d2\u05da\u05e3\u05e5"]       # m17h_disp_next(): these four keep two bytes
    a, b, air = pair(two.STANDARD)
    for x in texts:
        a.send_display(B, b"".join(bytes([0x89 + one.index(c)]) if c in one else c.encode() for c in x))
        air.run(5)
    return dict(sent=texts, got=[m["text"] for m in b.box(0)][::-1])


def whose_message():
    """What a computer does while the operator's own message waits for a clear channel, and the other way round. The channel clears at the end."""
    out = {}
    for who in ("operator", "computer"):
        for what in ("nothing", "new_program", "disarm", "abort"):
            a, b, air = pair(two.STANDARD)
            a.receipts(0, 0)
            car, h = Carrier(air), Host(a, air)
            h.arm()
            car.on = True
            air.run(.3)
            n = len(a.bursts)
            if who == "operator":
                a.send(two.PACKET, B, "one text")
            else:
                h.question()
                a.write(kiss.encode(kiss.PORT_FULL, kiss.CMD_DATA, kiss.full_packet(bearer.make_lsf(B, A, False), b"\x05one text\0")))
            air.run(.4)
            if what == "new_program":
                a.write(kiss.Control(kiss.OP_GET_INFO, h.seq - 100 & 255, b"").frame())
            elif what == "disarm":
                h.op(kiss.OP_TX_DISARM)
            elif what == "abort":
                h.op(kiss.OP_ABORT)
            air.run(.4)
            car.on = False
            air.run(6)
            out[f"{who}, {what}"] = dict(sent=len(a.bursts) - n, state=(a.box(1) or [{}])[0].get("state"))
    return out


def cut_on_air():
    """Disarm while the computer's packet is on the air; then the radio must still work: the operator's text, and a new permission and packet."""
    a, b, air = pair(two.STANDARD)
    a.receipts(0, 0)
    h = Host(a, air)
    h.arm()
    full = lambda t: kiss.encode(kiss.PORT_FULL, kiss.CMD_DATA, kiss.full_packet(bearer.make_lsf(B, A, False), b"\x05" + t + b"\0"))     # noqa: E731
    h.question()
    a.write(full(b"whole " * 13))
    air.run(4)
    whole = len(a.bursts[-1])
    n = len(a.bursts)
    h.question()
    a.write(full(b"cuts " * 15))
    for _ in range(60):
        air.run(two.STEP)
        if len(a.bursts) > n:
            break
    h.op(kiss.OP_TX_DISARM)
    air.run(4)
    cut = len(a.bursts[-1])
    keyed = a.get("keyed")
    a.send(two.PACKET, B, "from the operator")
    air.run(4)
    h.arm()
    h.question()
    a.write(full(b"again"))
    air.run(4)
    return dict(whole=whole, cut=cut, keyed_after=keyed, shown=[m["text"].strip() for m in b.box(0)])


def repeats():
    """Radio a asks for a receipt; b shows the text and never answers. After the first transmission something happens at a."""
    out = {}
    for what in ("nothing", "inhibit", "inhibit_then_off", "hd_data", "hd_live", "channel", "computer_arms", "ptt"):
        a, b, air = pair(two.STANDARD)
        a.receipts(1, 1)
        b.receipts(0, 1)
        air.run(.6)
        n = len(a.bursts)
        a.send(two.PACKET, B, "one text")
        air.run(3)
        first = len(a.bursts) - n
        if what.startswith("inhibit"):
            a.key(0)
            a.inhibit(1)
            if what.endswith("off"):
                air.run(20)
                a.key(0)
                a.inhibit(0)
        elif what.startswith("hd"):
            a.mode(two.DATA if what == "hd_data" else two.LIVE)
        elif what == "channel":
            a.channel(1)
        elif what == "computer_arms":
            Host(a, air).arm()
        elif what == "ptt":
            a.ptt(1)
            air.run(1)
            a.ptt(0)
            first += 1
        air.run(90)
        out[what] = dict(first=first, later=len(a.bursts) - n - first, state=a.box(1)[0]["state"], why=a.box(1)[0]["why"],
                         shown=[m["text"] for m in b.box(0)].count("one text"))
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


class Live:
    """HD LIVE of the computer (HD_VOICE_SERIAL.md), written for this review from the page alone: no turns, no flow, so it also breaks its rules."""

    def __init__(self, h):
        self.h, self.tx, self.rx, self.info, self.wanted = h, [], [], None, []
        self.dec, self.poll0 = kiss.Decoder(), h.poll
        h.air.each = self.poll
        read = h.r.read

        def tee():
            b = read()
            for f in self.dec.feed(b):
                if f.port == I.PORT and (m := I.unpack(f.payload)):
                    if m[0] == 0xA0:
                        self.info = list(m[1])
                    elif m[0] in (0xA1, 0xA2, 0xA3):
                        self.rx.append((m[0], m[1]))
                    elif m[0] == 0xA4:
                        c, st, why, n, fill, _ = struct.unpack(">HBBHBI", m[1][:11])
                        self.tx.append((c, st, why, n, fill))
                    elif m[0] == 0xA5:
                        self.wanted.append(struct.unpack(">HHB", m[1][:5]))
            return b
        h.r.read = tee

    def poll(self):
        self.poll0()

    def begin(self, c, dst=B, src=bytes(6)):
        self.h.raw(0x12, struct.pack(">H", c) + bearer.encode_callsign(dst).to_bytes(6, "big") + src + b"\1")

    def data(self, c, at, units):
        self.h.raw(0x13, struct.pack(">HH", c, at) + b"".join(units))

    def end(self, c, n):
        self.h.raw(0x14, struct.pack(">HH", c, n))

    def call(self, c, n, seconds=None, end=True, step=2):
        """n units at the pace of speech."""
        u = [bytes([(c * 7 + i * 13 + k) & 255 for k in range(22)]) for i in range(n)]
        self.begin(c)
        self.h.air.run(.06)
        at = 0
        while at < n:
            self.data(c, at, u[at:at + (6 if at == 0 else step)])
            at = min(n, at + (6 if at == 0 else step))
            self.h.air.run(.06 if at % 6 else .12)
        if end:
            self.end(c, n)
        return u

    def last(self, c):
        return [x[1:3] for x in self.tx if x[0] == c and x[1] in (3, 4, 5, 6)]


def hd_live_usb():
    """Calls of the computer, and what ends them. At the other radio a second computer takes the frames."""
    out = {}
    for how in ("whole", "disarm", "abort_kiss", "v_abort", "cable", "new_program", "inhibit", "silence", "carrier", "mode_off", "unarmed", "again", "ptt_before",
                "m17_text_meanwhile", "burst_meanwhile"):
        a, b, air = pair(two.LIVE)
        car, h = Carrier(air), Host(a, air)
        armed = h.arm()
        v = Live(h)
        h.raw(0x10, b"\1")
        far = []
        b.write(kiss.Control(kiss.OP_GET_INFO, 1, b"").frame())
        air.run(.2)
        b.write(I.pack(0x10, b"\1") + I.pack(0x11, b"\1"))
        air.run(.4)
        b.read()
        got, base = [], h.air.each

        def both(base=base, got=got, b=b):
            base()
            got.append(b.read())
        air.each = both
        n = len(a.bursts)
        if how == "unarmed":
            h.op(kiss.OP_TX_DISARM)
        if how == "mode_off":
            a.mode(two.STANDARD)
            air.run(1)
        if how == "carrier":
            car.on = True
            air.run(.2)
        if how == "ptt_before":
            a.ptt(1)
            air.run(.4)
            n = len(a.bursts)
        t0 = air.t
        u = v.call(500, 60, end=how in ("whole", "again", "carrier", "unarmed", "mode_off", "ptt_before", "m17_text_meanwhile", "burst_meanwhile"))
        if how == "disarm":
            h.op(kiss.OP_TX_DISARM)
        elif how == "abort_kiss":
            h.op(kiss.OP_ABORT)
        elif how == "v_abort":
            h.raw(0x15, struct.pack(">H", 500))
        elif how == "cable":
            h.alive = False
        elif how == "new_program":
            a.write(kiss.Control(kiss.OP_GET_INFO, h.seq - 100 & 255, b"").frame())
        elif how == "inhibit":
            a.key(0)
            a.inhibit(1)
        elif how == "m17_text_meanwhile":
            packets(h)
        elif how == "burst_meanwhile":
            h.burst(77, frames(5))
        stopped = air.t
        while a.get("keyed") and air.t - stopped < 20 and how != "ptt_before":
            air.run(two.STEP)
        tail = round(air.t - stopped, 2)
        car.on = False
        if how == "ptt_before":
            a.ptt(0)
        air.run(4)
        if how == "again":
            v.call(500, 20)
            air.run(3)
        dec = kiss.Decoder()
        for f in dec.feed(b"".join(got)):
            if f.port == I.PORT and (m := I.unpack(f.payload)) and m[0] == 0xA2 and not m[1][4] & 1:
                far.append(m[1][6:28])
        k = len(far)
        out[how] = dict(armed=armed, info=v.info, sent=len(a.bursts) - n, last=v.last(500), tail=tail, there=k, exact=far == u[:k], refused=h.states[-1][1:] if h.states else None,
                        keyed=a.get("keyed"), texts=len(b.box(0)), seconds=round(air.t - t0))
        air.done()
    return out


def fuzz_live(seed=1, steps=220):
    """The computer's HD LIVE messages in any order, also damaged ones, with keys, modes, inhibits, bursts, texts and permissions between them."""
    rng = np.random.default_rng(seed)
    a, b, air = pair(two.LIVE)
    car, h = Carrier(air), Host(a, air)
    h.arm()
    v, bad, on, inh, ptt, held = Live(h), [], [0.0], [0.0], [0], [-9.0]
    poll = v.poll

    def watch(prev=[0]):
        poll()
        k = a.get("keyed")
        if k and not prev[0]:
            on[0] = air.t
            if inh[0] and air.t - inh[0] > .2:
                bad.append("keyed under inhibit")
        if ptt[0]:
            held[0] = air.t
        if k and inh[0] and air.t - max(inh[0], held[0]) > 1.2:          # a held PTT goes on (K12); afterwards its last speech drains
            bad.append("on air under inhibit")
        if k and air.t - max(on[0], held[0]) > 32:
            bad.append("on air too long")
            on[0] = air.t
        prev[0] = k
    air.each = watch
    c, at = 1, 0
    v.begin(c)
    for _ in range(steps):
        op = int(rng.integers(20))
        if op < 3:
            c, at = c + int(rng.integers(3)), 0
            v.begin(c)
        elif op < 11:
            for _ in range(int(rng.integers(1, 6))):
                k = int(rng.integers(1, 9))
                v.data(c, max(0, at + int(rng.choice([0, 0, 0, 0, -3, 5]))), [bytes(rng.integers(0, 256, 22, np.uint8)) for _ in range(k)])
                at += k
                air.run(.06 * k // .06 * .06)
        elif op == 11:
            v.end(c, int(rng.choice([at, 0, 3, 9000])))
        elif op == 12:
            h.raw(int(rng.integers(0x10, 0x18)), bytes(rng.integers(0, 256, int(rng.integers(0, 184)), np.uint8)))
        elif op == 13:
            ptt[0] ^= 1
            a.ptt(ptt[0])
        elif op == 14:
            a.key(0)
            a.inhibit(0 if inh[0] else 1)
            inh[0] = 0 if inh[0] else air.t + 1e-6
        elif op == 15:
            a.mode(int(rng.choice([1, 1, 1, 0, 2])))
        elif op == 16:
            h.op(int(rng.choice([kiss.OP_TX_DISARM, kiss.OP_ABORT])))
        elif op == 17:
            car.on = not car.on
        elif op == 18:
            h.burst(int(rng.integers(1, 9999)), frames(int(rng.integers(2, 30))))
        else:
            b.ptt(int(rng.integers(2)))
        if rng.integers(4) == 0:
            h.op(kiss.OP_TX_ARM_REQUEST)
            air.run(.12)
            a.key(0)
            a.host_accept(1)
        air.run(float(rng.choice([.06, .12, .6])))
    car.on, inh[0], ptt[0] = False, 0, 0
    for r in (a, b):
        r.ptt(0)
        r.key(0)
        r.inhibit(0)
        r.mode(two.LIVE)
    h.op(kiss.OP_ABORT)
    air.run(20)
    h.arm()
    n = len(a.bursts)
    v.call(60000, 30)
    air.run(4)
    ends = {}
    for x in v.tx:
        if x[1] in (3, 4, 5, 6):
            ends.setdefault(x[0], set()).add(x[1:3])
    return dict(bad=bad[:5], works=[len(a.bursts) - n, v.last(60000)], calls=len(ends), two_ends=[k for k, e in ends.items() if len(e) > 1][:5], keyed=a.get("keyed"), seconds=round(air.t))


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


def fresh_radio():
    """K19: nothing saved. A computer arms the radio (the operator accepts it), then tries to send and to switch things with every
    control command. Then the same radio after its operator has switched TX inhibit off at its keys, as the control."""
    out = {}
    for name in ("fresh", "operator_enabled"):
        x, y = two.Radio(A, fresh=True), two.Radio(B)
        air = two.Air(x, y)
        for r in (x, y):
            r.mode(two.DATA)
        air.run(2)
        if name == "operator_enabled":
            x.key(0)
            x.inhibit(0)
        h = Host(x, air)
        armed = h.arm()
        packets(h)
        air.run(3)
        h.burst(1, frames(2))
        air.run(10)
        for op in range(256):
            h.op(op, b"\0")
        air.run(2)
        h.arm()
        packets(h)
        h.burst(2, frames(2, 2))
        air.run(10)
        x.ptt(1)
        air.run(.5)
        x.ptt(0)
        air.run(1)
        out[name] = dict(armed=armed, keyed=x.get("tx_calls"), states=[s for _, s, _ in h.states])
        air.done()
    return out


if __name__ == "__main__":
    print("RESULT " + json.dumps(globals()[sys.argv[2]](*map(int, sys.argv[3:]))))

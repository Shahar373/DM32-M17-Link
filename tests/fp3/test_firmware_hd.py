# SPDX-License-Identifier: MIT
"""SIMULATION. HD DATA, HD voice and standard M17 through the laboratory firmware's own C code, from IQ samples to what the radio's messenger and a
computer on its serial port get. No radio, no timing, nothing is transmitted."""
import os
import zlib

import numpy as np
import pytest
from air import HD, M17, speech
from hdlab import native as N
from hdlab import pipe as P
from m17link import kiss
from m17link_hd import objects as O
from m17link_hd import rawif
from m17link_hd import wire as W
from radio import LIB, Radio, signal

if not LIB.exists() and not os.environ.get("M17LINK_REQUIRE_FW"):
    pytest.skip("run research/m17link-hd-voice-data/native/build.sh with a prepared RadioFoundry tree", allow_module_level=True)
ME, PEER, OTHER = 0x00001E8C2D1A, 0x0000012F34AB, 0x000000000777


def data(o, session=7, mcs=2, src=PEER, dst=ME, keep=None, block=0, size=None):
    b = o if isinstance(o, bytes) else o.pack()
    n = W.MCS[mcs]
    f = {i: b[k:k + n] for i, k in enumerate(range(block * W.WINDOW * n, min(len(b), (block + 1) * W.WINDOW * n), n))}
    return W.Data(src, dst, session, mcs, block, len(f), size or len(b), zlib.crc32(b), {i: x for i, x in f.items() if keep is None or i in keep} if keep else f)


@pytest.fixture
def radio():
    made = []

    def make(*a, **k):
        made.append(Radio(*a, **k))
        return made[-1]
    yield make
    for r in made:
        r.done()


# --- one object ----------------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("mcs", [1, 2, 3])
@pytest.mark.parametrize("o", [O.text("Meet at the gate, 18:30"), O.text("שלום, נפגשים ב-18:30"), O.text("x" * 160),
                               O.position(32.0853, 34.7818), O.position(32.0853, 34.7818, alt_m=40)], ids=["text", "hebrew", "longest", "position", "position_b"])
def test_an_object_arrives_whole(radio, o, mcs):
    r = radio(ME)
    r.play(signal(data(o, mcs=mcs)))
    assert r.mails() == [(PEER, o.pack())]
    d = r.data()
    assert (d["bursts"], d["delivered"], d["damaged"], d["refused"]) == (1, 1, 0, 0)
    assert d["withheld"] == 1                                             # it would have answered: this radio cannot


def test_telemetry(radio):
    from m17link.telemetry import devtel
    o = O.telemetry(devtel.DT1(role="gateway"))
    r = radio(ME)
    r.play(signal(data(o)))
    assert r.mails() == [(PEER, o.pack())]


def test_an_object_beyond_the_handheld_is_refused_whole(radio):
    r = radio(ME)
    r.play(signal(data(O.text("y" * 161)), data(O.file("a.bin", bytes(300)), session=8), data(O.file("b", b"1"), session=9)))
    assert r.mails() == [] and r.data()["delivered"] == 0 and r.data()["withheld"] == 3


# --- what a real channel does ----------------------------------------------------------------------------------------------------------------------

def test_a_repeat_is_delivered_once(radio):
    m = data(O.text("once"))
    r = radio(ME)
    r.play(signal(m, m, m))
    assert len(r.mails()) == 1 and r.data()["repeats"] == 2


def test_an_interrupted_transfer_is_completed_by_the_missing_frames(radio):
    o = O.text("a message of several frames, cut in the middle by somebody walking past the antenna")
    n = data(o).block_frames
    assert n >= 4
    r = radio(ME)
    r.play(signal(data(o, keep={0, 2})))
    assert r.mails() == [] and r.data()["delivered"] == 0
    r.play(signal(data(o, keep=set(range(n)) - {0, 2})))
    assert r.mails() == [(PEER, o.pack())]


def test_an_abandoned_transfer_makes_room_for_the_next(radio):
    a, b = O.text("never finished, this one is"), O.text("the next message")
    r = radio(ME)
    r.play(signal(data(a, keep={0}), data(b, session=8), 48000))
    assert r.mails() == [] and r.data()["withheld"] == 2                   # busy: refused, not lost silently
    r.L.hd_pipe_wait(121000)                                              # hdmin's HDM_PARTIAL_TTL_S
    r.play(signal(data(b, session=9)))
    assert [m[1] for m in r.mails()][-1:] == [b.pack()]


def test_a_wrong_object_check_is_never_delivered(radio):
    from dataclasses import replace
    m = data(O.text("the sum does not fit"))
    r = radio(ME)
    r.play(signal(replace(m, crc=m.crc ^ 1)))
    assert r.mails() == [] and r.data()["damaged"] == 1


def test_for_another_station(radio):
    r = radio(ME)
    r.play(signal(data(O.text("not yours"), dst=OTHER), data(O.text("yours"), session=8)))
    assert [O.unpack(m[1]).value()["text"] for m in r.mails()] == ["yours"] and r.data()["others"] == 1


def test_a_radio_without_an_address_takes_nothing(radio):
    r = radio(0)
    r.play(signal(data(O.text("to somebody"), dst=OTHER), data(O.text("to you?"), session=8)))
    assert r.mails() == [] and r.data()["delivered"] == 0


def test_the_mailbox_refuses_what_it_cannot_hold(radio):
    r = radio(ME)
    r.play(signal(*[data(O.text(f"message {i}"), session=i) for i in range(4)]))
    assert r.data()["full"] == 2 and [O.unpack(m[1]).value()["text"] for m in r.mails()] == ["message 0", "message 1"]
    r.play(signal(data(O.text("message 2"), session=2)))                  # the sender asks again: room now
    assert len(r.mails()) == 1


@pytest.mark.parametrize("mcs,cn0", [(1, 47.0), (2, 48.0), (3, 49.5)])
def test_noise(radio, mcs, cn0):
    """A sender without answers repeats: three times must bring every message through, unharmed."""
    ok = 0
    for k in range(4):
        o = O.text(f"weak signal {k}, still readable")
        m = data(o, session=k, mcs=mcs)
        r = Radio(ME)
        r.play(signal(m, m, m, cn0=cn0, seed=k))
        got = r.mails()
        r.done()
        assert all(x == (PEER, o.pack()) for x in got) and len(got) <= 1
        ok += len(got)
    assert ok == 4


@pytest.mark.parametrize("cfo", [-600, 600])
def test_carrier_offset(radio, cfo):
    o = O.text("off frequency")
    r = radio(ME)
    r.play(signal(data(o), data(o, session=8), cfo=cfo, cn0=60))
    assert (PEER, o.pack()) in r.mails()


def test_noise_alone(radio):
    r = radio(ME)
    r.play(signal(48000 * 8, cn0=40, seed=5))
    assert r.mails() == [] and r.data()["delivered"] == 0 and not [e for e in r.events() if e[0].startswith("hd_start")]


# --- together with voice and standard M17 -------------------------------------------------------------------------------------------------------------

def test_voice_data_and_standard_m17_one_after_the_other(radio):
    bits, _ = P.imbe(speech())
    voice = (N.burst(ME, PEER, bits[:22 * 25]), HD)
    m17 = (P.m17(7, 9, b"standard\0", packet=True), M17)
    stream = (P.m17(7, 9, bytes(range(16)) * 25), M17)
    o = O.text("between two calls")
    r = radio(ME)
    pcm = r.play(signal(voice, data(o), m17, voice, data(o, session=8), stream))
    kinds = [e[0] for e in r.events()]
    assert kinds.count("hd_start") == 2 and kinds.count("m17_packet") == 1 and kinds.count("m17_voice") >= 25
    assert len(r.mails()) == 2 and np.any(pcm)
    assert r.heard()["calls"] == 2 and r.heard()["busy"] == 0


def test_data_changes_nothing_for_voice(radio):
    """The same calls with and without HD DATA on: sample for sample the same."""
    bits, _ = P.imbe(speech())
    z = signal((N.burst(ME, PEER, bits[:22 * 40]), HD), (P.m17(7, 9, bytes(range(16)) * 25), M17), cn0=47)
    a, b = Radio(None), Radio(ME)
    a.done()                                                              # one session at a time
    a = Radio(None)
    x, ea = a.play(z), a.events()
    a.done()
    b = Radio(ME)
    y, eb = b.play(z), b.events()
    b.done()
    assert np.array_equal(x, y) and ea == eb and np.any(x)


def test_standard_mode_hears_no_hd(radio):
    r = Radio(None, hd=False)
    bits, _ = P.imbe(speech())
    pcm = r.play(signal((N.burst(ME, PEER, bits[:22 * 25]), HD), data(O.text("nobody listens"))))
    assert not np.any(pcm) and r.mails() == []
    r.close()


def test_a_change_of_channel_in_the_middle(radio):
    o = O.text("a message of several frames, cut by a change of the channel in its middle")
    r = radio(ME)
    x = P.tap(signal(data(o), data(o, session=8)))
    cut = 8000 * 1
    r.run(x[:cut // 160 * 160])
    r.retune()
    r.run(x[cut // 160 * 160:])
    got = r.mails()
    assert got and all(g == (PEER, o.pack()) for g in got)


# --- the computer's port ---------------------------------------------------------------------------------------------------------------------------

class Serial:
    simulated = False                                                     # what a computer must assume of a radio

    def __init__(self, r):
        self.r, self.on_read, self.dec = r, None, kiss.Decoder()

    def write(self, b):
        for f in self.dec.feed(b):
            assert f.port == rawif.PORT
            self.r.host(f.payload)

    def pump(self):
        self.on_read(self.r.out())


def attach(r):
    s, got, tx = Serial(r), [], []
    h = rawif.RawHost(s, on_rx=lambda f, t: got.append(f), on_tx=lambda *a: tx.append(a))
    h.open()
    s.pump()
    return h, s, got, tx


def bursts(got, me):
    """What the computer makes of the receptions. Noise that looks like a header's sync word is a reception too, with nothing readable in it."""
    return [d for d in (W.decode_burst(g, me) for g in got) if d]


def feed(r, s, *z):
    """The radio's host task empties the ring between frames."""
    for x in z:
        x = P.tap(x)
        for i in range(0, x.size, 320):
            r.run(x[i:i + 320])
            s.pump()


def test_hello_offers_no_transmitter(radio):
    h, s, _, tx = attach(radio(ME))
    assert h.info == {"version": 1, "flags": 0, "max_frames": 90, "soft_bits": 4}
    with pytest.raises(rawif.TransmitDisabled):
        h.transmit(W.encode(data(O.text("no"))))


def test_the_firmware_itself_refuses_to_transmit(radio):
    """Even a computer without rawif's rule gets nothing sent."""
    r = radio(ME)
    h, s, _, tx = attach(r)
    s.write(rawif.pack(rawif.TX_BEGIN, b"\0\5" + bytes([4]) + bytes(4) + b"\0\x64") + rawif.pack(rawif.TX_DATA, b"\0\5\0" + bytes(47)) + rawif.pack(rawif.TX_COMMIT, b"\0\5"))
    s.pump()
    assert {(t[0], t[1], t[2]) for t in tx} == {(5, rawif.REFUSED, rawif.REASONS[rawif.R_TX_OFF])}


def test_the_computer_gets_the_same_frames(radio):
    """A file no handheld takes: the radio refuses it for itself and hands every frame to the computer, which decodes it."""
    o = O.file("notes.txt", np.random.default_rng(1).bytes(900))
    r = radio(ME)
    h, s, got, _ = attach(r)
    m = data(o, mcs=3)
    feed(r, s, signal(m))
    d, = bursts(got, ME)
    assert h.stats["bad_messages"] == 0
    assert d.frames == m.frames and O.unpack(b"".join(d.frames[i] for i in range(d.block_frames))) == o
    assert r.mails() == [] and r.data()["raw_dropped"] == 0


def test_the_computer_hears_bursts_for_others_too(radio):
    r = radio(ME)
    h, s, got, _ = attach(r)
    m = data(O.text("for the station next door"), dst=OTHER)
    feed(r, s, signal(m))
    assert [d.frames for d in bursts(got, OTHER)] == [m.frames] and r.mails() == []


def test_a_computer_that_does_not_read(radio):
    """The ring is small: frames are dropped and counted, the radio's own reception goes on."""
    o = O.text("z" * 160)
    r = radio(ME)
    h, s, got, _ = attach(r)
    r.play(signal(data(o, mcs=1)))
    s.pump()
    assert r.mails() == [(PEER, o.pack())] and r.data()["raw_dropped"] > 0


def test_a_computer_that_went_away(radio):
    r = radio(ME)
    h, s, got, _ = attach(r)
    r.L.hd_pipe_wait(31000)
    s.pump()
    feed(r, s, signal(data(O.text("after its lease"))))
    assert got == [] and len(r.mails()) == 1
    h.open()                                                              # and came back
    feed(r, s, signal(data(O.text("again"), session=8)))
    assert len(bursts(got, ME)) == 1


def test_nonsense_on_the_port(radio):
    r = radio(ME)
    h, s, got, _ = attach(r)
    g = np.random.default_rng(3)
    for i in range(3000):
        b = g.bytes(int(g.integers(0, 300)))
        r.host(b)
        if len(b) and i % 3 == 0:
            r.host(b + kiss.crc16(b).to_bytes(2, "big"))
        if i % 200 == 0:
            s.pump()
    s.pump()
    h.open()
    s.pump()
    feed(r, s, signal(data(O.text("still here"))))
    assert len(bursts(got, ME)) == 1 and len(r.mails()) == 1


# --- the self-test and the sizes ---------------------------------------------------------------------------------------------------------------------

def test_the_self_test_and_its_golden_values():
    import ctypes as C

    from radio import lib
    o = (C.c_uint32 * 4)()
    steps = lib().hd_pipe_self(o)
    assert (o[0], o[1], o[2], o[3]) == (0xF, 0x4C7D356D, 0x7E1E75E5, 1) and steps > 100


def test_the_lent_memory_fits_the_shared_block():
    from radio import lib
    assert max(lib().hd_pipe_lab(0), lib().hd_pipe_lab(1)) <= 8192

# SPDX-License-Identifier: MIT
"""SIMULATION. The receive-only session over a simulated radio that has no transmitter: what arrives, what it writes, and a line that misbehaves."""
import random
import struct

import pytest
from m17link import kiss
from m17link_hd import objects as O
from m17link_hd import rawif, sim, station
from m17link_hd import wire as W
from m17link_hd.rxsession import RxSession

ME, YOU = "N0CALL", "N0HDEM"


class Clock:
    t = 100.0

    def __call__(self):
        return self.t


class Rig:
    def __init__(self, path=":memory:", **k):
        from m17link import bearer
        self.a, self.b = bearer.encode_callsign(ME), bearer.encode_callsign(YOU)
        self.clock, self.events, self.sent = Clock(), [], []
        self.link = sim.ListenLink(self.clock, **k)
        self.radio, self.path = self.link.radio, path
        inner = self.link.write
        self.link.write = lambda b: (self.sent.append(b), inner(b))
        self.start()

    def start(self):
        self.s = RxSession(ME, self.link, self.path, lambda k, i: self.events.append((k, i)), self.clock, thread=False)
        self.run(1)

    def run(self, seconds, step=1.0):
        end = self.clock.t + seconds
        while self.clock.t < end:
            self.clock.t = min(end, self.clock.t + step)
            self.radio.poll()
            self.s.tick()

    def hear(self, obj, **k):
        r = self.radio.hear_object(self.b, self.a, obj, **k)
        self.s.tick()
        return r

    def kinds(self):
        return [r["kind"] for r in self.s.received()]

    def ops(self):
        return {rawif.unpack(f.payload)[0] for b in self.sent for f in kiss.Decoder().feed(b)}


@pytest.fixture
def rig():
    r = Rig()
    yield r
    r.s.close()


def test_every_kind_arrives_without_a_receipt(rig):
    for i, kind in enumerate(sim.EXAMPLES):
        if kind.startswith("voice"):
            from m17link_hd import voice
            c = "imbe_4400" if kind == "voice_imbe" else "opus_8000"
            if not voice.available(c):
                pytest.skip(f"no {c} library here")
        assert rig.hear(sim.example(kind, 1_760_000_000 + i)) in ("UNKNOWN", "INTERRUPTED")                 # the sender never learns
    assert rig.kinds() == ["text", "position", "telemetry", "file", "voice", "voice"]
    snap = rig.s.snapshot()
    assert snap["receive_only"] and not snap["receipts"] and snap["label"] == "SIMULATION" and snap["transfers"] == []
    assert snap["radio"]["state"] == "listening" and snap["radio"]["info"] == {"version": 1, "flags": 0, "max_frames": 90, "soft_bits": 4}
    assert [k for k, _ in rig.events].count("received") == 6 and all(i["peer"] == YOU for k, i in rig.events if k == "received")


def test_nothing_but_hello_and_rx_enable_is_ever_written(rig):
    rig.hear(sim.example("text", 1))
    rig.run(120)
    assert rig.ops() == {rawif.HELLO, rawif.RX_ENABLE} and rig.radio.stats["tx_refused"] == 0


def test_sending_is_impossible(rig):
    st = rig.s.station
    assert not hasattr(st.radio, "transmit") and not hasattr(rig.s, "send") and not st.rx.answer
    for call in (lambda: st.send(rig.b, O.text("x")), lambda: st.resume(1), lambda: st.release(1), lambda: st.cancel(1), lambda: st.send_again(1),
                 lambda: st._put("x", b"")):
        with pytest.raises(station.ReceiveOnly):
            call()
    assert rig.s.store.db.execute("SELECT COUNT(*) FROM outgoing").fetchone()[0] == 0


def test_a_transmission_request_is_refused_by_the_radio():
    """What the firmware answers if some other program tries."""
    said = []
    r = sim.ListenRadio(said.append)
    r.feed(rawif.pack(rawif.TX_BEGIN, struct.pack(">HB", 7, 3)) + rawif.pack(rawif.TX_COMMIT, struct.pack(">H", 7)))
    got = [rawif.unpack(f.payload) for b in said for f in kiss.Decoder().feed(b)]
    assert [(op, struct.unpack(">HBB", b[:4])) for op, b in got] == [(rawif.TX_STATE, (7, rawif.REFUSED, rawif.R_TX_OFF))] * 2


def test_the_heartbeat_keeps_the_radio_listening(rig):
    rig.run(300)
    assert rig.hear(sim.example("text", 1)) and rig.kinds() == ["text"]
    assert 28 <= rig.s.radio.stats["hellos"] <= 40


def test_the_radio_stops_by_itself_when_the_host_is_gone(rig):
    rig.clock.t += 31                                                       # no tick: this program hangs
    rig.radio.hear_object(rig.b, rig.a, sim.example("text", 1))
    assert rig.radio.stats["frames_not_sent"] > 0
    rig.s.tick()
    assert rig.kinds() == []


def test_a_radio_that_never_answers():
    r = Rig()
    r.s.close()
    r.radio.silent, r.sent = True, []
    r.start()
    assert r.s.snapshot()["radio"]["state"] == "waiting"
    r.run(3600)
    s = r.s.snapshot()["radio"]
    assert s["state"] == "no_answer" and s["info"] is None and len(r.sent) < 75                    # it does not keep knocking every 2 s
    r.radio.silent = False                                                  # the operator changes the radio's profile
    r.run(61)
    assert r.s.snapshot()["radio"]["state"] == "listening"
    r.hear(sim.example("text", 1))
    assert r.kinds() == ["text"]


def test_a_radio_that_stops_answering_is_shown_as_lost(rig):
    rig.radio.silent = True
    rig.run(50)
    assert rig.s.snapshot()["radio"]["state"] == "lost" and ("radio", {"state": "lost"}) in rig.events


@pytest.mark.parametrize("info,state", [((2, 0, 90, 4), "unsupported"), ((1, 0, 90, 8), "unsupported"), ((1, 0, 90, 4), "listening")])
def test_only_the_known_interface_is_used(rig, info, state):
    rig.link.on_read(rawif.pack(rawif.HELLO_REPLY, bytes(info)))
    rig.hear(sim.example("text", 1))
    assert rig.s.radio_state() == state and rig.kinds() == (["text"] if state == "listening" else [])


def test_a_real_line_with_a_simulated_radio_behind_it_is_refused(rig):
    rig.link.simulated = False
    assert rig.s.snapshot()["label"] == "RECEIVE ONLY"
    rig.link.on_read(rawif.pack(rawif.HELLO_REPLY, bytes([1, rawif.CAP_SIMULATED, 90, 4])))
    rig.hear(sim.example("text", 1))
    assert rig.s.radio_state() == "unsupported" and rig.kinds() == []


def test_a_restart_between_and_within_receptions():
    """The number of the reception starts again at the same value; only the radio's clock tells the two apart."""
    r = Rig(paced=True)
    r.run(200)
    r.radio.hear_object(r.b, r.a, sim.example("text", 1))
    r.run(.1, .04)                                                          # two frames of the first burst, then the power goes
    r.clock.t += 5
    r.radio.restart()
    r.run(12)
    r.radio.hear_object(r.b, r.a, sim.example("text", 2))
    r.run(20, .1)
    assert r.kinds() == ["text"] and r.s.radio.stats["radio_restarts"] == 1
    r.s.close()


@pytest.mark.parametrize("seed", range(6))
def test_lost_repeated_and_garbled_messages(seed):
    r, rng = Rig(), random.Random(seed)

    def fault(b):
        x = rng.random()
        if x < .06:
            return b""
        if x < .12:
            return b + b
        if x < .18:
            i = rng.randrange(1, len(b) - 1)
            return b[:i] + bytes([b[i] ^ 0x55]) + b[i + 1:]
        return rng.randbytes(20) + b if x < .24 else b
    r.radio.fault = fault
    objs = [O.file(f"{i}.bin", rng.randbytes(1500)) for i in range(4)]
    for o in objs:
        for _ in range(8):                                                  # the operator over there sends it again and again
            r.hear(o)
            r.run(1)
    r.radio.fault = None
    text = sim.example("text", 1)
    r.hear(text)
    got = [x["object_id"] for x in r.s.received()]
    assert len(got) == len(set(got)) and set(got) <= {o.object_id for o in objs} | {text.object_id}
    assert text.object_id in got and len(got) == 5       # whatever is there is complete and is there once
    assert r.s.radio.stats["bad_messages"] > 0
    r.s.close()


def test_a_lost_end_of_reception_does_not_hold_the_object_back(rig):
    end = rawif.pack(rawif.RX_END, bytes(7))[:3]
    rig.radio.fault = lambda b: b"" if b[:3] == end else b
    rig.radio.hear(W.encode(first_data(rig)))
    rig.s.tick()
    assert rig.kinds() == []
    rig.run(2)
    assert rig.kinds() == ["text"]


def first_data(rig):
    from m17link_hd import arq
    return arq.Sender(rig.b, rig.a, O.text("short").pack(), 9, 3).next(0.0)


def test_gaps_are_filled_by_the_repetition(rig):
    o = O.file("x.bin", random.Random(3).randbytes(1200))
    rig.hear(o, lost={8, 9, 20})
    assert rig.kinds() == [] and rig.s.snapshot()["receiving"][0]["percent"] in range(50, 100)
    assert rig.s.snapshot()["receiving"][0]["peer"] == YOU
    rig.hear(o, lost={12})
    assert rig.kinds() == ["file"] and rig.s.snapshot()["receiving"] == []


def test_abandoned_pieces_make_room(rig):
    for i in range(20):
        rig.hear(O.file("x.bin", random.Random(i).randbytes(1200)), lost={9})
    rig.hear(sim.example("text", 1))
    assert rig.kinds() == ["text"]


def test_duplicates_are_one_object(rig):
    o = sim.example("text", 1)
    for _ in range(3):
        rig.hear(o)
    assert len(rig.s.received()) == 1 and [k for k, _ in rig.events].count("received") == 1


def test_more_than_one_block_needs_receipts_and_does_not_arrive(rig):
    """The documented limit: without receipts a sender never gets past its first block of 88 frames."""
    o = O.file("big.bin", bytes(4000))
    assert rig.hear(o) in ("INTERRUPTED", "UNKNOWN", "FAILED") and rig.kinds() == []
    assert 0 < rig.s.snapshot()["receiving"][0]["percent"] < 100


def test_other_stations_and_noise_are_not_ours(rig):
    rig.radio.hear_object(rig.b, rig.a + 1, sim.example("text", 1))
    rig.link.on_read(random.Random(1).randbytes(5000))
    rig.link.on_read(b"\xc0\x30" + bytes(400) + b"\xc0")
    rig.s.tick()
    assert rig.kinds() == [] and rig.s.radio.stats["bad_messages"] >= 1


def test_restart_of_this_program_keeps_what_arrived(tmp_path):
    r = Rig(tmp_path / "rx.db")
    o = sim.example("text", 1)
    r.hear(o)
    r.s.close()
    r.start()
    assert r.kinds() == ["text"]
    r.hear(o)
    assert len(r.s.received()) == 1
    r.s.delete_received(r.s.received()[0]["id"])
    assert r.kinds() == []
    r.s.close()


def test_an_unplugged_cable_is_counted_not_raised(rig):
    def broken(b):
        raise OSError("unplugged")
    rig.link.write = broken
    rig.run(40)
    assert rig.s.snapshot()["radio"]["write_errors"] >= 3 and rig.s.radio_state() == "lost"


def test_a_flood_is_bounded(rig):
    from m17link_hd import rxsession
    for _ in range(30):
        rig.link.on_read(bytes(100_000))
    assert rig.s._waiting <= rxsession.MAX_WAITING and rig.s.line["overflow_bytes"] > 0
    rig.s.tick()
    rig.hear(sim.example("text", 1))
    assert rig.kinds() == ["text"]


def test_with_its_own_thread():
    import time
    link = sim.ListenLink()
    s = RxSession(ME, link)
    try:
        for _ in range(100):
            if s.radio_state() == "listening":
                break
            time.sleep(.05)
        r = Rig()
        link.radio.hear_object(r.b, r.a, sim.example("text", 1))
        for _ in range(100):
            if s.received():
                break
            time.sleep(.05)
        assert [x["from"] for x in s.received()] == [YOU]
        r.s.close()
    finally:
        s.close()
        s.close()

# SPDX-License-Identifier: MIT
"""SIMULATION. End to end with the real code on both sides of the serial line: samples through the laboratory firmware's receive chain, its raw frames as
KISS bytes, and the receive-only session that the Gateway and Studio use. The same signal through the SDR package's independent receiver agrees."""
import dataclasses
import zlib

import numpy as np
import pytest
from hdlab import pipe as P
from m17link import bearer
from m17link_hd import objects as O
from m17link_hd import sim, voice
from m17link_hd import wire as W
from m17link_hd.rxsession import RxSession
from radio import Radio, signal
from test_firmware_hd import Serial

ME, YOU = "N0CALL", "N0HDEM"
A, B = bearer.encode_callsign(ME), bearer.encode_callsign(YOU)
KINDS = ("text", "text_he", "position", "telemetry", "file", "voice_imbe", "voice_opus")


def objects():
    out = {"text": O.text("hello from the air"), "text_he": O.text("שלום, הודעה בעברית 123")}
    for i, k in enumerate(("position", "telemetry", "file", "voice_imbe", "voice_opus")):
        if k.startswith("voice") and not voice.available("imbe_4400" if k == "voice_imbe" else "opus_8000"):
            continue
        out[k] = sim.example(k, 1_760_000_000 + i)
    return out


def message(o, session, mcs=3, keep=None):
    o, n = o.pack(), W.MCS[mcs]
    k = -(-len(o) // n)
    assert k <= 88
    p = o.ljust(k * n, b"\0")
    m = W.Data(B, A, session, mcs, 0, k, len(o), zlib.crc32(o), {i: p[i * n:(i + 1) * n] for i in range(k)})
    return m if keep is None else dataclasses.replace(m, frames={i: m.frames[i] for i in sorted(keep)})


class Rig:
    def __init__(self):
        self.t, self.r = 100.0, Radio(A)
        self.line = Serial(self.r)
        self.s = RxSession(ME, self.line, clock=lambda: self.t, thread=False)
        self.quiet(1)

    def quiet(self, seconds):
        self.hear(np.zeros(int(8000 * seconds), np.int16))

    def hear(self, x):
        for i in range(0, x.size, 320):
            self.r.run(x[i:i + 320])
            self.t += .04
            self.line.pump()
            self.s.tick()

    def on_air(self, *m, **k):
        self.hear(P.tap(signal(*m, **k)))
        self.quiet(1.5)


@pytest.fixture
def rig():
    x = Rig()
    yield x
    x.s.close()
    x.r.done()


def test_the_session_knows_the_firmware(rig):
    s = rig.s.snapshot()
    assert s["radio"]["state"] == "listening" and s["radio"]["info"] == {"version": 1, "flags": 0, "max_frames": 90, "soft_bits": 4}
    assert s["label"] != "SIMULATION" and s["receive_only"]              # it takes the firmware for a radio: nothing here says "simulated"


@pytest.mark.parametrize("kind", KINDS)
def test_every_kind(rig, kind):
    o = objects().get(kind)
    if o is None:
        pytest.skip("codec library not built")
    rig.on_air(message(o, 5))
    got = rig.s.received()
    assert len(got) == 1 and got[0]["from"] == YOU
    assert rig.s.received_object(got[0]["id"]).pack() == o.pack()


def test_an_interrupted_file_is_completed_by_the_next_attempt(rig):
    o = sim.example("file", 1_760_000_009)
    n = -(-len(o.pack()) // W.MCS[3])
    rig.on_air(message(o, 9, keep=range(n // 2)))
    assert rig.s.received() == [] and len(rig.s.snapshot()["receiving"]) == 1
    rig.on_air(message(o, 9, keep=range(n // 2, n)))
    assert [g["kind"] for g in rig.s.received()] == ["file"] and rig.s.snapshot()["receiving"] == []


def test_again_is_not_twice(rig):
    o = objects()["text"]
    rig.on_air(message(o, 5), message(o, 5))
    rig.on_air(message(o, 6))
    assert len(rig.s.received()) == 1


def test_a_weak_long_transfer(rig):
    """48 dB-Hz: some frames are lost, the second sending fills the gaps."""
    o = sim.example("file", 1_760_000_010)
    for k in range(3):
        rig.on_air(message(o, 12, mcs=2), cn0=48, seed=k)
        if rig.s.received():
            break
    assert len(rig.s.received()) == 1


def test_the_radio_restarts_in_the_middle(rig):
    rig.on_air(message(objects()["text"], 5))
    rig.r.close()
    rig.r.L.hd_pipe_raw_stop()
    rig.r.L.hd_pipe_open(1, 0)
    rig.quiet(25)                                                         # the session's next greeting switches the reception on again
    rig.on_air(message(objects()["position"], 6))
    assert [g["kind"] for g in rig.s.received()] == ["text", "position"] or [g["kind"] for g in rig.s.received()] == ["position", "text"]


def test_the_independent_sdr_receiver_hears_the_same(rig):
    from m17link_sdr import hd
    o, ev = objects()["text_he"], []
    z = signal(message(o, 5))
    m = hd.HdMonitor(48000, 0, label="SYNTHETIC", on_event=ev.append)
    m.feed(z)
    m.close()
    rig.hear(P.tap(z))
    rig.quiet(1.5)
    heard = [e for e in ev if e["event"] == "HD_OBJECT"]
    assert len(heard) == 1 and heard[0]["state"] == "complete" and rig.s.received()[0]["from"] == heard[0]["src"] == YOU

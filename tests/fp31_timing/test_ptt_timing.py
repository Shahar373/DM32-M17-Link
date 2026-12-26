# SPDX-License-Identifier: MIT
"""SIMULATION: what the operator's PTT does while a computer transmits, in time (docs/fp31/PTT_TIMING.md). Two halves, both the firmware's own C code:

- the PTT gate of the DM-32 (drivers/input/sharedptt) on a made-up line: when a press is seen, and when it is not;
- a whole radio (tests/fp3) whose cable falls silent, which is what a held key does to it: when its transmission ends.

    M17LINK_FW_TREE=<prepared tree> M17LINK_RADIO_LIB=<libradio.so of m17link-fp3-full> python -m pytest tests/fp31_timing

Not shown, because no simulation can: the voltages on the shared line, the key's bounce, RF on the cable, the drivers of Windows and of the CH340."""
import json
import os
import struct
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TREE = Path(os.environ.get("M17LINK_FW_TREE", ROOT / "firmware/_work/pr"))
sys.path[:0] = [str(ROOT / p) for p in ("tests/fp3", "sdr", "hddata", "host/sdk/python", "research/m17link-hd-voice-data", "research/m17link-hd-voice-data/tests")]
GATE = TREE / "drivers/input/sharedptt/shared_ptt.c"
SHOW = os.environ.get("PTT_TIMING_SHOW")


# --- the gate --------------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def gate(tmp_path_factory):
    if not GATE.exists():
        pytest.skip("needs a prepared firmware tree (M17LINK_FW_TREE)")
    exe = tmp_path_factory.mktemp("ptt") / "ptt_line"
    subprocess.run(["cc", "-std=gnu11", "-O2", "-Wall", "-Werror", f"-I{TREE}/drivers", f"-I{TREE}", "-o", exe, Path(__file__).with_name("ptt_line.c"), GATE,
                    TREE / "drivers/input/plugptt/plug_ptt.c"], check=True)

    def run(every=0, req=0, wait=0, ans=0, tx_end=0, say=-1, again=-1):
        d = json.loads(subprocess.run([exe, *map(str, (every, req, wait, ans, tx_end, say, again))], check=True, capture_output=True, text=True).stdout)
        if SHOW:
            print(f"\ngate every={every} tx_end={tx_end} say={say} again={again}: {d}")
        return d
    return run


def test_an_idle_radio_sees_a_press_within_40_ms(gate):
    d = gate()
    assert d["lost"] == 0 and 20 <= d["best_ms"] and d["worst_ms"] <= 40


def test_a_polled_radio_sees_it_within_100_ms_or_not_until_the_next_press(gate):
    """A press in the few ms around a request and its answer looks like the line's latch, and is not taken until the key is up and down again."""
    d = gate(every=2000, req=2, wait=3, ans=6)
    assert d["worst_ms"] <= 100 and 0 < d["lost"] / (d["lost"] + d["taken"]) < .02 and d["stuck"] == d["lost"]


def test_a_press_during_a_transmission_is_never_seen_before_its_end(gate):
    d = gate(every=80, req=9, wait=3, ans=2, tx_end=680)
    assert d["best_ms"] >= 680 + 20


@pytest.mark.parametrize("say", [0, 5])
def test_a_key_still_held_at_the_end_is_not_taken_when_the_radio_reports_the_end(gate, say):
    """The report is the radio's own writing: a line that is low then may be latched. The driver waits for the key to come up."""
    assert gate(every=80, req=9, wait=3, ans=2, tx_end=680, say=say)["taken"] <= 400 * (say != 0)


def test_released_and_pressed_again_it_is_taken_at_once(gate):
    d = gate(every=80, req=9, wait=3, ans=2, tx_end=680, say=0, again=300)
    assert d["lost"] == 0 and d["worst_ms"] <= 100


# --- the whole radio -------------------------------------------------------------------------------------------------

try:
    import two
    HAVE = two.LIB.exists()
except ImportError:
    HAVE = False
if HAVE:
    import test_two_radios as R
    from m17link import bearer, kiss
    from m17link_hd import liveif
    from test_two_radios import pair, units  # noqa: F401
radio = pytest.mark.skipif(not HAVE, reason="needs tests/fp3/build_radio.sh (M17LINK_RADIO_LIB)")


def ground(p):
    """The key is down: nothing of the computer's reaches the radio any more. The other direction has a wire of its own."""
    p.write = lambda b: None


def air_ends(a, r, limit):
    """ms from now to the end of the transmission, in the simulation's records of 30 ms."""
    ms = 0
    for _ in range(int(limit / two.STEP)):
        a.run(two.STEP)
        if r.on & 2:
            ms += 60
        else:
            return ms + 30 * (r.on & 1)
    raise AssertionError("still on the air")


def show(*x):
    if SHOW:
        print("\n", *x)


@radio
@pytest.mark.parametrize("ahead", [3, 8, 16, 24])
def test_a_grounded_line_ends_a_computers_hd_call(pair, units, ahead):  # noqa: F811
    """What waits in the radio is still sent, then 400 ms of silence and the end words."""
    out = []
    for phase in range(4):
        a, x, y = pair(R.LIVE, R.IMBE)
        p = R.LivePort(a, y, arm=True)
        p.h.begin(b"\xff" * 6)
        t = a.t
        while a.t - t < 1.8 + phase * two.STEP:
            while len(p.h.units) < ahead + (a.t - t) / .04:
                p.h.unit(units[len(p.h.units) % len(units)])
            a.run(two.STEP)
        assert y.on == 3
        ground(p)
        held = p.h.sent - y.get("frames")                                   # not yet given to the modem
        out.append((held, air_ends(a, y, 4)))
        a.run(1)
        said = [s for s in p.states if s[0] == "aborted"]
        assert said == [("aborted", "audio_too_late")]
        a.run(3)
        assert y.get("keyed") == 0 and y.get("tx_calls") == 1               # it does not come back
    show("HD LIVE, program ahead by", ahead, "units: (units in the radio, ms to the end of the carrier)", out)
    assert all(400 + 40 * held <= ms <= 400 + 40 * held + 300 for held, ms in out)


@radio
def test_when_the_radio_reports_the_end(pair, units):  # noqa: F811
    """In the simulation the report comes with the end, to its step of 60 ms. On the radio the order of the two decides if a held key is taken (the
    gate's tests): not shown here."""
    a, x, y = pair(R.LIVE, R.IMBE)
    p = R.LivePort(a, y, arm=True)
    stamp, dec = [], kiss.Decoder()
    old = p.on_read

    def read(b):
        for f in dec.feed(b):
            i = f.payload.find(bytes([0xA4]))
            if f.cmd == kiss.CMD_DATA and i >= 0 and len(f.payload) >= i + 12 and f.payload[i + 3] == 5:
                stamp.append(struct.unpack(">I", f.payload[i + 8:i + 12])[0])
        if old:
            old(b)
    p.on_read = read
    p.h.begin(b"\xff" * 6)
    t = a.t
    while a.t - t < 1.8:
        while len(p.h.units) < 7 + (a.t - t) / .04:
            p.h.unit(units[len(p.h.units)])
        a.run(two.STEP)
    ground(p)
    end = y.get("now") + air_ends(a, y, 4)
    a.run(1)
    show("the end is reported", [s - end for s in stamp], "ms after the last symbol")
    assert len(stamp) == 1 and abs(stamp[0] - end) <= 60


@radio
def test_a_grounded_line_ends_a_computers_m17_stream(pair):  # noqa: F811
    out = []
    for phase in range(4):
        a, x, y = pair()
        p = R.Port(a, y)
        p.arm()
        lsf = bearer.make_lsf(R.A, R.B, stream=True, data_type=1, can=0)
        frames = [lsf, *kiss.stream_frames(lsf, bearer.stream_frame_payloads(bytes(1600)))]
        p.ask(kiss.OP_GET_STATUS)
        t, n = a.t, 0
        while a.t - t < 1.5 + phase * two.STEP:
            while n < 1 + R.pacing.DEFAULT_LEAD + (a.t - t) / .04:
                p.write(kiss.encode(kiss.PORT_STREAM, kiss.CMD_DATA, frames[n]))
                n += 1
            a.run(two.STEP)
        assert y.on == 3
        ground(p)
        out.append(air_ends(a, y, 4))
        a.run(4)
        assert y.get("keyed") == 0 and y.get("tx_calls") == 1
    show("M17 stream ends after ms", out)
    assert max(out) <= 500


@radio
def test_a_packet_or_burst_handed_over_is_sent_to_its_end(pair):  # noqa: F811
    """The radio has all of it: grounding the line stops nothing."""
    a, x, y = pair()
    p = R.Port(a, y)
    p.arm()
    p.ask(kiss.OP_GET_STATUS)
    R.m17_packet(p, bytes(range(1, 251)) * 3, dst=R.A, src=R.B)
    assert a.run(3, until=lambda: y.on == 3)
    ground(p)
    packet = air_ends(a, y, 4)
    a, x, y = pair(R.DATA)
    p, h, log, _ = R.host(a, y)
    p.arm()
    h.open()
    h.transmit(R.burst(500))
    assert a.run(3, until=lambda: y.on == 3)
    ground(p)
    b = air_ends(a, y, 6)
    show("M17 packet of 750 bytes ends after ms", packet, "; HD DATA burst", b)
    assert packet > 900 and b > 700


@radio
@pytest.mark.parametrize("codec", ["M17", "HD LIVE"])
def test_from_a_press_the_radio_sees_to_speech_on_the_air(pair, codec):  # noqa: F811
    a, x, y = pair(*((R.LIVE, R.IMBE) if codec == "HD LIVE" else ()))
    y.ptt(1)
    ms = 0
    while y.on == 0:
        a.run(two.STEP)
        ms += 60
    show(codec, "carrier with data at most", ms, "ms after the press event")
    assert ms <= 240
    y.ptt(0)
    a.run(1)


@radio
def test_a_press_the_radio_does_see_ends_it_at_once(pair, units):  # noqa: F811
    """What the firmware does with a key event during a computer's call. On the DM-32 the gate gives no such event then: this path is for radios
    whose key has a line of its own, or a hand microphone, if its contact is separate."""
    a, x, y = pair(R.LIVE, R.IMBE)
    p = R.LivePort(a, y, arm=True)
    p.talk(units[:40], end=False, tail=0)
    y.ptt(1)
    over = own = None
    for k in range(1, 40):
        a.run(two.STEP)
        over = over or (("aborted", "operator_took_over") in p.states and 60 * k)
        own = own or (y.get("tx_calls") == 2 and y.on == 3 and 60 * k)
    show("a seen press: the computer's call is reported over after ms", over, "; the operator's own call is on the air after ms", own)
    assert over <= 240 and own <= 480
    y.ptt(0)
    a.run(1)
    assert y.get("tx_calls") == 2


@radio
@pytest.mark.parametrize("codec", ["M17", "HD LIVE"])
def test_how_much_of_the_first_word_is_lost(pair, codec):  # noqa: F811
    """A loud sound of 120 ms, a later one in every run: the first that the other radio hears. Counted from the press event, not from the finger."""
    import numpy as np
    heard = {}
    t = np.arange(two.PCM) / 8000
    loud = (9000 * sum(np.sin(2 * np.pi * 150 * h * t) / h for h in range(1, 12))).clip(-20000, 20000).astype(np.int16)
    for at in range(0, 7):
        a, x, y = pair(*((R.LIVE, R.IMBE) if codec == "HD LIVE" else ()))
        a.run(.5)
        x.spk.clear()
        y.ptt(1)
        for k in range(20):
            y.mic = loud if k in (at, at + 1) else np.zeros(two.PCM, np.int16)
            a.run(two.STEP)
        y.ptt(0)
        a.run(1)
        s = np.concatenate(x.spk).astype(float)
        heard[at * 60] = int(np.sqrt((s.reshape(-1, two.PCM) ** 2).mean(1)).max())
    show(codec, "loudest 60 ms at the other radio, by the ms at which the sound begins:", heard)
    full = heard[360]
    first = min(ms for ms, v in heard.items() if v > full / 2)
    assert full > 300 and first <= 180

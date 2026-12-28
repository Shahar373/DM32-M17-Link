# SPDX-License-Identifier: MIT
"""S8-01 with both halves together, and S8-62 with the daily radio, which has no half of its own: run it with each. SIMULATION: the real Gateway
process, a pseudo-terminal, and a whole radio (the firmware's own C
code), in real time. The operator holds PTT while the Gateway sends a voice message: the key grounds the wire, so the radio only sees the data stop.

    M17LINK_FW_TREE=<prepared tree> M17LINK_RADIO_LIB=<libradio.so of m17link-dedicated, or of m17link-fp3-full> python -m pytest tests/fp31_timing/test_break_in_gateway.py

Needs ffmpeg and libcodec2 for the voice message. Not shown: the key and the wire themselves (HW-R3 to HW-R5)."""
import ctypes
import importlib.util
import io
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
import wave
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
LIB = os.environ.get("M17LINK_RADIO_LIB", "")
sys.path[:0] = [str(ROOT / p) for p in ("tests/fp3", "tests/fp31_integration", "sdr", "hddata", "host/sdk/python", "gateway/vgw", "gateway",
                                        "research/m17link-hd-voice-data", "research/m17link-hd-voice-data/tests")]
if not LIB:
    pytest.skip("needs a whole radio (M17LINK_RADIO_LIB)", allow_module_level=True)
HAS_ROLE = hasattr(ctypes.CDLL(LIB), "m17l_ar_op")        # m17link-dedicated: ends the permission itself; m17link-fp3-full does not (S8-62)
if not shutil.which("ffmpeg") or not (importlib.util.find_spec("fastapi") and importlib.util.find_spec("serial")):
    pytest.skip("needs ffmpeg and the gateway's packages", allow_module_level=True)

import rig  # noqa: E402
import two  # noqa: E402

from m17link import kiss  # noqa: E402

STAND_IN = """#include <string.h>
void *shim_open(int d) { return (void *)1; }
void shim_close(void *s) { }
int shim_encode(void *s, const short *pcm, unsigned char *out) { memset(out, 0x5A, 11); return 0; }
int shim_decode(void *s, const unsigned char *in, short *pcm) { memset(pcm, 0, 320); return 0; }
"""
HANDHELD = 0                                   # and it stays so: today's Gateway asks for the permission without an attach


class RealRadio:
    """What rig.Cable expects of a radio, with the whole radio behind it, stepped with the clock on the wall."""

    def __init__(self):
        self.x, self.y = two.Radio(rig.CALL), two.Radio(rig.FIELD)
        self.air = two.Air(self.x, self.y)
        for r in (self.x, self.y):
            r.mode(two.STANDARD)
            r.receipts(1, 1)
        self.air.run(1)
        self.gateway_radio, self.t0 = self, time.monotonic() - self.air.t
        self.grounded, self.asked, self.armed, self.lock = False, 0, None, threading.RLock()
        self.to_radio, self.from_radio = kiss.Decoder(), kiss.Decoder()
        self.starts, self.lose_start, self.back_at = 0, None, 0.0      # streams begun on the wire; the one whose first frame is lost, and until when

    def write(self, b):
        for f in self.to_radio.feed(b):
            c = kiss.Control.parse(f.payload) if f.cmd == kiss.CMD_SETHARDWARE else None
            self.asked += bool(c and c.opcode == kiss.OP_TX_ARM_REQUEST)
            if f.port == kiss.PORT_STREAM and f.cmd == kiss.CMD_DATA and len(f.payload) == 30:       # an LSF
                self.starts += 1
                if self.starts == self.lose_start:
                    self.back_at = time.monotonic() + .5
        with self.lock:
            if not self.grounded and time.monotonic() >= self.back_at:
                self.x.write(b)

    def read(self):
        with self.lock:
            b = self.x.read()
        for f in self.from_radio.feed(b):
            c = kiss.Control.parse(f.payload) if f.cmd == kiss.CMD_SETHARDWARE else None
            if c and c.opcode & 0x7F == kiss.OP_GET_STATUS:
                self.armed = kiss.parse_status(c.args)["armed"]                  # the radio's own word
        return b

    def tick(self):
        with self.lock:
            while self.air.t < time.monotonic() - self.t0:
                self.air.run(two.STEP)

    def operator_says_yes(self):
        with self.lock:
            self.x.key(0)
            self.x.host_accept(1)

    def role(self):
        with self.lock:
            return self.x.role_now() & 15

    def get(self, k):
        with self.lock:
            return self.x.get(k)

    def close(self):
        self.air.done()


def voice_message(gw, seconds):
    b, mark = io.BytesIO(), uuid.uuid4().hex
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"".join(int(9000 * ((i // 40) % 2 * 2 - 1)).to_bytes(2, "little", signed=True) for i in range(int(8000 * seconds))))
    body = (f'--{mark}\r\nContent-Disposition: form-data; name="station"\r\n\r\n{rig.FIELD}\r\n--{mark}\r\nContent-Disposition: form-data; '
            f'name="audio"; filename="a.wav"\r\nContent-Type: audio/wav\r\n\r\n').encode() + b.getvalue() + f"\r\n--{mark}--\r\n".encode()
    import json
    import urllib.request
    req = urllib.request.Request(f"http://127.0.0.1:{gw.http}/api/v1/voice", method="POST", data=body,
                                 headers={"Authorization": f"Bearer {gw.token}", "Content-Type": f"multipart/form-data; boundary={mark}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


@pytest.fixture
def setup(tmp_path, request):
    dirs = (tmp_path / "run", tmp_path / "phase10")
    for d in dirs:
        d.mkdir()
    cable = rig.Cable()
    radio = RealRadio()
    gw = rig.Gateway(tmp_path, cable, dirs)
    gw.conf.write_text(gw.conf.read_text().replace(f'port = "{cable.port}"', f'port = "{cable.port}"\nvoice_tx = true'))
    if getattr(request, "param", None) == "hd":                       # the recorded message goes out as HD LIVE, never as M17
        gw.conf.write_text(gw.conf.read_text() + '\n[hdlive]\nenabled = true\ntransmit = true\nreal_transmit = true\noutbound = "imbe_4400"\n')
        mbe = tmp_path / "mbe.so"                                    # a stand-in for the codec, whose licence is open: only the way of its frames is under test
        subprocess.run(["cc", "-shared", "-fPIC", "-o", mbe, "-x", "c", "-"], input=STAND_IN, text=True, check=True)
        gw.env["M17LINK_HD_MBE"] = str(mbe)
        for r in (radio.x, radio.y):
            r.mode(two.LIVE)
        radio.air.run(1)
    cable.radio = radio
    try:
        gw.start().connected()
        yield gw, radio
    finally:
        gw.stop()
        cable.close()


def armed(gw, radio):
    before = radio.asked
    assert gw.call("POST", "/radio/arm")[0] == 200
    rig.wait(lambda: radio.asked > before, "the gateway asks for the permission", 20)
    time.sleep(.3)
    radio.operator_says_yes()
    rig.wait(lambda: radio.armed, "the radio lets the gateway send", 15)


@pytest.mark.parametrize("setup", ["hd"], indirect=True)
def test_an_hd_voice_message_goes_out_whole(setup):
    """HD LIVE has its own end report, which S8-74 never touched. It must stay so: sent, allowed, and the text follows."""
    gw, radio = setup
    armed(gw, radio)
    asked = radio.asked
    v = voice_message(gw, 6)
    on_the_air(gw, radio, v)
    text = gw.call("POST", "/messages", {"station": rig.FIELD, "text": "waits behind the call"})[1]
    rig.wait(lambda: voice(gw, v)["state"] not in ("QUEUED", "TRANSMITTING"), "the voice message has ended", 30)
    item = voice(gw, v)
    assert item["state"] == "TRANSMITTED" and item["codec"] == "imbe_4400", item
    rig.wait(lambda: gw.get(f"/messages/{text['id']}")["state"] in ("TRANSMITTED", "ACKNOWLEDGED"), "the waiting text goes out", 30)
    assert radio.armed and gw.get("/status")["radio"]["tx"]["armed"] and radio.asked == asked and radio.get("tx_calls") == 2


SILENT = "did not answer before the stream"


def voice(gw, v):
    return next(i for i in gw.get("/voice")["items"] if i["id"] == v["id"])


def send_again(gw, radio, v):
    """By a person. A longer silence has ended the permission too; then both sides must allow it again first."""
    if not gw.get("/status")["radio"]["tx"]["armed"]:
        armed(gw, radio)
    assert gw.call("POST", f"/voice/{v['id']}/retry")[0] == 200


def on_the_air(gw, radio, v):
    """The call of ``v`` has started. A computer that stands still for a second (seen once in CI) keeps the radio's answer back, and then the Gateway
    does not start and does not try again, which is right
    (gateway/tests/unit/test_fp31_s7_silent_radio.py). Only after exactly that a person's "send again" is pressed, once."""
    def started():
        return bool(radio.get("tx_calls") == 1 and radio.x.on)
    try:
        item = rig.wait(lambda: started() or (lambda i: i["state"] == "FAILED" and i)(voice(gw, v)), "the call is on the air, or refused", 20)
    except AssertionError as e:
        raise AssertionError(f"{e}: {voice(gw, v)}") from None
    if item is not True:
        assert SILENT in item["error"] and radio.get("tx_calls") == 0, item
        print("the radio was silent before the call; sent again by hand:", item["error"])
        time.sleep(2)
        send_again(gw, radio, v)
        rig.wait(started, "the call is on the air", 20)


@pytest.mark.parametrize("longer", [0, 0.2, 0.5, 3.0])
def test_a_held_key_ends_the_gateways_call_and_everything_after_it(setup, longer):
    """``longer``: how long the key stays down after the radio has ended the call. Until it is up the Gateway's questions do not arrive either."""
    gw, radio = setup
    armed(gw, radio)
    v = voice_message(gw, 6)
    on_the_air(gw, radio, v)
    text = gw.call("POST", "/messages", {"station": rig.FIELD, "text": "waits behind the call"})[1]
    time.sleep(1.5)
    assert radio.x.on
    asked = radio.asked
    radio.grounded = True                                              # the key goes down. The radio cannot see it
    rig.wait(lambda: not radio.x.on, "the radio ends the call by itself", 5)
    time.sleep(longer)
    radio.grounded = False                                             # and up again
    time.sleep(10)
    st = gw.get("/status")
    item = voice(gw, v)
    waits = gw.get(f"/messages/{text['id']}")
    assert radio.get("tx_calls") == 1, "the radio sent for the gateway again"
    assert radio.armed is False
    if HAS_ROLE:
        assert radio.role() == HANDHELD
    assert radio.asked == asked, "the gateway asked for the permission by itself"
    assert not st["radio"]["tx"]["armed"], ("the gateway still counts itself allowed", item["error"])
    assert waits["state"] == "QUEUED" and waits["held"], (item["error"], waits["state"], waits["held"], st["radio"]["tx_check"])
    assert item["state"] not in ("TRANSMITTED", "QUEUED"), item

    armed(gw, radio)                                                   # a person allows it again, on both sides
    time.sleep(3)
    assert radio.get("tx_calls") == 1, "what was held went out because of a new permission"
    assert gw.call("POST", f"/messages/release?mid={text['id']}")[1]["released"] == 1
    rig.wait(lambda: radio.get("tx_calls") == 2, "the released message goes out", 20)


@pytest.mark.parametrize("seconds, parts", [(2, 1), (6, 1), (20, 3)])
def test_nobody_at_the_key(setup, seconds, parts):
    """The control of the test above (S8-74): the message goes out whole and says so, the permission stays, and what waits follows by itself."""
    gw, radio = setup
    armed(gw, radio)
    asked = radio.asked
    v = voice_message(gw, seconds)
    on_the_air(gw, radio, v)
    text = gw.call("POST", "/messages", {"station": rig.FIELD, "text": "waits behind the call"})[1]
    rig.wait(lambda: voice(gw, v)["state"] not in ("QUEUED", "TRANSMITTING"), "the voice message has ended", 60)
    assert voice(gw, v)["state"] == "TRANSMITTED", voice(gw, v)
    rig.wait(lambda: gw.get(f"/messages/{text['id']}")["state"] in ("TRANSMITTED", "ACKNOWLEDGED"), "the waiting text goes out", 30)
    assert radio.get("tx_calls") == parts + 1
    assert radio.armed and gw.get("/status")["radio"]["tx"]["armed"] and radio.asked == asked


@pytest.mark.parametrize("part", [False, True], ids=["second message", "second part"])
def test_the_answer_for_one_stream_is_not_taken_for_the_next(setup, part):
    """S8-77: a short key at the start of a call, and the radio never hears of the stream. Its status still says "sent", for the one before."""
    gw, radio = setup
    armed(gw, radio)
    asked, radio.lose_start = radio.asked, 2
    v = voice_message(gw, 20 if part else 2)
    on_the_air(gw, radio, v)
    if not part:
        rig.wait(lambda: voice(gw, v)["state"] == "TRANSMITTED", "the first message has gone out", 20)
        v = voice_message(gw, 2)
        rig.wait(lambda: radio.starts == 2, "the second has begun on the wire", 20)
    text = gw.call("POST", "/messages", {"station": rig.FIELD, "text": "waits behind the call"})[1]
    rig.wait(lambda: voice(gw, v)["state"] not in ("QUEUED", "TRANSMITTING"), "the call is over", 40)
    time.sleep(6)
    item, waits = voice(gw, v), gw.get(f"/messages/{text['id']}")
    assert radio.starts == 2, "the rest of the message was sent after a hole"
    assert item["state"] == "DELIVERY_UNKNOWN", item
    assert radio.get("tx_calls") == 1 and radio.asked == asked
    assert not gw.get("/status")["radio"]["tx"]["armed"]
    assert waits["state"] == "QUEUED" and waits["held"], waits


def pause(gw, radio):
    """The program stands still for a second and goes on: nobody touched the key, and the wire is whole."""
    os.kill(gw.p.pid, signal.SIGSTOP)
    try:
        time.sleep(1)
    finally:
        os.kill(gw.p.pid, signal.SIGCONT)


def on_the_radio(f):
    def do(gw, radio):
        with radio.lock:
            f(radio.x)
    return do


CUTS = {"cable pulled": lambda gw, radio: setattr(radio, "grounded", True),
        "program stands still": pause,
        "program dies": lambda gw, radio: gw.p.kill(),
        "stopped on the page": lambda gw, radio: gw.call("POST", "/radio/disarm"),
        "inhibited on the page": lambda gw, radio: gw.call("POST", "/radio/inhibit?on=true"),
        "inhibited on the radio": on_the_radio(lambda x: x.inhibit(1)),
        "time-out of the radio": on_the_radio(lambda x: x.tot(3))}


@pytest.mark.parametrize("how", CUTS)
def test_a_call_that_is_cut_is_not_sent_and_nothing_follows(setup, how):
    """What S8-74's correction must not touch: only a whole call is "sent". After every other end nothing goes out until a person says so."""
    gw, radio = setup
    if how.startswith("time-out"):
        CUTS[how](gw, radio)
    armed(gw, radio)
    v = voice_message(gw, 8)
    on_the_air(gw, radio, v)
    text = gw.call("POST", "/messages", {"station": rig.FIELD, "text": "waits behind the call"})[1]
    time.sleep(1.5)
    assert radio.x.on
    asked = radio.asked
    if not how.startswith("time-out"):
        CUTS[how](gw, radio)
    rig.wait(lambda: not radio.x.on, "the call is over", 5)
    time.sleep(6)
    if how == "program dies":
        gw.p.wait()
        gw.start().connected()
    assert radio.get("tx_calls") == 1 or how.startswith("time-out")
    radio.grounded = False
    on_the_radio(lambda x: x.inhibit(0))(gw, radio)
    if how == "inhibited on the page":
        gw.call("POST", "/radio/inhibit?on=false")
    time.sleep(8)
    allowed, item, waits = gw.get("/status")["radio"]["tx"]["armed"], voice(gw, v), gw.get(f"/messages/{text['id']}")
    seen = how, item["state"], item["error"], waits["state"], waits["held"], radio.armed, allowed, radio.get("tx_calls")
    assert item["state"] == "DELIVERY_UNKNOWN", seen
    assert radio.asked == asked, ("the gateway asked for the permission by itself", seen)
    if HAS_ROLE and "of the radio" in how or HAS_ROLE and "on the radio" in how:
        # m17link-dedicated decides by itself, and says so in every status: its own limit or its operator's inhibit ends the call and not the
        # permission, only a key does. The cut call is not repeated; what waited may follow, as a transmission of its own
        assert radio.armed and allowed, seen
        assert radio.get("tx_calls") == 1 + (waits["state"] in ("TRANSMITTED", "ACKNOWLEDGED")), seen
        return
    assert radio.get("tx_calls") == 1, ("something was sent after the call was cut", seen)
    assert not allowed, seen
    assert waits["state"] == ("DELIVERY_UNKNOWN" if how == "program dies" and waits["state"] != "QUEUED" else "QUEUED"), seen

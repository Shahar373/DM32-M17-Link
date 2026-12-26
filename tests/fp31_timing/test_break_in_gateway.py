# SPDX-License-Identifier: MIT
"""S8-01 with both halves together. SIMULATION: the real Gateway process, a pseudo-terminal, and a whole m17link-dedicated radio (the firmware's own C
code), in real time. The operator holds PTT while the Gateway sends a voice message: the key grounds the wire, so the radio only sees the data stop.

    M17LINK_FW_TREE=<prepared tree> M17LINK_RADIO_LIB=<libradio.so of m17link-dedicated> python -m pytest tests/fp31_timing/test_break_in_gateway.py

Needs ffmpeg and libcodec2 for the voice message. Not shown: the key and the wire themselves (HW-R3 to HW-R5)."""
import ctypes
import importlib.util
import io
import os
import shutil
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
if not LIB or not hasattr(ctypes.CDLL(LIB), "m17l_ar_op"):
    pytest.skip("needs the m17link-dedicated radio (M17LINK_RADIO_LIB)", allow_module_level=True)
if not shutil.which("ffmpeg") or not (importlib.util.find_spec("fastapi") and importlib.util.find_spec("serial")):
    pytest.skip("needs ffmpeg and the gateway's packages", allow_module_level=True)

import rig  # noqa: E402
import two  # noqa: E402

from m17link import kiss  # noqa: E402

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

    def write(self, b):
        for f in self.to_radio.feed(b):
            c = kiss.Control.parse(f.payload) if f.cmd == kiss.CMD_SETHARDWARE else None
            self.asked += bool(c and c.opcode == kiss.OP_TX_ARM_REQUEST)
        with self.lock:
            if not self.grounded:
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
def setup(tmp_path):
    dirs = (tmp_path / "run", tmp_path / "phase10")
    for d in dirs:
        d.mkdir()
    cable = rig.Cable()
    radio = RealRadio()
    gw = rig.Gateway(tmp_path, cable, dirs)
    gw.conf.write_text(gw.conf.read_text().replace(f'port = "{cable.port}"', f'port = "{cable.port}"\nvoice_tx = true'))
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


@pytest.mark.parametrize("longer", [0, 3.0])
def test_a_held_key_ends_the_gateways_call_and_everything_after_it(setup, longer):
    """``longer``: how long the key stays down after the radio has ended the call. Until it is up the Gateway's questions do not arrive either."""
    gw, radio = setup
    armed(gw, radio)
    v = voice_message(gw, 6)
    rig.wait(lambda: radio.get("tx_calls") == 1 and radio.x.on, "the call is on the air", 20)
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
    item = next(i for i in gw.get("/voice")["items"] if i["id"] == v["id"])
    waits = gw.get(f"/messages/{text['id']}")
    assert radio.get("tx_calls") == 1, "the radio sent for the gateway again"
    assert radio.role() == HANDHELD and radio.armed is False
    assert radio.asked == asked, "the gateway asked for the permission by itself"
    assert not st["radio"]["tx"]["armed"], ("the gateway still counts itself allowed", item["error"])
    assert waits["state"] == "QUEUED" and waits["held"], (item["error"], waits["state"], waits["held"], st["radio"]["tx_check"])
    assert item["state"] not in ("TRANSMITTED", "QUEUED"), item

    armed(gw, radio)                                                   # a person allows it again, on both sides
    time.sleep(3)
    assert radio.get("tx_calls") == 1, "what was held went out because of a new permission"
    assert gw.call("POST", f"/messages/release?mid={text['id']}")[1]["released"] == 1
    rig.wait(lambda: radio.get("tx_calls") == 2, "the released message goes out", 20)

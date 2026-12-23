# SPDX-License-Identifier: MIT
"""HOST, SIMULATION. The host contract of the image that transmits (docs/fp3/HOST_CONTRACT.md) against the computer's code.
The radio below is the project's SimRadio with the contract's rules written into it; tests/tx/full_radio.py asks the firmware itself."""
import json
import subprocess
import sys

import pytest

PRE = r"""
import json, struct
from m17link_hd import rawif as I, sim, wire as W
MAXF = 64
class Contract(I.SimRadio):
    '''Same-id rule as the firmware has it (m17hd_raw.c, begin): the last burst again, with its id, length and CRC, is answered and not sent.
    The contract's text names the id only, which would let a restarted program be told "done" for a burst that never left. 64 frames at most.'''
    last, ask = None, None
    def _state(self, burst, state, reason=I.R_OK):
        if state in I.FINAL: self.last = (self.ask, burst, state, reason)
        super()._state(burst, state, reason)
    def _message(self, op, b):
        if op == I.HELLO:
            return self.transport.write(I.pack(I.HELLO_REPLY, bytes([1, I.CAP_SIMULATED | I.CAP_TX | I.CAP_ARMED | 8, MAXF, 4])))
        if op == I.TX_BEGIN and self.last and self.last[0] == b[:7]:
            return super()._state(*self.last[1:])
        if op == I.TX_BEGIN: self.ask = b[:7]
        if op == I.TX_BEGIN and b[2] > MAXF:
            return self._state(struct.unpack('>H', b[:2])[0], I.REFUSED, I.R_TOO_LONG)
        super()._message(op, b)
w = sim.World()
pipe, other = sim.Pipe(w), sim.Pipe(w)
radio, ears = Contract(w, pipe.radio), I.SimRadio(w, other.radio)
w.radios += [radio, ears]
heard, states = [], []
far = I.RawHost(other.host, None, lambda f, t: heard.append(len(f))); far.open()
def burst(n, x): return W.encode(W.Data(11, 22, x, 3, 0, n, n * 34, 1, {i: bytes([x]) * 34 for i in range(n)}))
def program():      # a computer program that starts and opens the radio
    h = I.RawHost(pipe.host, lambda b, s, r, t: states.append(I.TX_NAMES[s])); h.open(); w.run(w.now + 1); return h
"""


def run(tree, code, name="fulldx"):
    r = tree(name)
    p = subprocess.run([sys.executable, "-c", PRE + code], capture_output=True, text=True, timeout=120,
                       env={"PYTHONPATH": f"{r}/hddata:{r}/host/sdk/python", "PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1"})
    if p.returncode:
        raise RuntimeError(p.stderr[-2000:])
    return json.loads(p.stdout.splitlines()[-1])


def test_a_repeated_request_is_not_sent_twice(tree):
    """The rule's purpose holds: the same bytes twice, one transmission, the same answer."""
    d = run(tree, """
h = program(); sent = []; write = pipe.host.write
pipe.host.write = lambda b: (sent.append(b), write(b))
h.transmit(burst(5, 1)); w.run(); write(sent[-1]); w.run()
print(json.dumps(dict(on_air=radio.stats['bursts'], states=states)))""")
    assert d["on_air"] == 1 and d["states"].count("done") == 2


def test_a_restarted_program_is_not_told_done_for_a_burst_that_was_never_sent(tree):
    """RawHost counts bursts from 1 in every run (CT-01, closed in the firmware)."""
    d = run(tree, """
program().transmit(burst(5, 1)); w.run()
states.clear(); program().transmit(burst(7, 2)); w.run()
print(json.dumps(dict(on_air=radio.stats['bursts'], states=states)))""")
    assert d["on_air"] == 2 or "done" not in d["states"], d


LIMIT = """
hello = I.SimRadio._message; asked = []
def message(self, op, b):       # every radio of the world takes 64 frames
    if op == I.HELLO:
        return self.transport.write(I.pack(I.HELLO_REPLY, bytes([1, I.CAP_SIMULATED | I.CAP_TX | I.CAP_ARMED, MAXF, 4])))
    if op == I.TX_BEGIN:
        asked.append(b[2])
        if b[2] > MAXF: return self._state(struct.unpack('>H', b[:2])[0], I.REFUSED, I.R_TOO_LONG)
    hello(self, op, b)
I.SimRadio._message = message
from m17link_hd import objects as O
v = sim.World("strong", 1); a, c = v.station(11), v.station(22)
a.send(22, O.file("x.bin", bytes(range(256)) * 16))
why = ''
try: v.run(300)
except ValueError as e: why = str(e)
print(json.dumps(dict(most=max(asked, default=0), error=why, state=a.transfers()[0]["state"], arrived=len(c.inbox()))))"""


@pytest.mark.parametrize("name", [pytest.param("hdlab", marks=pytest.mark.finding("CT-02")), "fulldx"])
def test_the_computer_keeps_to_the_radio_s_frame_limit(tree, name):
    """A file over two stations whose radios take 64 frames. hdlab, and gw which has the same package, make bursts of their own window size."""
    d = run(tree, LIMIT, name)
    print(d)
    assert d["error"] == "" and 0 < d["most"] <= 64 and d["state"] == "DELIVERED" and d["arrived"] == 1, d

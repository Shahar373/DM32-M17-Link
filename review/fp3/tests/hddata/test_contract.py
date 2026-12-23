# SPDX-License-Identifier: MIT
"""HOST, SIMULATION. The bidirectional candidate's host contract, revision 1 (docs/fp3/HOST_CONTRACT.md), against the computer's code that exists.
The radio below is the project's SimRadio with the contract's rules written into it. No firmware for them exists at the reviewed commit."""
import json
import subprocess
import sys

import pytest

PRE = r"""
import json, struct
from m17link_hd import rawif as I, sim, wire as W
MAXF = 64
class Contract(I.SimRadio):
    '''Same-id rule: "a TX_BEGIN with the id of the last ended burst is not sent. The radio repeats that burst's final TX_STATE". 64 frames at most.'''
    last = None
    def _state(self, burst, state, reason=I.R_OK):
        if state in I.FINAL: self.last = (burst, state, reason)
        super()._state(burst, state, reason)
    def _message(self, op, b):
        if op == I.HELLO:
            return self.transport.write(I.pack(I.HELLO_REPLY, bytes([1, I.CAP_SIMULATED | I.CAP_TX | I.CAP_ARMED | 8, MAXF, 4])))
        if op == I.TX_BEGIN and self.last and self.last[0] == struct.unpack('>H', b[:2])[0]:
            return super()._state(*self.last)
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


def run(tree, code):
    r = tree("fulldx")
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


@pytest.mark.finding("CT-01")
def test_a_restarted_program_is_not_told_done_for_a_burst_that_was_never_sent(tree):
    """RawHost counts bursts from 1 in every run. The contract does not say that HELLO, or another content, ends the memory of the last id."""
    d = run(tree, """
program().transmit(burst(5, 1)); w.run()
states.clear(); program().transmit(burst(7, 2)); w.run()
print(json.dumps(dict(on_air=radio.stats['bursts'], states=states)))""")
    assert d["on_air"] == 2 or "done" not in d["states"], d


@pytest.mark.finding("CT-02")
def test_the_computer_keeps_to_the_radio_s_frame_limit(tree):
    """The contract's radio takes 64 frames. The computer's sender makes bursts of its own window size and never looks at HELLO's number."""
    d = run(tree, """
from m17link_hd import arq
h = program()
m = arq.Sender(11, 22, bytes(4000), 7).next(0.0)
n = len(W.encode(m))
try: h.transmit(W.encode(m)); why = ''
except ValueError as e: why = str(e)
w.run()
print(json.dumps(dict(frames=n, limit=h.info['max_frames'], error=why, on_air=radio.stats['bursts'])))""")
    print(d)
    assert d["frames"] <= d["limit"] and d["on_air"] == 1, d

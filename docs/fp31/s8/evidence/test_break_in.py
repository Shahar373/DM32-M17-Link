# SPDX-License-Identifier: MIT
"""S8 review evidence, SIMULATION: the operator holds PTT to break into a computer's HD LIVE call, and lets go. What does the radio remember of it?

The key's effect is the one of tests/fp31_timing: the computer's bytes stop arriving, and the PTT gate accepts no press while the radio transmits."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT / p) for p in ("tests/fp3", "hddata", "host/sdk/python", "sdr", "research/m17link-hd-voice-data")]
import conftest  # noqa: E402, F401
import test_two_radios as R  # noqa: E402
import two  # noqa: E402
from m17link import kiss  # noqa: E402
from test_role_radio import attach, now  # noqa: E402
from test_two_radios import pair, units  # noqa: E402, F401


@pytest.mark.parametrize("seen", [False, True])
def test_after_a_break_in_the_radio_did_not_see_the_permission_is_still_there(pair, units, seen):
    a, x, y = pair(R.LIVE, R.IMBE)
    p = R.LivePort(a, x, arm=False)
    assert attach(p, 1)[0] == "ok"
    p.arm()
    p.h.begin(b"\xff" * 6)
    t = a.t
    while a.t - t < 1.8:
        while len(p.h.units) < 3 + (a.t - t) / .04:
            p.h.unit(units[len(p.h.units) % len(units)])
        a.run(two.STEP)
    assert x.on == 3
    write, p.write = p.write, lambda b: None                # the key is down
    if seen:                                                # a contact of its own, for comparison
        x.ptt(1)
    a.run(2.5)
    assert seen or not x.on
    if seen:
        x.ptt(0)
        a.run(1)
    p.write = write                                         # released, without a new press
    a.run(.3)
    n = x.get("tx_calls")
    st = p.status()
    print(f"\n  press seen={seen}: role={now(x)[0]} armed={st['armed']}")
    p.ask(kiss.OP_GET_STATUS)
    R.m17_packet(p, b"the computer again")
    a.run(4)
    more = x.get("tx_calls") - n
    print(f"  the computer's next request: transmissions={more} refusal={p.status()['last_refusal_code']}")
    assert (now(x)[0], bool(st["armed"]), more) == ((0, False, 0) if seen else (1, True, 1))

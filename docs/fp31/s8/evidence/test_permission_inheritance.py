# SPDX-License-Identifier: MIT
"""S8 review evidence, SIMULATION: a second program whose first request number happens to follow the last one inherits the permission (FW-09's rest).

Not a design for an attack: the number is one byte and both programs count alike, so it is a coincidence with a known chance."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT / p) for p in ("tests/fp3", "hddata", "host/sdk/python", "sdr", "research/m17link-hd-voice-data")]
import conftest  # noqa: E402, F401
from m17link import kiss  # noqa: E402
from test_two_radios import Port, m17_packet, pair  # noqa: E402, F401


@pytest.mark.parametrize("attached", [False, True])
@pytest.mark.parametrize("gone", [.5, 2, 6, 11, 20])
@pytest.mark.parametrize("step", [1, 2, 8, 9, 100])
def test_what_a_new_program_inherits(pair, step, gone, attached):
    a, x, y = pair()
    p = Port(a, x)
    if attached:
        from test_role_radio import attach
        assert attach(p, 1)[0] == "ok"
    p.arm()
    p.status()
    last = p.seq
    a.run(gone)
    p.write(kiss.Control(kiss.OP_GET_STATUS, last + step & 0xFF).frame())      # the first word of another program
    a.run(.1)
    m17_packet(p)
    a.run(4)
    print(f"\n  attached={attached} step=+{step} after {gone} s: transmissions={x.get('tx_calls')}")
    if step in (9, 100) or gone > 12 and step > 1:
        assert x.get("tx_calls") == 0


def test_attach_drops_a_permission_given_before_it_also_with_gateway_chosen_by_hand(pair):
    """Missing in the product's suites (mutation S8-M2 survived there). In Automatic the change of role drops it as well; with the role chosen
    by hand nothing changes, and only the line in attach() does."""
    from test_role_radio import BY_HAND, attach
    a, x, y = pair()
    p = Port(a, x)
    x.key(0)
    assert x.policy(BY_HAND)
    a.run(.1)
    p.ask(kiss.OP_GET_INFO, bytes([kiss.ROLE_GATEWAY]))
    p.arm()
    assert p.status()["armed"]
    assert attach(p, 1)[0] == "ok"
    assert not p.status()["armed"]

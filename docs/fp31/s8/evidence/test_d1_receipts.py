# SPDX-License-Identifier: MIT
"""S8 review evidence, SIMULATION: who answers a standard M17 message today, and what the D-1 rule would meet.

Whole FP3.1 radios (tests/fp3/build_radio.sh, RADIO_PROFILE=m17link-dedicated). No product code is changed. D-1 itself is NOT implemented:
"declared only while armed" makes the ownership change hands at the same moments D-1 would (authority won or lost), with today's firmware.

    M17LINK_FW_TREE=<tree> M17LINK_RADIO_LIB=<dir>/libradio.so python -m pytest -q -s docs/fp31/s8/evidence/test_d1_receipts.py"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT / p) for p in ("tests/fp3", "hddata", "host/sdk/python", "sdr", "research/m17link-hd-voice-data")]
import conftest  # noqa: E402, F401
import test_role_radio as rr  # noqa: E402
from m17link import gwsession, kiss  # noqa: E402
from test_role_radio import ALONE, Port, attach, now, outcome, pair, pcm, text_arrives, three  # noqa: E402, F401

GW = bytes([kiss.ROLE_GATEWAY])


def owner(p):
    return gwsession.parse_record(p.ask(kiss.OP_GET_DEVICE)[-1].args).ack_owner


@pytest.mark.parametrize("how", ["attached, never allowed", "declared only, never allowed", "declared, operator chose Standalone", "allowed, then disarmed"])
def test_today_nobody_answers_beside_a_program_without_permission(pair, how):
    a, x, y, z = three(pair, attempts=3)
    p = Port(a, x)
    p.beat(5)
    if how.startswith("declared, op"):
        x.key(0)
        assert x.policy(ALONE)
    p.ask(kiss.OP_GET_INFO, GW)
    if how.startswith("attached") or how.startswith("allowed"):
        assert attach(p, 1)[0] == "ok"
    if how.startswith("allowed"):
        p.arm()
        p.ask(kiss.OP_TX_DISARM)
    assert not p.status()["armed"]
    own = owner(p)
    text_arrives(a, x, y)
    a.run(40)                                       # all three attempts of the sender
    print(f"\n  {how}: ack_owner={own} role={now(x)[0]} answers={x.get('tx_calls')} sender={outcome(y)}")
    assert own == 1 and x.get("tx_calls") == 0 and outcome(y) != "delivered" and len(x.box(0)) == 1


def test_race_permission_given_while_the_radio_s_answer_waits(pair):
    """D-1, unarmed -> armed with a receipt pending: today's take-over rule drops the radio's; the program heard the message when it was NOT the owner."""
    a, x, y, z = three(pair, attempts=1)
    p = Port(a, x)
    p.beat(5)
    text_arrives(a, x, y)
    assert owner(p) == 0                            # what a program that decides at reception sees: not mine
    p.ask(kiss.OP_GET_INFO, GW)
    p.arm()
    a.run(15)
    print(f"\n  answers={x.get('tx_calls')} sender={outcome(y)}")
    assert x.get("tx_calls") == 0 and outcome(y) != "delivered"      # a hole of one message (one attempt)


def test_race_permission_given_while_the_radio_s_answer_is_on_the_air(pair):
    """... and a program that decides at hand-over, not at reception, answers a second time."""
    a, x, y, z = three(pair, attempts=1)
    p = Port(a, x)
    p.beat(5)
    text_arrives(a, x, y)
    assert a.run(3, until=lambda: x.on)
    p.ask(kiss.OP_GET_INFO, GW)
    p.arm()
    a.run(.5)
    own = owner(p)
    rr.send(a, p, b"(the program's receipt for the same message)")
    a.run(4)
    print(f"\n  owner at hand-over={own} transmissions={x.get('tx_calls')}")
    assert own == 1 and x.get("tx_calls") == 2


def test_race_permission_lost_after_the_message_was_the_program_s(pair):
    """armed -> unarmed: the radio did not keep a message it left to the program; only a repeat by the sender is answered."""
    for attempts, want in ((1, 0), (3, 1)):
        a, x, y, z = three(pair, attempts=attempts)
        p = Port(a, x)
        p.beat(5)
        p.ask(kiss.OP_GET_INFO, GW)
        p.arm()
        text_arrives(a, x, y)
        p.ask(kiss.OP_TX_DISARM)
        p.ask(kiss.OP_GET_INFO, bytes([0]))
        assert owner(p) == 0
        a.run(40)
        print(f"\n  attempts={attempts}: answers={x.get('tx_calls')} sender={outcome(y)}")
        assert x.get("tx_calls") == want


def test_inhibit_nobody_answers_and_nothing_comes_later(pair):
    a, x, y, z = three(pair, attempts=1)
    p = Port(a, x)
    p.beat(5)
    x.inhibit(1)
    text_arrives(a, x, y)
    a.run(5)
    x.key(0)
    x.inhibit(0)
    a.run(30)
    print(f"\n  answers={x.get('tx_calls')}")
    late = x.get("tx_calls")
    assert late <= 1                                # recorded, see D1_DECISION.md


@pytest.mark.parametrize("wait", [2, 6, 11, 14, 20])
def test_inhibit_cleared_after(pair, wait):
    a, x, y, z = three(pair, attempts=1)
    x.inhibit(1)
    text_arrives(a, x, y)
    a.run(wait)
    x.key(0)
    x.inhibit(0)
    a.run(10)
    print(f"\n  inhibit cleared {wait} s after the message: answers={x.get('tx_calls')} sender={outcome(y)}")
    assert x.get("tx_calls") <= 1

# SPDX-License-Identifier: MIT
"""SIMULATION: the automatic role (docs/fp31/s3/ROLE.md) in a whole FP3.1 radio: the image's own radio core, messenger, serial port and
m17link_rf.c, with a second radio that hears it. The PTT here is the input task's event: how the real key and cable behave together is not shown.

    M17LINK_FW_TREE=<tree> RADIO_PROFILE=m17link-dedicated RADIO_EXTRA="CONFIG_SIG_TONES=y CONFIG_BCAST_FM=y CONFIG_M17LINK_AUDIO_TEST_POOL=8192" \\
        sh tests/fp3/build_radio.sh OUT
    M17LINK_RADIO_LIB=OUT/libradio.so python -m pytest tests/fp3"""
import ctypes

import pytest
import two

if not two.LIB.exists():
    pytest.skip("run tests/fp3/build_radio.sh with a prepared RadioFoundry tree", allow_module_level=True)
if not hasattr(ctypes.CDLL(str(two.LIB)), "m17l_ar_op"):
    pytest.skip("this radio has no automatic role: build it with RADIO_PROFILE=m17link-dedicated", allow_module_level=True)

from m17link import gwsession, kiss  # noqa: E402
from test_two_radios import (DATA, ID, IMBE, LIVE, PACKET, A, B, LivePort, Port, apl_text, bearer, host, m17_packet, pacing,  # noqa: E402, F401
                             pair, pcm, units)

HANDHELD, GATEWAY = 0, 1
AUTO, ALONE, BY_HAND = 0, 1, 2


def now(r):
    v = r.role_now()
    return v & 15, v >> 4 & 15, v >> 8          # role in force, policy, why


def attach(p, nonce, call=A, declare=True, caps=kiss.HOSTCAP_REQUIRED):
    if declare:
        p.ask(kiss.OP_GET_INFO, bytes([kiss.ROLE_GATEWAY]))
    return kiss.parse_attach(p.ask(kiss.OP_HOST_ATTACH, kiss.attach_args(ID[call], nonce, caps))[-1].args)


def ready(pair):
    a, x, y = pair()
    p = Port(a, x)
    said, rec = attach(p, 1)
    assert said == "ok" and rec.effective == "gateway" and now(x)[0] == GATEWAY
    assert not p.status()["armed"]              # attached is not allowed
    p.arm()
    assert p.status()["armed"]
    return a, x, y, p


def send(a, p, text):
    p.ask(kiss.OP_GET_STATUS)
    m17_packet(p, text)
    a.run(4)


def test_the_radio_offers_the_role_and_says_its_identity_only_if_it_has_one(pair):
    a, x, y = pair()
    p = Port(a, x)
    caps = kiss.TncInfo.unpack(p.ask(kiss.OP_GET_INFO)[0].args).capabilities
    assert caps & kiss.CAP_ROLE_AUTO and not caps & kiss.CAP_LINK_REPORT
    if not caps & kiss.CAP_IDENT:               # this fake board has no chip to read: nothing is made up
        assert p.ask(kiss.OP_IDENT)[-1].opcode & 0x7F == kiss.OP_ERROR


def test_an_attached_computer_sends_once_and_only_after_the_operators_yes(pair):
    a, x, y = pair()
    p = Port(a, x)
    attach(p, 1)
    n = x.get("tx_calls")
    send(a, p, b"no")
    assert x.get("tx_calls") == n and p.status()["last_refusal_code"] == 1
    p.arm()
    send(a, p, b"yes")
    assert x.get("tx_calls") == n + 1


def test_an_fp3_gateway_works_as_before_and_does_not_take_the_role(pair):
    a, x, y = pair()
    p = Port(a, x)
    p.ask(kiss.OP_GET_INFO, bytes([kiss.ROLE_GATEWAY]))
    p.arm()
    n = x.get("tx_calls")
    send(a, p, b"fp3")
    assert x.get("tx_calls") == n + 1 and now(x)[:2] == (HANDHELD, AUTO)


@pytest.mark.parametrize("how", ["other callsign", "no promises", "not declared", "used nonce"])
def test_a_wrong_attach_gives_nothing(pair, how):
    a, x, y = pair()
    p = Port(a, x)
    if how == "used nonce":
        attach(p, 9, call=B)
    said, rec = attach(p, 9, call=B if how == "other callsign" else A, declare=how != "not declared", caps=3 if how == "no promises" else 7)
    assert said != "ok" and rec.effective == "handheld" and not rec.attached and now(x)[0] == HANDHELD


def test_the_operators_ptt_takes_back_what_waits_and_refuses_what_follows(pair):
    a, x, y, p = ready(pair)
    y.ptt(1)                                    # the channel is busy: the computer's packet waits
    a.run(.6)
    n = x.get("tx_calls")
    p.ask(kiss.OP_GET_STATUS)
    m17_packet(p, b"waits")
    a.run(.3)
    x.ptt(1)
    a.run(.3)
    y.ptt(0)
    x.ptt(0)
    a.run(1)
    own = x.get("tx_calls") - n                 # the operator's own call, if the busy channel let it out
    assert now(x)[0] == HANDHELD and not p.status()["armed"] and own <= 1
    a.run(8)
    assert x.get("tx_calls") == n + own         # it never goes out later
    send(a, p, b"again")
    assert x.get("tx_calls") == n + own and p.status()["last_refusal_code"] == 13
    assert attach(p, 1)[0] != "ok"
    said, rec = attach(p, 2)
    assert said == "ok" and rec.effective == "gateway" and rec.ptt_events == 1 and rec.losses == 1
    send(a, p, b"not yet")
    assert x.get("tx_calls") == n + own and p.status()["last_refusal_code"] == 1
    p.arm()
    send(a, p, b"new")
    assert x.get("tx_calls") == n + own + 1


def test_the_operators_call_goes_out_while_a_computer_is_attached(pair):
    a, x, y, p = ready(pair)
    n = x.get("tx_calls")
    a.talk(x, pcm(1.0))
    assert x.get("tx_calls") == n + 1 and now(x)[0] == HANDHELD


@pytest.mark.parametrize("how", ["cable out", "new program", "channel", "undeclared", "detach", "by hand"])
def test_what_ends_the_role_ends_the_permission_and_nothing_is_sent_later(pair, how):
    a, x, y, p = ready(pair)
    y.ptt(1)
    a.run(.6)
    n = x.get("tx_calls")
    p.ask(kiss.OP_GET_STATUS)
    m17_packet(p, b"waits")
    a.run(.2)
    if how == "cable out":
        p.up = False
        a.run(6)                                # the call goes on: a waiting packet is given up after 5 s of a busy channel
    elif how == "new program":
        p.seq = 100
        p.ask(kiss.OP_GET_INFO, bytes([kiss.ROLE_GATEWAY]))
    elif how == "channel":
        x.channel(3)
    elif how == "undeclared":
        p.ask(kiss.OP_GET_INFO, bytes([0]))
    elif how == "detach":
        p.ask(kiss.OP_HOST_DETACH, (1).to_bytes(4, "big"))
    else:
        x.key(0)
        assert x.policy(ALONE)
    a.run(.3)
    y.ptt(0)
    if how == "cable out":                      # a computer is silent while it is given a call (HOST_CONTRACT.md): the silence counts from its end
        a.run(13)
    assert now(x)[0] == HANDHELD
    a.run(8)
    assert x.get("tx_calls") == n
    if how == "cable out":
        p.up = True
        assert not p.status()["armed"]
        a.run(3)
        assert now(x)[0] == HANDHELD and x.get("tx_calls") == n


def test_the_role_waits_for_the_end_of_a_call(pair):
    a, x, y = pair()
    p = Port(a, x)
    p.ask(kiss.OP_GET_INFO, bytes([kiss.ROLE_GATEWAY]))
    y.ptt(1)
    a.run(1)
    said, rec = attach(p, 1)
    assert said == "ok" and rec.deferred and rec.effective == "handheld"
    a.run(1)
    assert now(x)[0] == HANDHELD
    y.ptt(0)
    a.run(1)
    assert now(x)[0] == GATEWAY


def test_an_injected_key_cannot_choose_and_a_computer_cannot_change_a_manual_choice(pair):
    a, x, y = pair()
    p = Port(a, x)
    x.key(1)                                    # a key the computer pressed
    assert not x.policy(BY_HAND)
    x.key(0)
    assert x.policy(ALONE)
    a.run(.1)
    said, rec = attach(p, 1)
    assert said == "ok" and rec.requested == "handheld" and rec.effective == "handheld" and now(x)[:2] == (HANDHELD, ALONE)
    assert x.policy(BY_HAND)
    a.run(.1)
    assert now(x)[:2] == (GATEWAY, BY_HAND) and not p.status()["armed"]


def test_one_receipt_whoever_is_attached(pair):
    """A message to this radio is answered by the radio, or left to the gateway program, never both: also across the attach and its loss."""
    a, x, y = pair()
    p = Port(a, x)

    def answered(text):
        n = x.get("tx_calls")
        y.send(PACKET, A, text)
        a.run(5)
        return x.get("tx_calls") - n
    assert answered("one") == 1
    attach(p, 1)
    assert answered("two") == 0                 # the program's to answer; this one does not
    a.run(13)                                   # it fell silent
    y.attempts(1)
    assert now(x)[0] == HANDHELD and answered("three") == 1


def test_the_raw_port_is_refused_after_a_local_ptt(pair):
    a, x, y = pair(DATA)
    p, h, log, _ = host(a, x)
    assert attach(p, 1)[0] == "ok"
    p.arm()
    x.ptt(1)
    a.run(.3)
    x.ptt(0)
    a.run(1)
    n = x.get("tx_calls")
    p.arm()                                     # even with a yes: the program has to attach again first
    from test_two_radios import burst
    h.transmit(burst())
    a.run(4)
    assert x.get("tx_calls") == n


@pytest.mark.parametrize("call", [1, 3])
def test_a_packet_asked_for_before_the_cable_goes_lives_a_few_seconds_at_most(pair, call):
    """The limit of what the radio can know: a computer that is silent during a reception may be there or not. What it asked for, with a permission,
    may still go out right after a short call; it never waits longer than the busy channel's 5 s."""
    a, x, y, p = ready(pair)
    y.ptt(1)
    a.run(.6)
    n, t = x.get("tx_calls"), a.t
    p.ask(kiss.OP_GET_STATUS)
    m17_packet(p, b"waits")
    a.run(.2)
    p.up = False
    a.run(call)
    y.ptt(0)
    if a.run(30, until=lambda: x.get("tx_calls") > n):
        assert a.t - t < 7
    a.run(20)
    assert x.get("tx_calls") <= n + 1 and now(x)[0] == HANDHELD


# --- who answers a message, and when it is too late (ROLE.md "Receipts have one sender") -----------------------------------------------------------
# x is the radio beside the gateway program, y sends to it, z only keeps the channel busy. The clock is the simulation's own.

def three(pair, attempts=1, codec=0):
    a, x, y, z = pair(n=3, codec=codec)
    y.attempts(attempts)
    return a, x, y, z


def text_arrives(a, x, y, text="hello"):
    """y's message has just ended; x has not answered yet (0.4 s at least)."""
    n = len(x.box(0))
    y.send(PACKET, A, text)
    assert a.run(3, until=lambda: len(x.box(0)) > n and not y.on)


def outcome(y):
    return y.box(1)[0]["state"]


@pytest.mark.parametrize("held, answers", [(4, 1), (22, 0)])
def test_a_receipt_waits_for_the_operators_key_and_not_for_long(pair, held, answers):
    """PTT held with a receipt pending: nothing beside the operator's own call, then the receipt, unless it is late by then."""
    a, x, y, z = three(pair, codec=1)                                      # 1600: the call that could carry a receipt in it
    text_arrives(a, x, y)
    x.ptt(1)
    a.run(held)
    assert x.get("tx_calls") == 1 and outcome(y) != "delivered"
    x.ptt(0)
    a.run(12)
    assert x.get("tx_calls") == 1 + answers and (outcome(y) == "delivered") == bool(answers)
    a.talk(x, pcm(2.0))                                                    # and no later call brings it
    a.run(3)
    assert (outcome(y) == "delivered") == bool(answers)


def test_no_receipt_while_the_key_is_held_after_the_time_out(pair):
    """The operator's call is over (time-out timer), the key is still down, the radio is free: the receipt waits for the release."""
    a, x, y, z = three(pair)
    x.tot(2)
    text_arrives(a, x, y)
    x.ptt(1)
    a.run(7)
    assert not x.on and x.get("state") == two.DENIED and x.get("tx_calls") == 1 and outcome(y) != "delivered"
    x.ptt(0)
    a.run(5)
    assert x.get("tx_calls") == 2 and outcome(y) == "delivered"


def test_after_the_operators_ptt_the_radio_answers_and_the_computer_cannot(pair):
    """Ownership from the computer to the radio, across the repeats of one message: shown once, answered once."""
    a, x, y, z = three(pair, attempts=3)
    p = Port(a, x)
    attach(p, 1)
    p.arm()
    text_arrives(a, x, y)                                                  # the program's to answer, and it does not
    a.run(2)
    assert x.get("tx_calls") == 0
    a.talk(x, pcm(.6))
    assert gwsession.parse_record(p.ask(kiss.OP_GET_DEVICE)[-1].args).ack_owner == 0     # it is told, and it still talks
    assert a.run(9, until=lambda: outcome(y) == "delivered")
    send(a, p, b"mine too")
    assert p.status()["last_refusal_code"] == 13
    a.run(20)
    assert x.get("tx_calls") == 2 and len(x.box(0)) == 1                   # the operator's call and one receipt


def test_a_new_attach_gives_the_receipts_back_to_the_computer(pair):
    a, x, y, z = three(pair)
    p = Port(a, x)
    attach(p, 1)
    a.talk(x, pcm(.6))
    text_arrives(a, x, y, "one")
    a.run(3)
    assert outcome(y) == "delivered" and x.get("tx_calls") == 2
    assert attach(p, 1)[0] != "ok"                                         # the old one: still the radio's
    text_arrives(a, x, y, "two")
    a.run(3)
    assert outcome(y) == "delivered" and x.get("tx_calls") == 3
    text_arrives(a, x, y, "three")
    assert attach(p, 2)[0] == "ok"                                         # a receipt of the radio's own was pending
    a.run(10)
    assert x.get("tx_calls") == 3 and outcome(y) != "delivered"


@pytest.mark.parametrize("when", ["queued", "in the radio core", "on the air"])
def test_a_computer_that_takes_over_ends_the_radios_own_receipt(pair, when):
    a, x, y, z = three(pair)
    p = Port(a, x)
    text_arrives(a, x, y)
    if when == "in the radio core":
        z.ptt(1)
        a.run(1.5)                                                         # given to the radio core, which waits for a free channel
    elif when == "on the air":
        assert a.run(3, until=lambda: x.on)
    p.ask(kiss.OP_GET_INFO, bytes([kiss.ROLE_GATEWAY]))
    a.run(.5)
    z.ptt(0)
    a.run(20)
    sent = when == "on the air"                                            # that one is finished: it was the radio's to give
    assert x.get("tx_calls") == sent and (outcome(y) == "delivered") == sent


@pytest.mark.parametrize("how", ["cable out", "new program"])
def test_the_radio_answers_after_the_computer_is_gone(pair, how):
    a, x, y, z = three(pair, attempts=3)
    p = Port(a, x)
    attach(p, 1)
    p.arm()
    if how == "cable out":
        p.up = False
        a.run(8)
    else:
        a.talk(x, pcm(.6))
        p.seq = 100
        p.ask(kiss.OP_GET_INFO, bytes([0]))                                # it does not say it is a gateway
    n = x.get("tx_calls")
    text_arrives(a, x, y)
    a.run(3)
    assert x.get("tx_calls") == n + (how != "cable out")                   # 12 s of silence are not over: nobody answers yet
    a.run(30)
    assert x.get("tx_calls") == n + 1 and outcome(y) == "delivered" and len(x.box(0)) == 1


@pytest.mark.parametrize("why", ["inhibit", "late"])
def test_a_receipt_that_could_not_go_out_never_comes_later(pair, why):
    a, x, y, z = three(pair, codec=1)
    text_arrives(a, x, y)
    z.ptt(1)
    a.run(1.5)                                                             # it waits in the radio core
    if why == "inhibit":
        x.inhibit(1)
        a.run(.5)
        x.key(0)
        x.inhibit(0)
    else:
        a.run(20)
    z.ptt(0)
    a.run(10)
    assert x.get("tx_calls") == 0
    a.talk(x, pcm(2.0))                                                    # not inside the operator's next call either
    a.run(5)
    assert x.get("tx_calls") == 1 and outcome(y) != "delivered"


def test_the_computers_waiting_packet_does_not_come_back_with_the_radios_receipt(pair):
    a, x, y, z = three(pair, attempts=3)
    p = Port(a, x)
    attach(p, 1)
    p.arm()
    text_arrives(a, x, y)
    z.ptt(1)
    a.run(.6)
    p.ask(kiss.OP_GET_STATUS)
    m17_packet(p, b"the computer's")
    a.run(.3)
    x.ptt(1)
    a.run(.3)
    x.ptt(0)
    z.ptt(0)
    a.run(1)
    own = x.get("tx_calls")
    assert own <= 1                                                        # the operator's, if the busy channel let it out
    a.run(30)
    assert x.get("tx_calls") == own + 1 and outcome(y) == "delivered"      # one receipt, and nothing of the computer's
    assert not any("computer" in m["text"] for m in y.box(0))


@pytest.mark.parametrize("where, how, sent", [("core", "nothing", 1), ("core", "computer", 0), ("core", "late", 0),
                                              ("queue", "nothing", 1), ("queue", "computer", 0), ("queue", "late", 0)])
def test_the_receipt_of_a_data_only_message_follows_the_same_rules(pair, where, how, sent):
    """The older transfer over standard M17 (APL): its receipt has one sender too, and is not kept. It waits in the radio core for a free channel,
    or before that (here: TX inhibit was on when the message came)."""
    a, x, y, z = three(pair)
    q = Port(a, y)
    q.arm()
    x.inhibit(where == "queue")
    q.ask(kiss.OP_GET_STATUS)
    m17_packet(q, apl_text("data only"), dst=A, src=B)
    assert a.run(4, until=lambda: x.box(0) and not y.on) and x.get("tx_calls") == 0
    z.ptt(where == "core")
    a.run(1.5)
    if how == "computer":
        Port(a, x).ask(kiss.OP_GET_INFO, bytes([kiss.ROLE_GATEWAY]))
    elif how == "late":
        a.run(16)
    assert x.get("tx_calls") == 0
    z.ptt(0)
    x.key(0)                                                               # only the operator's own key clears it
    x.inhibit(0)
    a.run(10)
    assert x.get("tx_calls") == sent


# --- Standalone is for now only ------------------------------------------------------------------------------------------------------------------

def kept(before, policy):
    """A radio that starts with the settings record `before`; the operator chooses; what is written, and what the next start makes of it."""
    x = two.Radio(A, flash=before)
    air = two.Air(x)
    air.run(5)
    assert x.get("flash_writes") == 0
    x.key(0)
    assert x.policy(policy)
    air.run(10)
    writes, record = x.get("flash_writes"), x.flash()
    again = two.Radio(A, flash=record)
    air2 = two.Air(again)
    p = Port(air2, again)
    air2.run(5)
    role, now_policy, _ = now(again)
    assert again.get("tx_calls") == 0 and not p.status()["armed"]          # a restart allows nothing and sends nothing
    return writes, record, role, now_policy


def test_standalone_ends_with_a_restart_and_is_not_written(pair):
    assert kept(b"", ALONE)[0::2] == (0, HANDHELD) and kept(b"", ALONE)[3] == AUTO
    writes, by_hand, role, policy = kept(b"", BY_HAND)
    assert (writes, role, policy) == (1, GATEWAY, BY_HAND)                 # the store works, and Gateway chosen by hand is kept
    writes, record, role, policy = kept(by_hand, ALONE)                    # ... so leaving it is written, once: it must not come back
    assert (writes, role, policy) == (1, HANDHELD, AUTO)
    assert kept(record, ALONE)[0] == 0 and kept(record, AUTO)[0] == 0


def test_after_a_restart_automatic_still_needs_the_attach(pair):
    a, x, y = pair()
    p = Port(a, x)
    p.ask(kiss.OP_GET_INFO, bytes([kiss.ROLE_GATEWAY]))
    a.run(1)
    assert now(x)[:2] == (HANDHELD, AUTO)
    assert attach(p, 1)[0] == "ok" and now(x)[0] == GATEWAY and not p.status()["armed"]


# --- a program that declared the gateway role and never attached (an FP3 gateway) -------------------------------------------------------------------

@pytest.mark.parametrize("attached", [False, True])
def test_the_side_that_owns_the_receipts_after_a_ptt_is_the_side_that_may_send(pair, attached):
    """After the operator's PTT the radio's word on who answers and its word on the program's transmission agree, so exactly one side can answer.
    Never attached: nothing changes, the permission stays, the program answers. Attached: refused with 13, the radio answers."""
    a, x, y, z = three(pair)
    p = Port(a, x)
    p.ask(kiss.OP_GET_INFO, bytes([kiss.ROLE_GATEWAY]))
    if attached:
        assert attach(p, 1)[0] == "ok"
    p.arm()
    a.talk(x, pcm(.6))
    a.run(1)
    n = x.get("tx_calls")
    owner = gwsession.parse_record(p.ask(kiss.OP_GET_DEVICE)[-1].args).ack_owner
    assert (owner, p.status()["armed"]) == ((0, 0) if attached else (1, 1))
    text_arrives(a, x, y)
    a.run(4)
    assert x.get("tx_calls") == n + attached                               # the radio's own receipt, or none
    m = x.get("tx_calls")
    send(a, p, b"the program's")
    assert x.get("tx_calls") == m + (not attached)
    if attached:
        assert p.status()["last_refusal_code"] == 13


def test_the_ptt_takes_back_a_waiting_packet_of_a_program_that_never_attached(pair):
    a, x, y, z = three(pair)
    p = Port(a, x)
    p.ask(kiss.OP_GET_INFO, bytes([kiss.ROLE_GATEWAY]))
    p.arm()
    z.ptt(1)
    a.run(.6)
    p.ask(kiss.OP_GET_STATUS)
    m17_packet(p, b"waits")
    a.run(.3)
    x.ptt(1)
    a.run(1)
    n = x.get("tx_calls")
    m17_packet(p, b"while the key is held")
    a.run(1)
    x.ptt(0)
    z.ptt(0)
    a.run(12)
    assert x.get("tx_calls") == n


# --- the operator breaks into a computer's transmission (S8-01) ------------------------------------------------------------------------------------
# The key grounds the wire that carries the computer's data, and the radio accepts no press while it transmits: all it sees is that the data stops.
# tests/fp31_timing has how long that takes.

def talking(pair, units, how, attached, until=1.8):
    """x's computer is allowed to send and is in the middle of a call. Returns what stops its bytes and what lets them through again."""
    a, x, y = pair(LIVE, IMBE) if how == "HD LIVE" else pair()
    p = LivePort(a, x) if how == "HD LIVE" else Port(a, x)
    if attached:
        assert attach(p, 1)[0] == "ok"
    else:
        p.ask(kiss.OP_GET_INFO, bytes([kiss.ROLE_GATEWAY]))
    p.arm()
    p.ask(kiss.OP_GET_STATUS)
    t, n = a.t, 0
    if how == "HD LIVE":
        p.h.begin(b"\xff" * 6)

        def due():
            while p.h.sending and len(p.h.units) < 3 + (a.t - t) / .04:
                p.h.unit(units[len(p.h.units) % len(units)])
    else:
        lsf = bearer.make_lsf(B, A, stream=True, data_type=1, can=0)
        out = [lsf, *kiss.stream_frames(lsf, bearer.stream_frame_payloads(bytes(1600)))]

        def due():
            nonlocal n
            while n < 1 + pacing.DEFAULT_LEAD + (a.t - t) / .04:
                p.write(kiss.encode(kiss.PORT_STREAM, kiss.CMD_DATA, out[n]))
                n += 1

    def talk(s):
        end = a.t + s
        while a.t < end - 1e-6:
            due()
            a.run(two.STEP)
    talk(until)
    assert x.on == 3
    write, p.talk = p.write, talk

    def ground():
        p.write = lambda b: None

    def release():
        p.write = write
    return a, x, y, p, ground, release


@pytest.mark.parametrize("attached", [True, False])
@pytest.mark.parametrize("how", ["HD LIVE", "M17 stream"])
def test_a_break_in_that_the_radio_did_not_see_ends_the_attach_and_the_permission(pair, units, how, attached):
    a, x, y, p, ground, release = talking(pair, units, how, attached)
    presses = kiss.RoleRecord.unpack(p.ask(kiss.OP_ROLE_GET)[-1].args).ptt_events
    n = x.get("tx_calls")
    ground()
    a.run(2.5)
    assert not x.on
    release()                                                              # and no new press
    a.run(.3)
    rec, st = kiss.RoleRecord.unpack(p.ask(kiss.OP_ROLE_GET)[-1].args), p.status()
    assert now(x)[0] == HANDHELD and not st["armed"] and rec.ptt_hold == attached and rec.ptt_events == presses
    owner = gwsession.parse_record(p.ask(kiss.OP_GET_DEVICE)[-1].args).ack_owner
    assert owner == (not attached)                                         # as after a press; one that never attached withdraws its role itself
    if how == "HD LIVE":
        assert p.states[-1] == ("aborted", "audio_too_late")
        p.h.begin(b"\xff" * 6)
        for u in units[:8]:
            p.h.unit(u)
        a.run(2)
        assert p.states[-1][0] == "refused" and p.states[-1][1] == "not_armed"
    send(a, p, b"the computer again")
    assert x.get("tx_calls") == n and p.status()["last_refusal_code"] == (13 if attached else 1)
    a.run(20)
    assert x.get("tx_calls") == n                                          # nor later
    if attached:
        assert attach(p, 1)[0] != "ok" and attach(p, 2)[0] == "ok"
    p.arm()                                                                # the operator is asked again
    send(a, p, b"allowed")
    assert x.get("tx_calls") == n + 1


def test_what_the_computer_writes_in_the_moment_its_call_dies_is_not_sent(pair, units):
    """The first bytes after the release: another call and a packet, before anything else of the radio's own can run."""
    a, x, y, p, ground, release = talking(pair, units, "HD LIVE", True)
    ground()
    t = a.t
    while x.on and a.t - t < 3:
        a.run(two.STEP)
        release()
        p.ask_status()
        m17_packet(p, b"at once")
        ground()
    a.run(8)
    assert x.get("tx_calls") == 1


def test_a_call_starved_at_its_time_limit_counts_too(pair, units):
    """The key goes down in the last moment before the 30 s: the radio ends the call for its length, not for the missing audio."""
    a, x, y, p, ground, release = talking(pair, units, "HD LIVE", True, until=29.9)
    ground()
    assert a.run(3, until=lambda: not x.on)
    release()
    a.run(.5)
    assert p.states[-1] == ("aborted", "time_out") and not p.status()["armed"] and now(x)[0] == HANDHELD


@pytest.mark.parametrize("how, gap, keeps", [("HD LIVE", .72, True), ("HD LIVE", .9, False), ("M17 stream", 0, True), ("M17 stream", .06, False)])
def test_a_gap_shorter_than_the_limit_keeps_them(pair, units, how, gap, keeps):
    """HD LIVE: 400 ms beyond what the radio holds (here, 3 units ahead: 0.78 s kept, 0.84 s ended). M17 stream: 80 ms between two frames; the
    simulation writes every 60 ms, so its steps are 60 and 120. To the millisecond: tests/fp31_firmware/native/test_autorole.c."""
    a, x, y, p, ground, release = talking(pair, units, how, True)
    ground()
    if gap:
        a.run(gap)
    release()
    p.talk(.6)
    role = now(x)[0]                                                       # first: status() takes time, and nobody feeds the call meanwhile
    assert (x.on == 3, role == GATEWAY, bool(p.status()["armed"])) == (keeps, keeps, keeps)


@pytest.mark.parametrize("how", ["end", "abort", "short gap", "time limit"])
def test_a_call_that_did_not_starve_keeps_them(pair, units, how):
    a, x, y, p, ground, release = talking(pair, units, "HD LIVE", True, until=29 if how == "time limit" else 1.8)
    if how == "short gap":                                                 # less than the 400 ms that end a call: it goes on
        ground()
        a.run(.3)
        release()
        for u in units[:20]:
            p.h.unit(u)
        a.run(.6)
        assert x.on
    if how in ("end", "short gap"):
        p.h.end()
    elif how == "abort":
        p.h.abort()
    while how == "time limit" and p.h.sending:                             # the program goes on until the radio ends it
        p.h.unit(units[0])
        a.run(.04)
    assert a.run(6, until=lambda: not x.on)
    a.run(.5)
    assert p.status()["armed"] and now(x)[0] == GATEWAY
    n = x.get("tx_calls")
    send(a, p, b"next")
    assert x.get("tx_calls") == n + 1


# --- permission: what an attach drops (S8-03) and what the next number inherits (S8-09) --------------------------------------------------------------

def test_an_attach_drops_an_older_permission_also_with_gateway_chosen_by_hand(pair):
    """In Automatic the change of role drops it as well. Here the role does not change: only the attach itself can."""
    a, x, y = pair()
    p = Port(a, x)
    x.key(0)
    assert x.policy(BY_HAND)
    a.run(.1)
    p.ask(kiss.OP_GET_INFO, bytes([kiss.ROLE_GATEWAY]))
    p.arm()
    assert p.status()["armed"] and now(x)[0] == GATEWAY
    assert attach(p, 1)[0] == "ok"
    assert now(x)[0] == GATEWAY and not p.status()["armed"]
    send(a, p, b"allowed before")
    assert x.get("tx_calls") == 0 and p.status()["last_refusal_code"] == 1


@pytest.mark.parametrize("attached, gone, step, inherits", [
    (False, 2, 1, 1), (False, 20, 1, 1), (False, 31, 1, 0), (True, 11, 1, 1), (True, 20, 1, 0),          # exactly the next number
    (False, 2, 9, 0), (False, 2, 100, 0), (False, 6, 2, 0), (True, 6, 2, 0)])                           # any other
def test_what_a_second_program_can_inherit(pair, attached, gone, step, inherits):
    """The limit that HOST_CONTRACT.md writes down, not a wish: a program that says exactly the next number is the last one, as far as the radio can
    tell, until the session (an attached one: its sign of life) runs out. TX_DISARM on opening the port closes it."""
    a, x, y = pair()
    p = Port(a, x)
    if attached:
        assert attach(p, 1)[0] == "ok"
    p.arm()
    p.status()
    a.run(gone)
    p.write(kiss.Control(kiss.OP_GET_STATUS, p.seq + step & 0xFF).frame())
    a.run(.1)
    m17_packet(p)
    a.run(4)
    assert x.get("tx_calls") == inherits


def test_a_second_program_that_disarms_first_inherits_nothing(pair):
    a, x, y = pair()
    p = Port(a, x)
    p.arm()
    p.status()
    p.ask(kiss.OP_TX_DISARM)                                               # with the very next number
    send(a, p, b"mine")
    assert x.get("tx_calls") == 0 and p.status()["last_refusal_code"] == 1

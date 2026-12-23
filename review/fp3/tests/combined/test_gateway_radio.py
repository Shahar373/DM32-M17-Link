# SPDX-License-Identifier: MIT
"""SIMULATION. The Gateway branch and the firmware branch together (worktree cand, see setup.sh): the production Gateway on the serial line of the production
radio code. A finding here is about the pair, also where each half passes its own tests."""
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

HERE = Path(__file__).parent
ALL = ("negotiation", "texts", "late_packet", "busy_for_long", "gateway_repeats", "radio_inhibit", "hd_to_the_gateway", "hd_cable_cut", "hd_live", "second_program",
       "hd_both_ways", "hd_late_burst", "hd_restart", "live_both_ways", "live_stops",
       "stop_details", "stop_during_a_call", "crashed_gateway", "crashed_gateway_later", "crashed_and_restarted", "truth")


@pytest.fixture(scope="module")
def go(tree, tmp_path_factory):
    cand = tree("cand")
    if not (cand / "research/m17link-hd-voice-data/_work/native/libradio.so").exists():
        pytest.skip("run review/fp3/setup.sh --firmware")
    lib = next((cand / "build").rglob("libm17link.so"), None)
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", **({"M17LINK_LIB": str(lib)} if lib else {})}
    imbe = (cand / "tools/audio-lab/build/fp21/libfp21mbe.so").exists()

    folder = {n: tmp_path_factory.mktemp(n) for n in ALL}

    def one(name):
        r = subprocess.run([sys.executable, HERE / "gateway_radio.py", cand, folder[name], name], env=env, capture_output=True, text=True, timeout=300)
        line = next((x for x in r.stdout.splitlines() if x.startswith("RESULT ")), None)
        return json.loads(line[7:]) if line else RuntimeError((r.stdout + r.stderr)[-2500:])
    with ThreadPoolExecutor(3) as ex:                    # each is mostly waiting: the radios run in real time
        res = dict(zip(ALL, ex.map(lambda n: one(n) if imbe or not n.startswith("live_") else None, ALL), strict=True))

    def get(name):
        if res[name] is None:
            pytest.skip("no IMBE codec: run tools/audio-lab/fp21/build.sh in the worktree cand")
        if isinstance(res[name], Exception):
            raise res[name]                              # a broken scenario is an error, never an expected failure
        print(res[name])
        return res[name]
    return get


def test_they_agree_on_what_the_radio_can_do(go):
    r = go("negotiation")
    assert r["info"]["own_src"] == "4X1AAA" and not r["problem"] and r["armed"]
    assert r["hd"]["state"] == "listening" and r["hd_info"]["max_frames"] == 64 and r["hd_info"]["version"] == 1
    p = {x["id"]: (x["rx"]["state"], x["tx"]["state"]) for x in r["protocols"]}
    assert p["m17_packet"] == ("ready", "ready") and p["hd_data"] == ("ready", "off") and p["hd_live"] == ("off", "off")
    assert r["tx_armed"]["problem"] == "real_tx_off" and r["refused_writes"] == 0 and r["status"]["protocol_violations"] == 0


def test_texts_both_ways_once_in_every_mode_of_the_radio(go):
    r = go("texts")
    assert r["unarmed"] == ["QUEUED", 0]
    for m in ("standard", "hd_live", "hd_data"):
        assert r[m] == {"state": "ACKNOWLEDGED", "at_the_field": 1, "from_the_field": 1, "field_says": "delivered"}, m


@pytest.mark.parametrize("how", ["disarm", "stopped"])
def test_the_operator_s_stop_at_the_gateway_reaches_the_radio(go, how):
    """Disarm and inhibit (or the end of the Gateway) while the text waits in the radio for a clear channel."""
    r = go("late_packet")
    if (r["nothing"]["before"], r["nothing"]["sent"], r[how]["before"]) != (0, 1, 0):
        raise RuntimeError("the control failed")
    assert r[how]["sent"] == 0


def test_a_text_that_never_went_out_is_not_called_transmitted(go):
    r = go("busy_for_long")
    said, _ = r["12"]["while_busy"]                      # 12 s of busy channel: the radio gave up after 5
    assert said not in ("TRANSMITTED", "ACKNOWLEDGED") and (r["12"]["state"] in ("TRANSMITTED", "ACKNOWLEDGED")) == (r["12"]["sent"] == 1)


def test_no_text_goes_out_twice_after_a_busy_channel(go):
    r = go("busy_for_long")
    assert all(x["sent"] <= 1 and x["shown"] <= 1 for x in r.values()) and r["3"]["sent"] == 1


def test_the_gateway_repeats_nothing_through_a_handheld(go):
    """Reliable messaging allowed for a physical radio; the radio's role is HANDHELD: one transmission each, also across disarm and arm."""
    r = go("gateway_repeats")
    assert r["owner"] == "none" and all(r[x]["sent"] == 1 for x in ("nothing", "disarm", "cancel"))


def test_tx_inhibit_on_the_radio_holds_the_gateway(go):
    assert go("radio_inhibit") == {"sent": 0, "state": "QUEUED", "attempts": 0}


def test_an_hd_text_to_the_gateway_s_radio_is_answered(go):
    r = go("hd_to_the_gateway")["unarmed"]
    assert (r["field_says"], r["at_the_gateway"], r["answers"]) == ("delivered", 1, 1)


def test_also_while_the_gateway_may_transmit_m17(go):
    r = go("hd_to_the_gateway")["armed"]
    if r["at_the_gateway"] != 1:
        raise RuntimeError("it did not arrive")
    assert r["field_says"] == "delivered"


def test_the_cable_goes_during_an_hd_text(go):
    r = go("hd_cable_cut")
    assert r["thread"] and r["received"][-1] == "second" and r["sent_after"] <= 1


def test_an_hd_live_call_holds_the_gateway_s_text_and_is_no_m17_call(go):
    r = go("hd_live")
    assert r["during"] == 0 and r["busy"] and r["heard"] > 1000 and r["state"] == "ACKNOWLEDGED" and r["voices_after_hd"] == 0 and r["violations"] == 0


def test_one_m17_call_is_one_recording(go):
    """The radio repeats the LSF to the computer with every six frames; the Gateway takes each for a new call."""
    r = go("hd_live")
    if not r["voices_after_m17"]:
        raise RuntimeError("no call was recorded")
    assert r["voices_after_m17"] == 1


def test_the_next_program_asks_the_operator_again(go):
    assert go("second_program")["get_info"] == 0


def test_also_one_that_does_not_introduce_itself(go):
    """The Gateway ended in an orderly way and did not give the permission back."""
    assert go("second_program")["silent"] == 0


# ---- [hddata] real_transmit = true ----
def test_hd_data_both_ways_once_and_beside_m17(go):
    r = go("hd_both_ways")
    assert r["sent_unarmed"] == 0 and r["first"] == {"state": "DELIVERED", "sent": 1, "shown": 1}
    assert r["back"] == {"field_says": "delivered", "at_the_gateway": 1}                      # INT-01 does not hold with this option
    assert r["beside"]["hd"] == "DELIVERED" and r["beside"]["shown"] == ["hd one", "hd two", "m17 beside it"]
    assert r["nobody"]["state"] == "UNKNOWN" and r["nobody"]["sent"] <= 4 and r["thread"] and r["errors"] == 0 and r["violations"] == 0


def test_a_cancelled_hd_burst_is_taken_back_from_the_radio(go):
    r = go("hd_late_burst")["cancel"]
    assert (r["before"], r["shown"], r["state"]) == (0, 0, "CANCELLED")


@pytest.mark.parametrize("how", ["disarm", "stopped"])
def test_the_operator_s_stop_also_ends_an_hd_burst(go, how):
    r = go("hd_late_burst")
    if (r["nothing"]["before"], r["nothing"]["shown"], r[how]["before"]) != (0, 1, 0):
        raise RuntimeError("the control failed")
    assert r[how]["sent"] == 0


def test_a_restarted_gateway_resumes_only_when_told(go):
    r = go("hd_restart")
    assert r["after"] in ("UNKNOWN", "INTERRUPTED") and r["sent_by_itself"] == 0 and "DELIVERED" in (r["resumed"], r.get("again")) and r["shown"] == 1


# ---- HD LIVE as IMBE frames through the cable: [hdlive], real_transmit = true ----
def test_hd_live_through_the_cable_both_ways(go):
    r = go("live_both_ways")
    assert len(r["in"]) == 1 and r["in"][0][0] == "imbe_4400" and 2.8 < r["in"][0][1] < 3.3 and r["answers"] == 0
    assert (r["ptt"]["why"], r["ptt"]["seconds"], r["ptt"]["sent"]) == ("released", 3.0, 1) and r["ptt"]["heard"] > 1000
    assert r["message"] == {"state": "TRANSMITTED", "sent": 1} and r["violations"] == 0
    assert (r["text_meanwhile"]["seconds"], r["text_meanwhile"]["sent"], r["text_meanwhile"]["shown"]) == (2.0, 2, 1)


@pytest.mark.parametrize("case, why", [("unarmed", "not_armed"), ("other_mode", "radio_mode"), ("no_option", "live_voice_unavailable")])
def test_hd_live_is_refused_without(go, case, why):
    r = go("live_both_ways")[case]
    assert (r["type"], r["reason"], r["sent"]) == ("refused", why, 0)


@pytest.mark.parametrize("how", ["disarm", "inhibit", "radio_inhibit", "vanish", "stopped", "cable"])
def test_what_ends_an_hd_live_call(go, how):
    """Seconds of transmission after the stop; nothing of the call afterwards."""
    r = go("live_stops")
    if r["nothing"]["after_s"] < 3.5:
        raise RuntimeError("the control failed")
    assert r[how]["after_s"] <= 1.5 and r[how]["calls"] == 1 and r[how]["later"] == 0


# ---- acceptance of GW-13, FW-09 and INT-03: harder than the tests that found them ----
@pytest.mark.parametrize("how", ["disarm", "inhibit"])
def test_each_stop_alone_takes_the_text_back_and_it_does_not_come_later(go, how):
    r = go("stop_details")[how]
    if r["before"]:
        raise RuntimeError("the control failed")
    assert r["sent"] == 0 and r["state"] not in ("TRANSMITTED", "ACKNOWLEDGED")


@pytest.mark.parametrize("how", ["disarm", "inhibit"])
def test_after_a_stop_the_gateway_still_hears_and_can_be_armed_again(go, how):
    """No repair of GW-13 may cost this."""
    r = go("stop_details")[how]
    assert r["hears"] and r["next"] in ("TRANSMITTED", "ACKNOWLEDGED") and r["next_shown"] == 1 and r["old_shown"] <= 1


def test_disarm_with_nothing_waiting_takes_the_radio_s_permission(go):
    r = go("stop_details")
    assert r["idle_told"] and r["idle_sent"] == 0


@pytest.mark.parametrize("call", ["hd_live", "m17"])
def test_disarm_while_a_call_comes_in(go, call):
    """The Gateway writes nothing to the line during a call, the text waits for the end of the same call. The radio leaves it a second for the stop (contract revision 4)."""
    r = go("stop_during_a_call")[call]
    if (r["nothing"]["before"], r["nothing"]["sent"], r["disarm"]["before"]) != (0, 1, 0):
        raise RuntimeError(f"the control failed: {r}")
    assert r["disarm"]["sent"] == 0


@pytest.mark.parametrize("call", ["hd_live", "m17"])
def test_until_then_the_stop_is_not_called_confirmed_and_the_radio_s_own_inhibit_works(go, call):
    """The text that never went out is not called sent or unknown either: it is still the Gateway's (contract revision 4 says that it was not on air)."""
    r = go("stop_during_a_call")[call]
    assert r["disarm"]["told"] == ["pending", "receiving"] and r["disarm"]["state"] == "QUEUED" and r["radio_inhibit"]["sent"] == 0


def test_a_new_program_that_says_get_info_asks_the_operator_after_a_crash_too(go):
    assert go("crashed_gateway")["get_info"] == 0


@pytest.mark.parametrize("how", ["silent", "ping", "status", "follows"])
def test_nobody_inherits_the_permission_of_a_crashed_gateway(go, how):
    """About a second after the last word of the dead one. It cannot say goodbye, so GW-13's repair does not help here."""
    assert go("crashed_gateway")[how] == 0


@pytest.mark.parametrize("how", ["silent", "ping", "status", "follows", "get_info"])
def test_nobody_inherits_it_after_that(go, how):
    assert go("crashed_gateway_later")[how] == 0


def test_a_crashed_gateway_that_is_started_again_disarms_the_radio_first(go):
    """What a service manager does. The text that waited in the radio is taken back before it could go."""
    r = go("crashed_and_restarted")
    assert r["before"] == 0 and 4 in r["first"][:3] and r["stop"]["state"] == "confirmed" and r["sent"] == 0


@pytest.mark.parametrize("how", ["clear", "short"])
def test_what_went_out_is_called_transmitted(go, how):
    r = go("truth")[how]
    assert (r["state"], r["sent"], r["shown"]) == ("TRANSMITTED", 1, 1)


def test_the_gateway_never_says_transmitted_before_it_is_true(go):
    r = go("truth")["long"]
    assert r["false_for_s"] <= .3 and (r["state"] == "TRANSMITTED") == (r["sent"] == 1)


def test_no_text_twice_whatever_the_channel_and_the_cable_do(go):
    assert all(x["sent"] <= 1 and x["shown"] <= 1 for x in go("truth").values())

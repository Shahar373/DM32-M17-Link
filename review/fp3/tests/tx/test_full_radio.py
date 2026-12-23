# SPDX-License-Identifier: MIT
"""SIMULATION: the image that transmits HD (fulldx), whole radios with their host link (full_radio.py). Its own process for each scenario."""
import json
import os
import pathlib
import subprocess
import sys

import pytest

HERE = pathlib.Path(__file__).parent
SEEDS = int(os.environ.get("FP3_FULL_SEEDS", 6))


@pytest.fixture(scope="module")
def go(tree):
    t = tree("fulldx")
    if not (t / "research/m17link-hd-voice-data/_work/native/libradio.so").exists():
        pytest.skip("libradio.so not built (setup.sh --firmware)")

    def f(*a):
        p = subprocess.run([sys.executable, str(HERE / "full_radio.py"), str(t), *map(str, a)], capture_output=True, text=True, timeout=300,
                           env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        if p.returncode:
            raise RuntimeError(p.stderr[-3000:])
        r = json.loads(p.stdout.splitlines()[-1][7:])
        print(r)
        return r
    return f


def test_a_burst_of_the_computer_is_sent_once_for_each_request(go):
    """The same request again is answered, not sent. Another burst with the same id, as from a restarted program, is sent (CT-01)."""
    r = go("raw_burst")
    assert r["armed"] and r["hello"][2] == 64 and (r["first"], r["repeated"], r["other"]) == (1, 0, 1)
    assert [s for _, s, _ in r["states"]].count("done") == 3


def test_nothing_is_sent_without_the_question_right_before(go):
    """FW-09 at the radio's own port: even the armed computer sends only right after a status request. With it, the same three go out."""
    r = go("not_asked")
    assert all(armed and (n > 0) == k.endswith(", asked") for k, (armed, n) in r.items()) and len(r) == 6, r


def test_a_waiting_burst_is_withdrawn(go):
    r = go("withdrawn")
    assert r["nothing"]["bursts"] == 1
    assert all(r[k]["bursts"] == 0 and r[k]["keyed"] == 0 for k in ("abort", "disarm", "gone", "inhibit")), r
    assert r["ptt"]["bursts"] == 0 and r["ptt"]["states"][-1][1:] == ["refused", 7]


def test_a_waiting_m17_packet_is_withdrawn(go):
    """The same for a standard M17 packet, which the control sends: Disarm or Abort, then the channel clears."""
    r = go("m17_packet_withdrawn")
    if r["nothing"] != 1:
        raise RuntimeError("the control did not send")
    assert (r["disarm"], r["abort"]) == (0, 0), r


def test_only_the_computer_s_own_packet_is_taken_back(go):
    """FW-01's fix and the operator's own message, which uses the same slot. A new program (GET_INFO out of sequence) ends the old one's packet too."""
    r = go("whose_message")
    assert all(v["sent"] == 1 and v["state"] == "sent" for k, v in r.items() if k.startswith("operator")), r
    assert r["computer, nothing"]["sent"] == 1 and all(r[f"computer, {k}"]["sent"] == 0 for k in ("new_program", "disarm", "abort")), r


def test_disarm_cuts_a_packet_on_the_air_and_the_radio_goes_on(go):
    r = go("cut_on_air")
    assert r["cut"] < r["whole"] / 3 and not r["keyed_after"], r
    assert sorted(x.split()[0] for x in r["shown"]) == ["again", "from", "whole"], r


def test_repeats_without_a_key_are_three_at_most_and_end(go):
    """K12. Nobody answers: three transmissions in all. TX inhibit and a channel change end the rest for good; the other radio shows the text once."""
    r = go("repeats")
    assert all(v["first"] + v["later"] - (k == "ptt") <= 3 and v["shown"] == 1 and v["state"] == "unknown" for k, v in r.items()), r
    assert all(r[k]["later"] == 0 for k in ("inhibit", "inhibit_then_off", "channel")) and r["nothing"]["later"] == 2, r


def test_ready_made_hebrew_replies_arrive_as_hebrew(go):
    """UI-01, closed on this branch. The letters are in the catalog's one-byte encoding, as the image has them."""
    r = go("ready_made_replies")
    assert len(r["sent"]) == 4 and r["got"] == r["sent"]


def test_hd_live_from_a_computer(go):
    """Contract revision 3: each call sent at most once, exactly one final state, the frames unchanged, and every way to take the permission back ends it."""
    r = go("hd_live_usb")
    assert all(v["armed"] and v["info"][:3] == [1, 14, 1] and not v["keyed"] for v in r.values())
    want = dict(whole=(1, [[3, 0]]), disarm=(1, [[5, 0]]), abort_kiss=(1, [[5, 0]]), v_abort=(1, [[5, 0]]), new_program=(1, [[5, 0]]), inhibit=(1, [[5, 9]]),
                silence=(1, [[5, 13]]), carrier=(0, [[4, 2]]), mode_off=(0, [[4, 10]]), unarmed=(0, [[4, 3]]), again=(1, [[3, 0], [3, 0]]),
                m17_text_meanwhile=(1, [[3, 0]]), burst_meanwhile=(1, [[3, 0]]))
    assert {k: (r[k]["sent"], r[k]["last"]) for k in want} == want
    assert r["cable"]["sent"] == 1 and r["ptt_before"]["sent"] == 0 and r["burst_meanwhile"]["refused"] == ["refused", 1] and r["m17_text_meanwhile"]["texts"] == 0
    assert all(r[k]["exact"] and r[k]["there"] == 60 for k in ("whole", "again", "m17_text_meanwhile", "burst_meanwhile"))
    assert all(r[k]["exact"] and r[k]["there"] < 60 and r[k]["tail"] < .5 for k in ("disarm", "abort_kiss", "v_abort", "new_program", "inhibit"))
    assert r["cable"]["tail"] < 1.5 and r["silence"]["tail"] < 1.5


@pytest.mark.parametrize("seed", range(1, SEEDS + 1))
def test_random_live_messages(go, seed):
    r = go("fuzz_live", seed)
    assert not r["bad"] and r["works"] == [1, [[3, 0]]] and r["calls"] > 5 and not r["keyed"], r


def test_ptt_wins_against_a_burst(go):
    r = go("ptt_in_a_burst")
    assert r["states"][-1][1:] == ["aborted", 7] and r["calls"] == 1 and r["keyed"] == 0 and r["rms"] > 1000


def test_leaving_hd_data_during_a_burst(go):
    r = go("mode_changed_in_a_burst")
    assert r["states"][-1][1] in ("done", "aborted") and (r["keyed"], r["running"]) == (0, 0)


def test_after_the_computer_left(go):
    r = go("the_computer_leaves")
    assert (r["sent_after_the_computer_left"], r["sent_unarmed"], r["sent_after_arming"]) == (0, 0, 1) and not r["hello"] and r["own_messages"] >= 3


def test_answers_only_when_the_operator_allows_them(go):
    r = go("receipts")
    assert r["off"]["sent"] == r["on, TX inhibit"]["sent"] == 0 and r["on"]["sent"] == 1
    assert (r["off"]["state"], r["on"]["state"]) == ("unknown", "delivered") and all(x["inbox"] == 1 for x in r.values())


def test_hd_voice_both_ways_with_an_interruption(go):
    """HD-04, with the image that can meet it: B presses PTT during A's HD call and hears the next calls, HD and standard M17."""
    r = go("hd_voice_interrupted")
    a, b = r["listened"], r["pressed"]
    assert b["b_calls"] == 1 and b["silence"] == 0 and min(b["next_hd_call"], b["next_m17_call"]) > 1000
    assert abs(b["next_hd_call"] - a["next_hd_call"]) < .1 * a["next_hd_call"]


def test_texts_both_ways_with_bursts_lost(go):
    r = go("lossy")
    assert all(r[k]["twice"] == 0 and r[k]["false"] == [] for k in "ab") and sum(s == "delivered" for k in "ab" for _, s in r[k]["states"]) >= 8


@pytest.mark.parametrize("seed", range(1, SEEDS + 1))
def test_random_operation(go, seed):
    r = go("fuzz", seed)
    assert r["bad"] == [] and r["answered_twice"] == 0 and r["starts"] > 10
    assert r["works"]["burst"] == 1 and r["works"]["text"] == "delivered" and r["works"]["voice"] > 1000


def test_a_new_radio_sends_nothing_a_computer_asks(go):
    """K19, TX inhibit with nothing saved: no packet, burst or control command keys the radio. The same program keys it once the operator
    has switched the inhibit off at the radio."""
    r = go("fresh_radio")
    assert r["fresh"]["keyed"] == 0 and "done" not in r["fresh"]["states"], r
    assert r["operator_enabled"]["keyed"] > 0 and "done" in r["operator_enabled"]["states"], r

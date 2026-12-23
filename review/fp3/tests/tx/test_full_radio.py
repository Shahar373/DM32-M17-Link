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


def test_a_waiting_burst_is_withdrawn(go):
    r = go("withdrawn")
    assert r["nothing"]["bursts"] == 1
    assert all(r[k]["bursts"] == 0 and r[k]["keyed"] == 0 for k in ("abort", "disarm", "gone", "inhibit")), r
    assert r["ptt"]["bursts"] == 0 and r["ptt"]["states"][-1][1:] == ["refused", 7]


@pytest.mark.finding("FW-01")
def test_a_waiting_m17_packet_is_withdrawn(go):
    """The same for a standard M17 packet, which the control sends: Disarm or Abort, then the channel clears."""
    r = go("m17_packet_withdrawn")
    if r["nothing"] != 1:
        raise RuntimeError("the control did not send")
    assert (r["disarm"], r["abort"]) == (0, 0), r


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

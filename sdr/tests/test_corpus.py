# SPDX-License-Identifier: MIT
"""The offline replay corpus decodes to exactly what ``sdr/corpus/expected.json`` records (SYNTHETIC, HOST), and the truth the
generator wrote is what was decoded for the clean cases."""
import importlib.util
import json
import pathlib

import pytest

pytest.importorskip("m17link.core")
P = pathlib.Path(__file__).resolve().parents[1] / "corpus" / "make_corpus.py"
spec = importlib.util.spec_from_file_location("make_corpus", P)
mc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mc)
EXP = json.loads((P.parent / "expected.json").read_text())


@pytest.mark.parametrize("i,case", list(enumerate(mc.CASES)), ids=[c["id"] for c in mc.CASES])
def test_case_decodes_as_recorded(i, case):
    r, _ = mc.run_case(case, i)
    assert mc.same(json.loads(json.dumps(r)), {k: v for k, v in EXP[case["id"]].items() if k != "case"})


def test_clean_cases_decode_to_what_was_sent():
    ev = lambda cid, t: [e for e in EXP[cid]["observed"]["events"] if e["type"] == t]       # noqa: E731
    assert ev("text_clean", "packet")[0]["text"] == "hello from the corpus" and ev("text_clean", "packet")[0]["vd_id"] == 0x1001
    assert [ev(c, "ack")[0]["result"] for c in ("ack_ok", "ack_duplicate", "ack_rejected")] == [0, 1, 2]
    assert [e["vd_repeat"] for e in ev("text_retry_pair", "packet")] == [False, True]
    loc = ev("position_v1_clean", "location")[0]
    assert (loc["latitude"], loc["longitude"], loc["fix_time"], loc["position_source"]) == (31.5, 34.5, None, None)
    v = ev("voice_clean_2s", "voice")[0]
    assert v["duration_s"] == 2.0 and v["stats"]["frames_lost_min"] == 0 and v["stats"]["tail_unknown"] is False
    assert ev("voice_no_eos", "voice")[0]["stats"]["tail_unknown"] is True
    assert ev("voice_late_entry", "voice")[0]["stats"]["frames_lead_missing"] > 0
    assert not [e for e in EXP["silence"]["observed"]["events"] if e["type"] != "activity"]
    assert "OTHER_ACTIVITY" in [e["state"] for e in ev("non_m17_carrier", "activity")]

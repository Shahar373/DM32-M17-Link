# SPDX-License-Identifier: MIT
"""c1a_report: parsing and verdicts. Every value here is SYNTHETIC test input, not a radio measurement."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools", "diagnostics"))
import c1a_report as C  # noqa: E402

GOOD = """c2.c1600_dec_crc=0xdf13a4ab
c2.c1600_dec_cycles=1176000
c2.c1600_dec_mean=900000
c2.c1600_enc_cycles=600000
c2.c1600_enc_mean=500000
c2.dec_cycles=400000
c2.audio_free=1500
"""
TASKS = '{"health.heap_min_free": "4096", "health.deadline_misses": "0", "health.stack_free.ui": "380", ' \
        '"apps.slot_ring_hwm": "3", "apps.slots_dropped": "0"}'


def run(tmp_path, *texts, **kw):
    paths = []
    for i, t in enumerate(texts):
        p = tmp_path / f"in{i}.txt"
        p.write_text(t)
        paths.append(str(p))
    out = tmp_path / "r.md"
    args = paths + ["-o", str(out)] + [x for k, v in kw.items() for x in (f"--{k.replace('_', '-')}", str(v))]
    return C.main(args), out.read_text()


def test_pass_converts_cycles_at_84mhz(tmp_path):
    rc, md = run(tmp_path, GOOD, TASKS, sha256="ab" * 32)
    assert rc == 0 and "**Result: PASS**" in md
    assert "14.00 ms (70 % of 20 ms" in md            # 1,176,000 / 84 MHz
    assert "84 MHz" in md and "measures nothing" in md and "ab" * 32 in md


def test_crc_mismatch_and_slow_decode_fail(tmp_path):
    rc, md = run(tmp_path, GOOD.replace("df13a4ab", "00000001"), TASKS)
    assert rc == 1 and "**Result: FAIL**" in md
    rc, md = run(tmp_path, GOOD.replace("1176000", "1500000"), TASKS)       # 17.9 ms: over the 16 ms limit
    assert rc == 1
    rc, md = run(tmp_path, GOOD.replace("1176000", "1500000"), TASKS, margin_pct=5)
    assert rc == 0                                      # under 19 ms with a 5 % margin


def test_missing_values_are_incomplete_not_pass(tmp_path):
    rc, md = run(tmp_path, "c2.c1600_dec_crc=0xdf13a4ab\n")
    assert rc == 2 and "INCOMPLETE" in md and "NOT GIVEN" in md


def test_jsonl_and_csv_inputs(tmp_path):
    jl = "\n".join(json.dumps({"health.heap_min_free": h}) for h in ("9000", "1000"))   # the last record wins
    rc, md = run(tmp_path, GOOD, jl)
    assert rc == 1 and "1000 B" in md
    csv_text = "health.heap_min_free,health.deadline_misses\n5000,0\n4000,2\n"
    assert C.parse_text(csv_text) == {"health.heap_min_free": "4000", "health.deadline_misses": "2"}
    rc, md = run(tmp_path, GOOD, csv_text)
    assert rc == 1                                      # 2 deadline misses


def test_replay_does_not_override_scheduled_peak(tmp_path):
    replay = "c2.c1600_ns0=840000\nc2.c1600_ns1=924000\n"
    rc, md = run(tmp_path, GOOD.replace("1176000", "2019202") + replay, TASKS)
    assert rc == 1 and "24.04 ms" in md and "10.00 ms" in md and "11.00 ms" in md
    rc, md = run(tmp_path, GOOD + replay.replace("840000", "2019202"), TASKS)
    assert rc == 0 and "24.04 ms" in md


def test_windows_bom_and_invalid_readings(tmp_path):
    p = tmp_path / "bench.txt"
    for encoding in ("utf-16", "utf-8-sig"):
        p.write_bytes((GOOD + "tasks.heap_min_free=4096\n").encode(encoding))
        assert C.main([str(p)]) == 0
    for bad in ("0", "-1", "NaN", "inf"):
        assert run(tmp_path, GOOD.replace("1176000", bad), TASKS)[0] == 2


def test_dsp_full_frame_is_not_a_half_deadline(tmp_path):
    rc, md = run(tmp_path, GOOD + "c2.dq40=84000\nc2.env40=1680000\nc2.syn40=420000\n", TASKS)
    assert rc == 0 and "20.000 ms per 40 ms frame" in md and "5.000 ms" in md


C16 = """c16.cyc_ms=84000
c16.cold=1008000
c16.h0_max=1680000
c16.h1_max=1092000
c16.p50=1008000
c16.p90=1092000
c16.p95=1176000
c16.own_max=1092000
c16.own_mean=1000000
c16.stolen_max=672000
c16.stolen_sum=700000
c16.preempted=3
c16.switches=5
c16.steal_longest=588000
c16.steal_slice=420000
c16.steal_by=dmr
c16.over16=1
c16.over20=0
c16.own_over16=0
c16.miss_run=0
c16.n=40
c16.hist=0,10,28,1,0,1,0,0
"""


def test_breakdown_explains_a_slow_peak_without_changing_the_gate(tmp_path):
    # A 20.0 ms scheduled peak of which 8 ms was another task: the gate still fails on the wall peak
    rc, md = run(tmp_path, GOOD.replace("1176000", "1680000") + C16, TASKS)
    assert rc == 1 and "**Result: FAIL**" in md
    assert "the decode itself fits (13.00 ms own)" in md and "longest absence by dmr" in md
    assert "84.000 MHz (+0.0 % vs the rate used)" in md and "0,10,28,1,0,1,0,0" in md
    assert "| DIAG | halves another task ran inside (of 40) | 3 |" in md


def test_breakdown_blames_the_codec_when_own_time_is_slow(tmp_path):
    rc, md = run(tmp_path, GOOD.replace("1176000", "1680000") + C16.replace("own_max=1092000", "own_max=1600000"),
                 TASKS)
    assert rc == 1 and "the decode alone exceeds the margin (19.05 ms own time)" in md


def test_breakdown_flags_a_counter_rate_mismatch(tmp_path):
    rc, md = run(tmp_path, GOOD + C16.replace("cyc_ms=84000", "cyc_ms=168000"), TASKS)
    assert rc == 0 and "**CHECK**" in md and "run again with" in md
    rc, md = run(tmp_path, GOOD + C16.replace("cyc_ms=84000", "cyc_ms=168000"), TASKS, tick_hz=168e6)
    assert "**CHECK**" not in md

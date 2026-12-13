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

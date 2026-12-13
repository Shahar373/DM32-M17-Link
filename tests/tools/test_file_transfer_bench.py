# SPDX-License-Identifier: MIT
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "tools/benchmark"))
import file_transfer as FT  # noqa: E402


def test_air_time_formulas_match_m17_framing():
    assert FT.stream_air(3836) == (0.080 + 240 * 0.040, 240)
    assert FT.stream_air(12) == (0.120, 1) and FT.stream_air(13)[1] == 2
    from m17link.bearer import packet_air_time
    assert FT.packet_air(800)[0] == packet_air_time(800)


def test_clean_channel_cases_succeed_and_oversize_is_reported():
    ok = FT.run("stream + APL fragments (1 KB)", 3000, 0.0, 1, 400.0, 0.3)
    assert ok["ok"] and ok["fragments"] == 3 and ok["goodput_bps"] > 1000
    big = FT.run("packet (1 datagram)", 1000, 0.0, 1, 400.0, 0.3)
    assert big["ok"] is None and "limit" in big["note"]

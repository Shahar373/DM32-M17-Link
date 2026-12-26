# SPDX-License-Identifier: MIT
"""G-16: S5's research is optional: absent, partial or broken files never fail the lab (HOST, SYNTHETIC files)."""
import pytest

from test_fp31_s6_lab_api import A, app_for

SYSTEM = "scenario,algorithm,usable,frames_right\ns1,fixed HD,0.9,0.95\n"


def client(tmp_path, files):
    c = app_for(tmp_path)
    d = tmp_path / "research"
    d.mkdir()
    for name, data in files.items():
        (d / name).write_bytes(data.encode() if isinstance(data, str) else data)
    c.service.research_dir = d
    return c


def test_absent_and_partial(tmp_path):
    out = client(tmp_path, {}).get(f"{A}/research").json()
    assert out["available"] is False
    (tmp_path / "research" / "system.csv").write_text(SYSTEM)
    out = app_for(tmp_path).service
    out.research_dir = tmp_path / "research"
    assert out.research()["available"] and out.research()["text"] == []


@pytest.mark.parametrize("files", [
    {"system.csv": "a,b\n1,2\n"}, {"system.csv": b"\xff\xfe\x00"}, {"system.csv": SYSTEM + "only-one-cell\n"},
    {"system.csv": SYSTEM, "delivery.csv": "scenario,kind,direction,how,delivered\ns1\n"},
    {"system.csv": "scenario,algorithm,usable,frames_right\n" + "x" * 200000 + ",a,1,1\n"},
], ids=["columns", "bytes", "short row", "short delivery row", "huge field"])
def test_broken_files_are_said_to_be_so_in_hebrew(tmp_path, files):
    r = client(tmp_path, files).get(f"{A}/research")
    assert r.status_code < 500 and r.json()["error"] == "bad_research"
    assert "קובצי המחקר אינם תקינים" in r.json()["detail"]

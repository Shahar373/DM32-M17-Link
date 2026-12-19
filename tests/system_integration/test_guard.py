"""The junit guard itself: a plain skip, a missing test or a different xfail must not pass for the expected G-3 xfail."""
import importlib.util
import pathlib
import textwrap

G = pathlib.Path(__file__).resolve().parents[2] / "tools" / "system_integration" / "guard.py"
spec = importlib.util.spec_from_file_location("si_guard", G)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


def junit(tmp_path, cases):
    body = "".join(f'<testcase name="{n}">{x}</testcase>' for n, x in cases)
    p = tmp_path / "j.xml"
    p.write_text(f'<testsuites><testsuite>{body}</testsuite></testsuites>')
    return str(p)


XF = '<skipped type="pytest.xfail" message="G-3"/>'
SK = '<skipped type="pytest.skip" message="no tree"/>'


def run(tmp_path, cases, total=4):
    return guard.check(junit(tmp_path, cases), total, ["g3"])[0]


def test_accepts_exactly_the_expected_xfail(tmp_path):
    assert run(tmp_path, [("a", ""), ("b", ""), ("c", ""), ("g3", XF)]) == []


def test_rejects_a_plain_skip_replacing_the_xfail(tmp_path):
    assert run(tmp_path, [("a", ""), ("b", ""), ("c", ""), ("g3", SK)])


def test_rejects_an_unrelated_skip_next_to_the_xfail(tmp_path):
    assert run(tmp_path, [("a", ""), ("b", SK), ("c", ""), ("g3", XF)])


def test_rejects_a_missing_g3_test(tmp_path):
    assert run(tmp_path, [("a", ""), ("b", ""), ("c", "")], total=3)


def test_rejects_g3_fixed_or_renamed(tmp_path):
    assert run(tmp_path, [("a", ""), ("b", ""), ("c", ""), ("g3", "")])               # passes -> not xfail -> must be noticed
    assert run(tmp_path, [("a", ""), ("b", ""), ("c", ""), ("other", XF)])


def test_rejects_a_failure_and_a_wrong_total(tmp_path):
    assert run(tmp_path, [("a", ""), ("b", '<failure message="x"/>'), ("c", ""), ("g3", XF)])
    assert run(tmp_path, [("a", ""), ("g3", XF)])
